"""Prepares an order to sell shares that the owner holds.

This only writes the order down. Selling still needs a signed approval of that exact
order, like every other order.
"""

import sqlite3
from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from hedgefund.approvals.kill_switch import KillSwitch
from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.approvals.service import ApprovalService, TicketState, TicketStatus
from hedgefund.clock import Clock
from hedgefund.domain.base import DomainModel, NonEmptyStr
from hedgefund.domain.portfolio import OrderSide, OrderTicket
from hedgefund.market_days import LONGEST_OPEN


class PlannedSale(DomainModel):
    """A sell order that is not stored yet, and what the rules say about it."""

    ticket: OrderTicket
    warnings: tuple[NonEmptyStr, ...] = ()
    is_allowed: bool = True


class SalesDesk(Protocol):
    def shares_held(self, symbol: str) -> int: ...

    def plan_sale(self, symbol: str, quantity: int) -> PlannedSale | None:
        """None if there is no current price to base the order on."""
        ...

    def add_ticket(self, ticket: OrderTicket) -> None: ...

    def tickets_since(self, moment: datetime) -> Sequence[OrderTicket]: ...


class SellingService:
    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        desk: SalesDesk,
        approvals: ApprovalService,
    ) -> None:
        self._clock = clock
        self._desk = desk
        self._approvals = approvals
        self._kill_switch = KillSwitch(connection, clock)

    def prepare(self, device_id: UUID, symbol: str, quantity: int) -> PlannedSale:
        """Store a sell order that waits for approval, in place of an earlier one.

        Only one can be open for each stock, so the same shares are never offered twice.
        """
        if self._kill_switch.state().is_on:
            raise RefusedError(Refusal.KILL_SWITCH_ON)
        held = self._desk.shares_held(symbol)
        if held == 0:
            raise RefusedError(Refusal.POSITION_NOT_FOUND)
        if quantity > held:
            raise RefusedError(Refusal.NOT_ENOUGH_SHARES)
        earlier = self._open_sales(symbol)
        if any(status.state is not TicketState.AWAITING_DECISION for status in earlier):
            raise RefusedError(Refusal.SALE_IN_PROGRESS)
        plan = self._desk.plan_sale(symbol, quantity)
        if plan is None:
            raise RefusedError(Refusal.PRICE_UNAVAILABLE)
        if not plan.is_allowed:
            raise RefusedError(Refusal.SALE_NOT_ALLOWED)
        for status in earlier:
            self._approvals.skip(device_id, status.ticket.id)
        self._desk.add_ticket(plan.ticket)
        return plan

    def _open_sales(self, symbol: str) -> list[TicketStatus]:
        tickets = self._desk.tickets_since(self._clock.now() - LONGEST_OPEN)
        sales = (t for t in tickets if t.side is OrderSide.SELL and t.symbol == symbol)
        waiting = {
            TicketState.AWAITING_DECISION,
            TicketState.APPROVED,
            TicketState.CHECK_BROKER,
        }
        return [s for s in map(self._approvals.status_of, sales) if s.state in waiting]
