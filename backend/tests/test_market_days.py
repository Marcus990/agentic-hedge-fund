from datetime import UTC, date, datetime, timedelta

import pytest

from hedgefund.market_days import closed_at, is_open, is_trading_day, last_close, next_close

HOLIDAYS = {
    2027: "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24",
    2028: "01-17 02-21 04-14 05-29 06-19 07-04 09-04 11-23 12-25",
    2029: "01-01 01-15 02-19 03-30 05-28 06-19 07-04 09-03 11-22 12-25",
}
SHORT_DAYS = {2027: "11-26", 2028: "07-03 11-24", 2029: "07-03 11-23 12-24"}
"""Both as published by the New York Stock Exchange."""


@pytest.mark.parametrize("year", HOLIDAYS)
def test_a_whole_year_matches_the_exchange(year: int) -> None:
    days = [date(year, 1, 1) + timedelta(days=n) for n in range(365)]
    weekdays = [day for day in days if day.isoweekday() <= 5]
    closed = [f"{day:%m-%d}" for day in weekdays if not is_trading_day(day)]
    short = [
        f"{day:%m-%d}"
        for day in weekdays
        if is_trading_day(day) and closed_at(day) != at_four_in_new_york(day)
    ]
    assert " ".join(closed) == HOLIDAYS[year]
    assert " ".join(short) == SHORT_DAYS[year]


def at_four_in_new_york(day: date) -> datetime:
    offset = datetime(day.year, day.month, day.day, 21, tzinfo=UTC)
    march, november = date(day.year, 3, 8), date(day.year, 11, 1)
    starts = march + timedelta(days=(6 - march.weekday()) % 7)
    ends = november + timedelta(days=(6 - november.weekday()) % 7)
    return offset - timedelta(hours=1) if starts <= day < ends else offset


@pytest.mark.parametrize(
    ("moment", "close"),
    [
        (datetime(2026, 1, 5, 20, 59, tzinfo=UTC), datetime(2026, 1, 5, 21, tzinfo=UTC)),
        (datetime(2026, 1, 5, 21, tzinfo=UTC), datetime(2026, 1, 6, 21, tzinfo=UTC)),
        (datetime(2026, 1, 9, 22, tzinfo=UTC), datetime(2026, 1, 12, 21, tzinfo=UTC)),
        (datetime(2026, 7, 1, 13, tzinfo=UTC), datetime(2026, 7, 1, 20, tzinfo=UTC)),
        (datetime(2026, 12, 31, 22, tzinfo=UTC), datetime(2027, 1, 4, 21, tzinfo=UTC)),
        (datetime(2026, 11, 26, 15, tzinfo=UTC), datetime(2026, 11, 27, 18, tzinfo=UTC)),
        (datetime(2026, 11, 27, 18, tzinfo=UTC), datetime(2026, 11, 30, 21, tzinfo=UTC)),
    ],
    ids=[
        "before the close",
        "at the close",
        "friday evening",
        "summer time",
        "over new year",
        "a holiday before a short day",
        "after a short day",
    ],
)
def test_next_close(moment: datetime, close: datetime) -> None:
    assert next_close(moment) == close


@pytest.mark.parametrize(
    ("moment", "is_open_then", "closed"),
    [
        (datetime(2026, 1, 5, 14, 29, tzinfo=UTC), False, datetime(2026, 1, 2, 21, tzinfo=UTC)),
        (datetime(2026, 1, 5, 14, 30, tzinfo=UTC), True, datetime(2026, 1, 2, 21, tzinfo=UTC)),
        (datetime(2026, 1, 5, 21, 0, tzinfo=UTC), False, datetime(2026, 1, 5, 21, tzinfo=UTC)),
        (datetime(2026, 1, 4, 16, 0, tzinfo=UTC), False, datetime(2026, 1, 2, 21, tzinfo=UTC)),
    ],
)
def test_knows_when_the_market_is_open(
    moment: datetime, is_open_then: bool, closed: datetime
) -> None:
    assert is_open(moment) is is_open_then
    assert last_close(moment) == closed
