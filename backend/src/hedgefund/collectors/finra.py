"""Short interest from FINRA's public twice-monthly files.

A file describes positions on a settlement date but appears about 11 days
later. Facts carry the publication time, never the settlement date, so a later
analysis cannot use a number before the market could see it.
"""

import csv
import logging
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from itertools import pairwise

import httpx

from hedgefund.clock import MARKET_TIME, Clock, market_date
from hedgefund.collectors.http import SourceClient, SourceError
from hedgefund.domain.research import Fact

BASE_URL = "https://cdn.finra.org/equity/otcmarket/biweekly"
_PUBLICATION_WEEKDAYS = 7
_HOLIDAY_SHIFT = 3
_SATURDAY = 5
_ABSENT = frozenset({HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND})
# FINRA writes 999.99 when the true figure is larger or volume was zero.
_DAYS_TO_COVER_CAP = Decimal("999.99")
_COLUMNS = frozenset(
    {
        "symbolCode",
        "marketClassCode",
        "currentShortPositionQuantity",
        "daysToCoverQuantity",
        "settlementDate",
    }
)

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ShortInterestReport:
    settlement: date
    published_at: datetime
    facts: tuple[Fact, ...]
    missing: tuple[str, ...]
    """Requested symbols without a usable row. Their short interest is unknown."""


class FinraShortInterest:
    def __init__(self, source: SourceClient, clock: Clock) -> None:
        self._source = source
        self._clock = clock

    def collect_latest(self, symbols: Iterable[str]) -> ShortInterestReport:
        """Collect the newest published file.

        Holidays can move a settlement date earlier or delay publication, so
        nearby dates are tried before the previous period.
        """
        wanted = tuple(symbols)
        today = market_date(self._clock.now())
        absent: SourceError | None = None
        for settlement in _likely_settlements(today):
            try:
                return self.collect(settlement, wanted)
            except SourceError as error:
                if error.status not in _ABSENT:
                    raise
                absent = error
        raise absent or AssertionError("unreachable")

    def collect(self, settlement: date, symbols: Iterable[str]) -> ShortInterestReport:
        """Return short interest and days to cover for listed `symbols`.

        If FINRA replaces a file, the new publication time gives new fact ids,
        so a correction is stored beside the original.
        """
        response = self._source.get(f"{BASE_URL}/shrt{settlement:%Y%m%d}.csv")
        retrieved_at = self._clock.now()
        published_at = _published_at(response, settlement, retrieved_at)
        rows = _listed_rows(response, settlement)
        facts: list[Fact] = []
        missing: list[str] = []
        for symbol, key in _finra_symbols(symbols).items():
            values = _values(rows[key]) if key in rows else None
            if values is None:
                missing.append(symbol)
                continue
            facts += (
                Fact(
                    id=f"finra:{symbol}:{metric}:{settlement}:{published_at:%Y%m%dT%H%M%SZ}:{value:f}",
                    symbol=symbol,
                    source="finra",
                    source_url=str(response.url),
                    metric=metric,
                    value=value,
                    text=f"positions settled by {settlement}",
                    unit=unit,
                    published_at=published_at,
                    retrieved_at=retrieved_at,
                )
                for metric, unit, value in values
            )
        if missing:
            _logger.info("no usable short interest for %d symbols", len(missing))
        return ShortInterestReport(settlement, published_at, tuple(facts), tuple(missing))


def _likely_settlements(today: date) -> Iterator[date]:
    """Dates to try, newest period first, whose file should be public by `today`."""
    nominal = (
        day
        for day in (today - timedelta(days=n) for n in range(60))
        if day.day == 15 or (day + timedelta(days=1)).day == 1  # noqa: PLR2004
    )
    due = [
        settlement
        for settlement in (_weekday_on_or_before(day) for day in nominal)
        if _earliest_publication(settlement) <= today
    ]
    for settlement in due[:2]:
        candidate = settlement
        for _ in range(_HOLIDAY_SHIFT + 1):
            yield candidate
            candidate = _weekday_on_or_before(candidate - timedelta(days=1))


def _weekday_on_or_before(day: date) -> date:
    return day - timedelta(days=max(0, day.weekday() - _SATURDAY + 1))


def _earliest_publication(settlement: date) -> date:
    """FINRA publishes on the seventh business day. Holidays only make it later."""
    day, remaining = settlement, _PUBLICATION_WEEKDAYS
    while remaining:
        day += timedelta(days=1)
        remaining -= day.weekday() < _SATURDAY
    return day


def _published_at(response: httpx.Response, settlement: date, retrieved_at: datetime) -> datetime:
    """When this exact file became public, erring late.

    `Last-Modified` is later than the schedule when FINRA replaced the file,
    which is right: the replacement was not visible before. Without a usable
    header, the only proven time is our own retrieval.
    """
    try:
        modified = parsedate_to_datetime(response.headers["Last-Modified"]).astimezone(UTC)
    except (KeyError, ValueError):
        return retrieved_at
    scheduled = datetime.combine(_earliest_publication(settlement), time(), MARKET_TIME)
    return max(modified, scheduled.astimezone(UTC))


def _listed_rows(response: httpx.Response, settlement: date) -> Mapping[str, Mapping[str, str]]:
    """Rows by FINRA symbol, without over-the-counter stocks, which are never traded here."""
    reader = csv.DictReader(response.text.splitlines(), delimiter="|", restval="")
    if not set(reader.fieldnames or ()) >= _COLUMNS:
        raise SourceError(response.url, "unexpected columns")
    rows: dict[str, Mapping[str, str]] = {}
    for row in reader:
        if row["settlementDate"] != settlement.isoformat():
            raise SourceError(response.url, "rows belong to another settlement date")
        if row["marketClassCode"] == "OTC":
            continue
        if row["symbolCode"] in rows:
            raise SourceError(response.url, f"{row['symbolCode']} appears twice")
        rows[row["symbolCode"]] = row
    if not rows:
        raise SourceError(response.url, "the file has no listed stocks")
    return rows


def _finra_symbols(symbols: Iterable[str]) -> dict[str, str]:
    """Map our symbols to FINRA's, which drop the class separator: BRK.B is BRKB."""
    mapped = {symbol: symbol.replace(".", "").replace("-", "") for symbol in sorted(set(symbols))}
    keys = sorted(mapped.values())
    if any(first == second for first, second in pairwise(keys)):
        raise ValueError("two requested symbols share one FINRA symbol")
    return mapped


def _values(row: Mapping[str, str]) -> list[tuple[str, str, Decimal]] | None:
    """Metric, unit and value for one row, or None if any number is malformed."""
    try:
        shares = Decimal(row["currentShortPositionQuantity"])
        days = Decimal(row["daysToCoverQuantity"])
    except InvalidOperation:
        return None
    if not (shares.is_finite() and days.is_finite() and shares >= 0 and days >= 0):
        return None
    values = [("short_interest", "shares", shares)]
    if days < _DAYS_TO_COVER_CAP:
        values.append(("days_to_cover", "days", days))
    return values
