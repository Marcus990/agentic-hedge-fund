import logging
import sqlite3
import traceback
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal

import httpx
import pytest

from hedgefund.collectors.alpha_vantage import (
    AlphaVantageCalendar,
    MissingKeyError,
    collect_calendar,
    open_client,
)
from hedgefund.collectors.http import RateLimiter, SourceClient, SourceError
from hedgefund.config import Settings
from hedgefund.db.calendar import EarningsCalendarRepository, ReportTiming
from trend_builders import FixedClock

KEY = "FAKEKEY123"
HEADER = "symbol,name,reportDate,fiscalDateEnding,estimate,currency,timeOfTheDay"
ROWS = (
    "ACME,ACME CORP,2026-01-20,2025-12-31,1.25,USD,post-market",
    'OTHR,"OTHER, INC",2026-01-21,2025-12-31,,USD,',
)

Handler = Callable[[httpx.Request], httpx.Response]


def make_settings(key: str | None = KEY) -> Settings:
    return Settings(_env_file=None, alpha_vantage_api_key=key)  # type: ignore[call-arg, arg-type]


def make_calendar(now: datetime, handler: Handler, *, minimum: int = 2) -> AlphaVantageCalendar:
    source = SourceClient(
        open_client(make_settings(), httpx.MockTransport(handler)),
        RateLimiter(1000, 1, sleep=lambda _: None),
        max_attempts=1,
    )
    return AlphaVantageCalendar(source, FixedClock(now), min_companies=minimum)


def answer(*rows: str, header: str = HEADER) -> Handler:
    return lambda _: httpx.Response(200, text="\r\n".join((header, *rows)) + "\r\n")


def test_reads_dates_for_every_company(now: datetime) -> None:
    snapshot = make_calendar(now, answer(*ROWS)).fetch()
    assert (snapshot.day, snapshot.retrieved_at) == (now.date(), now)
    first, second = snapshot.dates
    assert (first.symbol, first.report_on, first.period_end) == (
        "ACME",
        date(2026, 1, 20),
        date(2025, 12, 31),
    )
    assert (first.estimate, first.timing) == (Decimal("1.25"), ReportTiming.POST_MARKET)
    assert (second.symbol, second.estimate, second.timing) == ("OTHR", None, None)


def test_repeated_rows_and_unused_ticker_formats_are_skipped(now: datetime) -> None:
    preferred = "ACME-P-A,ACME PREFERRED,2026-01-20,2025-12-31,,USD,"
    snapshot = make_calendar(now, answer(*ROWS, ROWS[0], preferred)).fetch()
    assert [entry.symbol for entry in snapshot.dates] == ["ACME", "OTHR"]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (f'{{"Information": "Your API key is {KEY}. The rate limit is 25"}}', "limit reached"),
        (f'{{"Note": "{KEY}: 25 requests per day"}}', "limit reached"),
        (f'{{"Error Message": "the parameter apikey {KEY} is invalid"}}', "key was rejected"),
        (f"<html>{KEY}</html>", "not an earnings calendar"),
        ("", "not an earnings calendar"),
        (f"{HEADER}\r\nE,r,r,o,r, ,M\r\n", "only 0 companies"),
        (f"{HEADER}\r\n", "only 0 companies"),
        (f"{HEADER}\r\n{ROWS[0]}\r\n", "only 1 companies"),
    ],
)
def test_messages_sent_as_success_are_errors(now: datetime, body: str, reason: str) -> None:
    calendar = make_calendar(now, lambda _: httpx.Response(200, text=body))
    with pytest.raises(SourceError, match=reason) as caught:
        calendar.fetch()
    assert KEY not in str(caught.value)


@pytest.mark.parametrize(
    "bad",
    [
        "BAD,NAME,soon,2025-12-31,,USD,",
        "BAD,NAME,2026-01-20,2025-12-31,cheap,USD,",
        "BAD,NAME,2026-01-20,2025-12-31,NaN,USD,",
        "BAD,NAME,2026-01-20,2025-12-31,,,",
        "BAD,NAME,2026-01-20",
    ],
)
def test_a_few_malformed_rows_are_skipped_but_not_many(
    now: datetime, caplog: pytest.LogCaptureFixture, bad: str
) -> None:
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    good = [f"{a}{b},NAME,2026-01-20,2025-12-31,,USD," for a in letters[:10] for b in letters[:10]]
    snapshot = make_calendar(now, answer(*good, bad)).fetch()
    assert len(snapshot.dates) == 100
    assert "skipped 1 malformed" in caplog.text
    with pytest.raises(SourceError, match="2 of 102 rows"):
        make_calendar(now, answer(*good, bad, bad)).fetch()


def test_key_is_sent_but_never_logged(now: datetime, caplog: pytest.LogCaptureFixture) -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.url.params["apikey"])
        return httpx.Response(200, text="\n".join((HEADER, *ROWS)))

    with caplog.at_level(logging.DEBUG):
        make_calendar(now, handler).fetch()
    assert sent == [KEY]
    assert "EARNINGS_CALENDAR" in caplog.text
    assert KEY not in caplog.text


def test_key_stays_out_of_failures(now: datetime, caplog: pytest.LogCaptureFixture) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    with caplog.at_level(logging.DEBUG), pytest.raises(SourceError) as caught:
        make_calendar(now, refuse).fetch()
    assert KEY not in "".join(traceback.format_exception(caught.value))
    assert KEY not in caplog.text


def test_key_never_goes_to_another_host() -> None:
    reached: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        reached.append(request)
        return httpx.Response(200)

    with open_client(make_settings(), httpx.MockTransport(handler)) as client:
        for url in ("https://example.com/query", "http://www.alphavantage.co/query"):
            with pytest.raises(httpx.UnsupportedProtocol):
                client.get(url)
    assert reached == []


def test_a_missing_key_is_explained() -> None:
    with pytest.raises(MissingKeyError, match="HEDGEFUND_ALPHA_VANTAGE_API_KEY"):
        open_client(make_settings(None))


def test_calendar_is_requested_once_a_day(database: sqlite3.Connection, now: datetime) -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, text="\n".join((HEADER, *ROWS)))

    repository = EarningsCalendarRepository(database)
    calendar, clock = make_calendar(now, handler), FixedClock(now)
    assert collect_calendar(calendar, repository, clock)
    assert not collect_calendar(calendar, repository, clock)
    assert calls == 1


def test_a_failed_download_stores_nothing(database: sqlite3.Connection, now: datetime) -> None:
    repository = EarningsCalendarRepository(database)
    calendar = make_calendar(now, lambda _: httpx.Response(200, text="{}"))
    with pytest.raises(SourceError):
        collect_calendar(calendar, repository, FixedClock(now))
    assert not repository.has_day(now.date())
