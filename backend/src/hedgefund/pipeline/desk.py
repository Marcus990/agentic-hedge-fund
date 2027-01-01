"""One paper account: what it holds, and what the risk rules say about it.

New tickets and approved orders are judged here from the same inputs, so a
ticket cannot be created under one set of rules and executed under another.
"""

import logging
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from typing import Self
from uuid import UUID

from hedgefund.approvals.closing import SilentPosition
from hedgefund.approvals.execution import (
    ExecutionReceipt,
    OrderRejectedError,
    RiskVerdict,
)
from hedgefund.approvals.selling import PlannedSale
from hedgefund.broker.base import (
    AccountDataError,
    OrderRejected,
    QuoteSource,
    RejectionCode,
    SecurityDirectory,
)
from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.broker.paper import PaperBroker
from hedgefund.broker.sec_directory import SecSecurityDirectory
from hedgefund.broker.stored import (
    CombinedDirectory,
    LastKnownPrices,
    ListedSecurities,
    StoredQuotes,
)
from hedgefund.clock import Clock, market_date
from hedgefund.config import Settings
from hedgefund.db.approvals import ActivityKind, ApprovalRepository
from hedgefund.db.dividends import DividendRepository
from hedgefund.db.listings import ListingRepository
from hedgefund.db.orders import CashMovement, CashReason, OrderRepository, PositionClosure
from hedgefund.db.preferences import PreferencesRepository
from hedgefund.db.prices import PriceRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.db.securities import SecurityRepository
from hedgefund.domain.accounts import Account
from hedgefund.domain.portfolio import OrderSide, OrderTicket, PortfolioSnapshot, Preferences
from hedgefund.domain.research import Pitch
from hedgefund.market_days import next_close
from hedgefund.pipeline.dividends import DividendBook, Payment
from hedgefund.pipeline.monitor import PositionMonitor
from hedgefund.risk.context import RiskPolicy, Trade, TradeContext
from hedgefund.risk.engine import RiskEngine
from hedgefund.risk.results import Outcome, RiskReport
from hedgefund.risk.sizing import SizedPitch, size_pitch

_log = logging.getLogger(__name__)

TRADE_HISTORY = timedelta(days=366)
"""At least as long as the longest trade-frequency rule looks back."""

STORED_PRICE_AGE = timedelta(days=5)
"""Covers a long weekend, because stored prices are from the last market close."""

SILENT_AFTER = timedelta(days=5)
"""A stock without a price for this long has stopped trading. A short halt has not."""

LISTING_AGE = timedelta(days=21)
SECTOR_AGE = timedelta(days=45)

LIMIT_ABOVE_PRICE = Decimal("0.01")
"""How far above the last price a buy may still fill."""

LIMIT_BELOW_PRICE = Decimal("0.01")
"""How far below the last price a sale may still fill."""

_CENT = Decimal("0.01")
_MAY_PASS = frozenset(
    {RejectionCode.NO_PRICE, RejectionCode.STALE_PRICE, RejectionCode.LIMIT_NOT_MET}
)
"""Like a real limit order, the order waits for these until it expires."""


@dataclass(frozen=True)
class MarketView:
    """Where prices and security details come from, and how old a price may be."""

    quotes: QuoteSource
    directory: SecurityDirectory
    max_price_age: timedelta
    last_known: QuoteSource | None = None
    """For valuing holdings that have no current price."""

    @classmethod
    def stored(cls, connection: sqlite3.Connection, clock: Clock) -> Self:
        """Last closing prices, from what the collectors saved."""
        return cls(
            quotes=StoredQuotes(PriceRepository(connection), clock),
            directory=CombinedDirectory(
                ListedSecurities(ListingRepository(connection), clock, max_age=LISTING_AGE),
                SecSecurityDirectory(SecurityRepository(connection), clock, max_age=SECTOR_AGE),
            ),
            max_price_age=STORED_PRICE_AGE,
            last_known=LastKnownPrices(PriceRepository(connection), clock),
        )


@dataclass(frozen=True)
class _Inputs:
    """What the rules look at, read at one moment."""

    as_of: datetime
    portfolio: PortfolioSnapshot
    preferences: Preferences
    trades: tuple[Trade, ...]
    pick_gap: Decimal | None
    security: SecurityProfile | None
    quote: Quote | None


class PaperDesk:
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
        self.account = account
        market = market or MarketView.stored(connection, clock)
        self.orders = OrderRepository(connection, account.id)
        self.research = ResearchRepository(connection)
        self._prices = PriceRepository(connection)
        self._dividends = DividendBook(DividendRepository(connection), self.orders, self._prices)
        self._activity = ApprovalRepository(connection)
        self._index_symbol = settings.index_symbol
        self._preferences = PreferencesRepository(connection)
        self._clock = clock
        self._market = market
        self._engine = RiskEngine()
        self._policy = RiskPolicy(
            core_symbols=settings.core_symbols, max_price_age=market.max_price_age
        )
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

    @property
    def preferences(self) -> Preferences:
        return self._preferences.current()

    def snapshot(self) -> PortfolioSnapshot:
        """The account now, or `AccountDataError` if a holding cannot be valued."""
        return self._broker.snapshot()

    def propose(self, pitch: Pitch) -> SizedPitch:
        """Size a pitch and store its ticket, if the rules allow one.

        The ticket stays open until the market closes, because research runs before
        the owner is likely to look. Everything is checked again at approval.
        """
        inputs = self._read(pitch.symbol)
        if inputs.quote is None:
            raise AccountDataError(f"no price for {pitch.symbol}")
        limit = (inputs.quote.price * (1 + LIMIT_ABOVE_PRICE)).quantize(_CENT, ROUND_DOWN)
        sized = size_pitch(
            self._engine,
            pitch,
            account_id=self.account.id,
            limit_price=limit,
            as_of=inputs.as_of,
            portfolio=inputs.portfolio,
            preferences=inputs.preferences,
            policy=self._policy,
            trades=inputs.trades,
            pick_gap=inputs.pick_gap,
            security=inputs.security,
            quote=inputs.quote,
            lifetime=next_close(inputs.as_of) - inputs.as_of,
        )
        if sized.ticket is not None:
            self.orders.add_ticket(sized.ticket)
        else:
            blocks = sized.report.with_outcome(Outcome.BLOCK)
            self.research.set_block(self.account.id, pitch.id, [block.reason for block in blocks])
        return sized

    def recheck(self, ticket: OrderTicket) -> RiskVerdict:
        """Apply the rules to the account and prices as they are now."""
        report = self._judge(ticket, self._read(ticket.symbol))
        if report.is_executable:
            return RiskVerdict(allowed=True)
        stopping = (*report.with_outcome(Outcome.BLOCK), *report.with_outcome(Outcome.RESIZE))
        return RiskVerdict(allowed=False, reasons=tuple(result.reason for result in stopping))

    def shares_held(self, symbol: str) -> int:
        position = self.orders.positions(self._clock.now()).get(symbol)
        return 0 if position is None else position.quantity

    def plan_sale(self, symbol: str, quantity: int) -> PlannedSale | None:
        """Work out a sell order until the market closes, without storing it."""
        try:
            inputs = self._read(symbol)
        except AccountDataError:
            _log.warning("no sale without a value for the account", exc_info=True)
            return None
        quote = inputs.quote
        if quote is None or not quote.is_fresh(inputs.as_of, self._market.max_price_age):
            return None
        lowest = (quote.price * (1 - LIMIT_BELOW_PRICE)).quantize(_CENT, ROUND_UP)
        ticket = OrderTicket(
            account_id=self.account.id,
            symbol=symbol,
            side=OrderSide.SELL,
            quantity=quantity,
            # Rounding must not ask for more than the price of a stock worth cents.
            limit_price=min(lowest, quote.price),
            created_at=inputs.as_of,
            expires_at=next_close(inputs.as_of),
        )
        report = self._judge(ticket, inputs)
        warnings = tuple(result.reason for result in report.with_outcome(Outcome.WARN))
        return PlannedSale(ticket=ticket, warnings=warnings, is_allowed=report.is_executable)

    def add_ticket(self, ticket: OrderTicket) -> None:
        self.orders.add_ticket(ticket)

    def _judge(self, ticket: OrderTicket, inputs: _Inputs) -> RiskReport:
        pitch = None if ticket.pitch_id is None else self.research.get_pitch(ticket.pitch_id)
        return self._engine.evaluate(
            TradeContext(
                symbol=ticket.symbol,
                side=ticket.side,
                quantity=ticket.quantity,
                limit_price=ticket.limit_price,
                as_of=inputs.as_of,
                portfolio=inputs.portfolio,
                preferences=inputs.preferences,
                policy=self._policy,
                trades=inputs.trades,
                pick_gap=inputs.pick_gap,
                pitch=pitch,
                security=inputs.security,
                quote=inputs.quote,
            )
        )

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

    def tickets_since(self, moment: datetime) -> tuple[OrderTicket, ...]:
        return self.orders.tickets_since(moment)

    def trades_since(self, moment: datetime) -> tuple[Trade, ...]:
        return self.orders.trades_since(moment)

    def _read(self, symbol: str) -> _Inputs:
        portfolio = self.snapshot()
        quote = self._market.quotes.quotes([symbol]).get(symbol)
        security = self._market.directory.profiles([symbol]).get(symbol)
        now = self._clock.now()  # last, so that nothing above can be dated after it
        return _Inputs(
            as_of=now,
            portfolio=portfolio,
            preferences=self.preferences,
            trades=self.orders.trades_since(now - TRADE_HISTORY),
            pick_gap=self._monitor.pick_gap(portfolio),
            security=security,
            quote=quote,
        )


def _receipt(ticket_id: UUID) -> ExecutionReceipt:
    return ExecutionReceipt(reference=f"paper-{ticket_id}")
