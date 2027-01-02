"""Storage for the trades that members of the US Congress report."""

import sqlite3
from collections.abc import Iterable, Mapping
from datetime import date
from enum import StrEnum
from typing import Literal

from hedgefund.db.connection import transaction
from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol


class Chamber(StrEnum):
    HOUSE = "house"
    SENATE = "senate"


class CongressReport(DomainModel):
    id: NonEmptyStr
    member: NonEmptyStr
    published_on: date
    chamber: Chamber = Chamber.HOUSE


class CongressTrade(DomainModel):
    """One kind of trade on one day. The law asks only for a range of dollars."""

    symbol: Symbol
    side: Literal["bought", "sold"]
    traded_on: date
    amount: NonEmptyStr


type Reported = tuple[CongressReport, CongressTrade]


class CongressRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def read_reports(self) -> frozenset[str]:
        rows = self._connection.execute("SELECT id FROM congress_reports")
        return frozenset(row["id"] for row in rows)

    def add(self, report: CongressReport, trades: Iterable[CongressTrade]) -> None:
        with transaction(self._connection):
            self._connection.execute(
                "INSERT INTO congress_reports (id, member, published_on, chamber) "
                "VALUES (:id, :member, :published_on, :chamber)",
                report.model_dump(mode="json"),
            )
            self._connection.executemany(
                "INSERT INTO congress_trades (report_id, symbol, side, traded_on, amount) "
                "VALUES (:report_id, :symbol, :side, :traded_on, :amount)",
                [
                    {"report_id": report.id} | trade.model_dump(mode="json")
                    for trade in dict.fromkeys(trades)
                ],
            )

    def for_symbol(self, symbol: str, traded_since: date) -> tuple[Reported, ...]:
        """The newest report first."""
        rows = self._connection.execute(
            "SELECT r.id, r.member, r.published_on, r.chamber, "
            "t.symbol, t.side, t.traded_on, t.amount "
            "FROM congress_trades t JOIN congress_reports r ON r.id = t.report_id "
            "WHERE t.symbol = ? AND t.traded_on >= ? "
            "ORDER BY r.published_on DESC, t.traded_on DESC, r.id, t.side, t.amount",
            (symbol, traded_since.isoformat()),
        )
        return tuple(
            (_read(CongressReport, dict(row)), _read(CongressTrade, dict(row))) for row in rows
        )


def _read[Model: DomainModel](model: type[Model], row: Mapping[str, object]) -> Model:
    return model.model_validate({key: row[key] for key in model.model_fields})
