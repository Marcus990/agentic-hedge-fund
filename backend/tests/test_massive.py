import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from hedgefund.collectors.http import RateLimiter, SourceClient, SourceError
from hedgefund.collectors.massive import (
    GIVE_UP_AFTER,
    IncompleteDayError,
    MassiveClient,
    PriceBackfill,
    final_at,
    free_plan_limiter,
    last_final_day,
)
from hedgefund.db.prices import PriceBar, PriceRepository, Split

MONDAY = date(2025, 6, 2)
TUESDAY, WEDNESDAY, THURSDAY, FRIDAY = (MONDAY + timedelta(days=n) for n in range(1, 5))
SATURDAY_NOON = datetime(2025, 6, 7, 16, tzinfo=UTC)
KEY = "test-key"


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> MassiveClient:
    source = SourceClient(
        httpx.Client(transport=httpx.MockTransport(handler)),
        RateLimiter(1000, 1, sleep=lambda _: None),
        max_attempts=1,
    )
    return MassiveClient(source, SecretStr(KEY))


def row(symbol: str = "ACME", **changes: object) -> dict[str, object]:
    closing_bell = datetime(2025, 6, 2, 20, tzinfo=UTC)
    values = {"o": 10, "h": 12, "l": 9, "c": 11, "v": 500, "t": closing_bell.timestamp() * 1000}
    return {"T": symbol} | values | changes


def day_page(*rows: dict[str, object], **changes: object) -> dict[str, object]:
    page = {"status": "OK", "adjusted": False, "resultsCount": len(rows), "results": list(rows)}
    return page | changes


def fetch(page: object) -> tuple[PriceBar, ...]:
    return make_client(lambda _: httpx.Response(200, json=page)).fetch_day(MONDAY)


def split_row(**changes: object) -> dict[str, object]:
    values = {"id": "s1", "ticker": "ACME", "execution_date": "2025-06-03"}
    return values | {"split_from": 1, "split_to": 2} | changes


def test_day_request_is_unadjusted_and_hides_the_key() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=day_page(row()))

    make_client(handler).fetch_day(MONDAY)
    (request,) = requests
    assert request.url.host == "api.massive.com"
    assert request.url.path == "/v2/aggs/grouped/locale/us/market/stocks/2025-06-02"
    assert dict(request.url.params) == {"adjusted": "false", "include_otc": "false"}
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in str(request.url)


def test_prices_keep_every_digit() -> None:
    body = json.dumps(day_page(row(c=11))).replace('"c": 11', '"c": 10.100000000000000001')
    (bar,) = make_client(lambda _: httpx.Response(200, text=body)).fetch_day(MONDAY)
    assert bar.close == Decimal("10.100000000000000001")


def test_unsupported_tickers_are_skipped() -> None:
    bars = fetch(day_page(row("BRK.B"), row("ACMEpA"), row("TOOLONGNAME"), {"c": 1}))
    assert [bar.symbol for bar in bars] == ["BRK.B"]


def test_closed_day_has_no_bars() -> None:
    assert fetch({"status": "OK", "adjusted": False, "resultsCount": 0}) == ()


@pytest.mark.parametrize(
    "page", [day_page(row(), status="DELAYED"), day_page(row(), resultsCount=2)]
)
def test_partial_day_is_incomplete(page: dict[str, object]) -> None:
    with pytest.raises(IncompleteDayError):
        fetch(page)


@pytest.mark.parametrize(
    "page",
    [day_page(row(), adjusted=True), day_page(row(), row()), {"status": "OK"}, [], "text"],
)
def test_unusable_day_is_an_error(page: object) -> None:
    with pytest.raises(SourceError) as caught:
        fetch(page)
    assert not isinstance(caught.value, IncompleteDayError)


@pytest.mark.parametrize(
    "bad", [{"c": None}, {"l": 0}, {"h": 1}, {"v": -1}, {"t": 1}, {"t": 10**20}]
)
def test_rare_bad_rows_are_dropped_but_many_fail_the_day(bad: dict[str, object]) -> None:
    good = [row(f"{chr(65 + n // 26)}{chr(65 + n % 26)}") for n in range(99)]
    assert len(fetch(day_page(*good, row("ACME", **bad)))) == 99
    with pytest.raises(IncompleteDayError, match="1 malformed"):
        fetch(day_page(*good[1:], row("ACME", **bad)))


def test_splits_follow_every_page() -> None:
    pages = {
        "/stocks/v1/splits": {
            "status": "OK",
            "results": [split_row()],
            "next_url": "https://api.massive.com/stocks/v1/splits/next",
        },
        "/stocks/v1/splits/next": {
            "status": "OK",
            "results": [split_row(id="s2", split_from=1.5), split_row(id="s3", ticker="acmep")],
        },
    }
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=pages[request.url.path])

    assert make_client(handler).fetch_splits(MONDAY) == (
        Split("s1", "ACME", TUESDAY, Decimal(1), Decimal(2)),
        Split("s2", "ACME", TUESDAY, Decimal("1.5"), Decimal(2)),
    )
    assert requests[0].url.params["execution_date.gte"] == "2025-06-02"


@pytest.mark.parametrize(
    "next_url",
    [
        "https://api.massive.com.example.org/steal",
        "http://api.massive.com/stocks/v1/splits",
        "https://api.massive.com/stocks/v1/splits",
    ],
    ids=["other host", "not encrypted", "loop"],
)
def test_splits_reject_a_suspicious_next_page(next_url: str) -> None:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(200, json={"status": "OK", "results": [], "next_url": next_url})

    with pytest.raises(SourceError, match="next page"):
        make_client(handler).fetch_splits(MONDAY)
    assert hosts == ["api.massive.com"]


@pytest.mark.parametrize(
    "page",
    [
        {"status": "ERROR", "results": []},
        {"status": "OK"},
        {"status": "OK", "results": [split_row(split_to=0)]},
    ],
)
def test_bad_split_response_is_an_error(page: dict[str, object]) -> None:
    with pytest.raises(SourceError):
        make_client(lambda _: httpx.Response(200, json=page)).fetch_splits(MONDAY)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2025, 6, 4, 7, 59, tzinfo=UTC), MONDAY),
        (datetime(2025, 6, 4, 8, 0, tzinfo=UTC), TUESDAY),
        (datetime(2025, 1, 8, 8, 59, tzinfo=UTC), date(2025, 1, 6)),
        (datetime(2025, 1, 8, 9, 0, tzinfo=UTC), date(2025, 1, 7)),
    ],
)
def test_a_day_is_final_at_four_the_next_morning_in_new_york(now: datetime, expected: date) -> None:
    assert last_final_day(now) == expected


@pytest.mark.parametrize("day", [MONDAY, date(2025, 3, 8), date(2025, 11, 1)])
def test_final_time_agrees_with_last_final_day(day: date) -> None:
    assert last_final_day(final_at(day)) == day
    assert last_final_day(final_at(day) - timedelta(seconds=1)) == day - timedelta(days=1)


def test_free_plan_limiter_can_be_built() -> None:
    assert isinstance(free_plan_limiter(), RateLimiter)


@dataclass
class FixedClock:
    later: timedelta = timedelta(0)

    def now(self) -> datetime:
        return SATURDAY_NOON + self.later


class FakeMarket:
    """Returns ten symbols a day unless told otherwise."""

    def __init__(self, **days: int | Exception) -> None:
        self.days = {date.fromisoformat(key[1:].replace("_", "-")): v for key, v in days.items()}
        self.requested: list[date] = []

    def fetch_day(self, day: date) -> tuple[PriceBar, ...]:
        self.requested.append(day)
        outcome = self.days.get(day, 10)
        if isinstance(outcome, Exception):
            raise outcome
        one = Decimal(1)
        return tuple(PriceBar(chr(65 + n), one, one, one, one, one) for n in range(outcome))

    def fetch_splits(self, since: date) -> tuple[Split, ...]:
        return (Split("s1", "A", since, Decimal(1), Decimal(2)),)


@pytest.fixture
def prices(database: sqlite3.Connection) -> PriceRepository:
    return PriceRepository(database)


def make_backfill(
    market: FakeMarket, prices: PriceRepository, later: timedelta = timedelta(0)
) -> PriceBackfill:
    return PriceBackfill(market, prices, FixedClock(later), min_symbols=5)


def failure(kind: type[SourceError]) -> SourceError:
    return kind(httpx.URL("https://api.massive.com/day"), "failed")


def test_backfill_runs_newest_first_and_skips_stored_days(prices: PriceRepository) -> None:
    market = FakeMarket()
    report = make_backfill(market, prices).run(MONDAY)
    assert report.stored == (FRIDAY, THURSDAY, WEDNESDAY, TUESDAY, MONDAY)
    assert (report.closed, report.pending) == ((), ())
    market.requested.clear()
    assert make_backfill(market, prices).run(MONDAY).stored == ()
    assert market.requested == []


def test_holiday_is_recorded_once_a_later_day_has_data(prices: PriceRepository) -> None:
    market = FakeMarket(d2025_06_04=0)
    assert make_backfill(market, prices).run(MONDAY).closed == (WEDNESDAY,)
    market.requested.clear()
    make_backfill(market, prices).run(MONDAY)
    assert market.requested == []


def test_latest_empty_day_stays_pending(prices: PriceRepository) -> None:
    market = FakeMarket(d2025_06_06=0)
    assert make_backfill(market, prices).run(MONDAY).pending == (FRIDAY,)
    market.days.clear()
    assert make_backfill(market, prices).run(MONDAY).stored == (FRIDAY,)


@pytest.mark.parametrize("outcome", [4, 8, failure(IncompleteDayError)])
def test_partial_day_is_never_stored(prices: PriceRepository, outcome: int | Exception) -> None:
    report = make_backfill(FakeMarket(d2025_06_04=outcome), prices).run(MONDAY)
    assert report.pending == (WEDNESDAY,)
    assert len(report.stored) == 4
    assert prices.recorded_days(WEDNESDAY, WEDNESDAY) == frozenset()


def test_source_failure_stops_but_keeps_progress(prices: PriceRepository) -> None:
    market = FakeMarket(d2025_06_04=failure(SourceError))
    with pytest.raises(SourceError):
        make_backfill(market, prices).run(MONDAY)
    assert prices.recorded_days(MONDAY, FRIDAY) == {THURSDAY, FRIDAY}
    market.days.clear()
    assert make_backfill(market, prices).run(MONDAY).stored == (WEDNESDAY, TUESDAY, MONDAY)


def test_backfill_refuses_days_that_are_not_final(prices: PriceRepository) -> None:
    with pytest.raises(ValueError, match="last final day"):
        make_backfill(FakeMarket(), prices).run(date(2025, 6, 7))


def ticker_row(symbol: str = "ACME", **changes: object) -> dict[str, object]:
    return {"ticker": symbol, "name": "Acme", "type": "CS", "primary_exchange": "XNYS"} | changes


def test_listings_follow_every_page_and_skip_unusual_tickers() -> None:
    pages = [
        {
            "status": "OK",
            "results": [ticker_row(), ticker_row("ACMEpA")],
            "next_url": "https://api.massive.com/v3/reference/tickers?cursor=2",
        },
        {"status": "OK", "results": [ticker_row("FUND", type="ETF"), ticker_row("NEW", type=None)]},
    ]
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=pages[len(requests) - 1])

    listings = make_client(handler).fetch_listings()
    assert [(item.symbol, item.type_code) for item in listings] == [
        ("ACME", "CS"),
        ("FUND", "ETF"),
        ("NEW", None),
    ]
    assert requests[0].url.params["market"] == "stocks"
    assert all(KEY not in str(request.url) for request in requests)


@pytest.mark.parametrize(
    "page",
    [
        {"status": "ERROR", "results": []},
        {"status": "OK", "results": [ticker_row(), ticker_row()]},
        {"status": "OK", "results": [ticker_row(name="")]},
        {"status": "OK", "results": [], "next_url": "https://elsewhere.example/tickers"},
    ],
)
def test_an_unreliable_list_is_an_error(page: object) -> None:
    with pytest.raises(SourceError):
        make_client(lambda _: httpx.Response(200, json=page)).fetch_listings()


@pytest.mark.parametrize("outcome", [4, failure(IncompleteDayError)])
def test_a_day_that_stays_partial_is_left_out(
    prices: PriceRepository, outcome: int | Exception
) -> None:
    market = FakeMarket(d2025_06_04=outcome)
    make_backfill(market, prices).run(MONDAY)
    almost = make_backfill(market, prices, GIVE_UP_AFTER - timedelta(seconds=1)).run(MONDAY)
    assert almost.pending == (WEDNESDAY,)
    assert make_backfill(market, prices, GIVE_UP_AFTER).run(MONDAY).closed == (WEDNESDAY,)


def test_the_newest_day_is_never_given_up(prices: PriceRepository) -> None:
    market = FakeMarket(d2025_06_06=4)
    make_backfill(market, prices).run(MONDAY)
    report = make_backfill(market, prices, timedelta(hours=60)).run(MONDAY)
    assert FRIDAY in report.pending


def test_a_holiday_is_final_even_before_the_next_session(prices: PriceRepository) -> None:
    new_year = date(2026, 1, 1)
    later = datetime(2026, 1, 2, 14, tzinfo=UTC) - SATURDAY_NOON
    market = FakeMarket(d2026_01_01=0)
    report = make_backfill(market, prices, later).run(new_year)
    assert (report.closed, report.pending) == ((new_year,), ())


def test_dividends_are_asked_for_by_symbol_and_only_in_dollars() -> None:
    def item(name: str, **changes: object) -> dict[str, object]:
        values = {"id": name, "ticker": "ACME", "ex_dividend_date": "2025-06-03"}
        return values | {"cash_amount": 0.26, "currency": "USD"} | changes

    rows = [item("a", pay_date="2025-06-10"), item("b", currency="CAD"), item("c", ticker="NOPE")]
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"status": "OK", "results": rows})

    client = make_client(handler)
    [found] = client.fetch_dividends(["OTHR", "ACME"], MONDAY)
    assert (found.id, found.amount, found.pay_date) == ("a", Decimal("0.26"), date(2025, 6, 10))
    assert requests[0].url.params["ticker.any_of"] == "ACME,OTHR"
    assert requests[0].url.params["ex_dividend_date.gte"] == "2025-06-02"
    client.fetch_dividends([f"A{chr(65 + n // 26)}{chr(65 + n % 26)}" for n in range(101)], MONDAY)
    assert len(requests) == 3


def news_row(**changes: object) -> dict[str, object]:
    values = {"id": "n1", "publisher": {"name": "Paper"}, "title": "Acme wins a deal"}
    values |= {"article_url": "https://example.com/a", "published_utc": "2025-06-02T12:00:00Z"}
    return values | {"tickers": ["ACME"], "insights": [{"sentiment": "positive"}]} | changes


def test_news_is_asked_for_by_symbol_and_links_only_to_web_pages() -> None:
    requests: list[httpx.Request] = []
    rows = [news_row(description="A big one"), news_row(article_url="javascript:alert(1)")]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"status": "OK", "results": rows})

    first, second = make_client(handler).fetch_news("ACME", MONDAY)
    assert (first.publisher, first.title, first.summary) == (
        "Paper",
        "Acme wins a deal",
        "A big one",
    )
    assert first.published_at == datetime(2025, 6, 2, 12, tzinfo=UTC)
    assert (first.url, second.url, second.summary) == ("https://example.com/a", None, "")
    assert requests[0].url.params["ticker"] == "ACME"
    assert requests[0].url.params["published_utc.gte"] == "2025-06-02"
    assert KEY not in str(requests[0].url)


@pytest.mark.parametrize(
    "page",
    [
        {"status": "ERROR"},
        {"status": "OK", "results": [news_row(published_utc="2025-06-02T12:00")]},
    ],
)
def test_news_in_an_unknown_form_is_refused(page: object) -> None:
    with pytest.raises(SourceError):
        make_client(lambda _: httpx.Response(200, json=page)).fetch_news("ACME", MONDAY)
