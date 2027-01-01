"""Hands approved orders to the broker, and finishes the job after a crash.

An approval is stored together with a pending execution. Whatever happens next,
the pending record remains until the outcome is known, so trying again is safe:
the executor is asked first whether it already has the order.
"""

import logging
import sqlite3
from datetime import timedelta
from typing import Protocol
from uuid import UUID

from hedgefund.approvals.kill_switch import KillSwitch
from hedgefund.clock import Clock
from hedgefund.db.approvals import ApprovalRepository, Execution, ExecutionStatus, TicketDecision
from hedgefund.db.connection import transaction
from hedgefund.db.devices import DeviceRepository
from hedgefund.domain.accounts import AccountMode
from hedgefund.domain.base import DomainModel, NonEmptyStr
from hedgefund.domain.portfolio import OrderTicket

logger = logging.getLogger(__name__)

_TOO_LATE = "It could not be sent within 5 minutes of your approval. Nothing was sent."

CLAIM_LIFETIME = timedelta(minutes=1)

LIVE_PATIENCE = timedelta(minutes=5)
"""A real order goes out soon after its approval or not at all, so none can surprise."""


class TicketReader(Protocol):
    def get_ticket(self, ticket_id: UUID) -> OrderTicket | None: ...


class RiskVerdict(DomainModel):
    allowed: bool
    reasons: tuple[NonEmptyStr, ...] = ()


class RiskGate(Protocol):
    def recheck(self, ticket: OrderTicket) -> RiskVerdict:
        """Apply today's limits to today's portfolio and prices, not the ticket's."""
        ...


class ExecutionReceipt(DomainModel):
    reference: NonEmptyStr


class OrderRejectedError(Exception):
    """The broker will never accept this order. Any other error is tried again."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class OrderExecutor(Protocol):
    """A broker that treats the ticket id as an idempotency key."""

    def find(self, ticket_id: UUID) -> ExecutionReceipt | None:
        """Return the receipt if this ticket was ever submitted, and None if it was not.

        If nobody can tell, raise an error, so that the order is not sent again.
        """
        ...

    def submit(self, ticket: OrderTicket) -> ExecutionReceipt:
        """Place the order once. A repeated ticket returns its first receipt."""
        ...


class ExecutionService:
    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        tickets: TicketReader,
        risk: RiskGate,
        executor: OrderExecutor,
    ) -> None:
        self._connection = connection
        self._clock = clock
        self._tickets = tickets
        self._risk = risk
        self._executor = executor
        self._approvals = ApprovalRepository(connection)
        self._devices = DeviceRepository(connection)
        self._kill_switch = KillSwitch(connection, clock)

    def resume_pending(self) -> None:
        """Retry every approved order without a known outcome."""
        for ticket_id in self._approvals.pending_ticket_ids():
            self.execute(ticket_id)

    def execute(self, ticket_id: UUID) -> None:
        """Try one approved order. An unexpected failure leaves it pending."""
        decision = self._claim(ticket_id)
        if decision is None:
            return
        try:
            outcome = self._attempt(decision)
        except Exception as error:  # the broker and risk code may fail in any way
            logger.error("order %s is still pending: %s", ticket_id, type(error).__name__)
            with transaction(self._connection):
                self._approvals.set_claim(ticket_id, None)
        else:
            with transaction(self._connection):
                self._approvals.finish_execution(outcome, self._clock.now())

    def _claim(self, ticket_id: UUID) -> TicketDecision | None:
        """Reserve the order. A crashed process loses its claim when the time runs out.

        Only one order is sent at a time. Otherwise two could each pass the risk rules
        before either counts toward them. The recovery pass sends the one that waits.
        """
        with transaction(self._connection):
            now = self._clock.now()
            execution = self._approvals.execution(ticket_id)
            if execution is None or execution.status is not ExecutionStatus.PENDING:
                return None
            if execution.claimed_until is not None and now < execution.claimed_until:
                return None
            if self._approvals.another_is_claimed(ticket_id, now):
                return None
            self._approvals.set_claim(ticket_id, now + CLAIM_LIFETIME)
            return self._approvals.decision(ticket_id)

    def _attempt(self, decision: TicketDecision) -> Execution:
        ticket_id = decision.ticket_id
        try:
            receipt = self._executor.find(ticket_id)
        except OrderRejectedError as error:
            return _rejected(ticket_id, error.reason)
        if receipt is None:
            ticket = self._tickets.get_ticket(ticket_id)
            if ticket is None or ticket.digest() != decision.digest:
                return _rejected(ticket_id, "The order changed after you approved it.")
            verdict = self._judge(ticket, decision)
            if not verdict.allowed:
                return _rejected(ticket_id, *(verdict.reasons or ("Blocked by a risk rule.",)))
            # Last, so that stopping or revoking takes effect as late as possible.
            blocker = self._late_blocker(ticket, decision)
            if blocker is not None:
                return _rejected(ticket_id, blocker)
            try:
                receipt = self._executor.submit(ticket)
            except OrderRejectedError as error:
                return _rejected(ticket_id, error.reason)
        return Execution(
            ticket_id=ticket_id, status=ExecutionStatus.SUBMITTED, reference=receipt.reference
        )

    def _judge(self, ticket: OrderTicket, decision: TicketDecision) -> RiskVerdict:
        waited = self._clock.now() - decision.decided_at
        if ticket.mode is AccountMode.LIVE and waited > LIVE_PATIENCE:
            return RiskVerdict(allowed=False, reasons=(_TOO_LATE,))
        return self._risk.recheck(ticket)

    def _late_blocker(self, ticket: OrderTicket, decision: TicketDecision) -> str | None:
        device = self._devices.get(decision.device_id)
        if device is None or not device.is_active:
            return "The device that approved this order was revoked."
        if self._kill_switch.state().is_on:
            return "The kill switch is on."
        if ticket.is_expired(self._clock.now()):
            return "The order expired before it could be sent."
        return None


def _rejected(ticket_id: UUID, *reasons: str) -> Execution:
    return Execution(ticket_id=ticket_id, status=ExecutionStatus.REJECTED, reasons=reasons)
