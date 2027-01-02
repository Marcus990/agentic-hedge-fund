import sqlite3
from collections.abc import Mapping
from datetime import UTC, date, datetime

import httpx
import pytest

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.client import SecClient, SecFormatError, public_at
from hedgefund.collectors.sec.companies import Company
from hedgefund.collectors.sec.events import EVENT_HANDLERS, document_url, submissions_url
from hedgefund.collectors.sec.index import index_url
from hedgefund.collectors.sec.scanner import Discovery, FilingScanner, Processing
from hedgefund.db.facts import FactRepository
from hedgefund.db.filings import FilingKind, FilingRepository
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

FRIDAY, MONDAY, TUESDAY = date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6)
LISTING_URL = "https://www.sec.gov/Archives/edgar/daily-index/2026/QTR1/index.json"
NOW = datetime(2026, 1, 7, 12, tzinfo=UTC)
CLASS_B = Company(symbol="ACME.B", cik=ACME.cik, name="Acme Corp")


class FixedClock:
    def now(self) -> datetime:
        return NOW


class Harness:
    """A scanner over a fake EDGAR, unless changed.

    It lists Monday's index only, and its announcements say nothing beyond their items.
    """

    def __init__(self, database: sqlite3.Connection, pages: Mapping[str, object]) -> None:
        silent = {submission_url(number): submission(document("8-K", "")) for number in (1, 2, 3)}
        listing = {LISTING_URL: listing_page("master.20260105.idx")}
        self.edgar = FakeEdgar({**listing, **silent, **pages})
        self.filings = FilingRepository(database)
        self.facts = FactRepository(database)

    def discover(
        self, *companies: Company, since: date = MONDAY, until: date = MONDAY
    ) -> Discovery:
        with edgar_client(self.edgar) as client:
            return self._scanner(client).discover(companies or (ACME,), since, until)

    def process(self) -> Processing:
        with edgar_client(self.edgar) as client:
            return self._scanner(client).process()

    def texts(self, symbol: str = "ACME") -> set[str | None]:
        return {fact.text for fact in self.facts.for_symbol(symbol, known_by=NOW)}

    def _scanner(self, client: SecClient) -> FilingScanner:
        return FilingScanner(client, self.filings, self.facts, EVENT_HANDLERS, FixedClock())


def submissions(items: Mapping[int, str]) -> dict[str, object]:
    recent = {"accessionNumber": [accession(n) for n in items], "items": list(items.values())}
    return {"cik": str(ACME.cik), "filings": {"recent": recent, "files": []}}


def header(subject: int, filer: int = 77) -> str:
    return (
        "<SEC-DOCUMENT>sample.txt : 20260105\n<SEC-HEADER>sample.hdr.sgml : 20260105\n"
        "CONFORMED SUBMISSION TYPE:\tSCHEDULE 13D\nGROUP MEMBERS:\t\tJANE EXAMPLE\n\n"
        "SUBJECT COMPANY:\t\n\n\tCOMPANY DATA:\t\n"
        f"\t\tCOMPANY CONFORMED NAME:\t\t\tSUBJECT INC\n"
        f"\t\tCENTRAL INDEX KEY:\t\t\t{subject:010d}\n\n"
        "FILED BY:\t\t\n\n\tCOMPANY DATA:\t\n"
        f"\t\tCOMPANY CONFORMED NAME:\t\t\tACTIVIST LP\n\t\tCENTRAL INDEX KEY:\t\t\t{filer:010d}\n"
        "</SEC-HEADER>\n<DOCUMENT>body"
    )


def test_a_day_is_searched_once_per_company(database: sqlite3.Connection) -> None:
    page = index_page(index_row("8-K", 1), index_row("8-K", 1), index_row("10-Q", 2, cik=99))
    harness = Harness(database, {index_url(MONDAY): page})
    assert harness.discover() == Discovery(1, ())
    requests = len(harness.edgar.urls)
    assert harness.discover() == Discovery(0, ())
    assert len(harness.edgar.urls) == requests
    other = Company(symbol="OTHR", cik=99, name="Other Inc")
    assert harness.discover(ACME, other) == Discovery(1, ())


def test_days_without_an_index_are_reported_and_retried(database: sqlite3.Connection) -> None:
    harness = Harness(database, {index_url(MONDAY): index_page()})
    assert harness.discover(since=FRIDAY, until=TUESDAY) == Discovery(0, (FRIDAY, TUESDAY))
    harness.edgar.pages[LISTING_URL] = listing_page("master.20260105.idx", "master.20260106.idx")
    harness.edgar.pages[index_url(TUESDAY)] = index_page(index_row("8-K", 1))
    assert harness.discover(since=MONDAY, until=TUESDAY) == Discovery(1, ())


def test_quarter_without_a_folder_has_no_indexes(database: sqlite3.Connection) -> None:
    harness = Harness(database, {})
    del harness.edgar.pages[LISTING_URL]
    assert harness.discover() == Discovery(0, (MONDAY,))


def test_blocked_listing_is_not_mistaken_for_a_holiday(database: sqlite3.Connection) -> None:
    harness = Harness(database, {LISTING_URL: httpx.Response(403)})
    with pytest.raises(SourceError, match="403"):
        harness.discover()


def test_unreadable_index_leaves_the_day_unsearched(database: sqlite3.Connection) -> None:
    harness = Harness(database, {index_url(MONDAY): "garbage"})
    with pytest.raises(SecFormatError):
        harness.discover()
    harness.edgar.pages[index_url(MONDAY)] = index_page(index_row("8-K", 1))
    assert harness.discover().new_filings == 1


def test_backwards_range_is_rejected(database: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="since"):
        Harness(database, {}).discover(since=TUESDAY, until=MONDAY)


def test_events_and_reports_become_facts_once(database: sqlite3.Connection) -> None:
    harness = Harness(
        database,
        {
            index_url(MONDAY): index_page(index_row("8-K", 1), index_row("10-Q", 2)),
            submissions_url(ACME.cik): submissions({1: "2.02,9.01", 9: ""}),
        },
    )
    harness.discover(ACME, CLASS_B)
    assert harness.process() == Processing(4, ())
    expected = {
        "8-K item 2.02: Results of Operations and Financial Condition",
        "8-K item 9.01: Financial Statements and Exhibits",
        "10-Q filed",
    }
    assert harness.texts("ACME") == harness.texts("ACME.B") == expected
    fact = harness.facts.get(f"sec:{accession(1)}:ACME:sec.8k.item_2.02")
    assert fact is not None
    assert fact.published_at == public_at(MONDAY)
    assert harness.process() == Processing(0, ())


def test_unknown_item_code_is_kept(database: sqlite3.Connection) -> None:
    harness = Harness(
        database,
        {
            index_url(MONDAY): index_page(index_row("8-K/A", 1)),
            submissions_url(ACME.cik): submissions({1: "1.99"}),
        },
    )
    harness.discover()
    harness.process()
    assert harness.texts() == {"8-K/A item 1.99: title not known"}


def test_the_words_of_an_announcement_become_facts(database: sqlite3.Connection) -> None:
    form = document("8-K", "<p>Item 1.01 A Material Agreement</p><p>Acme sold its mill.</p>")
    release = document("EX-99.1", "<p>Acme sells its mill for $5 million</p>")
    harness = Harness(
        database,
        {
            index_url(MONDAY): index_page(index_row("8-K", 1)),
            submissions_url(ACME.cik): submissions({1: "1.01"}),
            submission_url(1): submission(form, release),
        },
    )
    harness.discover()
    assert harness.process() == Processing(1, ())
    found = harness.facts.for_symbol("ACME", known_by=NOW)
    assert {fact.metric: fact.text for fact in found} == {
        "sec.8k.item_1.01": "8-K item 1.01: Entry into a Material Definitive Agreement",
        "sec.8k.text.item_1.01.1": "A Material Agreement\nAcme sold its mill.",
        "sec.8k.text.ex-99.1.1": "Acme sells its mill for $5 million",
    }
    assert {fact.source_url for fact in found} == {submission_url(1)}


def test_an_announcement_without_documents_is_tried_again(database: sqlite3.Connection) -> None:
    harness = Harness(
        database,
        {
            index_url(MONDAY): index_page(index_row("8-K", 1)),
            submissions_url(ACME.cik): submissions({1: "8.01"}),
            submission_url(1): "Service temporarily unavailable",
        },
    )
    harness.discover()
    assert len(harness.process().failed) == 1
    assert harness.texts() == set()
    harness.edgar.pages[submission_url(1)] = submission(document("8-K", ""))
    assert harness.process() == Processing(1, ())


@pytest.mark.parametrize(
    "page",
    [submissions({2: "8.01"}), submissions({1: ""}), submissions({1: "Item 5"}), {"filings": 1}],
)
def test_unreadable_event_is_reported_and_retried(
    database: sqlite3.Connection, page: object
) -> None:
    harness = Harness(
        database,
        {
            index_url(MONDAY): index_page(index_row("8-K", 1), index_row("10-K", 2)),
            submissions_url(ACME.cik): page,
        },
    )
    harness.discover()
    result = harness.process()
    assert (result.processed, len(result.failed)) == (1, 1)
    [(failed, message)] = harness.filings.failures()
    assert failed.accession_number == accession(1)
    assert message
    harness.edgar.pages[submissions_url(ACME.cik)] = submissions({1: "8.01"})
    assert harness.process() == Processing(1, ())
    assert harness.filings.failures() == ()


def test_only_a_stake_in_the_followed_company_becomes_a_fact(database: sqlite3.Connection) -> None:
    rows = [index_row("SCHEDULE 13D", 1), index_row("SC 13D/A", 2)]
    harness = Harness(database, {index_url(MONDAY): index_page(*rows)})
    harness.discover()
    about_acme, by_acme = harness.filings.pending([FilingKind.ACTIVIST_STAKE])
    harness.edgar.pages[document_url(about_acme)] = header(subject=ACME.cik)
    harness.edgar.pages[document_url(by_acme)] = header(subject=77, filer=ACME.cik)
    assert harness.process() == Processing(2, ())
    assert harness.texts() == {"SCHEDULE 13D filed by ACTIVIST LP"}


@pytest.mark.parametrize("document", ["no header", "</SEC-HEADER>", None])
def test_stake_without_a_readable_header_fails(
    database: sqlite3.Connection, document: str | None
) -> None:
    harness = Harness(database, {index_url(MONDAY): index_page(index_row("SC 13D", 1))})
    harness.discover()
    [filing] = harness.filings.pending([FilingKind.ACTIVIST_STAKE])
    harness.edgar.pages[document_url(filing)] = document
    assert harness.process() == Processing(0, (filing,))


def test_a_block_stops_the_run_and_keeps_finished_work(database: sqlite3.Connection) -> None:
    rows = [index_row("10-Q", 1), index_row("8-K", 2), index_row("8-K", 3)]
    harness = Harness(
        database,
        {
            index_url(MONDAY): index_page(*rows),
            submissions_url(ACME.cik): httpx.Response(403),
        },
    )
    harness.discover()
    with pytest.raises(SourceError, match="403"):
        harness.process()
    assert len(harness.filings.pending(FilingKind)) == 2
    harness.edgar.pages[submissions_url(ACME.cik)] = submissions({2: "8.01", 3: "7.01"})
    assert harness.process() == Processing(2, ())


def test_kinds_without_a_handler_wait(database: sqlite3.Connection) -> None:
    harness = Harness(database, {index_url(MONDAY): index_page(index_row("4", 1))})
    harness.discover()
    assert harness.process() == Processing(0, ())
    assert len(harness.filings.pending([FilingKind.INSIDER_TRADE])) == 1


def test_a_new_quarter_may_be_forbidden_if_the_last_one_is_readable(
    database: sqlite3.Connection,
) -> None:
    before = "https://www.sec.gov/Archives/edgar/daily-index/2025/QTR4/index.json"
    harness = Harness(
        database,
        {LISTING_URL: httpx.Response(403), before: listing_page("master.20251231.idx")},
    )
    assert harness.discover().days_without_index == (MONDAY,)
    later = date(2026, 1, 9)
    with pytest.raises(SourceError, match="403"):
        harness.discover(since=later, until=later)


def test_a_filing_the_sec_cannot_serve_never_holds_up_the_others(
    database: sqlite3.Connection,
) -> None:
    rows = [index_row("SC 13D", n) for n in range(1, 5)]
    harness = Harness(database, {index_url(MONDAY): index_page(*rows, index_row("10-Q", 9))})
    harness.discover()
    for filing in harness.filings.pending([FilingKind.ACTIVIST_STAKE]):
        harness.edgar.pages[document_url(filing)] = httpx.Response(500)
    with pytest.raises(SourceError, match="500"):
        harness.process()  # Three in a row look like an outage.
    later = harness.process()  # The next run starts with what it has not tried.
    assert (later.processed, len(later.failed)) == (1, 4)
    assert harness.texts() == {"10-Q filed"}
    assert len(harness.process().failed) == 4
