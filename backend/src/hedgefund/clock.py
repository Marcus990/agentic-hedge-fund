"""The current time as a dependency, so time-based rules can be tested."""

from datetime import UTC, date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

MARKET_TIME = ZoneInfo("America/New_York")


class Clock(Protocol):
    def now(self) -> datetime:
        """Return the current time in UTC."""
        ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


def market_date(moment: datetime) -> date:
    """The calendar date in New York."""
    return moment.astimezone(MARKET_TIME).date()
