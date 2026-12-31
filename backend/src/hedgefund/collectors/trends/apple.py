"""Daily App Store charts from Apple's public feed."""

from datetime import datetime, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field

from hedgefund.clock import Clock
from hedgefund.collectors.http import SourceClient, SourceError
from hedgefund.collectors.trends.source import parse_response
from hedgefund.db.trends import TrendReading, TrendSnapshot
from hedgefund.domain.base import NonEmptyStr, UtcDatetime

BASE_URL = "https://rss.marketingtools.apple.com/api/v2/us/apps"
CHART_SIZE = 50
_MIN_ROWS = 45
_MAX_AGE = timedelta(days=2)
_CLOCK_SKEW = timedelta(minutes=10)


class Chart(StrEnum):
    TOP_FREE = "top-free"
    TOP_PAID = "top-paid"


def _parse_email_date(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("expected a date string")
    return parsedate_to_datetime(value)


class _App(BaseModel):
    id: Annotated[str, Field(pattern=r"^[0-9]+$")]
    name: NonEmptyStr


class _Feed(BaseModel):
    updated: Annotated[UtcDatetime, BeforeValidator(_parse_email_date)]
    results: list[_App]


class _Page(BaseModel):
    feed: _Feed


class AppleChartSource:
    """Stores each app's rank, where 1 is the top of the chart."""

    name = "apple_charts"

    def __init__(self, client: SourceClient, clock: Clock) -> None:
        self._client = client
        self._clock = clock

    def series(self) -> tuple[str, ...]:
        return tuple(Chart)

    def fetch(self, series: str) -> tuple[TrendSnapshot, ...]:
        """Return today's chart.

        A short or stale chart is an error, because an app missing from it
        would wrongly look as if it had dropped out.
        """
        response = self._client.get(f"{BASE_URL}/{Chart(series)}/{CHART_SIZE}/apps.json")
        feed = parse_response(response, _Page).feed
        now = self._clock.now()
        url = response.request.url
        if not -_CLOCK_SKEW <= now - feed.updated <= _MAX_AGE:
            raise SourceError(url, f"chart is dated {feed.updated.isoformat()}")
        if not _MIN_ROWS <= len(feed.results) <= CHART_SIZE:
            raise SourceError(url, f"chart has {len(feed.results)} apps")
        if len({app.id for app in feed.results}) != len(feed.results):
            raise SourceError(url, "chart lists an app twice")
        return (
            TrendSnapshot(
                source=self.name,
                series=series,
                day=min(feed.updated, now).date(),
                observed_at=now,
                readings=tuple(
                    TrendReading(item=app.id, label=app.name, value=Decimal(rank))
                    for rank, app in enumerate(feed.results, start=1)
                ),
            ),
        )
