"""Storage for the list of US-listed securities."""

import sqlite3
from collections.abc import Collection
from datetime import datetime

from hedgefund.db.connection import transaction
from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol, UtcDatetime


class Listing(DomainModel):
    """One security as the source describes it. `None` means the source gave no value."""

    symbol: Symbol
    name: NonEmptyStr
    type_code: NonEmptyStr | None = None
    exchange: NonEmptyStr | None = None


class SuspiciousListError(ValueError):
    """The new list is too short to be the whole market. The old one was kept."""


class ListingRepository:
    def __init__(self, connection: sqlite3.Connection, *, min_size: int = 5000) -> None:
        self._connection = connection
        self._min_size = min_size

    def replace(self, listings: Collection[Listing], retrieved_at: datetime) -> None:
        """Swap in a complete new list, so delisted securities disappear."""
        if len(listings) < self._min_size:
            raise SuspiciousListError(f"{len(listings)} listings, expected {self._min_size}")
        with transaction(self._connection):
            self._connection.execute("DELETE FROM listings")
            self._connection.executemany(
                "INSERT INTO listings (symbol, name, type_code, exchange, retrieved_at) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        item.symbol,
                        item.name,
                        item.type_code,
                        item.exchange,
                        retrieved_at.isoformat(),
                    )
                    for item in listings
                ],
            )

    def retrieved_at(self) -> datetime | None:
        row = self._connection.execute("SELECT max(retrieved_at) AS at FROM listings").fetchone()
        return None if row["at"] is None else _utc(row["at"])

    def get(self, symbol: str) -> Listing | None:
        row = self._connection.execute(
            "SELECT symbol, name, type_code, exchange FROM listings WHERE symbol = ?", (symbol,)
        ).fetchone()
        return None if row is None else Listing.model_validate(dict(row))


def _utc(text: str) -> UtcDatetime:
    return datetime.fromisoformat(text)
