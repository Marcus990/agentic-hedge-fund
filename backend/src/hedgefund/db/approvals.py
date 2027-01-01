"""Storage for challenges, decisions, executions and the activity log."""

import json
import sqlite3
from datetime import datetime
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


class Decision(StrEnum):
    APPROVE = "approve"
    SKIP = "skip"


class TicketDecision(DomainModel):
    ticket_id: UUID
    decision: Decision
    digest: str
    device_id: UUID
    nonce: str | None = None
    decided_at: UtcDatetime


class ExecutionStatus(StrEnum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    REJECTED = "rejected"


class Execution(DomainModel):
    ticket_id: UUID
    status: ExecutionStatus
    claimed_until: UtcDatetime | None = None
    reference: str | None = None
    reasons: tuple[str, ...] = ()


class ActivityKind(StrEnum):
    ORDER_APPROVED = "order_approved"
    ORDER_SKIPPED = "order_skipped"
    ORDER_SUBMITTED = "order_submitted"
    ORDER_REJECTED = "order_rejected"
    KILL_SWITCH_ON = "kill_switch_on"
    KILL_SWITCH_OFF = "kill_switch_off"
    LIVE_TRADING_ON = "live_trading_on"
    LIVE_TRADING_OFF = "live_trading_off"
    PREFERENCES_CHANGED = "preferences_changed"
    POSITION_CLOSED = "position_closed"
    DIVIDEND_PAID = "dividend_paid"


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

    def add_decision(self, decision: TicketDecision) -> None:
        """Record a decision and log it. An approval also becomes a pending execution."""
        ticket_id, device_id = str(decision.ticket_id), str(decision.device_id)
        self._connection.execute(
            "INSERT INTO ticket_decisions"
            " (ticket_id, decision, digest, device_id, nonce, decided_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                ticket_id,
                decision.decision.value,
                decision.digest,
                device_id,
                decision.nonce,
                decision.decided_at.isoformat(),
            ),
        )
        kind = ActivityKind.ORDER_SKIPPED
        if decision.decision is Decision.APPROVE:
            kind = ActivityKind.ORDER_APPROVED
            self._connection.execute(
                "INSERT INTO executions (ticket_id, status) VALUES (?, ?)",
                (ticket_id, ExecutionStatus.PENDING.value),
            )
        self.log(
            kind, decision.decided_at, ticket_id=decision.ticket_id, device_id=decision.device_id
        )

    def decision(self, ticket_id: UUID) -> TicketDecision | None:
        row = self._connection.execute(
            "SELECT * FROM ticket_decisions WHERE ticket_id = ?", (str(ticket_id),)
        ).fetchone()
        return None if row is None else TicketDecision.model_validate(dict(row))

    def execution(self, ticket_id: UUID) -> Execution | None:
        row = self._connection.execute(
            "SELECT * FROM executions WHERE ticket_id = ?", (str(ticket_id),)
        ).fetchone()
        if row is None:
            return None
        return Execution.model_validate({**dict(row), "reasons": json.loads(row["reasons"])})

    def pending_ticket_ids(self) -> tuple[UUID, ...]:
        rows = self._connection.execute("SELECT ticket_id FROM executions WHERE status = 'pending'")
        return tuple(UUID(row["ticket_id"]) for row in rows)

    def another_is_claimed(self, ticket_id: UUID, now: UtcDatetime) -> bool:
        """Whether some other order is being sent right now."""
        rows = self._connection.execute(
            "SELECT claimed_until FROM executions "
            "WHERE status = 'pending' AND claimed_until IS NOT NULL AND ticket_id != ?",
            (str(ticket_id),),
        )
        return any(datetime.fromisoformat(row["claimed_until"]) > now for row in rows)

    def set_claim(self, ticket_id: UUID, until: UtcDatetime | None) -> None:
        """Reserve a pending execution until a time, or give it back."""
        self._connection.execute(
            "UPDATE executions SET claimed_until = ? WHERE ticket_id = ?",
            (None if until is None else until.isoformat(), str(ticket_id)),
        )

    def finish_execution(self, outcome: Execution, finished_at: UtcDatetime) -> None:
        """Record and log an outcome.

        A submitted order is a fact, so it replaces anything except itself. A
        rejection only settles an execution that is still pending.
        """
        changed = self._connection.execute(
            "UPDATE executions SET status = ?1, claimed_until = NULL, reference = ?2, reasons = ?3"
            " WHERE ticket_id = ?4"
            " AND (status = 'pending' OR (status = 'rejected' AND ?1 = 'submitted'))",
            (
                outcome.status.value,
                outcome.reference,
                json.dumps(outcome.reasons),
                str(outcome.ticket_id),
            ),
        )
        if changed.rowcount:
            submitted = outcome.status is ExecutionStatus.SUBMITTED
            kind = ActivityKind.ORDER_SUBMITTED if submitted else ActivityKind.ORDER_REJECTED
            self.log(kind, finished_at, ticket_id=outcome.ticket_id, details=outcome.reasons)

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

    def page(self, *, before: int | None, limit: int) -> tuple[Activity, ...]:
        """Activity older than an entry, newest first. New entries never shift a page."""
        rows = self._connection.execute(
            "SELECT * FROM activity WHERE ?1 IS NULL OR id < ?1 ORDER BY id DESC LIMIT ?2",
            (before, limit),
        )
        return tuple(_activity(row) for row in rows)

    def latest_kill_switch_change(self) -> Activity | None:
        row = self._connection.execute(
            "SELECT * FROM activity WHERE kind IN (?, ?) ORDER BY id DESC LIMIT 1",
            (ActivityKind.KILL_SWITCH_ON.value, ActivityKind.KILL_SWITCH_OFF.value),
        ).fetchone()
        return None if row is None else _activity(row)


def _activity(row: sqlite3.Row) -> Activity:
    return Activity.model_validate({**dict(row), "details": json.loads(row["details"])})
