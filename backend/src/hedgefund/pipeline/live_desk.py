"""A real account at the broker, judged by the same rules as a paper one.

Everything about the account is read from the broker, because that is the only truth.
This desk prepares and judges orders. It cannot send one.
"""

import logging
import sqlite3
from collections.abc import Collection, Mapping, Sequence
from contextlib import suppress
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.approvals.selling import PlannedSale
from hedgefund.broker.base import AccountDataError, SecurityDirectory
from hedgefund.broker.moomoo_orders import BrokerOrder
from hedgefund.broker.moomoo_session import NotConnectedError
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.dividends import DividendRepository
from hedgefund.db.live_sends import LiveSendRepository
from hedgefund.db.prices import PriceRepository
from hedgefund.domain.accounts import Account, LiveLimits
from hedgefund.domain.portfolio import AssetKind, Holding, OrderSide, PortfolioSnapshot
from hedgefund.market_days import is_open, last_close
from hedgefund.pipeline.broker_ledger import BrokerLedger
from hedgefund.pipeline.dividends import DividendBook
from hedgefund.pipeline.monitor import PositionMonitor
from hedgefund.pipeline.order_desk import TRADE_HISTORY, MarketView, OrderDesk, Standing
from hedgefund.risk.context import canonical_symbol

_log = logging.getLogger(__name__)

_OPEN_PRICE_AGE = timedelta(minutes=15)
_CLOSED_PRICE_AGE = timedelta(hours=1)
"""How long before the last close the newest price may be, while the market is closed."""


def live_price_age(now: datetime) -> timedelta:
    """How old a real price may be. While the market is closed, the last one counts."""
    if is_open(now):
        return _OPEN_PRICE_AGE
    return now - last_close(now) + _CLOSED_PRICE_AGE


class AccountSource(Protocol):
    def snapshot(self, account_id: str) -> PortfolioSnapshot: ...


class OrderBook(Protocol):
    def orders(self, since: datetime) -> Sequence[BrokerOrder]: ...


class LiveDesk(OrderDesk):
    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        settings: Settings,
        market: MarketView,
        *,
        account: Account,
        broker_account_id: str,
        source: AccountSource,
        book: OrderBook,
        limits: LiveLimits | None,
    ) -> None:
        super().__init__(connection, clock, settings, market, account=account)
        self._source = source
        self._broker_account_id = broker_account_id
        self._book = book
        self._limits = limits
        self._sends = LiveSendRepository(connection)
        self._prices = PriceRepository(connection)
        self._dividends = DividendRepository(connection)
        self._index_symbol = settings.index_symbol

    def snapshot(self) -> PortfolioSnapshot:
        """The broker's figures now, or `AccountDataError` with the reason."""
        return self._source.snapshot(self._broker_account_id)

    def portfolio_snapshot(self) -> PortfolioSnapshot:
        return self.snapshot()

    def shares_held(self, symbol: str) -> int:
        """Whole shares that no open order has promised away."""
        return next((int(h.sellable) for h in self.snapshot().holdings if h.symbol == symbol), 0)

    def plan_sale(self, symbol: str, quantity: int) -> PlannedSale | None:
        plan = super().plan_sale(symbol, quantity)
        largest = self._largest_order
        if plan is not None and largest is not None and plan.ticket.notional > largest:
            raise RefusedError(Refusal.ORDER_ABOVE_LIMIT)
        return plan

    def trades_since(self, moment: datetime) -> tuple[BrokerOrder, ...]:
        """All of the account's trades, also those made without this app."""
        return _trades(self._book.orders(moment), moment)

    def progress(self, ticket_ids: Collection[UUID]) -> Mapping[UUID, BrokerOrder]:
        """What became of orders that were sent. Leaves out what the broker does not show."""
        sent = [moment for item in ticket_ids if (moment := self._sends.sent_at(item))]
        if not sent:
            return {}
        try:
            orders = self._book.orders(min(sent) - timedelta(days=1))
        except (AccountDataError, NotConnectedError):
            _log.warning("the progress of real orders is unknown", exc_info=True)
            return {}
        return {
            order.ticket_id: order
            for order in orders
            if order.ticket_id is not None and order.ticket_id in ticket_ids
        }

    def reviews(self, account: PortfolioSnapshot) -> Mapping[str, tuple[str, ...]]:
        """About what this app bought. The owner's other holdings are not its business."""
        first = self._sends.first_sent_at(self.account.id)
        if first is None:
            return {}
        with suppress(AccountDataError, NotConnectedError):
            ledger = self._ledger(self._book.orders(first - timedelta(days=1)))
            bought = ledger.bought_here(account)
            return {} if bought is None else self._monitor(ledger).reviews(bought)
        return {}

    @property
    def _largest_order(self) -> Decimal | None:
        return None if self._limits is None else self._limits.largest_order

    def _standing(self) -> Standing:
        now = self._clock.now()
        first = self._sends.first_sent_at(self.account.id) or now
        # Orders first: one that is filled in between then counts twice, and never not at all.
        orders = self._book.orders(min(now - TRADE_HISTORY, first - timedelta(days=1)))
        account = self.snapshot()
        ledger = self._ledger(orders)
        bought = ledger.bought_here(account)
        return Standing(
            portfolio=with_open_orders(account, orders, self._market.directory),
            trades=_trades(orders, now - TRADE_HISTORY),
            pick_gap=None if bought is None else self._monitor(ledger).pick_gap(bought),
        )

    def _ledger(self, orders: Sequence[BrokerOrder]) -> BrokerLedger:
        return BrokerLedger(orders, self.orders, self._prices.splits(), self._policy.fees)

    def _monitor(self, ledger: BrokerLedger) -> PositionMonitor:
        return PositionMonitor(
            ledger,
            self.research,
            self._prices,
            self._market.directory,
            self._clock,
            dividends=DividendBook(self._dividends, ledger, self._prices),
            policy=self._policy,
            index_symbol=self._index_symbol,
        )


def _trades(orders: Sequence[BrokerOrder], since: datetime) -> tuple[BrokerOrder, ...]:
    return tuple(o for o in orders if o.is_open or (o.is_trade and o.filled_at >= since))


def with_open_orders(
    account: PortfolioSnapshot, orders: Sequence[BrokerOrder], directory: SecurityDirectory
) -> PortfolioSnapshot:
    """The account as if every open purchase had been filled at its limit.

    Otherwise several orders could each fit the rules, and break them together.
    """
    holdings = {canonical_symbol(holding.symbol): holding for holding in account.holdings}
    cash = account.cash
    for order in orders:
        missing = order.quantity - order.filled_quantity
        if order.side is not OrderSide.BUY or not order.is_open or missing <= 0:
            continue
        cash -= missing * order.limit_price
        key = canonical_symbol(order.symbol)
        held = holdings.get(key)
        if held is not None:
            holdings[key] = held.model_copy(update={"quantity": held.quantity + missing})
            continue
        profile = directory.profiles([order.symbol]).get(order.symbol)
        kind = None if profile is None else profile.kind
        holdings[key] = Holding(
            symbol=order.symbol,
            kind=kind or AssetKind.STOCK,
            quantity=missing,
            average_cost=order.limit_price,
            market_price=order.limit_price,
            sector=None if profile is None else profile.sector,
        )
    changes = {"cash": max(cash, Decimal(0)), "holdings": tuple(holdings.values())}
    return account.model_copy(update=changes)
