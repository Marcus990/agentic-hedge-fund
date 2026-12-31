"""Typed inputs, settings and results of the market screen."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from hedgefund.domain.base import (
    DomainModel,
    Fraction,
    Money,
    NonEmptyStr,
    Price,
    Symbol,
    UtcDatetime,
)

_Finite = Annotated[Decimal, Field(allow_inf_nan=False)]
_Positive = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]


class ShareCount(DomainModel):
    """Shares as actually outstanding on `as_of`, not restated for later splits."""

    count: _Positive
    as_of: date


class Fundamentals(DomainModel):
    """Company figures in US dollars. None means unknown, never zero.

    Income covers the twelve months ending on `period_end`. `prior_shares` is
    the count about one year before `shares`.
    """

    symbol: Symbol
    period_end: date
    published_at: UtcDatetime
    operating_income: _Finite | None = None
    net_income: _Finite | None = None
    total_assets: _Positive | None = None
    total_debt: Money | None = None
    shares: ShareCount | None = None
    prior_shares: ShareCount | None = None


class Lead(DomainModel):
    """A name suggested from outside. The reason is untrusted text, not evidence."""

    symbol: Symbol
    reason: NonEmptyStr


class Component(StrEnum):
    MOMENTUM = "momentum"
    PROFITABILITY = "profitability"
    VALUE = "value"


class Flag(StrEnum):
    HIGH_DEBT = "high_debt"
    DEBT_UNKNOWN = "debt_unknown"
    DILUTION = "dilution"
    DILUTION_UNKNOWN = "dilution_unknown"


class Exclusion(StrEnum):
    NO_PRICE = "no_price"
    PRICE_TOO_LOW = "price_too_low"
    TOO_ILLIQUID = "too_illiquid"
    TOO_LITTLE_DATA = "too_little_data"
    NO_ROOM = "no_room"


class ScreenConfig(DomainModel):
    """Every knob of the screen. Defaults are cautious judgements, not optimums."""

    momentum_weight: Fraction = Decimal("0.30")
    profitability_weight: Fraction = Decimal("0.35")
    value_weight: Fraction = Decimal("0.35")
    flag_penalty: Fraction = Decimal("0.05")
    min_price: Price = Decimal(5)
    min_average_dollar_volume: Money = Decimal(10_000_000)
    min_known_weight: Fraction = Decimal("0.6")
    """Names whose known components weigh less than this are not ranked."""
    max_debt_to_assets: Money = Decimal("0.6")
    max_share_growth: Money = Decimal("0.05")
    max_price_age_days: Annotated[int, Field(ge=1)] = 5
    max_fundamentals_age_days: Annotated[int, Field(ge=1)] = 200
    max_candidates: Annotated[int, Field(ge=1)] = 50
    lead_slots: Annotated[int, Field(ge=0)] = 10
    """Places held for the best leads, even if they would not rank by score."""

    @model_validator(mode="after")
    def _is_consistent(self) -> Self:
        if sum(self.weights.values()) != 1:
            raise ValueError("component weights must add up to 1")
        if self.lead_slots > self.max_candidates:
            raise ValueError("lead_slots must not exceed max_candidates")
        return self

    @property
    def weights(self) -> dict[Component, Decimal]:
        return {
            Component.MOMENTUM: self.momentum_weight,
            Component.PROFITABILITY: self.profitability_weight,
            Component.VALUE: self.value_weight,
        }


class ComponentRank(DomainModel):
    """One component's part of the score. A missing value contributes nothing."""

    component: Component
    value: Decimal | None
    percentile: Fraction | None
    weight: Fraction
    contribution: Fraction


class Candidate(DomainModel):
    rank: Annotated[int, Field(ge=1)]
    symbol: Symbol
    score: Decimal
    components: tuple[ComponentRank, ...]
    flags: tuple[Flag, ...]
    reasons: tuple[NonEmptyStr, ...]
    lead_reasons: tuple[NonEmptyStr, ...] = ()

    @property
    def missing(self) -> tuple[Component, ...]:
        return tuple(item.component for item in self.components if item.value is None)


class RejectedLead(DomainModel):
    symbol: Symbol
    lead_reasons: tuple[NonEmptyStr, ...]
    exclusion: Exclusion


class ScreenResult(DomainModel):
    price_day: date
    known_by: UtcDatetime
    candidates: tuple[Candidate, ...]
    rejected_leads: tuple[RejectedLead, ...]
    excluded: dict[Exclusion, int]
    """How many priced symbols each filter removed."""
