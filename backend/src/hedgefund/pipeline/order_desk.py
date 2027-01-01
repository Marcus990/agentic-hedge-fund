"""What every account shares: judging an idea or an order by the same rules.

New tickets and approved orders are judged here from the same inputs, so a ticket
cannot be created under one set of rules and executed under another.
"""

import sqlite3
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from typing import Self

from hedgefund.approvals.execution import RiskVerdict
from hedgefund.approvals.selling import PlannedSale
from hedgefund.broker.base import AccountDataError, QuoteSource, SecurityDirectory
from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.broker.sec_directory import SecSecurityDirectory
from hedgefund.broker.stored import (
    CombinedDirectory,
    LastKnownPrices,
    ListedSecurities,
    StoredQuotes,
)
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.listings import ListingRepository
from hedgefund.db.orders import OrderRepository
from hedgefund.db.preferences import PreferencesRepository
from hedgefund.db.prices import PriceRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.db.securities import SecurityRepository
from hedgefund.domain.accounts import Account
from hedgefund.domain.portfolio import OrderSide, OrderTicket, PortfolioSnapshot, Preferences
from hedgefund.domain.research import Pitch
from hedgefund.market_days import next_close
from hedgefund.risk.context import RiskPolicy, Trade, TradeContext
from hedgefund.risk.engine import RiskEngine
from hedgefund.risk.results import Outcome, RiskReport
from hedgefund.risk.sizing import SizedPitch, size_pitch

TRADE_HISTORY = timedelta(days=366)
"""At least as long as the longest trade-frequency rule looks back."""

STORED_PRICE_AGE = timedelta(days=5)
"""Covers a long weekend, because stored prices are from the last market close."""

LISTING_AGE = timedelta(days=21)
SECTOR_AGE = timedelta(days=45)

LIMIT_ABOVE_PRICE = Decimal("0.01")
"""How far above the last price a buy may still fill."""

LIMIT_BELOW_PRICE = Decimal("0.01")
"""How far below the last price a sale may still fill."""

_CENT = Decimal("0.01")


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
class Standing:
    """The account as the rules should see it, read at one moment."""

    portfolio: PortfolioSnapshot
    trades: Sequence[Trade]
    pick_gap: Decimal | None


@dataclass(frozen=True)
class _Inputs:
    """What the rules look at, read at one moment."""

    as_of: datetime
    standing: Standing
    preferences: Preferences
    security: SecurityProfile | None
    quote: Quote | None


class OrderDesk(ABC):
    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        settings: Settings,
        market: MarketView,
        *,
        account: Account,
    ) -> None:
        self.account = account
        self.orders = OrderRepository(connection, account.id)
        self.research = ResearchRepository(connection)
        self._preferences = PreferencesRepository(connection)
        self._clock = clock
        self._market = market
        self._engine = RiskEngine()
        self._policy = RiskPolicy(
            core_symbols=settings.core_symbols, max_price_age=market.max_price_age
        )

    @abstractmethod
    def snapshot(self) -> PortfolioSnapshot:
        """The account now, or `AccountDataError` if it cannot be valued."""

    @abstractmethod
    def reviews(self, account: PortfolioSnapshot) -> Mapping[str, Sequence[str]]:
        """Reasons to look at a holding again, by symbol."""

    @abstractmethod
    def _standing(self) -> Standing: ...

    @property
    def _largest_order(self) -> Decimal | None:
        """What one order may be worth, on top of the risk rules. None for no such cap."""
        return None

    @property
    def preferences(self) -> Preferences:
        return self._preferences.current()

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
            mode=self.account.mode,
            largest_order=self._largest_order,
            limit_price=limit,
            as_of=inputs.as_of,
            portfolio=inputs.standing.portfolio,
            preferences=inputs.preferences,
            policy=self._policy,
            trades=inputs.standing.trades,
            pick_gap=inputs.standing.pick_gap,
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

    def plan_sale(self, symbol: str, quantity: int) -> PlannedSale | None:
        """Work out a sell order until the market closes, without storing it."""
        inputs = self._read(symbol)
        quote = inputs.quote
        if quote is None or not quote.is_fresh(inputs.as_of, self._market.max_price_age):
            return None
        lowest = (quote.price * (1 - LIMIT_BELOW_PRICE)).quantize(_CENT, ROUND_UP)
        ticket = OrderTicket(
            account_id=self.account.id,
            mode=self.account.mode,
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

    def tickets_since(self, moment: datetime) -> tuple[OrderTicket, ...]:
        return self.orders.tickets_since(moment)

    def _judge(self, ticket: OrderTicket, inputs: _Inputs) -> RiskReport:
        pitch = None if ticket.pitch_id is None else self.research.get_pitch(ticket.pitch_id)
        return self._engine.evaluate(
            TradeContext(
                symbol=ticket.symbol,
                side=ticket.side,
                quantity=ticket.quantity,
                limit_price=ticket.limit_price,
                as_of=inputs.as_of,
                portfolio=inputs.standing.portfolio,
                preferences=inputs.preferences,
                policy=self._policy,
                trades=inputs.standing.trades,
                pick_gap=inputs.standing.pick_gap,
                pitch=pitch,
                security=inputs.security,
                quote=inputs.quote,
            )
        )

    def _read(self, symbol: str) -> _Inputs:
        standing = self._standing()
        quote = self._market.quotes.quotes([symbol]).get(symbol)
        security = self._market.directory.profiles([symbol]).get(symbol)
        return _Inputs(
            as_of=self._clock.now(),  # last, so that nothing above can be dated after it
            standing=standing,
            preferences=self.preferences,
            security=security,
            quote=quote,
        )
