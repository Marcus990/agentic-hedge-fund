"""Everything the rules may look at when judging one trade."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Protocol

from pydantic import Field

from hedgefund.broker.fees import FeeSchedule
from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.domain.base import DomainModel, Symbol
from hedgefund.domain.portfolio import (
    AssetKind,
    Holding,
    OrderSide,
    PortfolioSnapshot,
    Preferences,
)
from hedgefund.domain.research import Pitch


class Trade(Protocol):
    """An executed trade. Stored fills satisfy this."""

    @property
    def symbol(self) -> str: ...
    @property
    def side(self) -> OrderSide: ...
    @property
    def filled_at(self) -> datetime: ...


def canonical_symbol(symbol: str) -> str:
    """One spelling for share classes, so BRK-B cannot slip past a rule on BRK.B."""
    return symbol.replace("-", ".")


class RiskPolicy(DomainModel):
    """Operator settings, separate from one person's preferences."""

    core_symbols: frozenset[Symbol] = frozenset()
    """Broad index ETFs forming the core. Any other ETF counts as a pick."""
    max_price_age: Annotated[timedelta, Field(ge=timedelta(0))] = timedelta(minutes=15)
    fees: FeeSchedule = FeeSchedule()
    pause_picks_at_gap: Annotated[Decimal, Field(gt=0, le=1)] = Decimal("0.15")
    """How far all picks may fall behind the index before new ones are paused."""

    def is_core(self, symbol: str, kind: AssetKind | None) -> bool:
        """True for a configured broad index ETF that is confirmed to be an ETF."""
        core = {canonical_symbol(item) for item in self.core_symbols}
        return kind is AssetKind.ETF and canonical_symbol(symbol) in core


@dataclass(frozen=True, kw_only=True)
class TradeContext:
    """A proposed trade and the facts needed to judge it.

    Nothing has a default: a caller must say `None` when data is missing, and the
    rules then fail closed for buys. `trades` must cover at least the last 365 days.
    """

    symbol: str
    side: OrderSide
    quantity: int
    limit_price: Decimal
    as_of: datetime
    portfolio: PortfolioSnapshot
    preferences: Preferences
    policy: RiskPolicy
    trades: Sequence[Trade]
    pick_gap: Decimal | None
    """How far all picks are ahead of the index, negative when behind."""
    pitch: Pitch | None
    security: SecurityProfile | None
    quote: Quote | None

    def __post_init__(self) -> None:
        if self.quantity < 1:
            raise ValueError("quantity must be at least one share")
        if not self.limit_price.is_finite() or self.limit_price <= 0:
            raise ValueError("limit price must be positive")
        if self.as_of.tzinfo is None:
            raise ValueError("as_of must be timezone-aware")
        for source in (self.pitch, self.security, self.quote):
            if source is not None and not self._is_this_symbol(source.symbol):
                raise ValueError(f"{type(source).__name__} describes a different symbol")

    def _is_this_symbol(self, symbol: str) -> bool:
        return canonical_symbol(symbol) == canonical_symbol(self.symbol)

    @property
    def is_buy(self) -> bool:
        return self.side is OrderSide.BUY

    @property
    def is_core(self) -> bool:
        kind = None if self.security is None else self.security.kind
        return self.policy.is_core(self.symbol, kind)

    @property
    def is_known_etf(self) -> bool:
        return self.security is not None and self.security.kind is AssetKind.ETF

    @property
    def held(self) -> tuple[Holding, ...]:
        return tuple(h for h in self.portfolio.holdings if self._is_this_symbol(h.symbol))

    @property
    def invested(self) -> Decimal:
        """Already in this company, also through a CDR, in US dollars."""
        return sum(
            (
                stake.market_value
                for stake in self.portfolio.stakes
                if stake.symbol is not None and self._is_this_symbol(stake.symbol)
            ),
            Decimal(0),
        )

    @property
    def own_trades(self) -> tuple[Trade, ...]:
        return tuple(trade for trade in self.trades if self._is_this_symbol(trade.symbol))

    @property
    def notional(self) -> Decimal:
        return self.quantity * self.limit_price
