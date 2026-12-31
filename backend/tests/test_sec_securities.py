import sqlite3
from datetime import datetime, timedelta
from itertools import pairwise

import httpx
import pytest

from hedgefund.broker.base import SecurityDirectory
from hedgefund.broker.market import SecurityProfile
from hedgefund.broker.sec_directory import SecSecurityDirectory
from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.companies import CompanyDirectory
from hedgefund.collectors.sec.events import submissions_url
from hedgefund.collectors.sec.sectors import SIC_RANGES, Sector, sector_for
from hedgefund.collectors.sec.securities import Refresh, refresh_securities
from hedgefund.db.securities import SecurityRecord, SecurityRepository
from sec_support import ACME, FakeEdgar, edgar_client

URL = submissions_url(ACME.cik)
COMPANIES = CompanyDirectory(
    [("ACME", ACME.cik, "Acme"), ("ACME-B", ACME.cik, "Acme"), ("WDG", 99, "Widget")]
)
WEEK, MONTH = timedelta(days=7), timedelta(days=30)


class MovableClock:
    def __init__(self, now: datetime) -> None:
        self.time = now

    def now(self) -> datetime:
        return self.time


class Harness:
    def __init__(self, database: sqlite3.Connection, now: datetime) -> None:
        self.edgar = FakeEdgar({URL: entity()})
        self.repository = SecurityRepository(database)
        self.clock = MovableClock(now)

    def refresh(self, *symbols: str) -> Refresh:
        with edgar_client(self.edgar) as client:
            return refresh_securities(
                client, COMPANIES, self.repository, symbols, self.clock, refresh_after=WEEK
            )

    def profile(self, symbol: str = "ACME") -> SecurityProfile | None:
        directory: SecurityDirectory = SecSecurityDirectory(
            self.repository, self.clock, max_age=MONTH
        )
        return directory.profiles([symbol]).get(symbol)


@pytest.fixture
def harness(database: sqlite3.Connection, now: datetime) -> Harness:
    return Harness(database, now)


def entity(**changes: object) -> dict[str, object]:
    values: dict[str, object] = {
        "cik": "0000001234",
        "entityType": "operating",
        "sic": "2834",
        "sicDescription": "Pharmaceutical Preparations",
        "name": "Acme Corp",
        "tickers": ["ACME", "ACME-B"],
        "exchanges": ["NYSE", "OTC"],
        "filings": {},
    }
    return values | changes


def test_ranges_are_ordered_and_do_not_overlap() -> None:
    assert all(first <= last for first, last, _ in SIC_RANGES)
    assert all(before[1] < after[0] for before, after in pairwise(SIC_RANGES))
    assert {sector for _, _, sector in SIC_RANGES} == set(Sector)


@pytest.mark.parametrize(
    ("sic", "sector"),
    [
        (100, Sector.CONSUMER_STAPLES),
        (299, Sector.CONSUMER_STAPLES),
        (300, None),
        (2834, Sector.HEALTH_CARE),
        (3533, Sector.ENERGY),
        (3674, Sector.TECHNOLOGY),
        (4911, Sector.UTILITIES),
        (6021, Sector.FINANCIALS),
        (6324, Sector.HEALTH_CARE),
        (6798, Sector.REAL_ESTATE),
        (6221, None),
        (6770, None),
        (7389, None),
        (9995, None),
        (None, None),
    ],
)
def test_codes_map_to_a_sector_or_stay_unknown(sic: int | None, sector: Sector | None) -> None:
    assert sector_for(sic) is sector


def test_profile_gives_sector_and_listing_but_never_a_kind(harness: Harness) -> None:
    assert harness.profile() is None
    assert harness.refresh("ACME") == Refresh(("ACME",), (), ())
    assert harness.profile() == SecurityProfile(
        symbol="ACME", kind=None, us_listed=True, sector="Health Care"
    )


def test_each_share_class_has_its_own_listing(harness: Harness) -> None:
    harness.refresh("ACME", "ACME.B")
    profile = harness.profile("ACME.B")
    assert profile is not None
    assert (profile.us_listed, profile.sector) == (False, "Health Care")


@pytest.mark.parametrize(
    ("changes", "listed", "sector"),
    [
        ({"exchanges": ["Nasdaq", None]}, True, "Health Care"),
        ({"exchanges": ["CBOE", None]}, True, "Health Care"),
        ({"exchanges": [None, None]}, None, "Health Care"),
        ({"exchanges": ["", ""]}, None, "Health Care"),
        ({"exchanges": ["Toronto", None]}, None, "Health Care"),
        ({"tickers": ["ACME", "ACME"]}, None, "Health Care"),
        ({"tickers": [], "exchanges": []}, None, "Health Care"),
        ({"sic": ""}, True, None),
        ({"sic": None}, True, None),
        ({"sic": "6221"}, True, None),
    ],
)
def test_what_the_sec_does_not_say_stays_unknown(
    harness: Harness, changes: dict[str, object], listed: bool | None, sector: str | None
) -> None:
    harness.edgar.pages[URL] = entity(**changes)
    harness.refresh("ACME")
    profile = harness.profile()
    assert profile is not None
    assert (profile.us_listed, profile.sector) == (listed, sector)


def test_fresh_records_are_not_requested_again(harness: Harness, now: datetime) -> None:
    harness.refresh("ACME", "ACME")
    harness.clock.time = now + WEEK - timedelta(seconds=1)
    assert harness.refresh("ACME") == Refresh((), (), ())
    assert len(harness.edgar.requests) == 1
    harness.clock.time = now + WEEK
    assert harness.refresh("ACME").updated == ("ACME",)
    record = harness.repository.get("ACME")
    assert record is not None
    assert record.retrieved_at == now + WEEK


def test_old_and_future_records_are_unknown(harness: Harness, now: datetime) -> None:
    harness.refresh("ACME")
    harness.clock.time = now + MONTH
    assert harness.profile() is not None
    harness.clock.time = now + MONTH + timedelta(seconds=1)
    assert harness.profile() is None
    harness.clock.time = now - timedelta(seconds=1)
    assert harness.profile() is None


def test_symbol_the_sec_no_longer_lists_is_forgotten(harness: Harness, now: datetime) -> None:
    harness.repository.save(SecurityRecord(symbol="GONE", cik=5, exchange="NYSE", retrieved_at=now))
    assert harness.refresh("GONE") == Refresh((), ("GONE",), ())
    assert harness.profile("GONE") is None


def test_symbol_that_moved_to_another_company_is_updated_at_once(
    harness: Harness, now: datetime
) -> None:
    harness.repository.save(SecurityRecord(symbol="ACME", cik=5, sic=6021, retrieved_at=now))
    harness.refresh("ACME")
    profile = harness.profile()
    assert profile is not None
    assert profile.sector == "Health Care"


def test_previous_owner_of_a_symbol_is_forgotten_even_if_the_new_one_is_unreadable(
    harness: Harness, now: datetime
) -> None:
    harness.repository.save(SecurityRecord(symbol="ACME", cik=5, sic=6021, retrieved_at=now))
    harness.edgar.pages[URL] = None
    assert harness.refresh("ACME").failed == ("ACME",)
    assert harness.profile() is None


@pytest.mark.parametrize(
    "page",
    [
        None,
        [],
        entity(cik="99"),
        entity(exchanges=["NYSE"]),
        entity(sic="drugs"),
        entity(tickers="ACME"),
    ],
)
def test_unreadable_company_keeps_its_record_and_does_not_stop_others(
    harness: Harness, now: datetime, page: object
) -> None:
    harness.refresh("ACME")
    harness.edgar.pages |= {
        URL: page,
        submissions_url(99): entity(cik="99", tickers=["WDG"], exchanges=["NYSE"]),
    }
    harness.clock.time = now + WEEK
    assert harness.refresh("ACME", "WDG") == Refresh(("WDG",), (), ("ACME",))
    record = harness.repository.get("ACME")
    assert record is not None
    assert record.retrieved_at == now


def test_a_block_stops_the_refresh(harness: Harness) -> None:
    harness.edgar.pages[URL] = httpx.Response(403)
    with pytest.raises(SourceError, match="403"):
        harness.refresh("ACME")


def test_a_profile_the_sec_cannot_serve_does_not_stop_others(harness: Harness) -> None:
    harness.edgar.pages[submissions_url(99)] = httpx.Response(500)
    assert harness.refresh("WDG", "ACME") == Refresh(("ACME",), (), ("WDG",))
