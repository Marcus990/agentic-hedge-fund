"""Current player counts from Steam's public web API."""

from collections.abc import Iterable
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from hedgefund.clock import Clock
from hedgefund.collectors.http import SourceClient
from hedgefund.collectors.trends.source import parse_response
from hedgefund.db.trends import TrendReading, TrendSnapshot

URL = "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/"


class _Players(BaseModel):
    """`result` is 1 on success. Other codes can arrive without a count."""

    result: Literal[1]
    player_count: int = Field(gt=0)


class _Page(BaseModel):
    response: _Players


class SteamPlayerSource:
    """Stores one count per game per day, at whatever time collection runs.

    Counts swing widely within a day, so run this at the same time every day.
    A zero is rejected: the games worth tracking always have players, so it
    points to an outage.
    """

    name = "steam"

    def __init__(self, client: SourceClient, clock: Clock, app_ids: Iterable[str]) -> None:
        self._client = client
        self._clock = clock
        self._app_ids = tuple(app_ids)

    def series(self) -> tuple[str, ...]:
        return self._app_ids

    def fetch(self, series: str) -> tuple[TrendSnapshot, ...]:
        page = parse_response(self._client.get(URL, params={"appid": series}), _Page)
        now = self._clock.now()
        count = Decimal(page.response.player_count)
        return (
            TrendSnapshot(
                source=self.name,
                series=series,
                day=now.date(),
                observed_at=now,
                readings=(TrendReading(item=series, label=f"Steam app {series}", value=count),),
            ),
        )
