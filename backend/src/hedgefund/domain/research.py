"""What the research team produces: sourced facts, scores, challenges and pitches."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from hedgefund.domain.base import DomainModel, Fraction, NonEmptyStr, Price, Symbol, UtcDatetime


class AgentRole(StrEnum):
    """The desks of the fund. The names are stored, so they stay as they were first
    chosen, and the app shows the desks that `docs/ARCHITECTURE.md` lists."""

    FUNDAMENTALS = "fundamentals"
    FILINGS = "filings"
    """The ownership desk."""
    CATALYST = "catalyst"
    """The news and events desk."""
    REGULATORY = "regulatory"
    STREET = "street"
    """Follows the analysts of Wall Street."""
    TECHNICAL = "technical"
    """The technical analysis desk."""
    TREND_SCOUT = "trend_scout"
    """The alternative data desk."""
    CREATOR_CROWD = "creator_crowd"
    """The sentiment desk."""
    SKEPTIC = "skeptic"
    """The short desk."""
    PORTFOLIO_MANAGER = "portfolio_manager"
    POSITION_MONITOR = "position_monitor"
    PERFORMANCE_REVIEWER = "performance_reviewer"


class EvidenceKind(StrEnum):
    """Independent families of evidence.

    Momentum, news and earnings reactions often describe one event, so they
    share `MARKET_EVENT` and count once.
    """

    FUNDAMENTALS = "fundamentals"
    INSIDER_ACTIVITY = "insider_activity"
    MARKET_EVENT = "market_event"
    PRODUCT_DEMAND = "product_demand"
    CREATOR_ATTENTION = "creator_attention"
    ANALYST_OPINION = "analyst_opinion"
    PRICE_ACTION = "price_action"


HARD_EVIDENCE = frozenset({EvidenceKind.FUNDAMENTALS, EvidenceKind.INSIDER_ACTIVITY})
"""Kinds that come from filings. A pitch needs at least one."""

COUNTABLE_EVIDENCE = frozenset(EvidenceKind) - {
    EvidenceKind.CREATOR_ATTENTION,
    EvidenceKind.ANALYST_OPINION,
    EvidenceKind.PRICE_ACTION,
}
"""Kinds that may support a pitch. What others think of a share, and how its price moves,
can shape a score but say nothing about the business."""


class Direction(StrEnum):
    SUPPORTS = "supports"
    OPPOSES = "opposes"
    NEUTRAL = "neutral"


class Fact(DomainModel):
    """One stored observation. Every number an agent cites must match a fact."""

    id: NonEmptyStr
    symbol: Symbol | None = None
    source: NonEmptyStr
    source_url: str | None = None
    metric: NonEmptyStr
    value: Decimal | None = None
    text: str | None = None
    unit: str | None = None
    published_at: UtcDatetime
    retrieved_at: UtcDatetime

    @model_validator(mode="after")
    def _has_content(self) -> Self:
        if self.value is None and not self.text:
            raise ValueError("a fact needs a value or text")
        return self


class CitedNumber(DomainModel):
    fact_id: NonEmptyStr
    value: Decimal


class Evidence(DomainModel):
    kind: EvidenceKind
    direction: Direction
    statement: NonEmptyStr
    fact_ids: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]
    numbers: tuple[CitedNumber, ...] = ()

    @model_validator(mode="after")
    def _numbers_are_cited(self) -> Self:
        if not {number.fact_id for number in self.numbers} <= set(self.fact_ids):
            raise ValueError("every number must come from a cited fact")
        return self


class Scorecard(DomainModel):
    """One analyst's separate view of one stock."""

    id: UUID = Field(default_factory=uuid4)
    agent: AgentRole
    symbol: Symbol
    created_at: UtcDatetime
    score: Annotated[int, Field(ge=1, le=5)]
    confidence: Fraction
    summary: NonEmptyStr
    evidence: tuple[Evidence, ...]
    warnings: tuple[NonEmptyStr, ...] = ()
    unknowns: tuple[NonEmptyStr, ...] = ()


class SkepticMemo(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    symbol: Symbol
    created_at: UtcDatetime
    headline: NonEmptyStr | None = None
    """The main worry in a few words. Empty in older memos."""
    strongest_case: NonEmptyStr
    evidence: tuple[Evidence, ...]
    missing_evidence: tuple[NonEmptyStr, ...] = ()
    kill_criteria: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]


class Valuation(DomainModel):
    bear: Price
    base: Price
    bull: Price
    method: NonEmptyStr

    @model_validator(mode="after")
    def _is_ordered(self) -> Self:
        if not self.bear <= self.base <= self.bull:
            raise ValueError("valuation must satisfy bear <= base <= bull")
        return self


class Catalyst(DomainModel):
    description: NonEmptyStr
    expected_on: date | None = None


class Pitch(DomainModel):
    """A complete proposal from the portfolio manager, before any risk check."""

    id: UUID = Field(default_factory=uuid4)
    symbol: Symbol
    company_name: NonEmptyStr
    created_at: UtcDatetime
    business: NonEmptyStr
    variant_view: NonEmptyStr
    evidence: Annotated[tuple[Evidence, ...], Field(min_length=1)]
    catalysts: tuple[Catalyst, ...] = ()
    valuation: Valuation | None = None
    bear_case: NonEmptyStr
    response_to_skeptic: NonEmptyStr
    kill_criteria: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]
    review_on: date
    suggested_weight: Annotated[Fraction, Field(gt=0)]
    unknowns: tuple[NonEmptyStr, ...] = ()

    def supporting_kinds(self) -> frozenset[EvidenceKind]:
        """Independent evidence families that count in favor of this pitch."""
        return COUNTABLE_EVIDENCE & {
            item.kind for item in self.evidence if item.direction is Direction.SUPPORTS
        }
