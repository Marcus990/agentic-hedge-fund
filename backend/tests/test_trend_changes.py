from datetime import date, timedelta
from decimal import Decimal

import pytest

from hedgefund.collectors.trends.changes import (
    Change,
    ChangeRules,
    DailyValue,
    NotEnoughHistory,
    detect_change,
)

AS_OF = date(2026, 3, 1)
RULES = ChangeRules(min_absolute=Decimal(10))


def make_history(*, days: int = 63, recent: int = 100, weekend: int = 100) -> list[DailyValue]:
    """Newest first: 100 on weekdays, `weekend` on weekends, and the last week at `recent`%."""
    history = []
    for age in range(days):
        day = AS_OF - timedelta(days=age)
        usual = Decimal(weekend if day.weekday() >= 5 else 100)
        history.append(DailyValue(day, usual * recent / 100 if age < 7 else usual))
    return history


def detect(history: list[DailyValue], rules: ChangeRules = RULES) -> Change:
    result = detect_change(history, AS_OF, rules)
    assert isinstance(result, Change)
    return result


@pytest.mark.parametrize(
    ("recent", "unusual", "rise"),
    [(100, False, False), (149, False, True), (150, True, True), (50, True, False)],
)
def test_change_must_reach_the_relative_minimum(recent: int, unusual: bool, rise: bool) -> None:
    change = detect(make_history(recent=recent))
    assert (change.recent, change.expected) == (recent, 100)
    assert (change.is_unusual, change.is_rise) == (unusual, rise)


def test_a_normal_weekend_peak_is_not_a_change() -> None:
    change = detect(make_history(weekend=900))
    assert change.recent == change.expected
    assert not change.is_unusual


def test_missing_weekend_days_do_not_look_like_a_fall() -> None:
    saturday = AS_OF - timedelta(days=1)
    history = [entry for entry in make_history(weekend=900) if entry.day != saturday]
    change = detect(history)
    assert change.recent == change.expected


def test_change_from_zero_needs_the_absolute_minimum() -> None:
    def from_zero(recent: int) -> list[DailyValue]:
        week_ago = AS_OF - timedelta(days=7)
        return [
            DailyValue(entry.day, Decimal(recent if entry.day > week_ago else 0))
            for entry in make_history()
        ]

    assert not detect(from_zero(9)).is_unusual
    assert detect(from_zero(10)).is_unusual


def test_noisy_series_need_a_larger_change() -> None:
    noisy = [
        DailyValue(e.day, e.value + (60 if (AS_OF - e.day).days // 7 % 2 else -60))
        if (AS_OF - e.day).days >= 7
        else e
        for e in make_history(recent=200)
    ]
    assert not detect(noisy).is_unusual
    assert detect(make_history(recent=200)).is_unusual


def test_one_past_spike_changes_nothing() -> None:
    history = make_history(recent=150)
    spike = history[20]
    history[20] = DailyValue(spike.day, Decimal(100_000))
    assert detect(history) == detect(make_history(recent=150))


def test_history_must_cover_enough_weeks() -> None:
    enough = 7 * (RULES.min_same_weekdays + 1)
    assert isinstance(detect_change(make_history(days=enough), AS_OF, RULES), Change)
    short = detect_change(make_history(days=enough - 1), AS_OF, RULES)
    assert short == NotEnoughHistory("3 earlier readings for a weekday, need 4")


def test_old_readings_outside_the_window_are_ignored() -> None:
    first = RULES.first_day(AS_OF)
    assert (AS_OF - first).days == 62
    old = [DailyValue(first - timedelta(days=n), Decimal(9999)) for n in range(1, 60)]
    assert detect(make_history() + old) == detect(make_history())


@pytest.mark.parametrize(
    ("missing", "reason"),
    [((0,), "no reading for 2026-03-01"), ((1, 2, 3), "4 readings in the last week, need 5")],
)
def test_recent_gaps_are_not_enough_history(missing: tuple[int, ...], reason: str) -> None:
    gaps = {AS_OF - timedelta(days=age) for age in missing}
    history = [entry for entry in make_history() if entry.day not in gaps]
    assert detect_change(history, AS_OF, RULES) == NotEnoughHistory(reason)


def test_no_history_at_all() -> None:
    assert isinstance(detect_change([], AS_OF, RULES), NotEnoughHistory)


@pytest.mark.parametrize(
    "changes",
    [
        {"min_absolute": Decimal(0)},
        {"min_same_weekdays": 9},
        {"min_same_weekdays": 0},
        {"min_recent_days": 8},
    ],
)
def test_impossible_rules_are_rejected(changes: dict[str, object]) -> None:
    values: dict[str, object] = {"min_absolute": Decimal(1)}
    with pytest.raises(ValueError, match="must be"):
        ChangeRules(**(values | changes))  # type: ignore[arg-type]
