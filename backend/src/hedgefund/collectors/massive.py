"""Whole-market daily prices, splits and company news from Massive (formerly Polygon).

Bars are requested with `adjusted=false`; `hedgefund.db.prices` explains why.
The key travels in a header, never in a URL.
"""

import json
import logging
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from itertools import batched
from typing import Protocol, TypeGuard

import httpx
from pydantic import AwareDatetime, BaseModel, Field, SecretStr, TypeAdapter, ValidationError

from hedgefund.clock import MARKET_TIME, Clock
from hedgefund.collectors.http import RateLimiter, SourceClient, SourceError
from hedgefund.collectors.news import Article
from hedgefund.db.dividends import Dividend
from hedgefund.db.listings import Listing
from hedgefund.db.prices import PriceBar, PriceRepository, Split, weekdays
from hedgefund.domain.base import Symbol
from hedgefund.market_days import is_trading_day

BASE_URL = "https://api.massive.com"
# After-hours trading ends at 20:00, and the next session's early trading starts at 04:00.
_FINAL_AT = time(4)
_SYMBOLS_PER_REQUEST = 100

_logger = logging.getLogger(__name__)
_symbol = TypeAdapter(Symbol)


def free_plan_limiter() -> RateLimiter:
    """The free plan's 5 calls a minute. Share one limiter per key."""
    return RateLimiter(5, 60)


def last_final_day(now: datetime) -> date:
    """The latest date whose trading, including after-hours, has ended."""
    local = now.astimezone(MARKET_TIME)
    return local.date() - timedelta(days=1 if local.time() >= _FINAL_AT else 2)


def final_at(day: date) -> datetime:
    """When a trading day's prices stop changing and may be used."""
    return datetime.combine(day + timedelta(days=1), _FINAL_AT, MARKET_TIME).astimezone(UTC)


class IncompleteDayError(SourceError):
    """The source answered, but not with a whole and final trading day."""


class MarketDataSource(Protocol):
    def fetch_day(self, day: date) -> tuple[PriceBar, ...]:
        """Return every usable bar, or none if the source has no data for the day."""
        ...

    def fetch_splits(self, since: date) -> tuple[Split, ...]:
        """Return every split effective on or after `since`."""
        ...


class _BarRow(BaseModel):
    open: Decimal = Field(alias="o")
    high: Decimal = Field(alias="h")
    low: Decimal = Field(alias="l")
    close: Decimal = Field(alias="c")
    volume: Decimal = Field(alias="v")
    window_end_ms: int = Field(alias="t", gt=0, lt=10**14)


class _DayPage(BaseModel):
    status: str
    adjusted: bool
    count: int = Field(alias="resultsCount")
    results: list[dict[str, object]] = []


class _SplitRow(BaseModel):
    id: str = Field(min_length=1)
    ticker: str
    execution_date: date
    split_from: Decimal = Field(gt=0)
    split_to: Decimal = Field(gt=0)


class _SplitPage(BaseModel):
    status: str
    results: list[_SplitRow]
    next_url: str | None = None


class _DividendRow(BaseModel):
    id: str = Field(min_length=1)
    ticker: str
    ex_dividend_date: date
    pay_date: date | None = None
    cash_amount: Decimal = Field(gt=0)
    currency: str


class _DividendPage(BaseModel):
    status: str
    results: list[_DividendRow]
    next_url: str | None = None


class _TickerRow(BaseModel):
    ticker: str
    name: str = Field(min_length=1)
    type: str | None = None
    primary_exchange: str | None = None


class _TickerPage(BaseModel):
    status: str
    results: list[_TickerRow]
    next_url: str | None = None


class _Publisher(BaseModel):
    name: str = Field(min_length=1)


class _NewsRow(BaseModel):
    id: str = Field(min_length=1)
    publisher: _Publisher
    title: str = Field(min_length=1)
    description: str | None = None
    article_url: str | None = None
    published_utc: AwareDatetime
    tickers: list[str]


class _NewsPage(BaseModel):
    status: str
    results: list[_NewsRow] = []


class MassiveClient:
    """Reads and validates Massive responses."""

    def __init__(
        self, source: SourceClient, api_key: SecretStr, *, max_rejected: Decimal = Decimal("0.01")
    ) -> None:
        self._source = source
        self._api_key = api_key
        self._max_rejected = max_rejected

    def fetch_day(self, day: date) -> tuple[PriceBar, ...]:
        """Return bars for common ticker formats, skipping preferred shares and the like.

        A few malformed rows are dropped and logged, so those symbols have no
        price that day. More than `max_rejected` of them fails the whole day.
        """
        response = self._get(
            f"{BASE_URL}/v2/aggs/grouped/locale/us/market/stocks/{day}",
            {"adjusted": "false", "include_otc": "false"},
        )
        page = _parse(response, _DayPage)
        if page.adjusted:
            raise SourceError(response.url, "prices are split-adjusted")
        if page.status != "OK":
            raise IncompleteDayError(response.url, f"status is {page.status!r}")
        if page.count != len(page.results):
            raise IncompleteDayError(
                response.url, f"{len(page.results)} rows received, {page.count} promised"
            )
        bars: dict[str, PriceBar] = {}
        rejected = 0
        for row in page.results:
            symbol = row.get("T")
            if not _is_symbol(symbol):
                continue
            if symbol in bars:
                raise SourceError(response.url, f"{symbol} appears twice")
            try:
                bars[symbol] = _to_bar(symbol, row, day)
            except ValueError:
                rejected += 1
        if rejected > self._max_rejected * (len(bars) + rejected):
            raise IncompleteDayError(response.url, f"{rejected} malformed rows")
        if rejected:
            _logger.warning("dropped %d malformed price rows for %s", rejected, day)
        return tuple(bars.values())

    def fetch_splits(self, since: date) -> tuple[Split, ...]:
        """Return splits, reverse splits and stock dividends from every page.

        One malformed row fails the call: a lost split would distort returns.
        """
        params: dict[str, str | int] = {
            "execution_date.gte": since.isoformat(),
            "limit": 5000,
            "sort": "execution_date.asc",
        }
        return tuple(
            Split(row.id, row.ticker, row.execution_date, row.split_from, row.split_to)
            for page in self._pages(f"{BASE_URL}/stocks/v1/splits", params, _SplitPage)
            for row in page.results
            if _is_symbol(row.ticker)
        )

    def fetch_dividends(self, symbols: Collection[str], since: date) -> tuple[Dividend, ...]:
        """Return cash dividends in US dollars for these symbols, also announced ones."""
        found = []
        for some in batched(sorted(symbols), _SYMBOLS_PER_REQUEST, strict=False):
            params: dict[str, str | int] = {
                "ticker.any_of": ",".join(some),
                "ex_dividend_date.gte": since.isoformat(),
                "limit": 5000,
                "sort": "ex_dividend_date.asc",
            }
            for page in self._pages(f"{BASE_URL}/stocks/v1/dividends", params, _DividendPage):
                for row in page.results:
                    if row.currency != "USD":
                        _logger.warning("left out a dividend of %s in another currency", row.ticker)
                    elif row.ticker in some:
                        found.append(_to_dividend(row))
        return tuple(found)

    def fetch_listings(self) -> tuple[Listing, ...]:
        """Return every active US-listed security with its type.

        One malformed row fails the call, because a gap would look like an
        unknown security.
        """
        params: dict[str, str | int] = {
            "market": "stocks",
            "active": "true",
            "limit": 1000,
            "sort": "ticker",
        }
        listings: dict[str, Listing] = {}
        for page in self._pages(f"{BASE_URL}/v3/reference/tickers", params, _TickerPage):
            for row in page.results:
                if not _is_symbol(row.ticker):
                    continue
                if row.ticker in listings:
                    raise SourceError(httpx.URL(BASE_URL), f"{row.ticker} is listed twice")
                listings[row.ticker] = Listing(
                    symbol=row.ticker,
                    name=row.name,
                    type_code=row.type or None,
                    exchange=row.primary_exchange or None,
                )
        return tuple(listings.values())

    def fetch_news(self, symbol: str, since: date) -> tuple[Article, ...]:
        """Return the newest articles that name this symbol. One page is plenty."""
        params: dict[str, str | int] = {
            "ticker": symbol,
            "published_utc.gte": since.isoformat(),
            "limit": 50,
            "order": "desc",
            "sort": "published_utc",
        }
        response = self._get(f"{BASE_URL}/v2/reference/news", params)
        page = _parse(response, _NewsPage)
        if page.status != "OK":
            raise SourceError(response.url, f"status is {page.status!r}")
        return tuple(
            Article(
                id=row.id,
                publisher=row.publisher.name,
                title=row.title,
                summary=row.description or "",
                url=_web_address(row.article_url),
                symbols=frozenset(row.tickers),
                published_at=row.published_utc.astimezone(UTC),
            )
            for row in page.results
        )

    def _pages[T: _SplitPage | _DividendPage | _TickerPage](
        self, url: str, params: Mapping[str, str | int], model: type[T]
    ) -> Iterator[T]:
        """Follow `next_url` to the end, refusing loops and other hosts."""
        following: str | None = url
        query: Mapping[str, str | int] | None = params
        visited: set[str] = set()
        while following is not None:
            visited.add(following)
            response = self._get(following, query)
            page = _parse(response, model)
            if page.status != "OK":
                raise SourceError(response.url, f"status is {page.status!r}")
            yield page
            following, query = page.next_url, None
            # The next request carries the key, so it may only go to the same host.
            if following is not None and (
                following in visited or not following.startswith(f"{BASE_URL}/")
            ):
                raise SourceError(response.url, "unexpected next page")

    def _get(self, url: str, params: Mapping[str, str | int] | None) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._api_key.get_secret_value()}"}
        return self._source.get(url, params=params, headers=headers)


@dataclass(frozen=True)
class BackfillReport:
    stored: tuple[date, ...]
    closed: tuple[date, ...]
    pending: tuple[date, ...]
    """Days without a trustworthy answer yet. The next run asks again."""


GIVE_UP_AFTER = timedelta(days=3)


class PriceBackfill:
    """Fills gaps in stored prices. Safe to stop and run again at any time."""

    def __init__(
        self,
        source: MarketDataSource,
        prices: PriceRepository,
        clock: Clock,
        *,
        min_symbols: int = 5000,
        min_share_of_nearest_day: Decimal = Decimal("0.9"),
    ) -> None:
        self._source = source
        self._prices = prices
        self._clock = clock
        self._min_symbols = min_symbols
        self._min_share = min_share_of_nearest_day

    def run(self, start: date) -> BackfillReport:
        """Refresh splits, then collect each missing day from newest to oldest.

        Always pass the start of the full history you need, because splits are
        only known from `start` onward. Stored days cost no request.

        Newest first means an empty day can be judged: it was a market holiday
        only if the calendar says so or a later day has data. Otherwise the data may
        just be late, so the day stays pending. A source failure stops the run and keeps every
        day already stored.
        """
        end = last_final_day(self._clock.now())
        if start > end:
            raise ValueError(f"start must not be after {end}, the last final day")
        self._prices.replace_splits(
            self._source.fetch_splits(start),
            since=start,
            through=end,
            retrieved_at=self._clock.now(),
        )
        stored: list[date] = []
        closed: list[date] = []
        pending: list[date] = []
        recorded = self._prices.recorded_days(start, end)
        for day in reversed(weekdays(start, end)):
            if day in recorded:
                continue
            try:
                bars = self._source.fetch_day(day)
            except IncompleteDayError as error:
                _logger.warning("%s", error)
                (closed if self._give_up_on(day) else pending).append(day)
                continue
            if self._is_whole_market(day, len(bars)):
                self._prices.record_open_day(day, bars, self._clock.now())
                stored.append(day)
            elif not bars and (not is_trading_day(day) or self._traded_after(day)):
                self._prices.record_closed_day(day, self._clock.now())
                closed.append(day)
            else:
                _logger.warning("%s has only %d symbols, not the whole market", day, len(bars))
                (closed if self._give_up_on(day) else pending).append(day)
        return BackfillReport(tuple(stored), tuple(closed), tuple(pending))

    def _give_up_on(self, day: date) -> bool:
        """Leave out a day that stayed partial for `GIVE_UP_AFTER`.

        One permanent hole at the source must not stop research until the day is a
        year old. Leaving it out shifts long averages by one day.
        """
        now = self._clock.now()
        first_seen = self._prices.note_gap(day, now)
        if now - first_seen < GIVE_UP_AFTER or not self._traded_after(day):
            return False
        self._prices.record_closed_day(day, now)
        return True

    def _is_whole_market(self, day: date, count: int) -> bool:
        nearest = self._prices.nearest_bar_count(day) or 0
        return count >= self._min_symbols and count >= self._min_share * nearest

    def _traded_after(self, day: date) -> bool:
        latest = self._prices.latest_open_day()
        return latest is not None and latest > day


def _web_address(url: str | None) -> str | None:
    """The app opens this, so nothing but a normal web page is allowed."""
    return url if url is not None and url.startswith("https://") else None


def _to_dividend(row: _DividendRow) -> Dividend:
    return Dividend(
        id=row.id,
        symbol=row.ticker,
        ex_date=row.ex_dividend_date,
        pay_date=row.pay_date,
        amount=row.cash_amount,
    )


def _parse[T: BaseModel](response: httpx.Response, model: type[T]) -> T:
    """Validate JSON, reading numbers as `Decimal` so no digits are lost."""
    try:
        return model.model_validate(json.loads(response.text, parse_float=Decimal))
    except ValueError as error:
        raise SourceError(response.url, f"unexpected response ({type(error).__name__})") from None


def _is_symbol(value: object) -> TypeGuard[str]:
    try:
        _symbol.validate_python(value)
    except ValidationError:
        return False
    return True


def _to_bar(symbol: str, row: Mapping[str, object], day: date) -> PriceBar:
    parsed = _BarRow.model_validate(row)
    traded = datetime.fromtimestamp(parsed.window_end_ms / 1000, UTC).astimezone(MARKET_TIME)
    if traded.date() != day:
        raise ValueError("the bar belongs to another day")
    return PriceBar(symbol, parsed.open, parsed.high, parsed.low, parsed.close, parsed.volume)
