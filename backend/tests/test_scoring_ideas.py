from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from hedgefund.broker.fees import FeeSchedule
from hedgefund.scoring.ideas import (
    Decision,
    Idea,
    IdeaScore,
    PriceBar,
    add_months,
    round_trip_cost,
    score_idea,
)
from hedgefund.scoring.results import PRIMARY_HORIZON, Horizon, MissingReason, NotEnoughData

FRIDAY = date(2026, 1, 2)
MONDAY = date(2026, 1, 5)
FEBRUARY = date(2026, 2, 5)
APRIL = date(2026, 4, 6)  # April 5 is a Sunday
COST = Decimal("0.01")


def idea(decision: Decision = Decision.APPROVED) -> Idea:
    return Idea(id=uuid4(), symbol="ACME", decision=decision, decided_on=FRIDAY)


def bars(*items: tuple[date, int], dividends: dict[date, int] | None = None) -> list[PriceBar]:
    paid = dividends or {}
    return [
        PriceBar(day=day, close=Decimal(close), dividend=Decimal(paid.get(day, 0)))
        for day, close in items
    ]


STOCK = bars((FRIDAY, 50), (MONDAY, 100), (FEBRUARY, 200), (APRIL, 130))
INDEX = bars((FRIDAY, 900), (MONDAY, 1000), (FEBRUARY, 900), (APRIL, 1050))


def scored(result: IdeaScore | NotEnoughData) -> IdeaScore:
    assert isinstance(result, IdeaScore)
    return result


def missing(result: IdeaScore | NotEnoughData) -> MissingReason:
    assert isinstance(result, NotEnoughData)
    return result.reason


def test_excess_return_uses_the_same_dates_and_subtracts_costs() -> None:
    score = scored(score_idea(idea(), STOCK, INDEX, PRIMARY_HORIZON, cost=COST))
    assert (score.start, score.end) == (MONDAY, APRIL)
    assert (score.idea_return, score.benchmark_return) == (Decimal("0.3"), Decimal("0.05"))
    assert score.excess_return == Decimal("0.24")


def test_every_decision_is_scored_identically() -> None:
    scores = [
        scored(score_idea(idea(decision), STOCK, INDEX, PRIMARY_HORIZON, cost=COST))
        for decision in Decision
    ]
    assert len({score.excess_return for score in scores}) == 1


def test_dividends_are_reinvested_on_both_sides() -> None:
    dividends = {MONDAY: 50, FEBRUARY: 20}  # the one on the start day belongs to earlier owners
    stock = bars((MONDAY, 100), (FEBRUARY, 200), (APRIL, 130), dividends=dividends)
    index = bars((MONDAY, 1000), (FEBRUARY, 900), (APRIL, 1050), dividends={APRIL: 105})
    score = scored(score_idea(idea(), stock, index, PRIMARY_HORIZON, cost=Decimal(0)))
    assert score.idea_return == Decimal("0.43")
    assert score.benchmark_return == Decimal("0.155")


def test_only_shared_days_are_used() -> None:
    tuesday = MONDAY + timedelta(days=1)
    stock = bars((tuesday, 100), (date(2026, 4, 7), 110))
    index = bars((MONDAY, 1), (tuesday, 100), (APRIL, 1), (date(2026, 4, 7), 100))
    score = scored(score_idea(idea(), stock, index, PRIMARY_HORIZON, cost=Decimal(0)))
    assert score.excess_return == Decimal("0.1")


@pytest.mark.parametrize(
    ("index", "horizon"), [(INDEX, Horizon.SIX_MONTHS), (INDEX[:1], PRIMARY_HORIZON)]
)
def test_unfinished_horizons_are_not_scored(index: list[PriceBar], horizon: Horizon) -> None:
    result = score_idea(idea(), STOCK, index, horizon, cost=COST)
    assert missing(result) is MissingReason.NOT_FINISHED


@pytest.mark.parametrize(
    "stock", [[], STOCK[:3], bars((MONDAY, 100), (APRIL + timedelta(days=7), 100))]
)
def test_vanished_stock_is_reported(stock: list[PriceBar]) -> None:
    index = [*INDEX, *bars((APRIL + timedelta(days=7), 1050))]
    result = score_idea(idea(), stock, index, PRIMARY_HORIZON, cost=COST)
    assert missing(result) is MissingReason.MISSING_PRICES


def test_repeated_days_are_rejected() -> None:
    with pytest.raises(ValueError, match="only once"):
        score_idea(idea(), STOCK + STOCK[:1], INDEX, PRIMARY_HORIZON, cost=COST)


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2026, 1, 31), 1, date(2026, 2, 28)),
        (date(2028, 1, 31), 1, date(2028, 2, 29)),
        (date(2026, 11, 30), 3, date(2027, 2, 28)),
        (date(2026, 12, 5), 12, date(2027, 12, 5)),
    ],
)
def test_add_months(day: date, months: int, expected: date) -> None:
    assert add_months(day, months) == expected


def test_round_trip_cost() -> None:
    cost = round_trip_cost(FeeSchedule(), order_value=Decimal(405), price=Decimal(10))
    assert cost == Decimal("3.98") / 400
    with pytest.raises(ValueError, match="at least one share"):
        round_trip_cost(FeeSchedule(), order_value=Decimal(9), price=Decimal(10))
