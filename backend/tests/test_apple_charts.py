from collections.abc import Callable
from datetime import datetime, timedelta
from email.utils import format_datetime
from typing import Any

import httpx
import pytest

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.trends.apple import AppleChartSource
from trend_builders import FixedClock, make_client


def make_page(updated: datetime, count: int = 50) -> dict[str, Any]:
    apps = [{"id": str(1000 + n), "name": f"Acme App {n}"} for n in range(count)]
    return {"feed": {"updated": format_datetime(updated), "results": apps}}


def make_source(now: datetime, page: object) -> AppleChartSource:
    return AppleChartSource(make_client(lambda _: httpx.Response(200, json=page)), FixedClock(now))


def test_ranks_follow_chart_order(now: datetime) -> None:
    (snapshot,) = make_source(now, make_page(now)).fetch("top-free")
    assert (snapshot.source, snapshot.series) == ("apple_charts", "top-free")
    assert (snapshot.day, snapshot.observed_at) == (now.date(), now)
    first, last = snapshot.readings[0], snapshot.readings[-1]
    assert (first.item, first.label, first.value) == ("1000", "Acme App 0", 1)
    assert last.value == 50


def test_each_chart_has_its_own_url(now: datetime) -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json=make_page(now))

    source = AppleChartSource(make_client(handler), FixedClock(now))
    for series in source.series():
        source.fetch(series)
    assert paths == [f"/api/v2/us/apps/{chart}/50/apps.json" for chart in ("top-free", "top-paid")]


def test_day_comes_from_the_chart_not_the_request(now: datetime) -> None:
    (snapshot,) = make_source(now, make_page(now - timedelta(days=1))).fetch("top-free")
    assert snapshot.day == now.date() - timedelta(days=1)


def test_small_clock_differences_never_create_a_future_day(now: datetime) -> None:
    just_before_midnight = now.replace(hour=23, minute=59)
    page = make_page(just_before_midnight + timedelta(minutes=5))
    (snapshot,) = make_source(just_before_midnight, page).fetch("top-free")
    assert snapshot.day == now.date()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda page, _: page["feed"].update(results=[]), "chart has 0 apps"),
        (lambda page, _: page["feed"]["results"].__delitem__(slice(44, None)), "chart has 44 apps"),
        (lambda page, _: page["feed"]["results"].append({"id": "1", "name": "x"}), "51 apps"),
        (lambda page, _: page["feed"]["results"][1].update(id="1000"), "twice"),
        (lambda page, _: page["feed"]["results"][1].update(id="../x"), "results.1.id"),
        (lambda page, _: page["feed"].update(updated="soon"), "feed.updated"),
        (lambda page, _: page["feed"].update(updated=5), "feed.updated"),
        (lambda page, _: page.pop("feed"), "at feed: missing"),
        (
            lambda page, now: page["feed"].update(
                updated=format_datetime(now - timedelta(days=2, seconds=1))
            ),
            "chart is dated",
        ),
        (
            lambda page, now: page["feed"].update(
                updated=format_datetime(now + timedelta(minutes=11))
            ),
            "chart is dated",
        ),
    ],
)
def test_unusable_charts_are_errors(
    now: datetime, change: Callable[[dict[str, Any], datetime], None], reason: str
) -> None:
    page = make_page(now)
    change(page, now)
    with pytest.raises(SourceError, match=reason):
        make_source(now, page).fetch("top-free")


def test_a_web_page_is_not_a_chart(now: datetime) -> None:
    client = make_client(lambda _: httpx.Response(200, text="<html>Sorry</html>"))
    with pytest.raises(SourceError, match="top level") as caught:
        AppleChartSource(client, FixedClock(now)).fetch("top-free")
    assert "Sorry" not in str(caught.value)
