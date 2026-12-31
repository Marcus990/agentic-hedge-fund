"""Storage for SEC filings and the progress made through them."""

import sqlite3
from collections.abc import Iterable
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated

from pydantic import Field, StringConstraints

from hedgefund.db.connection import transaction
from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol


class FilingKind(StrEnum):
    """Forms that are read. Amendments share the kind of the form they amend."""

    INSIDER_TRADE = "4"
    EVENT = "8-K"
    ANNUAL_REPORT = "10-K"
    QUARTERLY_REPORT = "10-Q"
    ACTIVIST_STAKE = "13D"


class Filing(DomainModel):
    accession_number: Annotated[str, StringConstraints(pattern=r"^\d{10}-\d{2}-\d{6}$")]
    symbol: Symbol
    cik: Annotated[int, Field(gt=0)]
    kind: FilingKind
    form: NonEmptyStr
    filed_on: date
    public_on: date
    """The later of the filing date and the day the index listed it."""
    path: Annotated[str, StringConstraints(pattern=r"^edgar/data/\d+/[\d-]+\.txt$")]


Followed = tuple[Symbol, int]
"""A symbol and its CIK."""

_COLUMNS = tuple(Filing.model_fields)


class FilingRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def searched_on(self, day: date) -> frozenset[Followed]:
        """Companies already searched for in the index of `day`."""
        rows = self._connection.execute(
            "SELECT symbol, cik FROM sec_index_days WHERE day = ?", (day.isoformat(),)
        )
        return frozenset((row["symbol"], row["cik"]) for row in rows)

    def record_day(self, day: date, followed: Iterable[Followed], filings: Iterable[Filing]) -> int:
        """Store a day's filings with the fact that it was searched. Returns how many are new."""
        placeholders = ", ".join("?" for _ in _COLUMNS)
        added = 0
        with transaction(self._connection):
            for filing in filings:
                values = filing.model_dump(mode="json")
                cursor = self._connection.execute(
                    f"INSERT INTO sec_filings ({', '.join(_COLUMNS)}) "  # noqa: S608
                    f"VALUES ({placeholders}) ON CONFLICT DO NOTHING",
                    tuple(values[column] for column in _COLUMNS),
                )
                added += cursor.rowcount
            self._connection.executemany(
                "INSERT INTO sec_index_days (day, symbol, cik) VALUES (?, ?, ?) "
                "ON CONFLICT DO NOTHING",
                [(day.isoformat(), symbol, cik) for symbol, cik in followed],
            )
        return added

    def pending(self, kinds: Iterable[FilingKind]) -> tuple[Filing, ...]:
        """Unprocessed filings of these kinds, oldest first, including earlier failures."""
        wanted = frozenset(kinds)
        rows = self._connection.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM sec_filings "  # noqa: S608
            "WHERE processed_at IS NULL ORDER BY public_on, accession_number, symbol"
        )
        filings = (Filing.model_validate(dict(row)) for row in rows)
        return tuple(filing for filing in filings if filing.kind in wanted)

    def mark_processed(self, filing: Filing, at: datetime) -> None:
        self._update(filing, processed_at=at.isoformat(), last_error=None)

    def mark_failed(self, filing: Filing, error: str) -> None:
        """Record why a filing could not be read. It stays pending and is tried again."""
        self._update(filing, processed_at=None, last_error=error)

    def failures(self) -> tuple[tuple[Filing, str], ...]:
        """Filings whose last attempt failed, with the reason."""
        rows = self._connection.execute(
            f"SELECT {', '.join(_COLUMNS)}, last_error FROM sec_filings "  # noqa: S608
            "WHERE last_error IS NOT NULL ORDER BY public_on, accession_number, symbol"
        )
        found = []
        for row in rows:
            values = dict(row)
            error = values.pop("last_error")
            found.append((Filing.model_validate(values), error))
        return tuple(found)

    def _update(self, filing: Filing, *, processed_at: str | None, last_error: str | None) -> None:
        self._connection.execute(
            "UPDATE sec_filings SET processed_at = ?, last_error = ? "
            "WHERE accession_number = ? AND symbol = ?",
            (processed_at, last_error, filing.accession_number, filing.symbol),
        )
