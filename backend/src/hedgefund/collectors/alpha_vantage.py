"""The expected earnings calendar for all US-listed companies, from Alpha Vantage.

Two habits of this source shape the code:

- The key must travel in the query string. `open_client` adds it below the
  layer that httpx logs, so it cannot reach logs, errors or responses.
- Errors and rate limits arrive with HTTP 200, sometimes as JSON and sometimes
  as the calendar's own header with the message's letters spread over columns.
  They can also repeat the key, so no part of an unexpected body is reported.
"""

import csv
import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import httpx
from pydantic import SecretStr, TypeAdapter, ValidationError

from hedgefund.clock import Clock
from hedgefund.collectors.http import SourceClient, SourceError, patience
from hedgefund.config import Settings
from hedgefund.db.calendar import (
    CalendarSnapshot,
    DateChange,
    EarningsCalendarRepository,
    EarningsDate,
    NextReport,
    ReportTiming,
)
from hedgefund.domain.base import Symbol
from hedgefund.domain.research import Fact

SOURCE = "alpha_vantage"
URL = "https://www.alphavantage.co/query"
_HEADER = [
    "symbol",
    "name",
    "reportDate",
    "fiscalDateEnding",
    "estimate",
    "currency",
    "timeOfTheDay",
]
_MAX_REJECTED = Decimal("0.01")

_logger = logging.getLogger(__name__)
_symbol = TypeAdapter(Symbol)


class MissingKeyError(RuntimeError):
    """No Alpha Vantage key is configured."""


class _KeyTransport(httpx.BaseTransport):
    """Adds the key to a copy of each request, only for the source's own host."""

    def __init__(self, api_key: SecretStr, inner: httpx.BaseTransport) -> None:
        self._api_key = api_key
        self._inner = inner

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        own = httpx.URL(URL)
        if (request.url.scheme, request.url.host) != (own.scheme, own.host):
            raise httpx.UnsupportedProtocol("the key may only be sent to Alpha Vantage")
        url = request.url.copy_merge_params({"apikey": self._api_key.get_secret_value()})
        return self._inner.handle_request(
            httpx.Request(
                request.method,
                url,
                headers=request.headers,
                stream=request.stream,
                extensions=request.extensions,
            )
        )

    def close(self) -> None:
        self._inner.close()


def open_client(settings: Settings, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """An HTTP client that holds the configured key and keeps it out of sight."""
    if settings.alpha_vantage_api_key is None:
        raise MissingKeyError("set HEDGEFUND_ALPHA_VANTAGE_API_KEY to collect earnings dates")
    inner = transport or httpx.HTTPTransport()
    return httpx.Client(
        transport=_KeyTransport(settings.alpha_vantage_api_key, inner), timeout=patience(60)
    )


class AlphaVantageCalendar:
    """Reads the next three months in one request.

    A real calendar lists thousands of companies. Fewer than `min_companies`
    is treated as a disguised message or a cut-off download, never as a quiet
    season.
    """

    def __init__(self, source: SourceClient, clock: Clock, *, min_companies: int = 1000) -> None:
        self._source = source
        self._clock = clock
        self._min_companies = min_companies

    def fetch(self) -> CalendarSnapshot:
        response = self._source.get(
            URL, params={"function": "EARNINGS_CALENDAR", "horizon": "3month"}
        )
        now = self._clock.now()
        url = response.request.url
        rows = csv.reader(response.text.splitlines())
        if next(rows, None) != _HEADER:
            raise SourceError(url, _describe_message(response.text))
        dates: dict[tuple[object, ...], EarningsDate] = {}
        malformed = total = 0
        for row in rows:
            total += 1
            try:
                entry = _parse_row(row)
            except ValueError:
                malformed += 1
                continue
            if entry is not None:
                dates.setdefault((entry.symbol, entry.period_end, entry.report_on), entry)
        companies = len({entry.symbol for entry in dates.values()})
        if companies < self._min_companies:
            raise SourceError(url, f"only {companies} companies, so the calendar is not usable")
        if malformed > _MAX_REJECTED * total:
            raise SourceError(url, f"{malformed} of {total} rows are malformed")
        if malformed:
            _logger.warning("skipped %d malformed earnings calendar rows", malformed)
        return CalendarSnapshot(day=now.date(), retrieved_at=now, dates=tuple(dates.values()))


def collect_calendar(
    calendar: AlphaVantageCalendar, repository: EarningsCalendarRepository, clock: Clock
) -> bool:
    """Save today's calendar once, returning False if it was already saved.

    Checking first protects the free plan's 25 requests a day.
    """
    if repository.has_day(clock.now().date()):
        return False
    return repository.add(calendar.fetch())


def next_report_fact(report: NextReport) -> Fact:
    expected = report.expected
    timing = f" ({expected.timing})" if expected.timing else ""
    return _fact(
        expected.symbol,
        "earnings.next_date",
        f"{expected.period_end}:{expected.report_on}",
        f"Expected to report on {expected.report_on}{timing} "
        f"for the period ending {expected.period_end}. The date is an estimate.",
        report.retrieved_at,
    )


def date_change_fact(change: DateChange) -> Fact:
    outcome = f"moved to {change.new}" if change.new else "was removed from the calendar"
    return _fact(
        change.symbol,
        "earnings.date_changed",
        f"{change.period_end}:{change.old}:{change.new or 'removed'}",
        f"The report for the period ending {change.period_end}, expected on {change.old}, "
        f"{outcome}.",
        change.retrieved_at,
    )


def _fact(symbol: str, metric: str, detail: str, text: str, retrieved_at: datetime) -> Fact:
    return Fact(
        id=f"{SOURCE}:{symbol}:{metric}:{detail}:{retrieved_at.date()}",
        symbol=symbol,
        source=SOURCE,
        source_url="https://www.alphavantage.co/documentation/#earnings-calendar",
        metric=metric,
        text=text,
        published_at=retrieved_at,
        retrieved_at=retrieved_at,
    )


def _parse_row(row: list[str]) -> EarningsDate | None:
    """Return None for ticker formats the app does not use, such as preferred shares."""
    if len(row) != len(_HEADER):
        raise ValueError("wrong number of columns")
    symbol, _, report_on, period_end, estimate, currency, timing = row
    report_day, period_day = date.fromisoformat(report_on), date.fromisoformat(period_end)
    try:
        _symbol.validate_python(symbol)
    except ValidationError:
        return None
    try:
        expected = Decimal(estimate) if estimate else None
    except InvalidOperation:
        raise ValueError("estimate is not a number") from None
    return EarningsDate(
        symbol=symbol,
        period_end=period_day,
        report_on=report_day,
        timing=ReportTiming(timing) if timing in set(ReportTiming) else None,
        estimate=expected,
        currency=currency,
    )


def _describe_message(body: str) -> str:
    """Name the likely problem without quoting the body, which can contain the key."""
    text = body.casefold()
    if "rate limit" in text or "per day" in text or "per second" in text:
        return "request limit reached"
    if "apikey" in text or "api key" in text:
        return "the key was rejected"
    return "the answer is not an earnings calendar"
