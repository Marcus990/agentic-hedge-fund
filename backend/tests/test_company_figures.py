import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.client import public_at
from hedgefund.collectors.sec.companies import Company, CompanyDirectory
from hedgefund.collectors.sec.xbrl import Observation, Period, company_facts_url
from hedgefund.db.company_figures import CompanyFiguresRepository
from hedgefund.pipeline.company_figures import (
    FiguresReport,
    RefreshPlan,
    refresh_figures,
    stored_fundamentals,
    to_fundamentals,
)
from hedgefund.screener.models import ShareCount
from sec_support import ACME, FakeEdgar, edgar_client

WIDGET = Company(symbol="WDG", cik=99, name="Widget")
YEAR_END, FILED = date(2025, 9, 30), date(2025, 11, 14)
PRIOR_YEAR_END, PRIOR_FILED = date(2024, 9, 30), date(2024, 11, 14)
KNOWN_BY = datetime(2026, 1, 5, 14, tzinfo=UTC)
MONTH = timedelta(days=30)


def balance(tag: str, value: int, end: date = YEAR_END, filed: date = FILED) -> Observation:
    return Observation(tag, Period(end, end), Decimal(value), filed)


def annual(tag: str, value: int, end: date = YEAR_END, filed: date = FILED) -> Observation:
    start = date(end.year - 1, 10, 1)
    return Observation(tag, Period(start, end), Decimal(value), filed)


SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"


def test_figures_are_translated_with_their_dates() -> None:
    found = to_fundamentals(
        "ACME",
        [
            balance("Assets", 900, PRIOR_YEAR_END, PRIOR_FILED),
            annual(SHARES, 50, PRIOR_YEAR_END, PRIOR_FILED),
            balance("Assets", 1000),
            balance("DebtLongtermAndShorttermCombinedAmount", 200),
            annual("OperatingIncomeLoss", 80),
            annual("NetIncomeLoss", -5),
            annual(SHARES, 55),
        ],
        KNOWN_BY,
    )
    assert found is not None
    assert (found.period_end, found.published_at) == (YEAR_END, public_at(FILED))
    assert (found.total_assets, found.total_debt) == (1000, 200)
    assert (found.operating_income, found.net_income) == (80, -5)
    assert found.shares == ShareCount(count=Decimal(55), as_of=FILED)
    assert found.prior_shares == ShareCount(count=Decimal(50), as_of=PRIOR_FILED)


def test_what_is_missing_or_impossible_stays_unknown() -> None:
    found = to_fundamentals(
        "ACME",
        [
            balance("Assets", 1000),
            balance("DebtLongtermAndShorttermCombinedAmount", -1),
            annual(SHARES, 0),
        ],
        KNOWN_BY,
    )
    assert found is not None
    assert (found.total_debt, found.shares, found.prior_shares) == (None, None, None)
    assert found.operating_income is None


def test_no_public_balance_sheet_means_no_figures() -> None:
    assert to_fundamentals("ACME", [], KNOWN_BY) is None
    before = datetime(2025, 11, 1, tzinfo=UTC)
    assert to_fundamentals("ACME", [balance("Assets", 1000)], before) is None


def facts_page(cik: int, assets: int = 1000) -> dict[str, object]:
    entry = {"end": "2025-09-30", "val": assets, "form": "10-K", "filed": "2025-11-14"}
    entry |= {"accn": "0000001234-25-000001", "fy": 2025, "fp": "FY"}
    concept = {"label": "Assets", "description": None, "units": {"USD": [entry]}}
    return {"cik": cik, "entityName": "Synthetic", "facts": {"us-gaap": {"Assets": concept}}}


def directory(*companies: Company) -> CompanyDirectory:
    return CompanyDirectory((item.symbol, item.cik, item.name) for item in companies)


class MovableClock:
    def __init__(self, now: datetime) -> None:
        self.time = now

    def now(self) -> datetime:
        return self.time


class Harness:
    def __init__(self, database: sqlite3.Connection) -> None:
        self.repository = CompanyFiguresRepository(database)
        self.clock = MovableClock(KNOWN_BY)
        self.companies = directory(ACME, WIDGET)
        self.edgar = FakeEdgar(
            {
                company_facts_url(ACME): facts_page(ACME.cik),
                company_facts_url(WIDGET): facts_page(WIDGET.cik),
            }
        )

    def refresh(self, *symbols: str, limit: int = 10) -> FiguresReport:
        self.edgar.requests.clear()
        plan = RefreshPlan(max_companies=limit, max_age=MONTH)
        with edgar_client(self.edgar) as client:
            return refresh_figures(
                client, self.companies, self.repository, symbols, self.clock, plan=plan
            )

    @property
    def assets(self) -> dict[str, Decimal | None]:
        return {item.symbol: item.total_assets for item in stored_fundamentals(self.repository)}


@pytest.fixture
def harness(database: sqlite3.Connection) -> Harness:
    return Harness(database)


def test_each_run_does_a_limited_number_and_missing_companies_come_first(
    harness: Harness,
) -> None:
    assert harness.refresh("ACME", "WDG", "NOTSEC", limit=1) == FiguresReport(1, 0, 1)
    assert harness.assets == {"ACME": 1000}
    harness.clock.time += MONTH + timedelta(days=1)
    assert harness.refresh("ACME", "WDG", limit=1) == FiguresReport(1, 0, 1)
    assert harness.edgar.urls == [company_facts_url(WIDGET)]


def test_fresh_figures_are_not_requested_again(harness: Harness) -> None:
    harness.refresh("ACME")
    harness.clock.time += MONTH
    assert harness.refresh("ACME") == FiguresReport(0, 0, 0)
    assert harness.edgar.urls == []


@pytest.mark.parametrize("page", [None, {"cik": 1}], ids=["not found", "malformed"])
def test_unusable_company_is_remembered_and_does_not_stop_others(
    harness: Harness, page: object
) -> None:
    harness.edgar.pages[company_facts_url(ACME)] = page
    assert harness.refresh("ACME", "WDG") == FiguresReport(2, 1, 0)
    assert harness.assets == {"WDG": 1000}
    assert harness.refresh("ACME") == FiguresReport(0, 0, 0)


def test_a_company_that_becomes_unreadable_keeps_its_figures(harness: Harness) -> None:
    harness.refresh("ACME")
    harness.edgar.pages[company_facts_url(ACME)] = {"cik": 1}
    harness.clock.time += 2 * MONTH
    assert harness.refresh("ACME") == FiguresReport(1, 1, 0)
    assert harness.assets == {"ACME": 1000}


def test_a_symbol_that_moved_never_keeps_the_old_companys_figures(harness: Harness) -> None:
    harness.refresh("ACME")
    harness.companies = directory(Company(symbol="ACME", cik=77, name="New Acme"))
    assert harness.refresh("ACME") == FiguresReport(1, 1, 0)
    assert harness.assets == {}


def test_a_block_stops_the_refresh_but_keeps_finished_work(harness: Harness) -> None:
    harness.edgar.pages[company_facts_url(WIDGET)] = httpx.Response(403)
    with pytest.raises(SourceError, match="403"):
        harness.refresh("ACME", "WDG")
    assert harness.assets == {"ACME": 1000}


def test_a_page_the_sec_cannot_serve_is_skipped_and_due_the_next_day(harness: Harness) -> None:
    harness.edgar.pages[company_facts_url(ACME)] = httpx.Response(500)
    assert harness.refresh("ACME", "WDG") == FiguresReport(2, 1, 0)
    assert harness.assets == {"WDG": 1000}
    assert harness.refresh("ACME") == FiguresReport(0, 0, 0)
    harness.edgar.pages[company_facts_url(ACME)] = facts_page(ACME.cik)
    harness.clock.time += timedelta(days=1, seconds=1)
    assert harness.refresh("ACME", "WDG") == FiguresReport(1, 0, 0)
    assert harness.assets == {"ACME": 1000, "WDG": 1000}
