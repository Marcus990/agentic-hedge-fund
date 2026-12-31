"""Storage for what the SEC says about each listed symbol."""

import sqlite3
from typing import Annotated

from pydantic import Field

from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol, UtcDatetime


class SecurityRecord(DomainModel):
    """The SEC's own values. `None` means the SEC gives none."""

    symbol: Symbol
    cik: Annotated[int, Field(gt=0)]
    sic: int | None = None
    exchange: NonEmptyStr | None = None
    retrieved_at: UtcDatetime


class SecurityRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def get(self, symbol: str) -> SecurityRecord | None:
        row = self._connection.execute(
            "SELECT symbol, cik, sic, exchange, retrieved_at FROM sec_securities WHERE symbol = ?",
            (symbol,),
        ).fetchone()
        return None if row is None else SecurityRecord.model_validate(dict(row))

    def save(self, record: SecurityRecord) -> None:
        """Store a record, replacing any earlier one for the symbol."""
        values = record.model_dump(mode="json")
        self._connection.execute(
            "INSERT INTO sec_securities (symbol, cik, sic, exchange, retrieved_at) "
            "VALUES (:symbol, :cik, :sic, :exchange, :retrieved_at) "
            "ON CONFLICT (symbol) DO UPDATE SET cik = excluded.cik, sic = excluded.sic, "
            "exchange = excluded.exchange, retrieved_at = excluded.retrieved_at",
            values,
        )

    def remove(self, symbol: str) -> None:
        self._connection.execute("DELETE FROM sec_securities WHERE symbol = ?", (symbol,))
