"""The desks of every account, and the way from an order to the right one."""

import sqlite3
from typing import Protocol
from uuid import UUID

from hedgefund.approvals.execution import ExecutionReceipt, RiskVerdict
from hedgefund.broker.base import QuoteSource
from hedgefund.broker.moomoo_session import NotConnectedError
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.accounts import AccountRepository
from hedgefund.db.influence import InfluenceRepository
from hedgefund.db.live_trading import LiveTradingRepository
from hedgefund.db.orders import TicketRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.accounts import Account, AccountMode
from hedgefund.domain.portfolio import OrderTicket
from hedgefund.pipeline.desk import PaperDesk
from hedgefund.pipeline.live_desk import AccountSource, LiveDesk, OrderBook, live_price_age
from hedgefund.pipeline.live_orders import LiveExecutor, OrderSender
from hedgefund.pipeline.order_desk import MarketView, OrderDesk


class UnknownAccountError(LookupError):
    """There is no such paper account."""


class RealBroker(Protocol):
    """Opens the parts of a connection to real accounts. Tests give it a fake server."""

    def allows_orders(self) -> bool: ...

    def reader(self, database: sqlite3.Connection) -> AccountSource: ...

    def quotes(self) -> QuoteSource: ...

    def order_book(self, account_id: str) -> OrderBook: ...

    def sender(self, account_id: str) -> OrderSender: ...


class Desks:
    """Sends each order to its own account, both to be judged and to be executed."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        settings: Settings,
        market: MarketView | None = None,
        *,
        broker: RealBroker | None = None,
    ) -> None:
        self._connection = connection
        self._clock = clock
        self._settings = settings
        self._market = market or MarketView.stored(connection, clock)
        self._broker = broker
        self._accounts = AccountRepository(connection)
        self._live_trading = LiveTradingRepository(connection)
        self.tickets = TicketRepository(connection)
        self.research = ResearchRepository(connection)
        self.influence = InfluenceRepository(connection)

    def all(self) -> tuple[PaperDesk, ...]:
        """Every paper account."""
        return tuple(self._paper(account) for account in self._with_mode(AccountMode.PAPER))

    def of(self, account_id: UUID) -> PaperDesk:
        account = self._accounts.get(account_id)
        if account is None or account.mode is not AccountMode.PAPER:
            raise UnknownAccountError(account_id)
        return self._paper(account)

    def real_accounts(self) -> tuple[Account, ...]:
        return self._with_mode(AccountMode.LIVE)

    def takes_orders(self, account: Account) -> bool:
        """Whether the owner has turned real orders on, here and at the broker."""
        latest = self._live_trading.latest(account.id)
        is_on = latest is not None and latest.limits is not None
        return is_on and self._broker is not None and self._broker.allows_orders()

    def live(self, account: Account) -> LiveDesk:
        """The desk of a real account, or `NotConnectedError`."""
        broker, number = self._link(account)
        now = self._clock.now()
        latest = self._live_trading.latest(account.id)
        return LiveDesk(
            self._connection,
            self._clock,
            self._settings,
            MarketView(
                quotes=broker.quotes(),
                directory=self._market.directory,
                max_price_age=live_price_age(now),
            ),
            account=account,
            broker_account_id=number,
            source=broker.reader(self._connection),
            book=broker.order_book(number),
            limits=None if latest is None else latest.limits,
        )

    def measured_symbols(self) -> frozenset[str]:
        return frozenset().union(*(desk.measured_symbols() for desk in self.all()))

    def recheck(self, ticket: OrderTicket) -> RiskVerdict:
        account = self._account(ticket)
        is_live = account.mode is AccountMode.LIVE
        desk: OrderDesk = self.live(account) if is_live else self._paper(account)
        return desk.recheck(ticket)

    def find(self, ticket_id: UUID) -> ExecutionReceipt | None:
        ticket = self.tickets.get_ticket(ticket_id)
        return None if ticket is None else self._executor(ticket).find(ticket_id)

    def submit(self, ticket: OrderTicket) -> ExecutionReceipt:
        return self._executor(ticket).submit(ticket)

    def _executor(self, ticket: OrderTicket) -> PaperDesk | LiveExecutor:
        account = self._account(ticket)
        if account.mode is AccountMode.PAPER:
            return self._paper(account)
        broker, number = self._link(account)
        return LiveExecutor(self._connection, self._clock, broker.sender(number))

    def _account(self, ticket: OrderTicket) -> Account:
        account = self._accounts.get(ticket.account_id)
        if account is None or account.mode is not ticket.mode:
            raise UnknownAccountError(ticket.account_id)
        return account

    def _paper(self, account: Account) -> PaperDesk:
        return PaperDesk(
            self._connection, self._clock, self._settings, self._market, account=account
        )

    def _link(self, account: Account) -> tuple[RealBroker, str]:
        number = self._accounts.linked_to(account.id)
        if self._broker is None or number is None:
            raise NotConnectedError("the account is not linked to the broker")
        return self._broker, number

    def _with_mode(self, mode: AccountMode) -> tuple[Account, ...]:
        return tuple(account for account in self._accounts.all() if account.mode is mode)
