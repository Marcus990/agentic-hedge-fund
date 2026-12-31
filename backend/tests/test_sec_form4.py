import logging
import sqlite3
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from hedgefund.collectors.sec.client import SecFormatError
from hedgefund.collectors.sec.events import document_url
from hedgefund.collectors.sec.form4 import InsiderTradeReader, ParsedForm4, parse_form4
from hedgefund.db.filings import (
    Filing,
    FilingKind,
    InsiderOwner,
    InsiderPurchase,
    InsiderReportRepository,
)
from sec_support import ACME, FakeEdgar, accession, edgar_client

NOW = datetime(2026, 1, 8, tzinfo=UTC)
FILING = Filing(
    accession_number=accession(1),
    symbol="ACME",
    cik=ACME.cik,
    kind=FilingKind.INSIDER_TRADE,
    form="4",
    filed_on=date(2026, 1, 7),
    public_on=date(2026, 1, 7),
    path=f"edgar/data/{ACME.cik}/{accession(1)}.txt",
)
PURCHASE = InsiderPurchase(
    traded_on=date(2026, 1, 5), shares=Decimal(1000), price=Decimal("10.50"), indirect=False
)


def trade(
    code: str = "P",
    *,
    shares: str = "1000",
    price: str = "10.50",
    day: str = "2026-01-05",
    direction: str = "A",
    ownership: str = "D",
    swap: str = "0",
    note: str = "",
) -> str:
    reference = f'<footnoteId id="{note}"/>' if note else ""
    return f"""
    <nonDerivativeTransaction>
      <securityTitle><value>Common Stock</value></securityTitle>
      <transactionDate><value>{day}</value></transactionDate>
      <transactionCoding>
        <transactionFormType>4</transactionFormType>
        <transactionCode>{code}</transactionCode>
        <equitySwapInvolved>{swap}</equitySwapInvolved>
      </transactionCoding>
      <transactionAmounts>
        <transactionShares><value>{shares}</value></transactionShares>
        <transactionPricePerShare><value>{price}</value>{reference}</transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>{direction}</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <ownershipNature>
        <directOrIndirectOwnership><value>{ownership}</value></directOrIndirectOwnership>
      </ownershipNature>
    </nonDerivativeTransaction>"""


def owner(cik: int = 501, name: str = "DOE JANE", relation: str = "") -> str:
    relation = relation or "<isDirector>1</isDirector>"
    return f"""
  <reportingOwner>
    <reportingOwnerId><rptOwnerCik>{cik:010d}</rptOwnerCik><rptOwnerName>{name}</rptOwnerName>
    </reportingOwnerId>
    <reportingOwnerRelationship>{relation}</reportingOwnerRelationship>
  </reportingOwner>"""


def form(
    *trades: str,
    kind: str = "4",
    issuer: str = "0000001234",
    owners: str | None = None,
    extra: str = "",
    prolog: str = "",
) -> str:
    return f"""<SEC-HEADER>
</SEC-HEADER>
<DOCUMENT>
<TYPE>EX-24
<TEXT>power of attorney</TEXT>
</DOCUMENT>
<DOCUMENT>
<TYPE>{kind}
<SEQUENCE>1
<TEXT>
<XML>
<?xml version="1.0"?>{prolog}
<ownershipDocument>
  <documentType>{kind}</documentType>
  <periodOfReport>2026-01-05</periodOfReport>
  <issuer><issuerCik>{issuer}</issuerCik><issuerName>Acme Corp</issuerName></issuer>
  {owner() if owners is None else owners}
  <nonDerivativeTable>{"".join(trades)}</nonDerivativeTable>
  <derivativeTable><derivativeTransaction><transactionCoding>
    <transactionCode>P</transactionCode></transactionCoding></derivativeTransaction>
  </derivativeTable>
  {extra}
</ownershipDocument>
</XML>
</TEXT>
</DOCUMENT>"""


def notes(**texts: str) -> str:
    inner = "".join(f'<footnote id="{key}">{text}</footnote>' for key, text in texts.items())
    return f"<footnotes>{inner}</footnotes>"


def parse(document: str) -> ParsedForm4:
    return parse_form4(document, FILING)


def test_reads_a_purchase_and_its_owner() -> None:
    parsed = parse(form(trade()))
    assert parsed.report.purchases == (PURCHASE,)
    assert parsed.report.owners == (InsiderOwner(cik=501, name="DOE JANE", roles=("director",)),)
    assert (parsed.report.issuer_cik, parsed.report.is_amendment) == (ACME.cik, False)
    assert parsed.incomplete_purchases == 0


def test_reads_several_trades_and_owners_with_every_role() -> None:
    relation = (
        "<isDirector>false</isDirector><isOfficer>true</isOfficer>"
        "<officerTitle>Chief Financial Officer</officerTitle>"
        "<isTenPercentOwner>1</isTenPercentOwner><isOther>1</isOther>"
    )
    owners = owner(501, relation=relation) + owner(502, "DOE FAMILY TRUST")
    parsed = parse(form(trade(), trade(ownership="I"), trade(shares="5"), owners=owners))
    assert [purchase.indirect for purchase in parsed.report.purchases] == [False, True, False]
    assert [person.roles for person in parsed.report.owners] == [
        ("Chief Financial Officer", "10% owner", "other"),
        ("director",),
    ]


@pytest.mark.parametrize(
    "line",
    [
        trade("A"),  # grant
        trade("M"),  # option exercise
        trade("S", direction="D"),
        trade("P", direction="D"),
        trade("P", swap="1"),
    ],
)
def test_other_transactions_are_left_out(line: str) -> None:
    assert parse(form(line, trade())).report.purchases == (PURCHASE,)


@pytest.mark.parametrize("line", [trade(price=""), trade(price="0"), trade(shares="")])
def test_purchases_without_size_or_price_are_counted_not_guessed(line: str) -> None:
    parsed = parse(form(line, trade()))
    assert (parsed.report.purchases, parsed.incomplete_purchases) == ((PURCHASE,), 1)


@pytest.mark.parametrize(
    "extra",
    [
        "<aff10b5One>1</aff10b5One>",
        "<aff10b5One>true</aff10b5One>",
        "<remarks>Made under a Rule 10b5-1 plan.</remarks>",
        notes(F9="Bought under a 10B5\u20111 plan."),
    ],
)
def test_a_plan_named_for_the_whole_form_excludes_every_trade(extra: str) -> None:
    assert parse(form(trade(), extra=extra)).report.purchases == ()


def test_a_plan_footnote_excludes_only_its_own_trade() -> None:
    extra = "<aff10b5One>0</aff10b5One>" + notes(F1="Rule 10b5-1 plan.", F2="Average price.")
    parsed = parse(form(trade(shares="7", note="F1"), trade(note="F2"), extra=extra))
    assert parsed.report.purchases == (PURCHASE,)


def test_amendment_keeps_the_original_date() -> None:
    extra = "<dateOfOriginalSubmission>2026-01-06-05:00</dateOfOriginalSubmission>"
    report = parse(form(kind="4/A", extra=extra)).report
    assert (report.is_amendment, report.amends_filed_on) == (True, date(2026, 1, 6))
    assert report.purchases == ()


BOMB = '<!DOCTYPE x [<!ENTITY a "ha"><!ENTITY b "&a;&a;&a;&a;">]>'
EXTERNAL = '<!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/hosts">]>'


@pytest.mark.parametrize(
    "document",
    [
        "",
        form(trade(), kind="3"),
        form(trade()).replace("</XML>", ""),
        form(trade()).replace("</issuer>", ""),
        form(trade()).replace("<documentType>4", "<documentType>5"),
        form(trade(), prolog=BOMB),
        form(trade(), prolog=EXTERNAL),
        form(trade(), prolog="<!DOCTYPE x>"),
        form(trade(), issuer=""),
        form(trade(), issuer="abc"),
        form(trade(), owners=""),
        form(trade(), extra="<aff10b5One>maybe</aff10b5One>"),
        form(trade(shares="many")),
        form(trade(shares="-5")),
        form(trade(price="NaN")),
        form(trade(day="yesterday")),
        form(trade(day="2026-02-30")),
        form(trade(day="2026-01-08")),
    ],
)
def test_unsafe_or_malformed_forms_are_rejected(document: str) -> None:
    with pytest.raises(SecFormatError):
        parse(document)


def read(database: sqlite3.Connection, document: str) -> InsiderReportRepository:
    repository = InsiderReportRepository(database)
    with edgar_client(FakeEdgar({document_url(FILING): document})) as client:
        for _ in range(2):
            assert InsiderTradeReader(repository)(client, FILING, NOW) == ()
    return repository


def test_reader_stores_a_report_once(database: sqlite3.Connection) -> None:
    document = form(trade())
    assert read(database, document).for_issuer(ACME.cik) == (parse(document).report,)


def test_reader_skips_trades_the_company_made_in_another_stock(
    database: sqlite3.Connection,
) -> None:
    repository = read(database, form(trade(), issuer="99"))
    assert repository.for_issuer(99) == repository.for_issuer(ACME.cik) == ()


def test_reader_logs_what_it_left_out(
    database: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        read(database, form(trade(price="")))
    assert "left out 1 purchases" in caplog.text
