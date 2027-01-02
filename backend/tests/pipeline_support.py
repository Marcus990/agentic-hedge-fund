"""A whole daily run over synthetic sources. Only the network and the models are fake."""

import sqlite3
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx

from agent_desk import FixedClock
from hedgefund.agents.fake import FakeLanguageModel, RecordedRequest, Reply
from hedgefund.agents.selection import DECIDERS, ROLES
from hedgefund.collectors.economy import EconomySource
from hedgefund.collectors.finra import FinraShortInterest
from hedgefund.collectors.house import HouseReports
from hedgefund.collectors.http import RateLimiter, SourceClient
from hedgefund.collectors.news import Article
from hedgefund.collectors.records.base import RecordSource
from hedgefund.collectors.sec.companies import COMPANY_TICKERS_URL
from hedgefund.collectors.sec.events import submissions_url
from hedgefund.collectors.sec.index import index_url
from hedgefund.collectors.sec.xbrl import company_facts_url
from hedgefund.collectors.senate import SenateReports
from hedgefund.collectors.trends.products import ProductMap
from hedgefund.config import Settings
from hedgefund.db.daily_runs import DailyRun
from hedgefund.db.dividends import Dividend
from hedgefund.db.listings import Listing
from hedgefund.db.orders import CashMovement, CashReason
from hedgefund.db.prices import PriceBar, Split
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.pipeline.collection import CollectionPlan
from hedgefund.pipeline.daily import DailyWork, Team
from hedgefund.pipeline.desk import PaperDesk
from hedgefund.pipeline.desks import Desks, RealBroker
from hedgefund.pipeline.sources import Sources
from sec_support import (
    ACME,
    FakeEdgar,
    accession,
    document,
    edgar_client,
    index_page,
    index_row,
    listing_page,
    submission,
    submission_url,
)

FRIDAY = date(2026, 1, 2)
LISTING_URL = "https://www.sec.gov/Archives/edgar/daily-index/2026/QTR1/index.json"


@dataclass
class FakeMarket:
    """Every weekday is a trading day on which each price stays the same."""

    prices: dict[str, Decimal] = field(
        default_factory=lambda: {"ACME": Decimal(20), "FUND": Decimal(50)}
    )
    listings: tuple[Listing, ...] = (
        Listing(symbol="ACME", name="Acme Corp", type_code="CS", exchange="XNYS"),
        Listing(symbol="FUND", name="A Fund", type_code="ETF", exchange="ARCX"),
    )
    days_fetched: list[date] = field(default_factory=list)
    splits_since: list[date] = field(default_factory=list)
    dividends: tuple[Dividend, ...] = ()
    news: dict[str, tuple[Article, ...] | Exception] = field(default_factory=dict)
    dividends_wanted: list[frozenset[str]] = field(default_factory=list)

    def fetch_day(self, day: date) -> tuple[PriceBar, ...]:
        self.days_fetched.append(day)
        volume = Decimal(5_000_000)
        return tuple(
            PriceBar(symbol, price, price, price, price, volume)
            for symbol, price in self.prices.items()
        )

    def fetch_splits(self, since: date) -> tuple[Split, ...]:
        self.splits_since.append(since)
        return ()

    def fetch_dividends(self, symbols: Collection[str], since: date) -> tuple[Dividend, ...]:
        self.dividends_wanted.append(frozenset(symbols))
        return tuple(item for item in self.dividends if item.ex_date >= since)

    def fetch_news(self, symbol: str, since: date) -> tuple[Article, ...]:
        found = self.news.get(symbol, ())
        if isinstance(found, Exception):
            raise found
        return tuple(item for item in found if item.published_at.date() >= since)

    def fetch_listings(self) -> tuple[Listing, ...]:
        return self.listings


def _figure(value: int, *, flow: bool) -> dict[str, object]:
    start = {"start": "2024-10-01"} if flow else {}
    return start | {
        "end": "2025-09-30",
        "val": value,
        "accn": accession(9),
        "fy": 2025,
        "fp": "FY",
        "form": "10-K",
        "filed": "2025-11-14",
    }


def edgar_pages() -> dict[str, object]:
    """Acme's annual figures, and one material agreement filed on Friday."""

    def concept(value: int, *, unit: str = "USD", flow: bool = True) -> dict[str, object]:
        return {
            "label": "",
            "description": None,
            "units": {unit: [_figure(value, flow=flow)]},
        }

    figures = {
        "Assets": concept(1_000_000_000, flow=False),
        "OperatingIncomeLoss": concept(150_000_000),
        "NetIncomeLoss": concept(120_000_000),
        "WeightedAverageNumberOfDilutedSharesOutstanding": concept(80_000_000, unit="shares"),
    }
    company = {
        "cik": f"{ACME.cik:010d}",
        "entityType": "operating",
        "sic": "2834",
        "tickers": ["ACME"],
        "exchanges": ["NYSE"],
        "filings": {"recent": {"accessionNumber": [accession(1)], "items": ["1.01"]}},
    }
    return {
        COMPANY_TICKERS_URL: {"0": {"cik_str": ACME.cik, "ticker": "ACME", "title": ACME.name}},
        company_facts_url(ACME): {"cik": ACME.cik, "facts": {"us-gaap": figures}},
        submissions_url(ACME.cik): company,
        LISTING_URL: listing_page(f"master.{FRIDAY:%Y%m%d}.idx"),
        submission_url(1): submission(
            document("8-K", "<p>Item 1.01 Agreement</p><p>Acme signed a supply deal.</p>")
        ),
        index_url(FRIDAY): index_page(index_row("8-K", 1, filed="20260102")),
    }


def _fact_id(request: RecordedRequest, metric: str) -> str:
    facts: Any = request.data["facts"]
    return next(fact["id"] for fact in facts if fact["metric"].startswith(metric))


def evidence(kind: str, fact_id: str, direction: str = "supports") -> dict[str, object]:
    return {
        "kind": kind,
        "direction": direction,
        "statement": "A synthetic statement",
        "fact_ids": [fact_id],
        "numbers": [],
    }


def scorecard(kind: str, metric: str) -> Reply:
    def reply(request: RecordedRequest) -> Mapping[str, object]:
        return {
            "score": 4,
            "confidence": "0.6",
            "summary": "A steady business",
            "evidence": [evidence(kind, _fact_id(request, metric))],
            "warnings": [],
            "unknowns": [],
        }

    return reply


def memo(request: RecordedRequest) -> Mapping[str, object]:
    fact_id = _fact_id(request, "fundamentals.")
    return {
        "headline": "Demand may not last",
        "strongest_case": "Demand may be temporary",
        "evidence": [evidence("fundamentals", fact_id, "opposes")],
        "missing_evidence": [],
        "kill_criteria": ["Revenue shrinks"],
    }


def decision(*refs: str) -> Mapping[str, object]:
    return {
        "ideas": [
            {
                "symbol": "ACME",
                "evidence_refs": list(refs),
                "business": "Makes anvils",
                "variant_view": "Demand is underestimated",
                "response_to_skeptic": "Contracts are long",
                "catalysts": [],
                "kill_criteria": ["Revenue shrinks"],
                "unknowns": [],
                "suggested_weight": "0.05",
            }
        ]
    }


ANALYST_REPLIES: tuple[Reply, ...] = (
    scorecard("fundamentals", "fundamentals."),
    scorecard("market_event", "sec.8k."),
    scorecard("price_action", "technicals."),
)


class DailyHarness:
    def __init__(self, database: sqlite3.Connection, now: datetime) -> None:
        self.database = database
        self.now = now
        self.market = FakeMarket()
        self.records: tuple[RecordSource, ...] = ()
        self.economy = httpx.MockTransport(lambda _: httpx.Response(404))
        self.house: dict[str, bytes] = {}
        """Files of the US House, by name."""
        self.edgar = FakeEdgar(edgar_pages())
        self.analysts = FakeLanguageModel(ANALYST_REPLIES)
        self.deciders = FakeLanguageModel((memo, decision("fundamentals-1", "catalyst-1")))
        self.plan = replace(CollectionPlan(), min_market_symbols=1)
        self.broker: RealBroker | None = None
        self.desk = self.desk_at(timedelta(0))

    def desk_at(self, after: timedelta) -> PaperDesk:
        return self.desks_at(after).of(PRACTICE_ACCOUNT_ID)

    def desks_at(self, after: timedelta) -> Desks:
        clock = FixedClock(self.now + after)
        return Desks(self.database, clock, Settings(_env_file=None), broker=self.broker)

    def deposit(self, amount: int = 20_000) -> None:
        self.desk.orders.add_cash(
            CashMovement(reason=CashReason.DEPOSIT, amount=Decimal(amount), occurred_at=self.now)
        )

    def run(self, *, after: timedelta = timedelta(0)) -> DailyRun:
        clock = FixedClock(self.now + after)
        with self._sources(clock) as sources:
            return DailyWork(
                self.database,
                clock,
                desks=self.desks_at(after),
                sources=sources,
                team=Team(
                    {role: self.deciders if role in DECIDERS else self.analysts for role in ROLES}
                ),
                plan=self.plan,
            ).run()

    @contextmanager
    def _sources(self, clock: FixedClock) -> Iterator[Sources]:
        """Short interest and the big funds are missing on purpose, because they are optional.

        So is the economy, unless a test fills it in.
        """
        nowhere = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(404)))
        limiter = RateLimiter(1, 1, monotonic=lambda: 0.0, sleep=lambda _: None)
        house = httpx.Client(transport=httpx.MockTransport(self._house_file))
        economy = httpx.Client(transport=self.economy)
        with nowhere, house, economy, edgar_client(self.edgar) as sec:
            yield Sources(
                market=self.market,
                sec=sec,
                short_interest=FinraShortInterest(SourceClient(nowhere, limiter), clock),
                trends=(),
                products=ProductMap(()),
                calendar=None,
                congress=(
                    HouseReports(SourceClient(house, limiter)),
                    SenateReports(SourceClient(house, limiter), clock),
                ),
                economy=EconomySource(SourceClient(economy, limiter)),
                records=self.records,
            )

    def _house_file(self, request: httpx.Request) -> httpx.Response:
        found = self.house.get(request.url.path.rpartition("/")[2])
        return httpx.Response(404) if found is None else httpx.Response(200, content=found)
