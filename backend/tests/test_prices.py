import sqlite3
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from hedgefund.db.prices import (
    PriceBar,
    PriceHistoryError,
    PriceRepository,
    PriceSummary,
    Split,
    SplitHistory,
    SummaryWindows,
    weekdays,
)

MONDAY = date(2025, 6, 2)
WEEK = weekdays(MONDAY, MONDAY + timedelta(days=4))
FRIDAY = WEEK[-1]
# Momentum runs from Monday to Thursday; liquidity covers Thursday and Friday.
WINDOWS = SummaryWindows(momentum=4, momentum_skip=1, liquidity=2)


def make_bar(symbol: str, close: str, volume: str = "1000") -> PriceBar:
    price = Decimal(close)
    return PriceBar(symbol, price, price, price, price, Decimal(volume))


def make_split(day: date, old: str = "1", new: str = "2", symbol: str = "ACME") -> Split:
    return Split(f"{symbol}-{day}", symbol, day, Decimal(old), Decimal(new))


@pytest.fixture
def prices(database: sqlite3.Connection) -> PriceRepository:
    return PriceRepository(database)


def store_week(
    prices: PriceRepository,
    now: datetime,
    closes: Mapping[str, tuple[str | None, ...]],
    *splits: Split,
) -> None:
    for index, day in enumerate(WEEK):
        bars = [make_bar(s, close) for s, row in closes.items() if (close := row[index])]
        prices.record_open_day(day, bars, now)
    prices.replace_splits(splits, since=MONDAY, through=FRIDAY, retrieved_at=now)


def summarize_one(prices: PriceRepository) -> PriceSummary:
    (summary,) = prices.summarize(FRIDAY, WINDOWS)
    return summary


def test_bar_round_trips_exactly(prices: PriceRepository, now: datetime) -> None:
    bar = PriceBar(
        "ACME", Decimal("10.0001"), Decimal("11.5"), Decimal("0.123456"), Decimal(11), Decimal(7)
    )
    assert prices.record_open_day(MONDAY, [bar], now) == 1
    assert prices.bar("ACME", MONDAY) == bar
    assert prices.bar("OTHER", MONDAY) is None


@pytest.mark.parametrize(
    "values",
    [
        ("1", "1", "0", "1", "1"),
        ("1", "2", "1.5", "2", "1"),
        ("1", "1", "1", "2", "1"),
        ("1", "1", "1", "1", "-1"),
        ("1", "NaN", "1", "1", "1"),
    ],
)
def test_impossible_bars_are_rejected(values: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="must"):
        PriceBar("ACME", *(Decimal(value) for value in values))


@pytest.mark.parametrize("old", ["0", "-1", "Infinity"])
def test_impossible_splits_are_rejected(old: str) -> None:
    with pytest.raises(ValueError, match="must be"):
        make_split(MONDAY, old=old)


@pytest.mark.parametrize(
    "bars", [[], [make_bar("ACME", "1"), make_bar("ACME", "2")]], ids=["empty", "duplicate"]
)
def test_invalid_day_stores_nothing(
    prices: PriceRepository, now: datetime, bars: list[PriceBar]
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        prices.record_open_day(MONDAY, bars, now)
    assert prices.recorded_days(MONDAY, MONDAY) == frozenset()


def test_day_bookkeeping(prices: PriceRepository, now: datetime) -> None:
    assert prices.latest_open_day() is None
    assert prices.nearest_bar_count(MONDAY) is None
    prices.record_open_day(WEEK[0], [make_bar("A", "1")], now)
    prices.record_open_day(WEEK[3], [make_bar("A", "1"), make_bar("B", "1")], now)
    prices.record_closed_day(WEEK[4], now)
    assert prices.latest_open_day() == WEEK[3]
    assert prices.nearest_bar_count(WEEK[1]) == 1
    assert prices.nearest_bar_count(WEEK[4]) == 2
    assert prices.recorded_days(WEEK[1], WEEK[4]) == {WEEK[3], WEEK[4]}


def test_summary_measures_momentum_and_liquidity(prices: PriceRepository, now: datetime) -> None:
    store_week(prices, now, {"ACME": ("10", "11", "12", "15", "30")})
    summary = summarize_one(prices)
    assert summary.close == 30
    assert summary.momentum == Decimal("0.5")
    assert summary.average_dollar_volume == (15 + 30) * 1000 / 2


@pytest.mark.parametrize(
    ("split_day", "closes"),
    [
        (WEEK[0], ("10", "10", "10", "15", "15")),
        (WEEK[1], ("20", "10", "10", "15", "15")),
        (WEEK[3], ("20", "20", "20", "15", "15")),
        (WEEK[4], ("20", "20", "20", "30", "15")),
    ],
)
def test_splits_never_change_momentum(
    prices: PriceRepository, now: datetime, split_day: date, closes: tuple[str, ...]
) -> None:
    store_week(prices, now, {"ACME": closes}, make_split(split_day))
    assert summarize_one(prices).momentum == Decimal("0.5")


def test_future_and_unrelated_splits_are_ignored(prices: PriceRepository, now: datetime) -> None:
    future = make_split(FRIDAY + timedelta(days=3))
    other = make_split(WEEK[1], symbol="OTHER")
    store_week(prices, now, {"ACME": ("10", "10", "10", "15", "15")}, future, other)
    summary = summarize_one(prices)
    assert summary.momentum == Decimal("0.5")
    assert summary.splits.splits == ()


def test_refreshing_splits_removes_cancelled_ones(prices: PriceRepository, now: datetime) -> None:
    store_week(prices, now, {"ACME": ("10",) * 5}, make_split(WEEK[1]))
    prices.replace_splits([], since=MONDAY, through=FRIDAY, retrieved_at=now)
    assert summarize_one(prices).momentum == 0


def test_missing_trading_is_unknown_not_zero(prices: PriceRepository, now: datetime) -> None:
    store_week(
        prices,
        now,
        {
            "GAPS": ("10", None, None, "20", "20"),
            "NEW": (None, "10", "10", "10", "10"),
            "GONE": ("10", "10", "10", "10", None),
        },
    )
    assert {s.symbol: s.momentum for s in prices.summarize(FRIDAY, WINDOWS)} == {
        "GAPS": None,
        "NEW": None,
    }


def test_missing_first_price_leaves_momentum_unknown(
    prices: PriceRepository, now: datetime
) -> None:
    store_week(prices, now, {"NEW": (None, "10", "10", "10", "10"), "OLD": ("10",) * 5})
    lenient = replace(WINDOWS, min_traded_fraction=Decimal(0))
    assert [s.momentum for s in prices.summarize(FRIDAY, lenient)] == [None, 0]


def test_untraded_days_lower_average_volume(prices: PriceRepository, now: datetime) -> None:
    store_week(prices, now, {"ACME": ("10", "10", "10", None, "10"), "B": ("1",) * 5})
    summary = prices.summarize(FRIDAY, WINDOWS)[0]
    assert summary.average_dollar_volume == 5000


def test_closed_days_do_not_count_as_trading_days(prices: PriceRepository, now: datetime) -> None:
    store_week(prices, now, {"ACME": ("10",) * 5})
    next_week = weekdays(FRIDAY + timedelta(days=3), FRIDAY + timedelta(days=4))
    prices.record_closed_day(next_week[0], now)
    prices.record_open_day(next_week[1], [make_bar("ACME", "10")], now)
    prices.replace_splits([], since=MONDAY, through=next_week[1], retrieved_at=now)
    (summary,) = prices.summarize(next_week[1], WINDOWS)
    assert summary.momentum == 0


def test_summary_refuses_incomplete_history(prices: PriceRepository, now: datetime) -> None:
    with pytest.raises(PriceHistoryError, match="not a stored trading day"):
        prices.summarize(FRIDAY, WINDOWS)
    for day in WEEK[1:]:
        prices.record_open_day(day, [make_bar("ACME", "10")], now)
    with pytest.raises(PriceHistoryError, match="need 5 trading days"):
        prices.summarize(FRIDAY, WINDOWS)
    prices.record_open_day(MONDAY - timedelta(days=3), [make_bar("ACME", "10")], now)
    with pytest.raises(PriceHistoryError, match=f"1 days not collected, first {MONDAY}"):
        prices.summarize(FRIDAY, WINDOWS)


def test_summary_refuses_stale_splits(prices: PriceRepository, now: datetime) -> None:
    for day in WEEK:
        prices.record_open_day(day, [make_bar("ACME", "10")], now)
    with pytest.raises(PriceHistoryError, match="splits have not been collected"):
        prices.summarize(FRIDAY, WINDOWS)
    for since, through in ((MONDAY, WEEK[3]), (WEEK[1], FRIDAY)):
        prices.replace_splits([], since=since, through=through, retrieved_at=now)
        with pytest.raises(PriceHistoryError, match="splits cover"):
            prices.summarize(FRIDAY, WINDOWS)


def test_share_factor_is_unknown_outside_its_range() -> None:
    history = SplitHistory(MONDAY, FRIDAY, (make_split(WEEK[2], "10", "1"),))
    assert history.share_factor(WEEK[1]) == Decimal("0.1")
    assert history.share_factor(WEEK[2]) == 1
    assert history.share_factor(MONDAY - timedelta(days=1)) is None
    assert history.share_factor(FRIDAY + timedelta(days=1)) is None


@pytest.mark.parametrize(
    "changes",
    [
        {"momentum_skip": 0},
        {"momentum_skip": 252},
        {"liquidity": 0},
        {"liquidity": 253},
        {"min_traded_fraction": Decimal(2)},
    ],
)
def test_windows_reject_nonsense(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="must be"):
        SummaryWindows(**changes)  # type: ignore[arg-type]
