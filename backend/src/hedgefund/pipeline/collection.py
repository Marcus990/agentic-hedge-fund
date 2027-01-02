"""Collects the day's data and picks the few companies worth studying."""

import logging
import sqlite3
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from hedgefund.agents.roles import RoleDefinition
from hedgefund.clock import Clock, market_date
from hedgefund.collectors.alpha_vantage import (
    collect_calendar,
    date_change_fact,
    next_report_fact,
)
from hedgefund.collectors.congress import LOOKBACK as CONGRESS_LOOKBACK
from hedgefund.collectors.congress import ChamberReports, CongressTrades
from hedgefund.collectors.http import SourceError
from hedgefund.collectors.massive import PriceBackfill, last_final_day
from hedgefund.collectors.news import news_facts, news_since
from hedgefund.collectors.records.base import RecordFormatError, RecordSource, record_facts
from hedgefund.collectors.records.names import brand
from hedgefund.collectors.records.quotes import QuotesError
from hedgefund.collectors.sec.big_funds import BigFunds, count_holders, newest_file
from hedgefund.collectors.sec.client import SecFormatError
from hedgefund.collectors.sec.companies import (
    Company,
    CompanyDirectory,
    fetch_company_directory,
)
from hedgefund.collectors.sec.events import EVENT_HANDLERS
from hedgefund.collectors.sec.failures import PageFailures
from hedgefund.collectors.sec.form4 import InsiderTradeReader
from hedgefund.collectors.sec.fundamentals import (
    fundamental_facts,
    fundamentals_as_of,
    restate_shares,
)
from hedgefund.collectors.sec.insiders import ClusterRule, cluster_facts, find_clusters
from hedgefund.collectors.sec.scanner import FilingScanner
from hedgefund.collectors.sec.securities import refresh_securities
from hedgefund.collectors.sec.xbrl import fetch_observations
from hedgefund.collectors.sec.yearly import yearly_results
from hedgefund.collectors.trends.signals import find_trends
from hedgefund.collectors.trends.source import collect_trends
from hedgefund.creators.attention import (
    call_fact,
    creator_lead,
    crowding_fact,
    crowding_warnings,
)
from hedgefund.db.big_funds import BigFundRepository
from hedgefund.db.calendar import EarningsCalendarRepository
from hedgefund.db.company_figures import CompanyFiguresRepository
from hedgefund.db.congress import CongressRepository
from hedgefund.db.creators import CreatorCall, CreatorCallRepository
from hedgefund.db.dividends import DividendRepository
from hedgefund.db.facts import FactRepository
from hedgefund.db.filings import FilingKind, FilingRepository, InsiderReportRepository
from hedgefund.db.listings import ListingRepository
from hedgefund.db.prices import PriceRepository, PriceSummary
from hedgefund.db.research import ResearchRepository
from hedgefund.db.securities import SecurityRepository
from hedgefund.db.trends import TrendRepository
from hedgefund.domain.checkups import Subject
from hedgefund.domain.portfolio import AssetKind
from hedgefund.domain.research import Fact
from hedgefund.pipeline.company_figures import (
    RefreshPlan,
    refresh_figures,
    stored_fundamentals,
)
from hedgefund.pipeline.order_desk import LISTING_AGE, SECTOR_AGE, MarketView
from hedgefund.pipeline.run_log import Finished
from hedgefund.pipeline.sources import Sources
from hedgefund.screener.facts import measure_facts, price_facts
from hedgefund.screener.models import Candidate, Lead, ScreenConfig
from hedgefund.screener.screen import screen, typical_price
from hedgefund.screener.technicals import LOOKBACK, technicals
from hedgefund.screener.valuation import typical_price_fact, valuation, valuation_facts

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CollectionPlan:
    """How much one run collects. Judgements that balance cost against coverage."""

    price_history: timedelta = timedelta(days=400)
    """A little more than the 253 trading days that momentum needs."""
    index_symbol: str = "VOO"
    """A fund of the whole market, which each share is compared with."""
    min_market_symbols: int = 5000
    filing_lookback: timedelta = timedelta(days=45)
    creator_lookback: timedelta = timedelta(days=14)
    figures: RefreshPlan = field(default_factory=RefreshPlan)
    screen: ScreenConfig = field(default_factory=ScreenConfig)
    clusters: ClusterRule = field(default_factory=ClusterRule)
    max_companies: int = 5
    lead_places: int = 2
    """Places kept for names that trends or creators brought up."""
    study_again_after: timedelta = timedelta(days=21)


class NoRecordsError(RuntimeError):
    """No source of public records could be read."""


class NothingToScreenError(RuntimeError):
    """No stock has both a price and a known type."""


@dataclass(frozen=True)
class Trends:
    facts: tuple[Fact, ...] = ()
    leads: tuple[Lead, ...] = ()


class Collector:
    """Each method is one step of a run and says in a few words what it did."""

    def __init__(
        self, connection: sqlite3.Connection, clock: Clock, sources: Sources, plan: CollectionPlan
    ) -> None:
        self._clock = clock
        self._sources = sources
        self._plan = plan
        self._prices = PriceRepository(connection)
        self._dividends = DividendRepository(connection)
        self._listings = ListingRepository(connection, min_size=plan.min_market_symbols)
        self._directory = MarketView.stored(connection, clock).directory
        self._figures = CompanyFiguresRepository(connection)
        self._securities = SecurityRepository(connection)
        self._facts = FactRepository(connection)
        self._insiders = InsiderReportRepository(connection)
        self._trends = TrendRepository(connection)
        self._calendar = EarningsCalendarRepository(connection)
        self._creators = CreatorCallRepository(connection)
        self._research = ResearchRepository(connection)
        self._congress = CongressRepository(connection)
        self._big_funds = BigFundRepository(connection)
        self._record_sources: tuple[RecordSource, ...] = (
            *sources.records,
            CongressTrades(self._congress),
            BigFunds(self._big_funds),
        )
        self._scanner = FilingScanner(
            sources.sec,
            FilingRepository(connection),
            self._facts,
            {**EVENT_HANDLERS, FilingKind.INSIDER_TRADE: InsiderTradeReader(self._insiders)},
            clock,
        )

    # Market-wide data

    def prices(self) -> Finished[None]:
        backfill = PriceBackfill(
            self._sources.market,
            self._prices,
            self._clock,
            min_symbols=self._plan.min_market_symbols,
        )
        start = last_final_day(self._clock.now()) - self._plan.price_history
        # Never later than the first run, or splits of long-held shares would be forgotten.
        first = self._prices.earliest_day() or start
        report = backfill.run(min(start, first))
        return Finished(None, f"{len(report.stored)} new days, {len(report.pending)} not ready")

    def dividends(self, symbols: Collection[str]) -> Finished[None]:
        since = self._clock.now().date() - self._plan.price_history
        found = self._sources.market.fetch_dividends(symbols, since)
        self._dividends.replace(symbols, since, found)
        return Finished(None, f"{len(found)} for {len(symbols)} symbols")

    def listings(self) -> Finished[None]:
        """Refresh the list well before it expires, so one failure does no harm."""
        retrieved = self._listings.retrieved_at()
        if retrieved is not None and self._clock.now() - retrieved < LISTING_AGE / 3:
            return Finished(None, "still fresh")
        found = self._sources.market.fetch_listings()
        self._listings.replace(found, self._clock.now())
        return Finished(None, f"{len(found)} securities")

    def companies(self) -> Finished[CompanyDirectory]:
        return Finished(fetch_company_directory(self._sources.sec), "list of SEC companies")

    def stocks(self) -> Finished[tuple[PriceSummary, ...]]:
        """Price summaries of plain shares, most traded first. Funds are not picks."""
        day = self._prices.latest_open_day()
        summaries = () if day is None else self._prices.summarize(day)
        profiles = self._directory.profiles([summary.symbol for summary in summaries])
        stocks = [
            summary
            for summary in summaries
            if (profile := profiles.get(summary.symbol)) and profile.kind is AssetKind.STOCK
        ]
        if not stocks:
            raise NothingToScreenError("no stock has both a price and a known type")
        stocks.sort(key=lambda summary: summary.average_dollar_volume, reverse=True)
        return Finished(tuple(stocks), f"{len(stocks)} stocks on {day}")

    def figures(
        self, stocks: Sequence[PriceSummary], companies: CompanyDirectory
    ) -> Finished[None]:
        config = self._plan.screen
        tradable = [
            stock.symbol
            for stock in stocks
            if stock.close >= config.min_price
            and stock.average_dollar_volume >= config.min_average_dollar_volume
        ]
        report = refresh_figures(
            self._sources.sec,
            companies,
            self._figures,
            tradable,
            self._clock,
            plan=self._plan.figures,
        )
        return Finished(
            None,
            f"{report.refreshed} companies refreshed, {report.unusable} without usable "
            f"figures, {report.waiting} waiting for a later run",
        )

    def trends(self) -> Finished[Trends]:
        report = collect_trends(self._sources.trends, self._trends)
        today = self._clock.now().date()
        results = find_trends(self._trends, self._sources.products, today=today)
        trends = Trends(
            facts=tuple(fact for result in results for fact in result.facts),
            leads=tuple(result.lead for result in results if result.lead is not None),
        )
        return Finished(
            trends,
            f"{report.stored} saved, {len(report.failures)} failed, {len(trends.leads)} leads",
        )

    def calendar(self) -> Finished[None]:
        if self._sources.calendar is None:
            return Finished(None, "skipped, because no key is set")
        added = collect_calendar(self._sources.calendar, self._calendar, self._clock)
        return Finished(None, "saved" if added else "already saved today")

    # Choosing what to study

    def shortlist(
        self,
        stocks: Sequence[PriceSummary],
        companies: CompanyDirectory,
        trend_leads: Iterable[Lead],
        held: Collection[str],
    ) -> Finished[tuple[Company, ...]]:
        """Pick the best names not held and not studied recently."""
        now = self._clock.now()
        creator_leads = (creator_lead(call) for call in self._creator_calls())
        result = screen(
            stocks,
            stored_fundamentals(self._figures),
            known_by=now,
            leads=[*trend_leads, *(lead for lead in creator_leads if lead is not None)],
            config=self._plan.screen,
        )
        skip = self._research.symbols_studied_since(now - self._plan.study_again_after) | set(held)
        fresh = [
            (candidate, company)
            for candidate in result.candidates
            if candidate.symbol not in skip
            and (company := companies.find(candidate.symbol)) is not None
        ]
        chosen = _choose(fresh, self._plan)
        names = ", ".join(company.symbol for company in chosen) or "nothing new"
        return Finished(chosen, f"{len(result.candidates)} ranked, studying {names}")

    # Company research

    def sectors(self, symbols: Collection[str], companies: CompanyDirectory) -> Finished[None]:
        """Refresh what each company is, before the earlier answer expires."""
        report = refresh_securities(
            self._sources.sec,
            companies,
            self._securities,
            symbols,
            self._clock,
            refresh_after=SECTOR_AGE / 3,
        )
        return Finished(None, f"{len(report.updated)} updated, {len(report.failed)} failed")

    def filings(self, chosen: Sequence[Company]) -> Finished[None]:
        """Read recent filings, and the sector and listing of each company."""
        companies = CompanyDirectory((item.symbol, item.cik, item.name) for item in chosen)
        self.sectors([item.symbol for item in chosen], companies)
        today = market_date(self._clock.now())
        found = self._scanner.discover(chosen, today - self._plan.filing_lookback, today)
        read = self._scanner.process()
        return Finished(
            None, f"{found.new_filings} new, {read.processed} read, {len(read.failed)} unreadable"
        )

    def fundamentals(
        self, chosen: Sequence[Company], stocks: Sequence[PriceSummary]
    ) -> Finished[tuple[Fact, ...]]:
        """Figures and insider buying. One unreadable company does not stop the others."""
        facts: list[Fact] = []
        failures = PageFailures()
        prices = {stock.symbol: stock for stock in stocks}
        typical = typical_price(
            stocks,
            stored_fundamentals(self._figures),
            known_by=self._clock.now(),
            config=self._plan.screen,
        )
        for company in chosen:
            now = self._clock.now()
            clusters = find_clusters(
                self._insiders.for_issuer(company.cik), self._plan.clusters, now
            )
            since = now.date() - self._plan.filing_lookback
            for cluster in clusters:
                if cluster.last_trade_on >= since:
                    facts += cluster_facts(company, cluster, now)
            try:
                observations = fetch_observations(self._sources.sec, company)
            except (SecFormatError, SourceError) as error:
                failures.skip_or_raise(error)
                _log.warning("no figures for %s: %s", company.symbol, error)
                continue
            failures.page_was_read()
            price = prices[company.symbol]
            figures = restate_shares(fundamentals_as_of(observations, now), price.splits)
            years = yearly_results(observations, now)
            for results in (figures, *years):
                facts += fundamental_facts(company, results, now)
            if self._trades_as_whole_shares(company.symbol):
                measures = valuation(figures, years, price.close)
                facts += valuation_facts(company, measures, price, now)
                if typical is not None:
                    facts.append(typical_price_fact(company.symbol, typical, price))
        return Finished(tuple(facts), f"{len(facts)} figures")

    def _trades_as_whole_shares(self, symbol: str) -> bool:
        """A depositary receipt may stand for any number of shares, so its price misleads."""
        listing = self._listings.get(symbol)
        return listing is not None and listing.type_code == "CS"

    def short_interest(self, chosen: Sequence[Company]) -> Finished[tuple[Fact, ...]]:
        report = self._sources.short_interest.collect_latest([item.symbol for item in chosen])
        return Finished(report.facts, f"settled {report.settlement}")

    def earnings_dates(self, wanted: Collection[str]) -> Finished[tuple[Fact, ...]]:
        if self._sources.calendar is None:
            return Finished((), "skipped, because no key is set")
        now, symbols = self._clock.now(), set(wanted)
        reports = [self._calendar.next_report(symbol, now) for symbol in sorted(symbols)]
        facts = [next_report_fact(report) for report in reports if report is not None]
        facts += [
            date_change_fact(change)
            for change in self._calendar.latest_changes(now)
            if change.symbol in symbols
        ]
        return Finished(tuple(facts), f"{len(facts)} dates")

    def news(self, symbols: Collection[str]) -> Finished[tuple[Fact, ...]]:
        """Recent articles. A failure for one company does not stop the others."""
        now = self._clock.now()
        facts: list[Fact] = []
        failures = PageFailures()
        unread = 0
        for symbol in symbols:
            try:
                articles = self._sources.market.fetch_news(symbol, news_since(now))
            except SourceError as error:
                failures.skip_or_raise(error)
                _log.warning("no news for %s: %s", symbol, error)
                unread += 1
                continue
            failures.page_was_read()
            facts += news_facts(symbol, articles, now)
        missing = f", {unread} companies could not be read" if unread else ""
        return Finished(tuple(facts), f"{len(facts)} recent articles{missing}")

    def economy(self) -> Finished[tuple[Fact, ...]]:
        facts = self._sources.economy.facts(self._clock.now())
        return Finished(facts, f"{len(facts)} readings")

    def congress(self) -> Finished[None]:
        """Read new reports of both chambers. One that is down does not stop the other."""
        notes, down = [], []
        for reports in self._sources.congress:
            try:
                notes.append(f"{reports.chamber}: {self._read_reports(reports)}")
            except (RecordFormatError, SourceError) as error:
                _log.warning("no new reports of the %s: %s", reports.chamber, error)
                down.append(f"no answer about the {reports.chamber}")
        if down and not notes:
            raise NoRecordsError("; ".join(down))
        return Finished(None, "; ".join([*notes, *down]))

    def _read_reports(self, reports: ChamberReports) -> str:
        """Each is read once, even if it is unreadable."""
        today = self._clock.now().date()
        known = self._congress.read_reports()
        listed = reports.published(today - CONGRESS_LOOKBACK, today)
        new = [report for report in listed if report.id not in known]
        failures = PageFailures()
        read = unreadable = 0
        for report in new:
            try:
                trades = reports.trades(report)
            except RecordFormatError as error:
                _log.warning("cannot read report %s: %s", report.id, error)
                trades = ()
                unreadable += 1
            except SourceError as error:
                failures.skip_or_raise(error)
                continue
            failures.page_was_read()
            self._congress.add(report, trades)
            read += 1
        return f"{read} of {len(new)} new reports read, {unreadable} unreadable"

    def big_funds(self) -> Finished[None]:
        """Compare the newest quarter with the one before. New files come four times a year."""
        stored = self._big_funds.quarter()
        if stored is not None and stored.file == newest_file(self._sources.sec):
            return Finished(None, f"nothing newer than {stored.day}")
        quarter, holders = count_holders(self._sources.sec)
        self._big_funds.replace(quarter, holders)
        return Finished(None, f"{quarter.investors} investors in {len(holders)} shares")

    def records(
        self, companies: Collection[Subject], wanted_by: RoleDefinition | None = None
    ) -> Finished[tuple[Fact, ...]]:
        """What is published about each company. A source that is down does not stop the others.

        Sources that `wanted_by` never reads are not asked.
        """
        sources = [
            source
            for source in self._record_sources
            if wanted_by is None or source.name in wanted_by.sources
        ]
        wanted = [item for item in companies if not item.is_fund and brand(item.name)]
        facts: list[Fact] = []
        down: list[str] = []
        for source in sources:
            try:
                facts += self._records_from(source, wanted)
            except (QuotesError, RecordFormatError, SecFormatError, SourceError) as error:
                _log.warning("no more %s in this run: %s", source.name, error)
                down.append(source.name)
        if down and len(down) == len([item for item in sources if item in self._sources.records]):
            raise NoRecordsError(f"no answer about {', '.join(down)}")
        missing = f"; no answer about {', '.join(down)}" if down else ""
        return Finished(tuple(facts), f"{len(facts)} records{missing}")

    def _records_from(self, source: RecordSource, companies: Iterable[Subject]) -> Iterable[Fact]:
        """Facts as they arrive, so that those read before a failure are kept."""
        for company in companies:
            now = self._clock.now()
            yield from record_facts(source.name, company, source.records(company, now), now)

    def attention(
        self, chosen: Sequence[Company], stocks: Sequence[PriceSummary]
    ) -> Finished[tuple[Fact, ...]]:
        """Prices and creator calls, which give context and never count as evidence."""
        now, symbols = self._clock.now(), {item.symbol for item in chosen}
        calls = self._creator_calls()
        studied = [stock for stock in stocks if stock.symbol in symbols]
        facts = [
            *price_facts(studied, retrieved_at=now),
            *(fact for stock in studied for fact in self._technicals(stock, now)),
            *(call_fact(call) for call in calls if call.symbol in symbols),
            *(
                crowding_fact(warning)
                for warning in crowding_warnings(calls, now)
                if warning.symbol in symbols
            ),
        ]
        return Finished(tuple(facts), f"{len(facts)} facts")

    def movements(self, symbols: Collection[str]) -> Finished[tuple[Fact, ...]]:
        """Prices of anything traded in the US, funds included."""
        now, day = self._clock.now(), self._prices.latest_open_day()
        summaries = () if day is None else self._prices.summarize(day)
        found = [summary for summary in summaries if summary.symbol in symbols]
        facts = [
            *price_facts(found, retrieved_at=now),
            *(fact for summary in found for fact in self._technicals(summary, now)),
        ]
        return Finished(tuple(facts), f"{len(found)} of {len(symbols)} have a price")

    def subjects(self, symbols: Collection[str]) -> tuple[Subject, ...]:
        """What an agent may know about each holding: what it is, and nothing else."""
        listings = [self._listings.get(symbol) for symbol in sorted(symbols)]
        return tuple(
            Subject(symbol=item.symbol, name=item.company_name, is_fund=item.type_code == "ETF")
            for item in listings
            if item is not None
        )

    def known_before(self, symbol: str, moment: datetime) -> frozenset[str]:
        """The ids of every fact that was already stored at that moment."""
        return frozenset(fact.id for fact in self._facts.for_symbol(symbol, known_by=moment))

    def _technicals(self, stock: PriceSummary, now: datetime) -> tuple[Fact, ...]:
        start, end = stock.as_of - LOOKBACK, stock.as_of
        measures = technicals(
            self._prices.trading(stock.symbol, start, end),
            self._prices.closes(self._plan.index_symbol, start, end),
            self._plan.index_symbol,
        )
        return measure_facts(stock.symbol, end, measures, retrieved_at=now)

    def file_away(
        self, wanted: Collection[str], todays: Iterable[Fact]
    ) -> Finished[dict[str, tuple[Fact, ...]]]:
        """Store today's facts and return what is known about each company.

        Only filed events are taken from earlier runs. An old price or player count
        beside today's would only confuse the agents. A fact without a symbol, such as
        an interest rate, belongs to every company.
        """
        symbols = set(wanted)
        current = [fact for fact in todays if fact.symbol is None or fact.symbol in symbols]
        self._facts.add_many(current)
        now = self._clock.now()
        found: dict[str, tuple[Fact, ...]] = {}
        for symbol in sorted(symbols):
            events = [
                fact
                for fact in self._facts.for_symbol(symbol, known_by=now)
                if fact.metric.startswith("sec.")
                and now - fact.published_at <= self._plan.filing_lookback
            ]
            found[symbol] = (*events, *(fact for fact in current if fact.symbol in {None, symbol}))
        return Finished(found, f"{sum(map(len, found.values()))} facts")

    def _creator_calls(self) -> tuple[CreatorCall, ...]:
        today = self._clock.now().date()
        return self._creators.said_between(today - self._plan.creator_lookback, today)


def _choose(
    fresh: Sequence[tuple[Candidate, Company]], plan: CollectionPlan
) -> tuple[Company, ...]:
    """Keep places for the best leads, then fill up by rank."""
    leads = [company for candidate, company in fresh if candidate.lead_reasons]
    held_places = leads[: min(plan.lead_places, plan.max_companies)]
    others = [company for _, company in fresh if company not in held_places]
    chosen = {*held_places, *others[: plan.max_companies - len(held_places)]}
    return tuple(company for _, company in fresh if company in chosen)
