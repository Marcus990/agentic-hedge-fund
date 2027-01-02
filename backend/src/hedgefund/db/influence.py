"""Storage for how much each analyst and source counts."""

import sqlite3
from uuid import UUID

from hedgefund.domain.base import UtcDatetime
from hedgefund.domain.influence import Influence


class InfluenceRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def current(self) -> Influence:
        """The newest levels, or the defaults if nothing was ever changed."""
        row = self._connection.execute(
            "SELECT body FROM influence_changes ORDER BY version DESC LIMIT 1"
        ).fetchone()
        return Influence() if row is None else Influence.model_validate_json(row["body"])

    def add(self, influence: Influence, *, changed_at: UtcDatetime, device_id: UUID) -> None:
        self._connection.execute(
            "INSERT INTO influence_changes (body, changed_at, device_id) VALUES (?, ?, ?)",
            (influence.model_dump_json(), changed_at.isoformat(), str(device_id)),
        )
