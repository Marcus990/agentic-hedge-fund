"""Public records, read from synthetic answers in each site's own format."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from hedgefund.agents.numbers import known_fact_dates
from hedgefund.agents.roles import ANALYSTS, MONITOR, SKEPTIC, RoleDefinition
from hedgefund.collectors.http import RateLimiter, SourceClient, SourceError
from hedgefund.collectors.records.base import Record, RecordFormatError, RecordSource, record_facts
from hedgefund.collectors.records.contracts import GovernmentContracts
from hedgefund.collectors.records.jobs import JobPostings
from hedgefund.collectors.records.names import is_same_company
from hedgefund.collectors.records.recalls import Recalls
from hedgefund.collectors.records.trials import DrugTrials
from hedgefund.db.daily_runs import RunStatus, StepStatus
from hedgefund.domain.checkups import Subject
from hedgefund.domain.research import AgentRole, EvidenceKind
from pipeline_support import DailyHarness

ACME = Subject(symbol="ACME", name="Acme Rockets, Inc.", is_fund=False)
RECORD = Record(
    kind="award", text="A contract worth $5 on 2025-12-30", published_on=date(2025, 12, 30)
)

type Answer = Callable[[httpx.Request], httpx.Response]


def client(answer: Answer) -> SourceClient:
    limiter = RateLimiter(1, 1, monotonic=lambda: 0.0, sleep=lambda _: None)
    return SourceClient(httpx.Client(transport=httpx.MockTransport(answer)), limiter)


def always(page: object) -> SourceClient:
    return client(lambda _: httpx.Response(200, json=page))


@pytest.mark.parametrize(
    ("name", "recorded", "expected"),
    [
        ("Rocket Lab Corporation", "ROCKET LAB USA INC", True),
        ("Rocket Lab Corporation", "ROCKET LAUNCHERS INC", False),
        ("Target Corp", "TARGET CORPORATION", True),
        ("Target Corp", "TARGET HOSPITALITY CORP", False),
        ("Amazon.com, Inc.", "AMAZON WEB SERVICES, INC.", True),
        ("Eli Lilly and Company", "Eli Lilly & Co.", True),
        ("Bank of America Corp /DE/", "BANK OF AMERICA", True),
        ("The Trade Desk, Inc.", "Trade Desk", True),
        ("Ford Motor Co", "Ford Foundation", False),
        ("™", "Anybody", False),
    ],
)
def test_matches_a_company_and_its_branches(name: str, recorded: str, expected: bool) -> None:
    assert is_same_company(name, recorded) is expected


class TestFacts:
    def test_keep_their_id_until_the_record_changes(self, now: datetime) -> None:
        [first] = record_facts("contracts", ACME, [RECORD, RECORD], now)
        [again] = record_facts("contracts", ACME, [RECORD], now + timedelta(days=3))
        [changed] = record_facts("contracts", ACME, [replace(RECORD, text="Worth $6")], now)
        assert first.id == again.id != changed.id
        assert first.published_at == again.published_at
        assert (first.metric, first.symbol) == ("contracts.award", "ACME")

    def test_are_never_from_the_future(self, now: datetime) -> None:
        days = [now.date(), now.date() + timedelta(days=1)]
        records = [replace(RECORD, published_on=day) for day in days]
        [fact] = record_facts("contracts", ACME, records, now)
        assert fact.published_at <= now
        assert fact.published_at.date() == now.date()


def award(**changes: object) -> dict[str, object]:
    return {
        "Recipient Name": "ACME ROCKETS USA INC",
        "Award Amount": 112_000_000.0,
        "Awarding Agency": "Department of Defense",
        "Description": "TWO\n ROCKETS",
        "Base Obligation Date": "2025-12-01",
        "generated_internal_id": "CONT_1",
    } | changes


class TestContracts:
    def test_reads_large_new_contracts_of_this_company(self, now: datetime) -> None:
        asked: list[httpx.Request] = []
        page = {
            "results": [
                award(),
                award(**{"Recipient Name": "ACME BAKERY"}),
                award(**{"Award Amount": 999_999}),
                award(**{"Base Obligation Date": "2023-01-01"}),
                award(**{"Base Obligation Date": None}),
            ]
        }

        def answer(request: httpx.Request) -> httpx.Response:
            asked.append(request)
            return httpx.Response(200, json=page)

        [record] = GovernmentContracts(client(answer)).records(ACME, now)
        assert record.text == (
            "Department of Defense signed a contract worth $112,000,000 with "
            "ACME ROCKETS USA INC on 2025-12-01: TWO ROCKETS"
        )
        assert (record.value, record.unit) == (Decimal(112_000_000), "USD")
        assert record.url == "https://www.usaspending.gov/award/CONT_1"
        assert asked[0].method == "POST"
        assert json.loads(asked[0].content)["filters"]["recipient_search_text"] == ["acme rockets"]

    def test_refuses_an_unknown_format(self, now: datetime) -> None:
        with pytest.raises(RecordFormatError, match="usaspending"):
            GovernmentContracts(always({"rows": []})).records(ACME, now)


def study(number: int, status: str, phases: list[str], **changes: object) -> dict[str, object]:
    state = {
        "overallStatus": status,
        "lastUpdatePostDateStruct": {"date": "2025-12-20"},
        "primaryCompletionDateStruct": {"date": "2026-11"},
    }
    return {
        "protocolSection": {
            "identificationModule": {"nctId": f"NCT{number}", "briefTitle": f"Study {number}"},
            "statusModule": state | changes,
            "sponsorCollaboratorsModule": {"leadSponsor": {"name": "Acme Rockets, Inc."}},
            "designModule": {"phases": phases},
        }
    }


class TestTrials:
    def test_puts_stopped_studies_and_late_phases_first(self, now: datetime) -> None:
        old = {"lastUpdatePostDateStruct": {"date": "2025-01-01"}}
        studies = [
            study(1, "RECRUITING", ["PHASE1"]),
            study(2, "ACTIVE_NOT_RECRUITING", ["PHASE2", "PHASE3"]),
            study(3, "TERMINATED", ["PHASE1"], whyStopped="It did not work"),
            study(4, "RECRUITING", ["PHASE3"], **old),
        ]
        found = DrugTrials(always({"studies": studies})).records(ACME, now)
        assert [record.kind for record in found] == ["stopped", "study", "study"]
        assert found[0].url == "https://clinicaltrials.gov/study/NCT3"
        assert "Why it stopped: It did not work" in found[0].text
        assert found[1].text == (
            "Study 2 (phase 2 and phase 3), run by Acme Rockets, Inc. Status: active not "
            "recruiting, as last updated on 2025-12-20. Main data complete: 2026-11."
        )

    def test_a_study_may_leave_out_what_is_optional(self, now: datetime) -> None:
        plain = study(1, "RECRUITING", [])
        section = plain["protocolSection"]
        assert isinstance(section, dict)
        del section["designModule"]
        [record] = DrugTrials(always({"studies": [plain]})).records(ACME, now)
        assert "(no phase)" in record.text


def product(reason: str, danger: str, **changes: object) -> dict[str, object]:
    return {
        "recalling_firm": "Acme Rockets",
        "classification": danger,
        "product_description": "Rocket fuel drink",
        "reason_for_recall": reason,
        "report_date": "20251220",
    } | changes


CAR = {
    "manufacturer": "Acme Rockets, LLC",
    "subject": "Wheels May Fall Off",
    "defect_summary": "They do.",
    "potentially_affected": "20038",
    "report_received_date": "2025-12-23T00:00:00.000",
    "recall_link": {"url": "https://www.nhtsa.gov/recalls?nhtsaId=1"},
}


class TestRecalls:
    def test_puts_the_most_dangerous_first(self, now: datetime) -> None:
        rows = [
            product("Wrong label", "Class III"),
            product("Glass", "Class I", product_description="Small"),
            product("Glass", "Class I", product_description="Large"),
            product("Glass", "Class I", recalling_firm="Another"),
        ]

        def answer(request: httpx.Request) -> httpx.Response:
            if request.url.host == "data.transportation.gov":
                return httpx.Response(200, json=[CAR])
            if "/food/" in request.url.path:
                return httpx.Response(200, json={"results": rows})
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})

        danger, label, car = Recalls(client(answer)).records(ACME, now)
        assert danger.text == (
            "Acme Rockets called back Small (may cause serious harm or death), reported on "
            "2025-12-20. Reason: Glass"
        )
        assert "unlikely to cause harm" in label.text
        assert "up to 20,038 vehicles or parts, reported on 2025-12-23" in car.text
        assert (car.kind, car.url) == ("vehicle", "https://www.nhtsa.gov/recalls?nhtsaId=1")

    def test_an_outage_is_not_the_same_as_no_recall(self, now: datetime) -> None:
        with pytest.raises(SourceError):
            Recalls(client(lambda _: httpx.Response(403))).records(ACME, now)


def openings(*days_ago: int | None) -> list[dict[str, object]]:
    """Jobs that were opened so long before the test's day."""
    first = datetime(2026, 1, 2, tzinfo=UTC)
    return [
        {
            "title": f"Engineer {number}",
            "first_published": None if days is None else (first - timedelta(days=days)).isoformat(),
        }
        for number, days in enumerate(days_ago)
    ]


class TestJobs:
    @staticmethod
    def board(owner: str, jobs: object) -> JobPostings:
        def answer(request: httpx.Request) -> httpx.Response:
            pages = {"/v1/boards/acmerockets": {"name": owner}}
            pages["/v1/boards/acmerockets/jobs"] = {"jobs": jobs}  # type: ignore[dict-item]
            page = pages.get(request.url.path)
            return httpx.Response(404) if page is None else httpx.Response(200, json=page)

        return JobPostings(client(answer))

    def test_counts_open_and_new_jobs(self, now: datetime) -> None:
        [record] = self.board("Acme Rockets", openings(40, 9, 3, None)).records(ACME, now)
        assert record.text == (
            f"ACME listed 4 open jobs on {now.date()}, 2 of them opened in the last 30 days. "
            "Newest: Engineer 2; Engineer 1"
        )
        [fact] = record_facts("jobs", ACME, [record], now)
        assert (fact.metric, fact.published_at <= now) == ("jobs.open", True)

    @pytest.mark.parametrize(
        ("owner", "jobs", "name"),
        [
            ("Another Company", openings(1), ACME.name),
            ("Acme Rockets", [], ACME.name),
            ("Acme Rockets", openings(1), "Unlisted Corp"),
        ],
    )
    def test_says_nothing_without_a_board_of_its_own(
        self, owner: str, jobs: object, name: str, now: datetime
    ) -> None:
        company = ACME.model_copy(update={"name": name})
        assert self.board(owner, jobs).records(company, now) == ()

    def test_reads_a_checked_lever_board(self, now: datetime) -> None:
        opened = int((now - timedelta(days=1)).timestamp() * 1000)
        page = always([{"text": "Engineer", "createdAt": opened}])
        company = Subject(symbol="PLTR", name="Palantir Technologies Inc.", is_fund=False)
        [record] = JobPostings(page).records(company, now)
        assert "PLTR listed 1 open jobs" in record.text
        assert record.url == "https://jobs.lever.co/palantir"


def test_jobs_are_context_only(now: datetime) -> None:
    role = next(role for role in ANALYSTS if role.agent is AgentRole.FUNDAMENTALS)
    visible = role.visible(record_facts("jobs", ACME, [RECORD], now), "ACME", now)
    assert visible
    assert not role.can_report(visible)
    assert all("jobs.v1" in item.prompt.parts for item in (role, SKEPTIC, MONITOR))


@pytest.mark.parametrize(
    "role",
    [next(role for role in ANALYSTS if role.agent is AgentRole.REGULATORY), SKEPTIC, MONITOR],
    ids=lambda role: role.agent,
)
@pytest.mark.parametrize("source", ["contracts", "trials", "recalls"])
def test_records_are_events_and_come_with_a_warning(
    role: RoleDefinition, source: str, now: datetime
) -> None:
    facts = record_facts(source, ACME, [RECORD], now)
    visible = role.visible(facts, "ACME", now)
    assert [item["can_back"] for item in role.describe(visible)] == [[EvidenceKind.MARKET_EVENT]]
    assert "public_records.v1" in role.prompt.parts
    assert RECORD.published_on in known_fact_dates(facts)


@dataclass
class FakeRecords:
    name: str
    error: Exception | None = None
    asked: list[str] = field(default_factory=list)

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        assert now.tzinfo is not None
        self.asked.append(company.name)
        if self.error is not None:
            raise self.error
        return (RECORD,)


class TestDailyRun:
    @pytest.fixture
    def harness(self, database: sqlite3.Connection, now: datetime) -> DailyHarness:
        harness = DailyHarness(database, now)
        harness.deposit()
        return harness

    def test_records_reach_the_agents_even_if_a_source_is_down(self, harness: DailyHarness) -> None:
        down = FakeRecords("trials", RecordFormatError("changed"))
        sources: tuple[RecordSource, ...] = (down, FakeRecords("contracts"))
        harness.records = sources
        details = {step.name: step.detail for step in harness.run().steps}
        assert details["public records"] == "1 records; no answer about trials"
        assert any(RECORD.text in str(request) for request in harness.analysts.requests)

    def test_nothing_else_stops_if_every_source_is_down(self, harness: DailyHarness) -> None:
        harness.records = (FakeRecords("trials", RecordFormatError("changed")),)
        run = harness.run()
        step = next(step for step in run.steps if step.name == "public records")
        assert step.status is StepStatus.FAILED
        assert run.status is not RunStatus.FAILED
