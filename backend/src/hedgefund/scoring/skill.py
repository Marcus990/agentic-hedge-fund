"""Estimates skill from many idea scores without overstating what they prove."""

from collections.abc import Sequence
from decimal import Decimal
from itertools import combinations
from typing import Annotated

from pydantic import Field

from hedgefund.domain.base import DomainModel
from hedgefund.scoring.ideas import IdeaScore
from hedgefund.scoring.results import Horizon, MissingReason, NotEnoughData

ASSUMED_CORRELATION = Decimal("0.2")
"""Assumed link between two different stocks' excess returns over the same dates.

A judgement, not a measurement: with few ideas the real value cannot be estimated.
"""
MINIMUM_EFFECTIVE_IDEAS = Decimal(10)
_PRIOR_IDEAS = Decimal(100)
_Z_95 = Decimal("1.959964")


class SkillEstimate(DomainModel):
    horizon: Horizon
    ideas: Annotated[int, Field(ge=2)]
    effective_ideas: Decimal
    average: Decimal
    """Plain average excess return."""
    low: Decimal
    high: Decimal
    """`low` to `high` is a 95% range for the plain average, not for `shrunken`."""
    shrunken: Decimal
    """The average pulled toward zero. Use this one to compare or weight agents."""
    missing_prices: Annotated[int, Field(ge=0)]
    """Finished ideas left out for lack of prices, which can hide large losses."""


def effective_ideas(scores: Sequence[IdeaScore], correlation: Decimal) -> Decimal:
    """How many independent ideas the scores are worth.

    Two ideas count as related in proportion to how much their dates overlap, and
    fully so if they are the same stock. This is n / (1 + (n - 1) * average
    pairwise correlation).
    """
    if not scores:
        return Decimal(0)
    return len(scores) / (1 + (len(scores) - 1) * _average_correlation(scores, correlation))


def estimate_skill(
    results: Sequence[IdeaScore | NotEnoughData],
    *,
    correlation: Decimal = ASSUMED_CORRELATION,
    minimum: Decimal = MINIMUM_EFFECTIVE_IDEAS,
) -> SkillEstimate | NotEnoughData:
    """Summarize every scored idea for one horizon, whatever was decided about it."""
    if not 0 <= correlation <= 1:
        raise ValueError("correlation must be between 0 and 1")
    if minimum < 2:  # noqa: PLR2004 - a spread needs two values
        raise ValueError("at least two effective ideas are needed")
    scores = [result for result in results if isinstance(result, IdeaScore)]
    if len({score.horizon for score in scores}) > 1:
        raise ValueError("scores for different horizons cannot be averaged")
    if len({score.idea.id for score in scores}) != len(scores):
        raise ValueError("each idea may be counted only once")
    missing = sum(
        isinstance(result, NotEnoughData) and result.reason is MissingReason.MISSING_PRICES
        for result in results
    )

    effective = effective_ideas(scores, correlation)
    if effective < minimum:
        return NotEnoughData(
            reason=MissingReason.TOO_FEW_IDEAS,
            detail=(
                f"{len(scores)} scored ideas are worth about {effective:.1f} independent ones; "
                f"at least {minimum} are needed."
            ),
            missing_prices=missing,
        )
    values = [score.excess_return for score in scores]
    average = sum(values, Decimal(0)) / len(values)
    squares = sum(((value - average) ** 2 for value in values), Decimal(0))
    if squares == 0:
        return NotEnoughData(
            reason=MissingReason.NO_VARIATION,
            detail="Every score is identical, so no uncertainty range can be calculated.",
            missing_prices=missing,
        )
    # Related ideas also look more alike than independent ones would, so the plain
    # sample variance is too small by this factor.
    independence = 1 - _average_correlation(scores, correlation)
    variance = squares / (len(values) - 1) / independence
    margin = _t_95(effective - 1) * (variance / effective).sqrt()
    return SkillEstimate(
        horizon=scores[0].horizon,
        ideas=len(scores),
        effective_ideas=effective,
        average=average,
        low=average - margin,
        high=average + margin,
        shrunken=average * effective / (effective + _PRIOR_IDEAS),
        missing_prices=missing,
    )


def _average_correlation(scores: Sequence[IdeaScore], correlation: Decimal) -> Decimal:
    pairs = len(scores) * (len(scores) - 1) // 2
    if pairs == 0:
        return Decimal(0)
    total = sum(
        (
            _overlap(first, second)
            * (1 if first.idea.symbol == second.idea.symbol else correlation)
            for first, second in combinations(scores, 2)
        ),
        Decimal(0),
    )
    return total / pairs


def _overlap(first: IdeaScore, second: IdeaScore) -> Decimal:
    """Shared days as a fraction of the shorter window."""
    shared = (min(first.end, second.end) - max(first.start, second.start)).days
    shorter = min((first.end - first.start).days, (second.end - second.start).days)
    return Decimal(max(shared, 0)) / shorter


def _t_95(degrees: Decimal) -> Decimal:
    """Two-sided 95% point of Student's t, by the standard series around the normal value.

    Within 0.01 of the exact value for 9 or more degrees of freedom. It matters
    because the normal value alone would make small samples look too certain.
    """
    z = _Z_95
    first = (z**3 + z) / (4 * degrees)
    second = (5 * z**5 + 16 * z**3 + 3 * z) / (96 * degrees**2)
    return z + first + second
