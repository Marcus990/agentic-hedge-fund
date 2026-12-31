"""What a rule says about a trade, and the combined report."""

from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from hedgefund.domain.base import DomainModel, NonEmptyStr


class Outcome(StrEnum):
    """Ordered from least to most severe."""

    PASS = "pass"  # noqa: S105
    WARN = "warn"
    RESIZE = "resize"
    BLOCK = "block"

    @property
    def severity(self) -> int:
        return tuple(Outcome).index(self)


class RiskCode(StrEnum):
    SECURITY_TYPE = "security_type"
    EVIDENCE = "evidence"
    EXCLUSION = "exclusion"
    PRICE_FRESHNESS = "price_freshness"
    PORTFOLIO_DATA = "portfolio_data"
    POSITION_LIMIT = "position_limit"
    PICK_SLEEVE_LIMIT = "pick_sleeve_limit"
    SECTOR_LIMIT = "sector_limit"
    SECTOR_UNKNOWN = "sector_unknown"
    MINIMUM_ORDER = "minimum_order"
    CASH = "cash"
    SHARES_HELD = "shares_held"
    WEEKLY_TRADES = "weekly_trades"
    YEARLY_TRADES = "yearly_trades"
    HOLDING_PERIOD = "holding_period"
    EMERGENCY_BRAKE = "emergency_brake"
    BELOW_ONE_SHARE = "below_one_share"


class RuleResult(DomainModel):
    code: RiskCode
    outcome: Outcome
    reason: NonEmptyStr
    max_quantity: Annotated[int, Field(ge=1)] | None = None
    """The most shares the rule accepts. Set only when the outcome is a resize."""

    @model_validator(mode="after")
    def _resize_names_a_quantity(self) -> Self:
        if (self.outcome is Outcome.RESIZE) != (self.max_quantity is not None):
            raise ValueError("a resize, and only a resize, needs a maximum quantity")
        return self


def worst_outcome(results: Iterable[RuleResult]) -> Outcome:
    return max((result.outcome for result in results), key=lambda outcome: outcome.severity)


class RiskReport(DomainModel):
    """Every rule's result. The validator makes a hidden block impossible."""

    requested_quantity: Annotated[int, Field(ge=1)]
    approved_quantity: Annotated[int, Field(ge=0)]
    results: Annotated[tuple[RuleResult, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _quantity_matches_results(self) -> Self:
        expected = {
            Outcome.PASS: self.approved_quantity == self.requested_quantity,
            Outcome.WARN: self.approved_quantity == self.requested_quantity,
            Outcome.RESIZE: 0 < self.approved_quantity < self.requested_quantity,
            Outcome.BLOCK: self.approved_quantity == 0,
        }
        if not expected[self.outcome]:
            raise ValueError("the approved quantity contradicts the rule results")
        return self

    @property
    def outcome(self) -> Outcome:
        return worst_outcome(self.results)

    @property
    def is_executable(self) -> bool:
        """True only if the exact requested quantity is allowed.

        A resized order is a different order, so it needs a new ticket and a new
        approval.
        """
        return self.outcome in {Outcome.PASS, Outcome.WARN}

    def with_outcome(self, outcome: Outcome) -> tuple[RuleResult, ...]:
        return tuple(result for result in self.results if result.outcome is outcome)
