"""Storage for sourced facts."""

import sqlite3
from collections.abc import Iterable
from datetime import datetime

from hedgefund.db.connection import transaction
from hedgefund.domain.research import Fact

_COLUMNS = tuple(Fact.model_fields)


class ConflictingFactError(ValueError):
    """A stored fact has the same id but different content."""


class FactRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def add_many(self, facts: Iterable[Fact]) -> int:
        """Store new facts and return how many were added.

        Collecting the same fact again is harmless and keeps the first
        retrieval time. Reusing an id for different content is an error.
        """
        added = 0
        with transaction(self._connection):
            for fact in facts:
                existing = self.get(fact.id)
                if existing is None:
                    self._insert(fact)
                    added += 1
                elif existing != fact.model_copy(update={"retrieved_at": existing.retrieved_at}):
                    raise ConflictingFactError(fact.id)
        return added

    def get(self, fact_id: str) -> Fact | None:
        row = self._connection.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone()
        return None if row is None else Fact.model_validate(dict(row))

    def for_symbol(self, symbol: str, *, known_by: datetime) -> tuple[Fact, ...]:
        """Facts already published and collected by `known_by`, oldest first."""
        rows = self._connection.execute(
            "SELECT * FROM facts WHERE symbol = ? ORDER BY published_at, id", (symbol,)
        )
        facts = (Fact.model_validate(dict(row)) for row in rows)
        return tuple(f for f in facts if max(f.published_at, f.retrieved_at) <= known_by)

    def _insert(self, fact: Fact) -> None:
        values = fact.model_dump(mode="json")
        placeholders = ", ".join("?" for _ in _COLUMNS)
        self._connection.execute(
            f"INSERT INTO facts ({', '.join(_COLUMNS)}) VALUES ({placeholders})",  # noqa: S608
            tuple(values[column] for column in _COLUMNS),
        )
