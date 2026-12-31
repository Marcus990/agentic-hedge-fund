from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from creator_builders import make_call
from hedgefund.creators.track_record import (
    CREATOR_HORIZONS,
    CreatorRecord,
    score_call,
    track_record,
)
from hedgefund.db.creators import CreatorCall
from hedgefund.scoring.ideas import IdeaScore, PriceBar
from hedgefund.scoring.results import Horizon, MissingReason, NotEnoughData

MONDAY = date(2026, 1, 5)
ONE_MONTH = Horizon.ONE_MONTH


def make_prices(daily_gain: int, *, days: int = 250) -> list[PriceBar]:
    """Weekday closes that start at 1000 and move by a fixed amount each day."""
    found = [MONDAY + timedelta(days=n) for n in range(days)]
    return [
        PriceBar(day=day, close=Decimal(1000 + daily_gain * n))
        for n, day in enumerate(found)
        if day.weekday() < 5
    ]


def at(hour: int, minute: int = 0, *, day: int = 5) -> datetime:
    """A January 2026 UTC time. New York is five hours behind."""
    return datetime(2026, 1, day, hour, minute, tzinfo=UTC)


def make_calls(count: int, **changes: object) -> list[CreatorCall]:
    return [make_call(at(15), link=f"https://example.com/{n}", **changes) for n in range(count)]


@pytest.mark.parametrize(
    ("logged_at", "start"),
    [
        (at(15), MONDAY),
        (at(17, 59), MONDAY),
        (at(18), MONDAY + timedelta(days=1)),
        (at(23), MONDAY + timedelta(days=1)),
        (at(3, day=6), MONDAY + timedelta(days=1)),
        (at(20, day=9), date(2026, 1, 12)),
    ],
)
def test_scoring_starts_at_the_first_close_after_logging(logged_at: datetime, start: date) -> None:
    call = make_call(logged_at, said_on=date(2025, 6, 1))
    score = score_call(call, make_prices(2), make_prices(1), ONE_MONTH)
    assert isinstance(score, IdeaScore)
    assert score.start == start
    assert score.cost == 0


def test_all_three_horizons_can_finish() -> None:
    assert [int(horizon) for horizon in CREATOR_HORIZONS] == [1, 3, 6]
    for horizon in CREATOR_HORIZONS:
        result = score_call(make_call(at(15)), make_prices(2), make_prices(1), horizon)
        assert isinstance(result, IdeaScore)


@pytest.mark.parametrize(("count", "shown"), [(29, False), (30, True)])
def test_no_score_before_30_finished_calls(count: int, shown: bool) -> None:
    result = track_record(make_calls(count), {"ACME": make_prices(2)}, make_prices(1), ONE_MONTH)
    assert isinstance(result, CreatorRecord) is shown
    if isinstance(result, NotEnoughData):
        assert result.reason is MissingReason.TOO_FEW_IDEAS
        assert "29 finished calls; 30 are needed" in result.detail


def test_unfinished_and_neutral_calls_do_not_count() -> None:
    prices = {"ACME": make_prices(2)}
    neutral = make_calls(5, stance="neutral")
    result = track_record([*make_calls(29), *neutral], prices, make_prices(1), ONE_MONTH)
    assert isinstance(result, NotEnoughData)
    too_soon = track_record(make_calls(30), prices, make_prices(1, days=20), ONE_MONTH)
    assert isinstance(too_soon, NotEnoughData)
    assert (too_soon.detail[:2], too_soon.missing_prices) == ("0 ", 0)


def test_bearish_calls_win_when_the_stock_lags() -> None:
    prices = {"ACME": make_prices(2), "WEAK": make_prices(-2)}
    calls = [*make_calls(20), *make_calls(10, symbol="WEAK", stance="bearish")]
    record = track_record(calls, prices, make_prices(0), ONE_MONTH)
    assert isinstance(record, CreatorRecord)
    assert (record.finished_calls, record.distinct_symbols) == (30, 2)
    assert record.beat_rate == 1
    # January 5 to February 5 is 31 days at 2 points a day on a price of 1000.
    assert record.average_advantage == Decimal("0.062")


def test_matching_the_benchmark_is_not_beating_it() -> None:
    record = track_record(make_calls(30), {"ACME": make_prices(1)}, make_prices(1), ONE_MONTH)
    assert isinstance(record, CreatorRecord)
    assert (record.average_advantage, record.beat_rate) == (0, 0)


def test_vanished_stocks_are_counted_not_hidden() -> None:
    calls = [*make_calls(30), *make_calls(4, symbol="GONE")]
    record = track_record(calls, {"ACME": make_prices(2)}, make_prices(1), ONE_MONTH)
    assert isinstance(record, CreatorRecord)
    assert record.missing_prices == 4


def test_creators_are_never_mixed() -> None:
    calls = [make_call(at(15)), make_call(at(15), creator="Someone Else")]
    with pytest.raises(ValueError, match="one creator"):
        track_record(calls, {}, make_prices(1), ONE_MONTH)


def test_a_creator_without_calls_has_no_score() -> None:
    assert isinstance(track_record([], {}, make_prices(1), ONE_MONTH), NotEnoughData)
