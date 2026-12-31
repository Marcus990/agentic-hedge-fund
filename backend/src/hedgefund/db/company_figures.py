"""Storage for the company figures that the market screen reads."""

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class StoredFigures:
    cik: int
    body: str | None
    """JSON owned by the caller, or None if the source had nothing usable."""
    retrieved_at: datetime


class CompanyFiguresRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def save(self, symbol: str, figures: StoredFigures) -> None:
        """Store figures, replacing any earlier ones for the symbol."""
        self._connection.execute(
            "INSERT OR REPLACE INTO company_figures (symbol, cik, body, retrieved_at) "
            "VALUES (?, ?, ?, ?)",
            (symbol, figures.cik, figures.body, figures.retrieved_at.isoformat()),
        )

    def all(self) -> Mapping[str, StoredFigures]:
        rows = self._connection.execute("SELECT * FROM company_figures ORDER BY symbol")
        return {
            row["symbol"]: StoredFigures(
                cik=row["cik"],
                body=row["body"],
                retrieved_at=datetime.fromisoformat(row["retrieved_at"]),
            )
            for row in rows
        }
