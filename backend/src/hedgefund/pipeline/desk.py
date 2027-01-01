"""One paper account, whose own ledger is the truth about it."""

import logging
import sqlite3
from collections.abc import Collection, Mapping
from datetime import datetime, timedelta
from uuid import UUID

from hedgefund.approvals.closing import SilentPosition
from hedgefund.approvals.execution import (
    ExecutionReceipt,
    OrderRejectedError,
)
from hedgefund.approvals.selling import PlannedSale
from hedgefund.broker.base import (
    AccountDataError,
    OrderRejected,
    RejectionCode,
)
from hedgefund.broker.moomoo_orders import BrokerOrder
from hedgefund.broker.paper import PaperBroker
from hedgefund.clock import Clock, market_date
from hedgefund.config import Settings
from hedgefund.db.approvals import ActivityKind, ApprovalRepository
from hedgefund.db.dividends import DividendRepository
from hedgefund.db.orders import CashMovement, CashReason, PositionClosure
from hedgefund.db.prices import PriceRepository
from hedgefund.domain.accounts import Account
from hedgefund.domain.portfolio import OrderTicket, PortfolioSnapshot
from hedgefund.pipeline.dividends import DividendBook, Payment
from hedgefund.pipeline.monitor import PositionMonitor
from hedgefund.pipeline.order_desk import TRADE_HISTORY, MarketView, OrderDesk, Standing
from hedgefund.risk.context import Trade

_log = logging.getLogger(__name__)

SILENT_AFTER = timedelta(days=5)
"""A stock without a price for this long has stopped trading. A short halt has not."""

_MAY_PASS = frozenset(
    {RejectionCode.NO_PRICE, RejectionCode.STALE_PRICE, RejectionCode.LIMIT_NOT_MET}
)
"""Like a real limit order, the order waits for these until it expires."""


class PaperDesk(OrderDesk):
    """Implements what the API needs to check, execute and show paper orders."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        settings: Settings,
        market: MarketView | None = None,
        *,
        account: Account,
    ) -> None:
        market = market or MarketView.stored(connection, clock)
        super().__init__(connection, clock, settings, market, account=account)
        self._prices = PriceRepository(connection)
        self._dividends = DividendBook(DividendRepository(connection), self.orders, self._prices)
        self._activity = ApprovalRepository(connection)
        self._index_symbol = settings.index_symbol
        self._monitor = PositionMonitor(
            self.orders,
            self.research,
            self._prices,
            market.directory,
            clock,
            dividends=self._dividends,
            policy=self._policy,
            index_symbol=settings.index_symbol,
        )
        self._broker = PaperBroker(
            self.orders,
            market.quotes,
            market.directory,
            clock,
            fees=self._policy.fees,
            max_price_age=market.max_price_age,
            last_known=market.last_known,
        )

    def snapshot(self) -> PortfolioSnapshot:
        """The account now, or `AccountDataError` if a holding cannot be valued."""
        return self._broker.snapshot()

    def shares_held(self, symbol: str) -> int:
        position = self.orders.positions(self._clock.now()).get(symbol)
        return 0 if position is None else position.quantity

    def plan_sale(self, symbol: str, quantity: int) -> PlannedSale | None:
        try:
            return super().plan_sale(symbol, quantity)
        except AccountDataError:
            _log.warning("no sale without a value for the account", exc_info=True)
            return None

    def find(self, ticket_id: UUID) -> ExecutionReceipt | None:
        return None if self.orders.get_fill(ticket_id) is None else _receipt(ticket_id)

    def submit(self, ticket: OrderTicket) -> ExecutionReceipt:
        try:
            self._broker.submit(ticket)
        except OrderRejected as error:
            if error.code in _MAY_PASS:
                raise
            raise OrderRejectedError(str(error)) from error
        return _receipt(ticket.id)

    def measured_symbols(self) -> frozenset[str]:
        """Everything whose result counts: what was bought or studied, and the index."""
        bought = {fill.symbol for fill in self.orders.fills()}
        studied = {card.symbol for card in self.research.all_scorecards()}
        return frozenset(bought | studied | {self._index_symbol})

    def pay_dividends(self) -> tuple[Payment, ...]:
        """Add every dividend that is due to the cash, once. A later correction changes
        nothing, because the ledger only grows."""
        now = self._clock.now()
        due = [
            payment
            for payment in self._dividends.payments(market_date(now))
            if not self.orders.has_cash(payment.id)
        ]
        for payment in due:
            self.orders.add_cash(
                CashMovement(
                    id=payment.id,
                    reason=CashReason.DIVIDEND,
                    amount=payment.amount,
                    occurred_at=now,
                )
            )
            details = (f"US${payment.amount} from {payment.dividend.symbol}, after US tax",)
            self._activity.log(ActivityKind.DIVIDEND_PAID, now, details=details)
        return tuple(due)

    def holds(self, symbol: str) -> bool:
        return symbol in self.orders.positions(self._clock.now())

    def silent_position(self, symbol: str) -> SilentPosition | None:
        """Measured against the newest stored market day, so a Mac that was off for a
        while never makes every stock look dead."""
        position = self.orders.positions(self._clock.now()).get(symbol)
        newest = self._prices.latest_open_day()
        last = None if newest is None else self._prices.last_close(symbol, newest)
        if position is None or newest is None or last is None or newest - last[0] < SILENT_AFTER:
            return None
        return SilentPosition(
            account_id=self.account.id,
            symbol=symbol,
            quantity=position.quantity,
            last_traded_on=last[0],
        )

    def close_position(self, closure: PositionClosure) -> None:
        self.orders.add_closure(closure)

    def portfolio_snapshot(self) -> PortfolioSnapshot | None:
        try:
            return self.snapshot()
        except AccountDataError:
            _log.warning("the account cannot be valued", exc_info=True)
            return None

    def reviews(self, account: PortfolioSnapshot) -> Mapping[str, tuple[str, ...]]:
        return self._monitor.reviews(account)

    def progress(self, ticket_ids: Collection[UUID]) -> Mapping[UUID, BrokerOrder]:  # noqa: ARG002
        """A paper order is filled as soon as it is sent."""
        return {}

    def trades_since(self, moment: datetime) -> tuple[Trade, ...]:
        return self.orders.trades_since(moment)

    def _standing(self) -> Standing:
        portfolio = self.snapshot()
        return Standing(
            portfolio=portfolio,
            trades=self.orders.trades_since(self._clock.now() - TRADE_HISTORY),
            pick_gap=self._monitor.pick_gap(portfolio),
        )


def _receipt(ticket_id: UUID) -> ExecutionReceipt:
    return ExecutionReceipt(reference=f"paper-{ticket_id}")
