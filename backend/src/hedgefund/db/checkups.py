"""Storage for what the monitor said about each holding."""

import sqlite3
from uuid import UUID

from hedgefund.domain.checkups import Checkup


class CheckupRepository:
    """Check-ups are added once and never changed. Callers must verify them first."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def add(self, run_id: UUID, checkup: Checkup) -> None:
        self._connection.execute(
            "INSERT INTO checkups (id, run_id, symbol, created_at, body) VALUES (?, ?, ?, ?, ?)",
            (
                str(checkup.id),
                str(run_id),
                checkup.symbol,
                checkup.created_at.isoformat(),
                checkup.model_dump_json(),
            ),
        )

    def latest(self, symbol: str) -> Checkup | None:
        row = self._connection.execute(
            "SELECT body FROM checkups WHERE symbol = ? "
            "ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (symbol,),
        ).fetchone()
        return None if row is None else Checkup.model_validate_json(row["body"])

    def count(self, run_id: UUID) -> int:
        row = self._connection.execute(
            "SELECT COUNT(*) AS answers FROM checkups WHERE run_id = ?", (str(run_id),)
        ).fetchone()
        return int(row["answers"])
