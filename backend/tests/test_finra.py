from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest

from hedgefund.agents.numbers import known_fact_dates
from hedgefund.collectors.finra import FinraShortInterest, ShortInterestReport
from hedgefund.collectors.http import RateLimiter, SourceClient, SourceError

SETTLEMENT = date(2025, 6, 13)
MODIFIED = datetime(2025, 6, 25, 11, 0, 43, tzinfo=UTC)
NOW = datetime(2025, 6, 26, 14, tzinfo=UTC)
HEADER = (
    '"accountingYearMonthNumber"|"symbolCode"|"issueName"|"issuerServicesGroupExchangeCode"|'
    '"marketClassCode"|"currentShortPositionQuantity"|"previousShortPositionQuantity"|'
    '"stockSplitFlag"|"averageDailyVolumeQuantity"|"daysToCoverQuantity"|"revisionFlag"|'
    '"changePercent"|"changePreviousNumber"|"settlementDate"'
)


class FixedClock:
    def __init__(self, now: datetime = NOW) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def line(
    symbol: str = "ACME",
    market: str = "NYSE",
    shares: str = "4585658",
    days: str = "3.03",
    settlement: date = SETTLEMENT,
) -> str:
    values = (f"{settlement:%Y%m%d}", symbol, "Example Inc.", "A", market, shares, "1", "")
    return "|".join(f'"{v}"' for v in (*values, "9", days, "", "0.1", "1", str(settlement)))


def reply(*lines: str, modified: str | None = "Wed, 25 Jun 2025 11:00:43 GMT") -> httpx.Response:
    headers = {} if modified is None else {"Last-Modified": modified}
    return httpx.Response(200, text="\n".join((HEADER, *lines)) + "\n", headers=headers)


def make_collector(
    handler: Callable[[httpx.Request], httpx.Response], now: datetime = NOW
) -> FinraShortInterest:
    source = SourceClient(
        httpx.Client(transport=httpx.MockTransport(handler)),
        RateLimiter(1000, 1, sleep=lambda _: None),
        max_attempts=1,
    )
    return FinraShortInterest(source, FixedClock(now))


def collect(response: httpx.Response, *symbols: str) -> ShortInterestReport:
    return make_collector(lambda _: response).collect(SETTLEMENT, symbols or ("ACME",))


def test_facts_use_publication_time_and_exact_values() -> None:
    report = collect(reply(line(), line("OTHER")))
    assert {fact.metric: (fact.value, fact.unit) for fact in report.facts} == {
        "short_interest": (Decimal(4585658), "shares"),
        "days_to_cover": (Decimal("3.03"), "days"),
    }
    assert {fact.published_at for fact in report.facts} == {MODIFIED}
    assert {fact.retrieved_at for fact in report.facts} == {NOW}
    assert report.facts[0].source_url == (
        "https://cdn.finra.org/equity/otcmarket/biweekly/shrt20250613.csv"
    )
    assert report.missing == ()
    assert all(SETTLEMENT in known_fact_dates([fact]) for fact in report.facts)


def test_replaced_file_gets_new_fact_ids() -> None:
    first = collect(reply(line()))
    second = collect(reply(line(shares="5"), modified="Thu, 26 Jun 2025 11:00:00 GMT"))
    assert not {f.id for f in first.facts} & {f.id for f in second.facts}


def test_file_staged_early_counts_from_the_schedule() -> None:
    report = collect(reply(line(), modified="Mon, 16 Jun 2025 11:00:00 GMT"))
    assert report.published_at == datetime(2025, 6, 24, 4, tzinfo=UTC)


@pytest.mark.parametrize("modified", [None, "not a date"])
def test_unknown_publication_falls_back_to_retrieval(modified: str | None) -> None:
    assert collect(reply(line(), modified=modified)).published_at == NOW


def test_capped_days_to_cover_is_left_out() -> None:
    report = collect(reply(line(days="999.99")))
    assert [fact.metric for fact in report.facts] == ["short_interest"]


def test_share_classes_match_without_a_separator() -> None:
    report = collect(reply(line("BRKB")), "BRK.B")
    assert {fact.symbol for fact in report.facts} == {"BRK.B"}
    with pytest.raises(ValueError, match="share one FINRA symbol"):
        collect(reply(line("BRKB")), "BRK.B", "BRKB")


@pytest.mark.parametrize(
    "row",
    [
        line("OTHER"),
        line(shares="many") + "\n" + line("OTHER"),
        line(shares="-1"),
        line(days="NaN"),
        line(days=""),
        line(market="OTC") + "\n" + line("OTHER"),
    ],
)
def test_unusable_rows_are_reported_missing(row: str) -> None:
    report = collect(reply(row))
    assert (report.facts, report.missing) == ((), ("ACME",))


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>Maintenance</html>"),
        httpx.Response(200, text=""),
        reply(),
        reply(line(market="OTC")),
        reply(line(), line()),
        reply(line(settlement=date(2025, 5, 30))),
        reply('"20250613"|"ACME"'),
    ],
    ids=["html", "empty", "no rows", "only otc", "duplicate", "wrong date", "truncated"],
)
def test_untrustworthy_file_is_an_error(response: httpx.Response) -> None:
    with pytest.raises(SourceError):
        collect(response)


def latest_from(published: set[date], now: datetime) -> tuple[date, list[date]]:
    """The settlement date that was found, and every date that was requested."""
    requested: list[date] = []

    def handler(request: httpx.Request) -> httpx.Response:
        day = datetime.strptime(request.url.path[-12:-4], "%Y%m%d").replace(tzinfo=UTC).date()
        requested.append(day)
        return reply(line(settlement=day)) if day in published else httpx.Response(403)

    return make_collector(handler, now).collect_latest(["ACME"]).settlement, requested


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # June 15 is a Sunday, so positions settle on the 13th and appear on the 24th.
        (datetime(2025, 6, 24, 3, 59, tzinfo=UTC), date(2025, 5, 30)),
        (datetime(2025, 6, 24, 4, 0, tzinfo=UTC), date(2025, 6, 13)),
        (datetime(2025, 7, 9, 12, 0, tzinfo=UTC), date(2025, 6, 30)),
    ],
)
def test_latest_asks_only_for_files_that_are_due(now: datetime, expected: date) -> None:
    published = {date(2025, 5, 30), date(2025, 6, 13), date(2025, 6, 30)}
    assert latest_from(published, now) == (expected, [expected])


def test_latest_follows_a_settlement_date_moved_by_a_holiday() -> None:
    found, requested = latest_from({date(2025, 6, 12)}, NOW)
    assert found == date(2025, 6, 12)
    assert requested == [date(2025, 6, 13), date(2025, 6, 12)]


def test_latest_uses_the_previous_period_when_publication_is_late() -> None:
    assert latest_from({date(2025, 5, 30)}, NOW)[0] == date(2025, 5, 30)


def test_latest_fails_when_nothing_is_published() -> None:
    with pytest.raises(SourceError, match="403"):
        latest_from(set(), NOW)


def test_latest_does_not_hide_an_outage() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(500)

    with pytest.raises(SourceError, match="500"):
        make_collector(handler).collect_latest(["ACME"])
    assert len(calls) == 1
