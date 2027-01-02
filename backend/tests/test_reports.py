import os
import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from agent_desk import FixedClock
from hedgefund.agents.fake import FakeLanguageModel
from hedgefund.agents.model import ModelTimeoutError, RateLimitedError
from hedgefund.db.daily_runs import DailyRunRepository
from hedgefund.db.facts import FactRepository
from hedgefund.domain.records import RejectionReason, RunOutcome, RunReport
from hedgefund.domain.research import AgentRole, Fact
from hedgefund.pipeline.reports import StoredRuns
from hedgefund.pipeline.run_log import ABANDONED_AFTER
from pipeline_support import ANALYST_REPLIES, DailyHarness, memo


@pytest.fixture
def harness(database: sqlite3.Connection, now: datetime) -> DailyHarness:
    harness = DailyHarness(database, now)
    harness.deposit()
    return harness


def latest(harness: DailyHarness, *, after: timedelta = timedelta(0)) -> RunReport:
    clock = FixedClock(harness.now + after)
    report = StoredRuns(harness.database, harness.desk.research, clock).latest()
    assert report is not None
    return report


def start_run(harness: DailyHarness, *, process_id: int | None, after: timedelta) -> None:
    DailyRunRepository(harness.database).start(
        harness.now + after, abandoned_after=ABANDONED_AFTER, process_id=process_id
    )


def test_there_is_no_report_before_the_first_run(harness: DailyHarness) -> None:
    runs = StoredRuns(harness.database, harness.desk.research, FixedClock(harness.now))
    assert runs.latest() is None


def test_a_finished_run_shows_what_every_agent_said(harness: DailyHarness) -> None:
    harness.run()
    report = latest(harness)
    assert (report.outcome, report.stopped_at) == (RunOutcome.FINISHED, None)
    [company] = report.companies
    assert (company.symbol, len(company.scorecards), company.gaps) == ("ACME", 3, ())
    assert company.skeptic_memo is not None


def test_a_company_has_its_name_and_yearly_profits(harness: DailyHarness) -> None:
    harness.run()
    [company] = latest(harness).companies
    assert company.company_name == "Acme Corp"
    [profit] = company.yearly_profits
    assert profit.amount == 120_000_000


def test_profits_that_the_team_could_not_know_are_left_out(harness: DailyHarness) -> None:
    harness.run()
    later = harness.now + timedelta(hours=1)
    fact = Fact(
        id="sec:fundamentals:ACME:yearly.net_income:2019-12-31:abc",
        symbol="ACME",
        source="sec",
        metric="fundamentals.yearly.net_income",
        value=Decimal(5),
        unit="USD",
        published_at=later,
        retrieved_at=later,
    )
    FactRepository(harness.database).add_many([fact])
    [company] = latest(harness).companies
    assert len(company.yearly_profits) == 1


def test_a_run_is_cut_short_when_the_skeptic_gives_nothing_usable(harness: DailyHarness) -> None:
    harness.deciders = FakeLanguageModel((memo_with_unknown_fact(),) * 2)
    harness.run()
    report = latest(harness)
    assert report.outcome is RunOutcome.CUT_SHORT
    [company] = report.companies
    assert not company.reached_a_decision
    assert [(gap.agent, gap.reason) for gap in company.gaps] == [
        (AgentRole.SKEPTIC, RejectionReason.FAILED_CHECKS)
    ]


def test_one_silent_analyst_does_not_cut_a_run_short(harness: DailyHarness) -> None:
    harness.analysts = FakeLanguageModel(
        (ANALYST_REPLIES[0], RateLimitedError(None), ANALYST_REPLIES[2])
    )
    harness.deciders = FakeLanguageModel((memo, {"ideas": []}))
    harness.run()
    report = latest(harness)
    assert report.outcome is RunOutcome.FINISHED
    assert [gap.agent for gap in report.companies[0].gaps] == [AgentRole.CATALYST]


def test_a_failed_step_is_named(harness: DailyHarness) -> None:
    harness.deciders = FakeLanguageModel((ModelTimeoutError("the model took too long"),))
    harness.run()
    report = latest(harness)
    assert (report.outcome, report.stopped_at) == (RunOutcome.STOPPED, "skeptic")
    assert "no answer from the model" in (report.stopped_because or "")


def test_a_new_run_does_not_show_the_research_of_an_earlier_one(harness: DailyHarness) -> None:
    harness.run()
    hour = timedelta(hours=1)
    start_run(harness, process_id=os.getpid(), after=hour)
    report = latest(harness, after=hour)
    assert (report.outcome, report.companies) == (RunOutcome.RUNNING, ())


def test_a_run_that_never_finished_has_stopped(harness: DailyHarness) -> None:
    start_run(harness, process_id=os.getpid(), after=timedelta(0))
    assert latest(harness, after=ABANDONED_AFTER).outcome is RunOutcome.STOPPED


def memo_with_unknown_fact() -> dict[str, object]:
    return {
        "headline": "Demand may not last",
        "strongest_case": "Demand may be temporary",
        "evidence": [
            {
                "kind": "fundamentals",
                "direction": "opposes",
                "statement": "Sales are weak",
                "fact_ids": ["made-up"],
                "numbers": [],
            }
        ],
        "missing_evidence": [],
        "kill_criteria": ["Revenue shrinks"],
    }
