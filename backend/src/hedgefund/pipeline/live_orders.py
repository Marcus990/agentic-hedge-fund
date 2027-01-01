"""Sends each approved real order at most once, and only inside the owner's limits."""

import sqlite3
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from hedgefund.approvals.execution import ExecutionReceipt, OrderRejectedError
from hedgefund.broker.moomoo_orders import OrderRefusedError
from hedgefund.broker.moomoo_session import NotConnectedError
from hedgefund.clock import Clock, market_date
from hedgefund.db.connection import survive_power_loss, transaction
from hedgefund.db.live_sends import LiveSendRepository
from hedgefund.db.live_trading import LiveTradingRepository
from hedgefund.domain.portfolio import OrderTicket

_LOOK_FOR = timedelta(days=7)
"""An order is good for one day, so one that is not shown by then will never be."""


class OutcomeUnknownError(RuntimeError):
    """The order may be at the broker, so the owner must look there."""


class OrderSender(Protocol):
    def require_permission(self) -> None:
        """Raise `NotConnectedError` if the owner has not allowed orders at the broker."""
        ...

    def place(self, ticket: OrderTicket) -> str: ...

    def find(self, ticket_id: UUID, *, sent_at: datetime) -> str | None: ...


class LiveExecutor:
    """An `OrderExecutor` for one real account.

    The plan to send is stored before anything goes out. From then on this order is only
    ever looked up, even if the program stops at the worst moment.
    """

    def __init__(self, connection: sqlite3.Connection, clock: Clock, sender: OrderSender) -> None:
        survive_power_loss(connection)
        self._connection = connection
        self._clock = clock
        self._sender = sender
        self._sends = LiveSendRepository(connection)
        self._switch = LiveTradingRepository(connection)

    def find(self, ticket_id: UUID) -> ExecutionReceipt | None:
        sent_at = self._sends.sent_at(ticket_id)
        if sent_at is None:
            return None
        if self._clock.now() - sent_at > _LOOK_FOR:
            raise OutcomeUnknownError("the broker never showed this order")
        number = self._look_up(ticket_id, sent_at)
        if number is None:
            raise OutcomeUnknownError("the broker does not show this order")
        return ExecutionReceipt(reference=number)

    def submit(self, ticket: OrderTicket) -> ExecutionReceipt:
        try:
            self._sender.require_permission()
        except NotConnectedError as error:
            raise OrderRejectedError(f"Nothing was sent, because {error}.") from error
        with transaction(self._connection):
            now = self._clock.now()
            if self._sends.sent_at(ticket.id) is not None:
                raise OutcomeUnknownError("this order was sent before")
            self._require_limits(ticket, now)
            self._sends.add(ticket.id, now)
        try:
            return ExecutionReceipt(reference=self._sender.place(ticket))
        except OrderRefusedError as error:
            # A refusal ends the order, so make sure that the broker really has none.
            number = self._look_up(ticket.id, now)
            if number is None:
                raise OrderRejectedError(str(error)) from error
            return ExecutionReceipt(reference=number)

    def _look_up(self, ticket_id: UUID, sent_at: datetime) -> str | None:
        try:
            return self._sender.find(ticket_id, sent_at=sent_at)
        except OrderRefusedError as error:
            raise OrderRejectedError(str(error)) from error

    def _require_limits(self, ticket: OrderTicket, now: datetime) -> None:
        latest = self._switch.latest(ticket.account_id)
        limits = None if latest is None else latest.limits
        if limits is None:
            raise OrderRejectedError("Real orders are off for this account.")
        if ticket.notional > limits.largest_order:
            raise OrderRejectedError(
                f"It is worth US${ticket.notional:,.2f}, and your limit for one order is "
                f"US${limits.largest_order:,.2f}."
            )
        total = self._sends.value_sent(ticket.account_id, market_date(now)) + ticket.notional
        if total > limits.largest_day:
            raise OrderRejectedError(
                f"It would bring today's orders to US${total:,.2f}, and your limit for a day is "
                f"US${limits.largest_day:,.2f}."
            )
