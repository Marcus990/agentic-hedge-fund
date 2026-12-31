"""Storage for the owner's preferences and risk limits."""

import sqlite3
from uuid import UUID

from hedgefund.domain.base import UtcDatetime
from hedgefund.domain.portfolio import Preferences


class PreferencesRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def current(self) -> Preferences:
        """The newest version, or the cautious defaults if nothing was ever saved.

        A stored version that no longer validates raises. Falling back to the
        defaults could loosen a limit without anyone deciding to.
        """
        row = self._connection.execute(
            "SELECT body FROM preferences ORDER BY version DESC LIMIT 1"
        ).fetchone()
        return Preferences() if row is None else Preferences.model_validate_json(row["body"])

    def add(
        self,
        preferences: Preferences,
        *,
        changed_at: UtcDatetime,
        device_id: UUID,
        nonce: str | None,
    ) -> None:
        """Store a new version. The caller chooses the transaction."""
        self._connection.execute(
            "INSERT INTO preferences (body, changed_at, device_id, nonce) VALUES (?, ?, ?, ?)",
            (preferences.model_dump_json(), changed_at.isoformat(), str(device_id), nonce),
        )
