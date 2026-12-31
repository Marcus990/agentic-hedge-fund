from datetime import date

import pytest

from hedgefund.collectors.sec.client import SecFormatError
from hedgefund.collectors.sec.index import parse_index, published_days
from hedgefund.db.filings import FilingKind
from sec_support import (
    ACME,
    FakeEdgar,
    edgar_client,
    index_page,
    index_row,
    listing_page,
)

FRIDAY, MONDAY = date(2026, 1, 2), date(2026, 1, 5)
LISTING_URL = "https://www.sec.gov/Archives/edgar/daily-index/2026/QTR1/index.json"


def test_index_keeps_followed_companies_and_forms_with_amendments() -> None:
    page = index_page(
        index_row("8-K", 1),
        index_row("10-K/A", 2),
        index_row("SCHEDULE 13D", 3),
        index_row("SC 13D/A", 4),
        index_row("SC 13G", 5),
        index_row("424B2", 6),
        index_row("8-K", 7, cik=99),
    )
    found = parse_index(page, MONDAY, [ACME])
    assert [(filing.form, filing.kind) for filing in found] == [
        ("8-K", FilingKind.EVENT),
        ("10-K/A", FilingKind.ANNUAL_REPORT),
        ("SCHEDULE 13D", FilingKind.ACTIVIST_STAKE),
        ("SC 13D/A", FilingKind.ACTIVIST_STAKE),
    ]


def test_index_accepts_dashed_dates_and_separators_in_names() -> None:
    row = index_row("8-K", 1, filed="2026-01-05").replace("ACME CORP", "ACME | CO")
    [filing] = parse_index(index_page(row), MONDAY, [ACME])
    assert (filing.form, filing.filed_on) == ("8-K", MONDAY)


def test_late_listing_delays_the_public_date() -> None:
    [filing] = parse_index(index_page(index_row("4", 1, filed="20260102")), MONDAY, [ACME])
    assert (filing.filed_on, filing.public_on) == (FRIDAY, MONDAY)


@pytest.mark.parametrize(
    "page",
    [
        "",
        "<html>Request Rate Threshold Exceeded</html>",
        index_page("not a row"),
        index_page("x|ACME CORP|8-K|20260105|edgar/data/1234/0000001234-26-000001.txt"),
        index_page(index_row("8-K", 1, filed="20261305")),
        index_page("1234|ACME CORP|8-K|20260105|edgar/data/1234/other.txt"),
        index_page("1234|ACME CORP|8-K|20260105|../../secret/0000001234-26-000001.txt"),
    ],
)
def test_malformed_index_is_rejected(page: str) -> None:
    with pytest.raises(SecFormatError):
        parse_index(page, MONDAY, [ACME])


def test_listing_ignores_other_files() -> None:
    names = ("company.20260106.idx", "master.20260105.idx", "sitemap.xml")
    with edgar_client(FakeEdgar({LISTING_URL: listing_page(*names)})) as client:
        assert published_days(client, 2026, 1) == {MONDAY}


def test_malformed_listing_is_rejected() -> None:
    with (
        edgar_client(FakeEdgar({LISTING_URL: {"directory": []}})) as client,
        pytest.raises(SecFormatError),
    ):
        published_days(client, 2026, 1)
