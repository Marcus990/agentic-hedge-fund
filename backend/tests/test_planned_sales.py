"""Notices of planned insider sales, from synthetic forms."""

from datetime import date, datetime
from decimal import Decimal

import pytest

from hedgefund.agents.roles import ANALYSTS, MONITOR, SKEPTIC, RoleDefinition
from hedgefund.collectors.records.base import record_facts
from hedgefund.collectors.sec.client import SecFormatError
from hedgefund.collectors.sec.companies import COMPANY_TICKERS_URL
from hedgefund.collectors.sec.events import submissions_url
from hedgefund.collectors.sec.planned_sales import PlannedSales, read_notice
from hedgefund.domain.checkups import Subject
from hedgefund.domain.research import AgentRole, EvidenceKind
from sec_support import ACME, FakeEdgar, accession, edgar_client

SUBJECT = Subject(symbol="ACME", name="Acme Corp", is_fund=False)
FILED = date(2025, 12, 20)


def notice(*, cik: int = ACME.cik, value: str = "5000.49", plan: str = "") -> str:
    return f"""<edgarSubmission xmlns="http://www.sec.gov/edgar/ownership"><formData>
    <issuerInfo><issuerCik>{cik:010d}</issuerCik>
    <nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>Ann
      Example</nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>
    <relationshipsToIssuer><relationshipToIssuer>Officer</relationshipToIssuer>
    <relationshipToIssuer>Director</relationshipToIssuer></relationshipsToIssuer></issuerInfo>
    <noOfUnitsSold>1466</noOfUnitsSold><aggregateMarketValue>{value}</aggregateMarketValue>
    <planAdoptionDates>{plan}</planAdoptionDates></formData></edgarSubmission>"""


def test_says_who_sells_how_much_and_whether_it_was_planned() -> None:
    dates = "".join(
        f"<planAdoptionDate>{day}</planAdoptionDate>" for day in ("08/13/2025", "01/02/2025")
    )
    [planned] = read_notice(notice(plan=dates), ACME, accession(1), FILED)
    assert planned.text == (
        "Ann Example (officer, director) gave notice on 2025-12-20 of selling 1,466 shares "
        "worth $5,000. The sale follows a trading plan from 2025-08-13."
    )
    [unplanned] = read_notice(notice(), ACME, accession(1), FILED)
    assert unplanned.text.endswith("No trading plan is named.")


def test_leaves_out_shares_of_another_company() -> None:
    assert read_notice(notice(cik=ACME.cik + 1), ACME, accession(1), FILED) == ()


@pytest.mark.parametrize(
    "document",
    [
        "no form",
        "<a/>",
        notice(value="much"),
        notice(plan="<planAdoptionDate>soon</planAdoptionDate>"),
        f'<!DOCTYPE a [<!ENTITY b "c">]>{notice()}',
    ],
)
def test_refuses_an_unreadable_form(document: str) -> None:
    with pytest.raises(SecFormatError):
        read_notice(document, ACME, accession(1), FILED)


def test_shows_the_largest_recent_notices(now: datetime) -> None:
    def url(number: int) -> str:
        folder = accession(number).replace("-", "")
        return f"https://www.sec.gov/Archives/edgar/data/{ACME.cik}/{folder}/primary_doc.xml"

    recent = {
        "accessionNumber": [accession(number) for number in range(1, 6)],
        "form": ["144", "144", "8-K", "144", "144"],
        "filingDate": ["2025-12-20", "2025-12-19", "2025-12-18", "2025-12-17", "2025-01-01"],
    }
    pages: dict[str, object] = {
        COMPANY_TICKERS_URL: {"0": {"cik_str": ACME.cik, "ticker": "ACME", "title": ACME.name}},
        submissions_url(ACME.cik): {"filings": {"recent": recent}},
        url(1): notice(value="10"),
        url(2): notice(value="999"),
        url(4): "broken",
    }
    with edgar_client(FakeEdgar(pages)) as client:
        source = PlannedSales(client)
        found = source.records(SUBJECT, now)
        assert source.records(SUBJECT.model_copy(update={"symbol": "NONE"}), now) == ()
    assert [record.value for record in found] == [Decimal(999), Decimal(10)]
    assert record_facts(source.name, SUBJECT, found, now)[0].metric == "planned_sales.notice"


@pytest.mark.parametrize(
    "role",
    [next(role for role in ANALYSTS if role.agent is AgentRole.FILINGS), SKEPTIC, MONITOR],
    ids=lambda role: role.agent,
)
@pytest.mark.parametrize("source", ["planned_sales", "congress"])
def test_cannot_back_an_idea_alone(role: RoleDefinition, source: str, now: datetime) -> None:
    facts = record_facts(source, SUBJECT, read_notice(notice(), ACME, accession(1), FILED), now)
    visible = role.visible(facts, "ACME", now)
    assert [item["can_back"] for item in role.describe(visible)] == [[EvidenceKind.MARKET_EVENT]]
    assert "ownership.v1" in role.prompt.parts
