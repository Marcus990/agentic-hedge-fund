"""Turns a person's decision about one exact order into a stored fact."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from hedgefund.approvals.challenges import Challenge, SignedActions
from hedgefund.approvals.execution import ExecutionService, TicketReader
from hedgefund.approvals.kill_switch import KillSwitch
from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.approvals.signing import Purpose, SignedAction
from hedgefund.clock import Clock
from hedgefund.db.approvals import (
    ApprovalRepository,
    Decision,
    Execution,
    ExecutionStatus,
    TicketDecision,
)
from hedgefund.db.connection import transaction
from hedgefund.db.live_sends import LiveSendRepository
from hedgefund.domain.portfolio import OrderTicket


class TicketState(StrEnum):
    AWAITING_DECISION = "awaiting_decision"
    EXPIRED = "expired"
    SKIPPED = "skipped"
    APPROVED = "approved"
    """It will be sent, or is being sent right now."""
    CHECK_BROKER = "check_broker"
    """A real order went out, and nobody knows whether the broker has it."""
    SUBMITTED = "submitted"
    REJECTED = "rejected"


@dataclass(frozen=True)
class TicketStatus:
    ticket: OrderTicket
    state: TicketState
    reasons: tuple[str, ...] = ()


def approval_action(ticket: OrderTicket) -> SignedAction:
    return SignedAction(
        Purpose.ORDER_APPROVAL, str(ticket.id), ticket.digest(), Decision.APPROVE.value
    )


class ApprovalService:
    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        tickets: TicketReader,
        executions: ExecutionService,
    ) -> None:
        self._connection = connection
        self._clock = clock
        self._tickets = tickets
        self._executions = executions
        self._approvals = ApprovalRepository(connection)
        self._sends = LiveSendRepository(connection)
        self._signed = SignedActions(connection)
        self._kill_switch = KillSwitch(connection, clock)

    def challenge(self, device_id: UUID, ticket_id: UUID) -> tuple[OrderTicket, Challenge]:
        ticket = self._ticket(ticket_id)
        with transaction(self._connection):
            now = self._clock.now()
            self._require_open(ticket, now)
            self._require_kill_switch_off()
            return ticket, self._signed.issue(
                device_id, approval_action(ticket), now, until=ticket.expires_at
            )

    def approve(
        self, device_id: UUID, ticket_id: UUID, *, nonce: str, signature: str
    ) -> TicketStatus:
        """Record a signed approval, then try to execute it.

        Every condition is checked after the write lock is held, so two requests
        cannot both see an unused nonce or an undecided ticket.
        """
        ticket = self._ticket(ticket_id)
        with transaction(self._connection):
            now = self._clock.now()
            self._require_open(ticket, now)
            self._require_kill_switch_off()
            action = approval_action(ticket)
            self._signed.redeem(device_id, action, nonce, signature, now)
            self._decide(ticket, Decision.APPROVE, device_id, now, nonce)
        self._executions.execute(ticket_id)
        return self.status(ticket_id)

    def skip(self, device_id: UUID, ticket_id: UUID) -> TicketStatus:
        """Needs no signature, because doing nothing cannot lose money."""
        ticket = self._ticket(ticket_id)
        with transaction(self._connection):
            now = self._clock.now()
            self._require_open(ticket, now)
            self._decide(ticket, Decision.SKIP, device_id, now)
        return self.status(ticket_id)

    def status(self, ticket_id: UUID) -> TicketStatus:
        return self.status_of(self._ticket(ticket_id))

    def status_of(self, ticket: OrderTicket) -> TicketStatus:
        decision = self._approvals.decision(ticket.id)
        if decision is None:
            expired = ticket.is_expired(self._clock.now())
            state = TicketState.EXPIRED if expired else TicketState.AWAITING_DECISION
            return TicketStatus(ticket, state)
        execution = self._approvals.execution(ticket.id)
        if execution is None:
            return TicketStatus(ticket, TicketState.SKIPPED)
        if execution.status is ExecutionStatus.PENDING and self._is_lost(ticket.id, execution):
            return TicketStatus(ticket, TicketState.CHECK_BROKER)
        states = {
            ExecutionStatus.PENDING: TicketState.APPROVED,
            ExecutionStatus.SUBMITTED: TicketState.SUBMITTED,
            ExecutionStatus.REJECTED: TicketState.REJECTED,
        }
        return TicketStatus(ticket, states[execution.status], execution.reasons)

    def _is_lost(self, ticket_id: UUID, execution: Execution) -> bool:
        claimed = execution.claimed_until
        is_being_sent = claimed is not None and self._clock.now() < claimed
        return not is_being_sent and self._sends.sent_at(ticket_id) is not None

    def _ticket(self, ticket_id: UUID) -> OrderTicket:
        ticket = self._tickets.get_ticket(ticket_id)
        if ticket is None:
            raise RefusedError(Refusal.TICKET_NOT_FOUND)
        return ticket

    def _require_open(self, ticket: OrderTicket, now: datetime) -> None:
        if self._approvals.decision(ticket.id) is not None:
            raise RefusedError(Refusal.TICKET_ALREADY_DECIDED)
        if ticket.is_expired(now):
            raise RefusedError(Refusal.TICKET_EXPIRED)

    def _require_kill_switch_off(self) -> None:
        if self._kill_switch.state().is_on:
            raise RefusedError(Refusal.KILL_SWITCH_ON)

    def _decide(
        self,
        ticket: OrderTicket,
        decision: Decision,
        device_id: UUID,
        now: datetime,
        nonce: str | None = None,
    ) -> None:
        self._approvals.add_decision(
            TicketDecision(
                ticket_id=ticket.id,
                decision=decision,
                digest=ticket.digest(),
                device_id=device_id,
                nonce=nonce,
                decided_at=now,
            )
        )
