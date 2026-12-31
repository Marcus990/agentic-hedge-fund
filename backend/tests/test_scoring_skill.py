from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from hedgefund.scoring.ideas import Decision, Idea, IdeaScore
from hedgefund.scoring.results import Horizon, MissingReason, NotEnoughData
from hedgefund.scoring.skill import SkillEstimate, effective_ideas, estimate_skill

START = date(2020, 1, 1)
RHO = Decimal("0.2")
GONE = NotEnoughData(reason=MissingReason.MISSING_PRICES, detail="Delisted.")
PENDING = NotEnoughData(reason=MissingReason.NOT_FINISHED, detail="Too early.")


def make_score(
    excess: str = "0.01",
    *,
    offset: int = 0,
    symbol: str = "ACME",
    idea_id: UUID | None = None,
    horizon: Horizon = Horizon.THREE_MONTHS,
) -> IdeaScore:
    start = START + timedelta(days=offset)
    return IdeaScore(
        idea=Idea(
            id=idea_id or uuid4(), symbol=symbol, decision=Decision.SKIPPED, decided_on=start
        ),
        horizon=horizon,
        start=start,
        end=start + timedelta(days=90),
        idea_return=Decimal(excess),
        benchmark_return=Decimal(0),
        cost=Decimal(0),
    )


def separate(count: int) -> list[IdeaScore]:
    """Ideas that never overlap, alternating between +3% and -1%."""
    return [make_score("0.03" if n % 2 else "-0.01", offset=90 * n) for n in range(count)]


def estimate(results: Any, **options: Any) -> SkillEstimate:
    result = estimate_skill(results, **options)
    assert isinstance(result, SkillEstimate)
    return result


def refusal(results: Any, **options: Any) -> NotEnoughData:
    result = estimate_skill(results, **options)
    assert isinstance(result, NotEnoughData)
    return result


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        ([], Decimal(0)),
        ([make_score()], Decimal(1)),
        (separate(20), Decimal(20)),
        ([make_score(), make_score(symbol="OTHR")], 2 / Decimal("1.2")),
        ([make_score(), make_score(symbol="OTHR", offset=45)], 2 / Decimal("1.1")),
        ([make_score(), make_score()], Decimal(1)),
    ],
)
def test_effective_ideas(scores: list[IdeaScore], expected: Decimal) -> None:
    assert effective_ideas(scores, RHO) == expected


def test_simultaneous_ideas_add_little_information() -> None:
    """At 0.2 correlation, any number of simultaneous ideas is worth fewer than five."""
    scores = [make_score(symbol=f"A{n}") for n in range(200)]
    assert effective_ideas(scores, RHO) < 5
    assert refusal(scores).reason is MissingReason.TOO_FEW_IDEAS


def test_independent_ideas() -> None:
    result = estimate(separate(100))
    assert (result.ideas, result.effective_ideas) == (100, 100)
    assert result.average == Decimal("0.01")
    assert result.shrunken == Decimal("0.005")
    # Standard deviation 0.0201, standard error 0.00201, t(99) = 1.984.
    assert float(result.high - result.average) == pytest.approx(0.003989, abs=1e-5)
    assert result.average - result.low == result.high - result.average


def test_small_samples_get_wider_ranges() -> None:
    result = estimate(separate(10))
    # Standard error 0.02108 / sqrt(10), t(9) = 2.262.
    assert float(result.high - result.average) == pytest.approx(0.01508, abs=5e-5)
    assert float(result.shrunken) == pytest.approx(0.01 / 11)


def test_correlation_widens_the_range_and_shrinks_the_estimate() -> None:
    scores = [
        make_score("0.03" if n % 2 else "-0.01", offset=30 * n, symbol=f"A{n}") for n in range(60)
    ]
    independent = estimate(scores, correlation=Decimal(0))
    related = estimate(scores, correlation=Decimal("0.5"))
    assert related.average == independent.average
    assert related.effective_ideas < independent.effective_ideas
    assert related.high > independent.high
    assert related.shrunken < independent.shrunken


def test_too_few_ideas_is_explicit() -> None:
    result = refusal([*separate(9), GONE, PENDING])
    assert (result.reason, result.missing_prices) == (MissingReason.TOO_FEW_IDEAS, 1)
    assert refusal([]).reason is MissingReason.TOO_FEW_IDEAS


def test_missing_prices_are_disclosed() -> None:
    assert estimate([*separate(10), GONE, GONE, PENDING]).missing_prices == 2


def test_identical_scores_give_no_false_certainty() -> None:
    scores = [make_score(offset=90 * n) for n in range(20)]
    assert refusal(scores).reason is MissingReason.NO_VARIATION


@pytest.mark.parametrize(
    ("scores", "options", "message"),
    [
        ([make_score(), make_score(horizon=Horizon.ONE_MONTH)], {}, "horizons"),
        ([make_score(idea_id=UUID(int=1)), make_score(idea_id=UUID(int=1))], {}, "only once"),
        ([], {"correlation": Decimal("1.1")}, "between"),
        ([], {"minimum": Decimal(1)}, "two effective"),
    ],
)
def test_invalid_input_is_rejected(
    scores: list[IdeaScore], options: dict[str, Decimal], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        estimate_skill(scores, **options)
