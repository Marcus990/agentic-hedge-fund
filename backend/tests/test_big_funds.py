"""Large investors and what they hold, from synthetic files of Form 13F."""

import io
import sqlite3
import zipfile
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from hedgefund.agents.numbers import known_fact_dates
from hedgefund.agents.roles import ANALYSTS
from hedgefund.collectors.records.base import record_facts
from hedgefund.collectors.sec import big_funds
from hedgefund.collectors.sec.big_funds import (
    HOLDINGS_PAGE,
    SYMBOLS_PAGE,
    BigFunds,
    count_holders,
)
from hedgefund.collectors.sec.client import SecFormatError
from hedgefund.db.big_funds import BigFundRepository, FundQuarter, Holders
from hedgefund.domain.checkups import Subject
from hedgefund.domain.research import AgentRole
from pipeline_support import DailyHarness
from sec_support import FakeEdgar, edgar_client

ACME = Subject(symbol="ACME", name="Acme Corp", is_fund=False)
WWW = "https://www.sec.gov"
QUARTER = FundQuarter(
    file="new.zip",
    day=date(2025, 9, 30),
    day_before=date(2025, 6, 30),
    published_on=date(2025, 11, 28),
    investors=8000,
)

type Row = tuple[str, ...]


def archive(files: Mapping[str, str]) -> bytes:
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as packed:
        for name, text in files.items():
            packed.writestr(name, text)
    return content.getvalue()


def table(*rows: Row) -> str:
    return "".join("\t".join(row) + "\r\n" for row in rows)


def quarter(period: str, filed: str, holdings: Mapping[str, tuple[Row, ...]]) -> bytes:
    """One report for each investor, with its rows of CUSIP, kind and option."""
    reports = [(f"{who}-{period}", filed, "13F-HR", who, period) for who in holdings]
    late = ("late", filed, "13F-HR", "1", "31-MAR-2020")
    amended = ("amended", filed, "13F-HR/A", "1", period)
    held = [
        (f"{who}-{period}", "An issuer", *row) for who, rows in holdings.items() for row in rows
    ]
    extra = [(report, "An issuer", "ACME00000", "SH", "") for report in ("late", "amended")]
    return archive(
        {
            "SUBMISSION.tsv": table(
                ("ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT"),
                *reports,
                late,
                amended,
            ),
            "INFOTABLE.tsv": table(
                ("ACCESSION_NUMBER", "NAMEOFISSUER", "CUSIP", "SSHPRNAMTTYPE", "PUTCALL"),
                *held,
                *extra,
                ("a broken row",),
            ),
        }
    )


SHARE = ("ACME00000", "SH", "")
TWICE = (SHARE, ("BETA00000", "SH", ""), SHARE)
NOT_SHARES = (("ACME00000", "SH", "Call"), ("ACME00000", "PRN", ""))
NEW = quarter(
    "30-SEP-2025", "14-NOV-2025", {"1": TWICE, "2": (SHARE,), "3": (SHARE,), "9": (SHARE,)}
)
OLD = quarter("30-JUN-2025", "14-AUG-2025", {"1": (SHARE,), "2": (SHARE,), "3": NOT_SHARES})
SYMBOLS = (
    "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE\n"
    "20251201|ACME00000|ACME|1|ACME|1\n"
    "20251201|BETA00000|BETA|1|BETA|1\n"
    "20251201|ODD000000|lower case|1|ODD|1\n"
    "Trailer record count 3\n"
)


def pages(**changes: object) -> dict[str, object]:
    files: dict[str, object] = {
        HOLDINGS_PAGE: '<a href="/files/new.zip">1</a><a href="/files/old.zip">2</a>',
        SYMBOLS_PAGE: '<a href="/files/names.zip">1</a>',
        f"{WWW}/files/new.zip": NEW,
        f"{WWW}/files/old.zip": OLD,
        f"{WWW}/files/names.zip": archive({"names.txt": SYMBOLS}),
    }
    return files | {f"{WWW}/files/{name}.zip": page for name, page in changes.items()}


@pytest.fixture(autouse=True)
def _few_are_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(big_funds, "MIN_HOLDERS", 1)


def test_counts_each_investor_once_and_only_if_it_reported_twice() -> None:
    with edgar_client(FakeEdgar(pages())) as client:
        compared, holders = count_holders(client)
    assert holders == {"ACME": Holders(now=3, before=2)}
    assert compared == FundQuarter(
        file=f"{WWW}/files/new.zip",
        day=date(2025, 9, 30),
        day_before=date(2025, 6, 30),
        published_on=date(2025, 11, 14),
        investors=3,
    )


def test_ignores_shares_with_hardly_any_holders(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(big_funds, "MIN_HOLDERS", 3)
    with edgar_client(FakeEdgar(pages())) as client:
        assert count_holders(client)[1] == {}


def test_a_symbol_that_two_shares_claim_belongs_to_neither() -> None:
    both = SYMBOLS.replace("|BETA|1|", "|ACME|1|")
    with edgar_client(FakeEdgar(pages(names=archive({"names.txt": both})))) as client:
        assert count_holders(client)[1] == {}


@pytest.mark.parametrize(
    "new",
    [
        b"no archive",
        archive({"INFOTABLE.tsv": "A\tB\n"}),
        archive({"SUBMISSION.tsv": "A\tB\n"}),
        quarter("30-SEP-2025", "soon", {"1": (SHARE,)}),
        quarter("30-SEP-2025", "14-NOV-2025", {"7": (SHARE,)}),
    ],
)
def test_refuses_files_in_an_unknown_format(new: bytes) -> None:
    with edgar_client(FakeEdgar(pages(new=new))) as client, pytest.raises(SecFormatError):
        count_holders(client)


@pytest.mark.parametrize("page", ["", '<a href="/files/new.zip">1</a>'])
def test_needs_two_quarters(page: str) -> None:
    listing = pages() | {HOLDINGS_PAGE: page}
    with edgar_client(FakeEdgar(listing)) as client, pytest.raises(SecFormatError):
        count_holders(client)


def test_gives_the_change_as_context_only(database: sqlite3.Connection, now: datetime) -> None:
    stored = BigFundRepository(database)
    source = BigFunds(stored)
    assert source.records(ACME, now) == ()
    stored.replace(QUARTER, {"ACME": Holders(now=1180, before=1200)})
    found = source.records(ACME, now)
    assert found[0].text == (
        "1,180 large investors held ACME on 2025-09-30, and 1,200 on 2025-06-30, a change of "
        "-1.7%. Counted are the 8,000 who reported both times."
    )
    assert found[0].value == Decimal("-1.7")
    assert source.records(ACME.model_copy(update={"symbol": "NONE"}), now) == ()
    assert source.records(ACME, now - timedelta(days=60)) == ()

    facts = record_facts(source.name, ACME, found, now)
    assert {QUARTER.day, QUARTER.day_before} <= known_fact_dates(facts)
    filings = next(role for role in ANALYSTS if role.agent is AgentRole.FILINGS)
    assert not filings.can_report(filings.visible(facts, "ACME", now))


def test_a_run_counts_again_only_after_a_new_file(
    database: sqlite3.Connection, now: datetime
) -> None:
    harness = DailyHarness(database, now)
    harness.deposit()
    harness.edgar.pages.update(pages())
    first = {step.name: step.detail for step in harness.run().steps}
    assert first["big funds"] == "3 investors in 1 shares"
    again = {step.name: step.detail for step in harness.run(after=timedelta(days=1)).steps}
    assert again["big funds"] == "nothing newer than 2025-09-30"
