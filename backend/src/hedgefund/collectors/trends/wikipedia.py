"""Daily English Wikipedia page views, as a sign of public interest."""

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated
from urllib.parse import quote

from pydantic import BaseModel, BeforeValidator, Field

from hedgefund.clock import Clock
from hedgefund.collectors.http import RateLimiter, SourceClient, SourceError
from hedgefund.collectors.trends.source import parse_response
from hedgefund.db.trends import TrendReading, TrendSnapshot

BASE_URL = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user"
)
# Wikimedia asks clients to identify themselves. The repository is a public
# contact point, so no personal address is sent.
USER_AGENT = "agentic-hedge-fund/0.1 (https://github.com/Marcus990/agentic-hedge-fund)"


def wikimedia_limiter() -> RateLimiter:
    """10 requests a minute, well under Wikimedia's published limits."""
    return RateLimiter(10, 60)


def _parse_day(value: object) -> date:
    if not isinstance(value, str):
        raise ValueError("expected a timestamp string")
    return datetime.strptime(value, "%Y%m%d00").replace(tzinfo=UTC).date()


class _Item(BaseModel):
    article: str
    day: Annotated[date, BeforeValidator(_parse_day), Field(alias="timestamp")]
    views: int = Field(ge=0)


class _Page(BaseModel):
    items: list[_Item]


class WikipediaPageViews:
    """Stores views by people, leaving out known bots.

    Unlike the other sources this one has history, so every run asks for the
    last `lookback_days` complete days and fills any gaps.
    """

    name = "wikipedia"

    def __init__(
        self,
        client: SourceClient,
        clock: Clock,
        articles: Iterable[str],
        *,
        lookback_days: int = 90,
    ) -> None:
        if lookback_days < 1:
            raise ValueError("lookback_days must be at least 1")
        self._client = client
        self._clock = clock
        self._articles = tuple(articles)
        self._lookback = timedelta(days=lookback_days)

    def series(self) -> tuple[str, ...]:
        return self._articles

    def fetch(self, series: str) -> tuple[TrendSnapshot, ...]:
        """Return the days Wikimedia reports. Days it omits stay unknown."""
        now = self._clock.now()
        today = now.date()
        start, end = today - self._lookback, today - timedelta(days=1)
        response = self._client.get(
            f"{BASE_URL}/{quote(series, safe='')}/daily/{start:%Y%m%d}/{end:%Y%m%d}",
            headers={"User-Agent": USER_AGENT},
        )
        items = parse_response(response, _Page).items
        days = {item.day for item in items}
        url = response.request.url
        if not items or len(days) != len(items):
            raise SourceError(url, "missing or repeated days")
        if min(days) < start or max(days) > end or {item.article for item in items} != {series}:
            raise SourceError(url, "answer does not match the request")
        return tuple(
            TrendSnapshot(
                source=self.name,
                series=series,
                day=item.day,
                observed_at=now,
                readings=(
                    TrendReading(
                        item=series, label=series.replace("_", " "), value=Decimal(item.views)
                    ),
                ),
            )
            for item in items
        )
