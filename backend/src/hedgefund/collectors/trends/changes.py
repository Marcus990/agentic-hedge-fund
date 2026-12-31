"""Finds unusual change in a daily series by comparing it with its own past.

Each recent day is compared with the same weekday in earlier weeks, so a normal
weekend peak is not a trend. Medians keep one past spike from hiding or
creating a signal.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

_WEEK = 7
# Makes a median absolute deviation comparable to a standard deviation.
_MAD_SCALE = Decimal("1.4826")


@dataclass(frozen=True, slots=True)
class DailyValue:
    day: date
    value: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeRules:
    """Starting judgements, not proven optimums. A change must pass every minimum."""

    min_absolute: Decimal
    """Smallest average daily change that matters, in the series' own unit."""
    min_relative: Decimal = Decimal("0.5")
    min_spreads: Decimal = Decimal(4)
    """How many times the series' normal day-to-day variation the change must be."""
    baseline_weeks: int = 8
    min_same_weekdays: int = 4
    min_recent_days: int = 5

    def __post_init__(self) -> None:
        if min(self.min_absolute, self.min_relative, self.min_spreads) <= 0:
            raise ValueError("minimum changes must be positive")
        if not 1 <= self.min_same_weekdays <= self.baseline_weeks:
            raise ValueError("min_same_weekdays must be between 1 and baseline_weeks")
        if not 1 <= self.min_recent_days <= _WEEK:
            raise ValueError("min_recent_days must be between 1 and 7")

    def first_day(self, as_of: date) -> date:
        """The oldest day that can affect a result for `as_of`."""
        return as_of - timedelta(days=_WEEK * (self.baseline_weeks + 1) - 1)


@dataclass(frozen=True, slots=True)
class NotEnoughHistory:
    reason: str


@dataclass(frozen=True, slots=True)
class Change:
    """Daily averages over the last week, and what earlier weeks suggested."""

    as_of: date
    recent: Decimal
    expected: Decimal
    is_unusual: bool

    @property
    def is_rise(self) -> bool:
        return self.recent > self.expected


def detect_change(
    history: Iterable[DailyValue], as_of: date, rules: ChangeRules
) -> Change | NotEnoughHistory:
    """Compare the week ending on `as_of` with the same weekdays before it."""
    values = {entry.day: entry.value for entry in history}
    if as_of not in values:
        return NotEnoughHistory(f"no reading for {as_of}")
    recent_start = as_of - timedelta(days=_WEEK - 1)
    recent = {day: value for day, value in values.items() if recent_start <= day <= as_of}
    if len(recent) < rules.min_recent_days:
        return NotEnoughHistory(
            f"{len(recent)} readings in the last week, need {rules.min_recent_days}"
        )

    by_weekday: defaultdict[int, list[Decimal]] = defaultdict(list)
    for day, value in values.items():
        if rules.first_day(as_of) <= day < recent_start:
            by_weekday[day.weekday()].append(value)
    fewest = min(len(by_weekday[day.weekday()]) for day in recent)
    if fewest < rules.min_same_weekdays:
        return NotEnoughHistory(
            f"{fewest} earlier readings for a weekday, need {rules.min_same_weekdays}"
        )

    normal = {weekday: median(past) for weekday, past in by_weekday.items() if past}
    deviations = [abs(v - normal[weekday]) for weekday, past in by_weekday.items() for v in past]
    spread = _MAD_SCALE * median(deviations)
    average = sum(recent.values(), Decimal(0)) / len(recent)
    expected = sum((normal[day.weekday()] for day in recent), Decimal(0)) / len(recent)
    needed = max(rules.min_absolute, rules.min_relative * expected, rules.min_spreads * spread)
    return Change(as_of, average, expected, is_unusual=abs(average - expected) >= needed)
