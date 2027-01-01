"""The desks of every account, and the way from an order to the right one."""

import sqlite3
from uuid import UUID

from hedgefund.approvals.execution import ExecutionReceipt, RiskVerdict
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.accounts import AccountRepository
from hedgefund.db.orders import TicketRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.accounts import AccountMode
from hedgefund.domain.portfolio import OrderTicket
from hedgefund.pipeline.desk import MarketView, PaperDesk


class UnknownAccountError(LookupError):
    """There is no paper account with this id."""


class Desks:
    """Sends each order to its own account, both to be judged and to be executed."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        settings: Settings,
        market: MarketView | None = None,
    ) -> None:
        self._connection = connection
        self._clock = clock
        self._settings = settings
        self._market = market or MarketView.stored(connection, clock)
        self._accounts = AccountRepository(connection)
        self.tickets = TicketRepository(connection)
        self.research = ResearchRepository(connection)

    def all(self) -> tuple[PaperDesk, ...]:
        """Every paper account. A real one can only be looked at."""
        return tuple(
            self.of(account.id)
            for account in self._accounts.all()
            if account.mode is AccountMode.PAPER
        )

    def of(self, account_id: UUID) -> PaperDesk:
        account = self._accounts.get(account_id)
        if account is None or account.mode is not AccountMode.PAPER:
            raise UnknownAccountError(account_id)
        return PaperDesk(
            self._connection, self._clock, self._settings, self._market, account=account
        )

    def measured_symbols(self) -> frozenset[str]:
        return frozenset().union(*(desk.measured_symbols() for desk in self.all()))

    def recheck(self, ticket: OrderTicket) -> RiskVerdict:
        return self.of(ticket.account_id).recheck(ticket)

    def find(self, ticket_id: UUID) -> ExecutionReceipt | None:
        ticket = self.tickets.get_ticket(ticket_id)
        return None if ticket is None else self.of(ticket.account_id).find(ticket_id)

    def submit(self, ticket: OrderTicket) -> ExecutionReceipt:
        return self.of(ticket.account_id).submit(ticket)
