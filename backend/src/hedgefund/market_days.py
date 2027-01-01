"""When the New York exchanges are open, worked out from their published rules.

See https://www.nyse.com/markets/hours-calendars. Closings that are announced at short
notice, such as for a storm or a day of mourning, are not known here.
"""

from datetime import UTC, date, datetime, time, timedelta
from functools import cache

from hedgefund.clock import MARKET_TIME

_MONDAY, _THURSDAY, _SATURDAY, _SUNDAY = 0, 3, 5, 6
_DAY = timedelta(days=1)
_OPEN, _CLOSE, _EARLY_CLOSE = time(9, 30), time(16), time(13)

LONGEST_OPEN = timedelta(days=5)
"""An order stays open until the next close, at most over a long holiday weekend."""


def is_trading_day(day: date) -> bool:
    return day.weekday() < _SATURDAY and day not in _holidays(day.year)


def closed_at(day: date) -> datetime:
    """When regular trading ends on a trading day."""
    close = _EARLY_CLOSE if day in _short_days(day.year) else _CLOSE
    return datetime.combine(day, close, MARKET_TIME).astimezone(UTC)


def next_close(now: datetime) -> datetime:
    """The end of the current or the next trading session."""
    day = now.astimezone(MARKET_TIME).date()
    while not is_trading_day(day) or closed_at(day) <= now:
        day += _DAY
    return closed_at(day)


def last_close(now: datetime) -> datetime:
    """The end of the latest finished trading session."""
    day = now.astimezone(MARKET_TIME).date()
    while not is_trading_day(day) or closed_at(day) > now:
        day -= _DAY
    return closed_at(day)


def is_open(now: datetime) -> bool:
    """During regular hours, which are the only ones this app trades in."""
    day = now.astimezone(MARKET_TIME).date()
    opened = datetime.combine(day, _OPEN, MARKET_TIME)
    return is_trading_day(day) and opened <= now < closed_at(day)


@cache
def _holidays(year: int) -> frozenset[date]:
    new_year = date(year, 1, 1)
    return frozenset(
        {
            # On a Saturday it is not made up for, because the year ends on that Friday.
            new_year if new_year.weekday() == _SATURDAY else _observed(new_year),
            _nth(year, 1, _MONDAY, 3),  # Martin Luther King Jr. Day
            _nth(year, 2, _MONDAY, 3),  # Washington's Birthday
            _easter(year) - 2 * _DAY,  # Good Friday
            _nth(year, 6, _MONDAY, 1) - 7 * _DAY,  # Memorial Day, the last Monday of May
            _observed(date(year, 6, 19)),  # Juneteenth
            _observed(date(year, 7, 4)),  # Independence Day
            _nth(year, 9, _MONDAY, 1),  # Labor Day
            _thanksgiving(year),
            _observed(date(year, 12, 25)),  # Christmas Day
        }
    )


@cache
def _short_days(year: int) -> frozenset[date]:
    days = {date(year, 7, 3), _thanksgiving(year) + _DAY, date(year, 12, 24)}
    return frozenset(day for day in days if is_trading_day(day))


def _observed(day: date) -> date:
    """A holiday on a weekend moves to the nearest weekday."""
    return day + {_SATURDAY: -_DAY, _SUNDAY: _DAY}.get(day.weekday(), timedelta(0))


def _thanksgiving(year: int) -> date:
    return _nth(year, 11, _THURSDAY, 4)


def _nth(year: int, month: int, weekday: int, count: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7, weeks=count - 1)


def _easter(year: int) -> date:
    """Western Easter Sunday, by the anonymous Gregorian algorithm."""
    golden, century, rest = year % 19, year // 100, year % 100
    correction = (century - (century + 8) // 25 + 1) // 3
    moon = (19 * golden + century - century // 4 - correction + 15) % 30
    weekday = (32 + 2 * (century % 4) + 2 * (rest // 4) - moon - rest % 4) % 7
    shift = (golden + 11 * moon + 22 * weekday) // 451
    month, day = divmod(moon + weekday - 7 * shift + 114, 31)
    return date(year, month, day + 1)
