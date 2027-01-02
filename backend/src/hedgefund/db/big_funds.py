"""Storage for how many large investors hold each share."""

import sqlite3
from collections.abc import Mapping
from datetime import date
from typing import Annotated, NamedTuple

from pydantic import Field

from hedgefund.db.connection import transaction
from hedgefund.domain.base import DomainModel, NonEmptyStr


class FundQuarter(DomainModel):
    """The two days that are compared, and who is counted."""

    file: NonEmptyStr
    day: date
    day_before: date
    published_on: date
    investors: Annotated[int, Field(gt=0)]
    """Large investors that reported both times. Only they are counted."""


class Holders(NamedTuple):
    now: int
    before: int


class BigFundRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def quarter(self) -> FundQuarter | None:
        row = self._connection.execute("SELECT * FROM fund_quarters").fetchone()
        return None if row is None else FundQuarter.model_validate(dict(row))

    def replace(self, quarter: FundQuarter, holders: Mapping[str, Holders]) -> None:
        with transaction(self._connection):
            self._connection.execute("DELETE FROM fund_quarters")
            self._connection.execute("DELETE FROM fund_holders")
            self._connection.execute(
                "INSERT INTO fund_quarters (file, day, day_before, published_on, investors) "
                "VALUES (:file, :day, :day_before, :published_on, :investors)",
                quarter.model_dump(mode="json"),
            )
            self._connection.executemany(
                "INSERT INTO fund_holders (symbol, now, before) VALUES (?, ?, ?)",
                [(symbol, *counts) for symbol, counts in holders.items()],
            )

    def holders(self, symbol: str) -> Holders | None:
        row = self._connection.execute(
            "SELECT now, before FROM fund_holders WHERE symbol = ?", (symbol,)
        ).fetchone()
        return None if row is None else Holders(row["now"], row["before"])
