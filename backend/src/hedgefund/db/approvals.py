"""Storage for challenges and the activity log."""

import json
import sqlite3
from enum import StrEnum
from uuid import UUID

from hedgefund.domain.base import DomainModel, UtcDatetime


class StoredChallenge(DomainModel):
    nonce: str
    device_id: UUID
    purpose: str
    subject: str
    digest: str
    decision: str
    expires_at: UtcDatetime
    consumed_at: UtcDatetime | None = None


class ActivityKind(StrEnum):
    KILL_SWITCH_ON = "kill_switch_on"
    KILL_SWITCH_OFF = "kill_switch_off"


class Activity(DomainModel):
    id: int
    kind: ActivityKind
    occurred_at: UtcDatetime
    ticket_id: UUID | None = None
    device_id: UUID | None = None
    details: tuple[str, ...] = ()


class ApprovalRepository:
    """Plain reads and writes. Callers choose the transaction."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def add_challenge(self, challenge: StoredChallenge) -> None:
        """Store a challenge and drop this device's unused ones for the same thing."""
        self._connection.execute(
            "DELETE FROM signing_challenges"
            " WHERE device_id = ? AND purpose = ? AND subject = ? AND consumed_at IS NULL",
            (str(challenge.device_id), challenge.purpose, challenge.subject),
        )
        self._connection.execute(
            "INSERT INTO signing_challenges"
            " (nonce, device_id, purpose, subject, digest, decision, expires_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                challenge.nonce,
                str(challenge.device_id),
                challenge.purpose,
                challenge.subject,
                challenge.digest,
                challenge.decision,
                challenge.expires_at.isoformat(),
            ),
        )

    def challenge(self, nonce: str) -> StoredChallenge | None:
        row = self._connection.execute(
            "SELECT nonce, device_id, purpose, subject, digest, decision, expires_at, consumed_at"
            " FROM signing_challenges WHERE nonce = ?",
            (nonce,),
        ).fetchone()
        return None if row is None else StoredChallenge.model_validate(dict(row))

    def consume_challenge(self, nonce: str, signature: str, consumed_at: UtcDatetime) -> None:
        self._connection.execute(
            "UPDATE signing_challenges SET consumed_at = ?, signature = ? WHERE nonce = ?",
            (consumed_at.isoformat(), signature, nonce),
        )

    def log(
        self,
        kind: ActivityKind,
        occurred_at: UtcDatetime,
        *,
        ticket_id: UUID | None = None,
        device_id: UUID | None = None,
        details: tuple[str, ...] = (),
    ) -> None:
        self._connection.execute(
            "INSERT INTO activity (kind, occurred_at, ticket_id, device_id, details)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                kind.value,
                occurred_at.isoformat(),
                None if ticket_id is None else str(ticket_id),
                None if device_id is None else str(device_id),
                json.dumps(details),
            ),
        )

    def latest_kill_switch_change(self) -> Activity | None:
        row = self._connection.execute(
            "SELECT * FROM activity WHERE kind IN (?, ?) ORDER BY id DESC LIMIT 1",
            (ActivityKind.KILL_SWITCH_ON.value, ActivityKind.KILL_SWITCH_OFF.value),
        ).fetchone()
        return None if row is None else _activity(row)


def _activity(row: sqlite3.Row) -> Activity:
    return Activity.model_validate({**dict(row), "details": json.loads(row["details"])})
