"""Storage for cash dividends."""

import sqlite3
from collections.abc import Collection, Iterable
from datetime import date

from hedgefund.db.connection import transaction
from hedgefund.domain.base import DomainModel, NonEmptyStr, Price, Symbol


class Dividend(DomainModel):
    id: NonEmptyStr
    symbol: Symbol
    ex_date: date
    """Whoever held the share before this day gets the dividend."""
    pay_date: date | None = None
    amount: Price
    """US dollars for each share held at that time, before tax."""


class DividendRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def replace(self, symbols: Collection[str], since: date, dividends: Iterable[Dividend]) -> None:
        """Store what is known now, because companies change and cancel dividends."""
        with transaction(self._connection):
            self._connection.executemany(
                "DELETE FROM dividends WHERE symbol = ? AND ex_date >= ?",
                [(symbol, since.isoformat()) for symbol in symbols],
            )
            self._connection.executemany(
                "INSERT INTO dividends (id, symbol, ex_date, pay_date, amount) "
                "VALUES (:id, :symbol, :ex_date, :pay_date, :amount)",
                [dividend.model_dump(mode="json") for dividend in dividends],
            )

    def all(self) -> tuple[Dividend, ...]:
        """Oldest first."""
        rows = self._connection.execute("SELECT * FROM dividends ORDER BY ex_date, id")
        return tuple(Dividend.model_validate(dict(row)) for row in rows)

    def for_symbol(self, symbol: str) -> tuple[Dividend, ...]:
        rows = self._connection.execute(
            "SELECT * FROM dividends WHERE symbol = ? ORDER BY ex_date, id", (symbol,)
        )
        return tuple(Dividend.model_validate(dict(row)) for row in rows)
