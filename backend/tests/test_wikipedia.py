from datetime import date, datetime, timedelta
from typing import Any

import httpx
import pytest

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.trends.wikipedia import WikipediaPageViews
from trend_builders import FixedClock, make_client


def item(day: str, views: object = 7, article: str = "Acme_Game") -> dict[str, object]:
    return {"article": article, "timestamp": f"{day}00", "views": views}


def make_source(now: datetime, items: list[dict[str, object]]) -> WikipediaPageViews:
    client = make_client(lambda _: httpx.Response(200, json={"items": items}))
    return WikipediaPageViews(client, FixedClock(now), ["Acme_Game"], lookback_days=3)


def test_each_reported_day_becomes_a_snapshot(now: datetime) -> None:
    snapshots = make_source(now, [item("20260102", 0), item("20260104", 9)]).fetch("Acme_Game")
    assert [(s.day, s.readings[0].value) for s in snapshots] == [
        (date(2026, 1, 2), 0),
        (date(2026, 1, 4), 9),
    ]
    assert {s.observed_at for s in snapshots} == {now}
    assert snapshots[0].readings[0].label == "Acme Game"


def test_request_covers_complete_days_and_names_no_owner(now: datetime) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": [item("20260104", article="AC/DC?")]})

    WikipediaPageViews(make_client(handler), FixedClock(now), ["AC/DC?"], lookback_days=3).fetch(
        "AC/DC?"
    )
    assert seen[0].url.raw_path.endswith(b"/user/AC%2FDC%3F/daily/20260102/20260104")
    # An exact name and version leaves no room for a URL, an email or a person.
    assert seen[0].headers["User-Agent"] == "trend-research-client/0.1"
    sent = f"{seen[0].url} {seen[0].headers}".lower()
    assert not any(text in sent for text in ("@", "github", "hedge"))


@pytest.mark.parametrize(
    "items",
    [
        [],
        [item("20260104"), item("20260104")],
        [item("20260105")],
        [item("20260101")],
        [item("20260104", article="Other")],
        [item("20260104", -1)],
        [item("20260104", None)],
        [item("2026-01-04")],
        [{**item("20260104"), "timestamp": 2026010400}],
    ],
)
def test_unexpected_answers_are_errors(now: datetime, items: list[dict[str, Any]]) -> None:
    with pytest.raises(SourceError):
        make_source(now, items).fetch("Acme_Game")


def test_lookback_must_be_positive(now: datetime) -> None:
    client = make_client(lambda _: httpx.Response(200))
    with pytest.raises(ValueError, match="at least 1"):
        WikipediaPageViews(client, FixedClock(now), [], lookback_days=0)


def test_lookback_ends_yesterday(now: datetime) -> None:
    yesterday = now.date() - timedelta(days=1)
    source = make_source(now, [item(f"{yesterday:%Y%m%d}")])
    assert source.series() == ("Acme_Game",)
    (snapshot,) = source.fetch("Acme_Game")
    assert snapshot.day == yesterday
