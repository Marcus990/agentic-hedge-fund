"""Opens every outside source a daily run reads, from the settings."""

from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from typing import Protocol

import httpx

from hedgefund.clock import Clock
from hedgefund.collectors import alpha_vantage
from hedgefund.collectors.alpha_vantage import AlphaVantageCalendar
from hedgefund.collectors.congress import ChamberReports
from hedgefund.collectors.contact import user_agent
from hedgefund.collectors.economy import EconomySource
from hedgefund.collectors.finra import FinraShortInterest
from hedgefund.collectors.house import HouseReports
from hedgefund.collectors.http import RateLimiter, SourceClient, patience
from hedgefund.collectors.massive import MarketDataSource, MassiveClient, free_plan_limiter
from hedgefund.collectors.news import Article
from hedgefund.collectors.records.analysts import AnalystViews
from hedgefund.collectors.records.base import RecordSource
from hedgefund.collectors.records.contracts import GovernmentContracts
from hedgefund.collectors.records.flows import TradingFlows
from hedgefund.collectors.records.jobs import JobPostings
from hedgefund.collectors.records.quotes import QuoteReader
from hedgefund.collectors.records.ratios import PublishedRatios
from hedgefund.collectors.records.recalls import Recalls
from hedgefund.collectors.records.reddit import RedditMentions
from hedgefund.collectors.records.signals import PriceSignals
from hedgefund.collectors.records.trials import DrugTrials
from hedgefund.collectors.sec.client import SecClient, open_sec_client
from hedgefund.collectors.sec.planned_sales import PlannedSales
from hedgefund.collectors.senate import SenateReports
from hedgefund.collectors.trends.apple import AppleChartSource
from hedgefund.collectors.trends.products import ProductMap, load_products
from hedgefund.collectors.trends.source import TrendSource
from hedgefund.collectors.trends.steam import SteamPlayerSource
from hedgefund.collectors.trends.wikipedia import (
    WikipediaPageViews,
    wikimedia_limiter,
)
from hedgefund.config import Settings
from hedgefund.db.dividends import Dividend
from hedgefund.db.listings import Listing

_TIMEOUT_SECONDS = 60


class MissingSettingError(RuntimeError):
    """A daily run cannot start without this setting."""


class MarketSource(MarketDataSource, Protocol):
    def fetch_listings(self) -> tuple[Listing, ...]: ...

    def fetch_dividends(self, symbols: Collection[str], since: date) -> tuple[Dividend, ...]: ...

    def fetch_news(self, symbol: str, since: date) -> tuple[Article, ...]: ...


@dataclass(frozen=True)
class Sources:
    market: MarketSource
    sec: SecClient
    short_interest: FinraShortInterest
    trends: tuple[TrendSource, ...]
    products: ProductMap
    calendar: AlphaVantageCalendar | None
    """None without a key. Earnings dates are then unknown."""
    congress: tuple[ChamberReports, ...]
    economy: EconomySource
    records: tuple[RecordSource, ...] = ()
    """Official public records about one company."""


def polite_limiter() -> RateLimiter:
    """One request a second, for public sites without a published limit."""
    return RateLimiter(1, 1)


@contextmanager
def open_sources(
    settings: Settings,
    clock: Clock,
    quotes: QuoteReader,
    *,
    transport: Callable[[], httpx.BaseTransport] = httpx.HTTPTransport,
) -> Iterator[Sources]:
    if settings.massive_api_key is None:
        raise MissingSettingError("set HEDGEFUND_MASSIVE_API_KEY to collect prices")
    products = load_products()
    with (
        httpx.Client(transport=transport(), timeout=patience(_TIMEOUT_SECONDS)) as public,
        httpx.Client(
            transport=transport(),
            timeout=patience(_TIMEOUT_SECONDS),
            headers={"User-Agent": user_agent(settings)},
        ) as wikimedia,
        open_sec_client(settings, transport=transport()) as sec,
        _open_calendar(settings, clock, transport()) as calendar,
    ):
        site = SourceClient(public, polite_limiter())
        yield Sources(
            market=MassiveClient(
                SourceClient(public, free_plan_limiter()), settings.massive_api_key
            ),
            sec=sec,
            short_interest=FinraShortInterest(site, clock),
            trends=(
                AppleChartSource(site, clock),
                SteamPlayerSource(site, clock, products.items("steam")),
                WikipediaPageViews(
                    SourceClient(wikimedia, wikimedia_limiter()),
                    clock,
                    products.items("wikipedia"),
                ),
            ),
            products=products,
            calendar=calendar,
            economy=EconomySource(site),
            congress=(
                HouseReports(SourceClient(public, polite_limiter())),
                SenateReports(site, clock),
            ),
            records=(
                GovernmentContracts(site),
                DrugTrials(site),
                Recalls(site),
                PlannedSales(sec),
                JobPostings(SourceClient(public, polite_limiter())),
                RedditMentions(site),
                PublishedRatios(quotes),
                AnalystViews(quotes),
                PriceSignals(quotes),
                TradingFlows(quotes),
            ),
        )


@contextmanager
def _open_calendar(
    settings: Settings, clock: Clock, transport: httpx.BaseTransport
) -> Iterator[AlphaVantageCalendar | None]:
    if settings.alpha_vantage_api_key is None:
        yield None
        return
    with alpha_vantage.open_client(settings, transport) as client:
        yield AlphaVantageCalendar(SourceClient(client, polite_limiter()), clock)
