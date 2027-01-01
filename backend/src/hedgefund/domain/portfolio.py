"""Holdings, preferences, limits and paper orders."""

import hashlib
import json
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from hedgefund.domain.accounts import AccountMode
from hedgefund.domain.base import (
    DomainModel,
    Fraction,
    Money,
    NonEmptyStr,
    Price,
    Symbol,
    UtcDatetime,
)


class AssetKind(StrEnum):
    STOCK = "stock"
    ETF = "etf"


class Holding(DomainModel):
    symbol: Symbol
    kind: AssetKind
    quantity: Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
    average_cost: Money
    market_price: Money
    sector: str | None = None
    opened_at: UtcDatetime | None = None
    free_quantity: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)] | None = None
    """Not yet promised to an open order to sell. None if that is not known to differ."""

    @property
    def sellable(self) -> Decimal:
        return self.quantity if self.free_quantity is None else self.free_quantity

    @property
    def market_value(self) -> Decimal:
        return self.quantity * self.market_price


class OtherHolding(DomainModel):
    """Something in a real account that the rules cannot judge, such as a Canadian stock."""

    name: NonEmptyStr
    code: NonEmptyStr
    quantity: Annotated[Decimal, Field(allow_inf_nan=False)]
    currency: NonEmptyStr
    market_value: Annotated[Decimal, Field(allow_inf_nan=False)] | None = None
    """In `currency`. It is never converted here."""


class PortfolioSnapshot(DomainModel):
    """Account state at one moment, in US dollars."""

    as_of: UtcDatetime
    cash: Money
    holdings: tuple[Holding, ...] = ()
    other_holdings: tuple[OtherHolding, ...] = ()
    reported_total: Annotated[Decimal, Field(allow_inf_nan=False)] | None = None
    """The broker's own total in US dollars, which also counts the other holdings."""
    free_cash: Money | None = None
    """Not yet promised to an open order to buy. None if that is not known to differ."""

    @property
    def spendable(self) -> Decimal:
        return self.cash if self.free_cash is None else min(self.cash, self.free_cash)

    @model_validator(mode="after")
    def _symbols_are_unique(self) -> Self:
        symbols = [holding.symbol for holding in self.holdings]
        if len(symbols) != len(set(symbols)):
            raise ValueError("each symbol may appear only once")
        return self

    @property
    def total_value(self) -> Decimal:
        """Only what the rules can judge, which is never more than the whole account."""
        return self.cash + sum((h.market_value for h in self.holdings), Decimal(0))


class RiskLimits(DomainModel):
    """Hard limits. The defaults are the plan's cautious starting values."""

    max_pick_sleeve: Fraction = Decimal("0.10")
    max_position: Fraction = Decimal("0.05")
    max_sector: Fraction = Decimal("0.10")
    min_order_value: Money = Decimal(400)
    warn_trades_per_week: Annotated[int, Field(ge=0)] = 3
    max_trades_per_week: Annotated[int, Field(ge=0)] = 5
    max_trades_per_year: Annotated[int, Field(ge=0)] = 24
    warn_sell_within_days: Annotated[int, Field(ge=0)] = 90

    @model_validator(mode="after")
    def _warning_precedes_limit(self) -> Self:
        if self.warn_trades_per_week > self.max_trades_per_week:
            raise ValueError("the weekly warning must not exceed the weekly limit")
        return self


class Preferences(DomainModel):
    """The personal layer. Research never sees these values."""

    horizon_years: Annotated[int, Field(ge=0, le=80)] = 10
    excluded_symbols: frozenset[Symbol] = frozenset()
    excluded_sectors: frozenset[NonEmptyStr] = frozenset()
    limits: RiskLimits = RiskLimits()


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderTicket(DomainModel):
    """One exact order for a human to approve.

    `mode` always equals the mode of its account, which the database also checks.
    """

    id: UUID = Field(default_factory=uuid4)
    account_id: UUID
    """Part of the digest, so an approval only ever fits one account."""
    pitch_id: UUID | None = None
    mode: AccountMode = AccountMode.PAPER
    symbol: Symbol
    side: OrderSide
    quantity: Annotated[int, Field(gt=0)]
    limit_price: Price
    created_at: UtcDatetime
    expires_at: UtcDatetime

    @model_validator(mode="after")
    def _expires_after_creation(self) -> Self:
        if self.expires_at <= self.created_at:
            raise ValueError("a ticket must expire after it is created")
        return self

    @property
    def notional(self) -> Decimal:
        return self.quantity * self.limit_price

    def is_expired(self, now: UtcDatetime) -> bool:
        return now >= self.expires_at

    def digest(self) -> str:
        """Fingerprint of every field, so an approval cannot fit a changed order."""
        fields = {
            **self.model_dump(mode="json"),
            "limit_price": f"{self.limit_price.normalize():f}",
        }
        canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()
