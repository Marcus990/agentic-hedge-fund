from datetime import datetime

import httpx
import pytest

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.trends.steam import SteamPlayerSource
from trend_builders import FixedClock, make_client


def make_source(now: datetime, response: httpx.Response) -> SteamPlayerSource:
    return SteamPlayerSource(make_client(lambda _: response), FixedClock(now), ["10", "20"])


def test_stores_the_current_count(now: datetime) -> None:
    page = {"response": {"player_count": 1234, "result": 1}}
    source = make_source(now, httpx.Response(200, json=page))
    assert source.series() == ("10", "20")
    (snapshot,) = source.fetch("20")
    assert (snapshot.source, snapshot.series, snapshot.day) == ("steam", "20", now.date())
    assert [(r.item, r.value) for r in snapshot.readings] == [("20", 1234)]


def test_asks_for_the_requested_game(now: datetime) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["appid"] == "20"
        return httpx.Response(200, json={"response": {"player_count": 5, "result": 1}})

    assert SteamPlayerSource(make_client(handler), FixedClock(now), ["20"]).fetch("20")


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, json={"response": {"result": 42}}),
        httpx.Response(200, json={"response": {"result": 42}}),
        httpx.Response(200, json={"response": {"result": 42, "player_count": 7}}),
        httpx.Response(200, json={"response": {"result": 1}}),
        httpx.Response(200, json={"response": {"result": 1, "player_count": 0}}),
        httpx.Response(200, json={}),
        httpx.Response(200, text="maintenance"),
    ],
)
def test_failures_are_never_a_reading(now: datetime, response: httpx.Response) -> None:
    with pytest.raises(SourceError):
        make_source(now, response).fetch("10")
