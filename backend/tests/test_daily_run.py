import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from hedgefund.agents.fake import FakeLanguageModel
from hedgefund.agents.model import BudgetExceededError, ModelTimeoutError
from hedgefund.collectors.sec.xbrl import company_facts_url
from hedgefund.db.daily_runs import DailyRun, RunStatus, StepStatus
from hedgefund.db.listings import Listing
from hedgefund.db.prices import PriceRepository
from hedgefund.domain.portfolio import AssetKind
from pipeline_support import ANALYST_REPLIES, LISTING_URL, DailyHarness, decision, memo, scorecard
from sec_support import ACME


@pytest.fixture
def harness(database: sqlite3.Connection, now: datetime) -> DailyHarness:
    harness = DailyHarness(database, now)
    harness.deposit()
    return harness


def failures(run: DailyRun) -> dict[str, str]:
    return {step.name: step.detail for step in run.steps if step.status is StepStatus.FAILED}


def test_a_day_ends_with_an_order_waiting_for_approval(harness: DailyHarness) -> None:
    run = harness.run()
    assert set(failures(run)) == {"short interest"}
    assert run.status is RunStatus.INCOMPLETE
    assert run.steps[-1].name == "tickets"

    [ticket] = harness.desk.tickets_since(harness.now)
    assert (ticket.symbol, ticket.quantity) == ("ACME", 49)
    assert ticket.expires_at == datetime(2026, 1, 5, 21, tzinfo=UTC)
    assert harness.desk.orders.fills() == ()

    assert ticket.pitch_id is not None
    research = harness.desk.research.research_for_pitch(ticket.pitch_id)
    assert research is not None
    assert len(research.scorecards) == 3
    assert research.skeptic_memo is not None


def test_an_approved_order_fills_against_the_same_day(harness: DailyHarness) -> None:
    harness.run()
    [ticket] = harness.desk.tickets_since(harness.now)
    assert harness.desk.recheck(ticket).allowed
    harness.desk.submit(ticket)
    [holding] = harness.desk.snapshot().holdings
    assert (holding.symbol, holding.kind, holding.sector) == (
        "ACME",
        AssetKind.STOCK,
        "Health Care",
    )


def test_one_kind_of_evidence_is_blocked_with_the_reason(harness: DailyHarness) -> None:
    harness.deciders = FakeLanguageModel((memo, decision("fundamentals-1")))
    run = harness.run()
    assert "two independent kinds" in run.steps[-1].detail
    assert harness.desk.tickets_since(harness.now) == ()


def test_no_ideas_is_a_normal_day(harness: DailyHarness) -> None:
    harness.deciders = FakeLanguageModel((memo, {"ideas": []}))
    run = harness.run()
    assert run.steps[-1].detail == "no ideas, 0 rejected by checks"
    assert run.status is not RunStatus.FAILED


def test_the_next_day_reuses_stored_data_and_does_not_repeat_a_study(
    harness: DailyHarness,
) -> None:
    harness.run()
    harness.market.days_fetched.clear()
    run = harness.run(after=timedelta(days=1))
    assert [str(day) for day in harness.market.days_fetched] == ["2026-01-05"]
    assert run.steps[-1].detail == "1 ranked, studying nothing new"


def test_a_company_is_studied_again_later(harness: DailyHarness) -> None:
    harness.run()
    harness.analysts = FakeLanguageModel(ANALYST_REPLIES)
    harness.deciders = FakeLanguageModel((memo, {"ideas": []}))
    run = harness.run(after=timedelta(days=22))
    assert run.steps[-1].name == "portfolio manager"


def test_an_empty_account_stops_before_any_research(
    database: sqlite3.Connection, now: datetime
) -> None:
    harness = DailyHarness(database, now)
    run = harness.run()
    assert failures(run) == {"account": "the paper account is empty; add practice money first"}
    assert harness.analysts.requests == []


def test_a_blocked_sec_stops_the_run(harness: DailyHarness) -> None:
    harness.edgar.pages[LISTING_URL] = httpx.Response(403)
    run = harness.run()
    assert run.status is RunStatus.FAILED
    assert harness.analysts.requests == []


def test_an_exhausted_budget_stops_the_run_without_a_pitch(harness: DailyHarness) -> None:
    def refuse(_: object) -> dict[str, object]:
        raise BudgetExceededError("the daily budget is spent")

    harness.analysts = FakeLanguageModel((ANALYST_REPLIES[0], refuse))
    run = harness.run()
    assert failures(run)["analysts"] == "the daily budget is spent"
    assert harness.deciders.requests == []
    assert harness.desk.tickets_since(harness.now) == ()


def test_missing_figures_leave_nothing_to_study_but_do_not_stop_the_run(
    harness: DailyHarness,
) -> None:
    harness.edgar.pages[company_facts_url(ACME)] = httpx.Response(403)
    run = harness.run()
    assert set(failures(run)) == {"company figures"}
    assert run.steps[-1].detail == "0 ranked, studying nothing new"


def test_splits_are_always_requested_from_the_first_stored_day(harness: DailyHarness) -> None:
    harness.run()
    harness.run(after=timedelta(days=20))
    first = PriceRepository(harness.database).earliest_day()
    assert harness.market.splits_since[-1] == first


def out_of_order(_: object) -> dict[str, object]:
    raise ModelTimeoutError("the model took too long")


def test_a_silent_manager_fails_the_run_and_the_work_is_done_again(harness: DailyHarness) -> None:
    harness.deciders = FakeLanguageModel((memo, out_of_order))
    run = harness.run()
    assert run.status is RunStatus.FAILED
    assert "took too long" in failures(run)["portfolio manager"]

    harness.analysts = FakeLanguageModel(ANALYST_REPLIES)
    harness.deciders = FakeLanguageModel((memo, decision("fundamentals-1", "filings-1")))
    harness.run(after=timedelta(minutes=30))
    assert len(harness.desk.tickets_since(harness.now)) == 1


@pytest.mark.parametrize("silent", ["analysts", "skeptic"])
def test_a_silent_agent_is_reported(harness: DailyHarness, silent: str) -> None:
    if silent == "analysts":
        harness.analysts = FakeLanguageModel([out_of_order] * 3)
    else:
        harness.deciders = FakeLanguageModel([out_of_order])
    assert "no answer from the model" in failures(harness.run())[silent]
    assert harness.desk.research.symbols_studied_since(harness.now) == frozenset()


def test_an_answer_that_fails_the_checks_is_still_an_answer(harness: DailyHarness) -> None:
    unfounded = scorecard("insider_activity", "fundamentals.")
    harness.analysts = FakeLanguageModel((unfounded, out_of_order, out_of_order))
    run = harness.run()
    assert "analysts" not in failures(run)
    [step] = [step for step in run.steps if step.name == "analysts"]
    assert step.detail.startswith("1 rejected by checks, 2 unanswered")
    assert harness.desk.research.symbols_studied_since(harness.now) == frozenset()


def test_a_pitch_without_a_price_is_not_lost(harness: DailyHarness) -> None:
    def halt(request: object) -> Mapping[str, object]:  # noqa: ARG001
        harness.database.execute("DELETE FROM price_bars WHERE symbol = 'ACME'")
        return decision("fundamentals-1", "filings-1")

    harness.deciders = FakeLanguageModel((memo, halt))
    run = harness.run()
    assert "ACME: not sized" in run.steps[-1].detail
    [pitch] = harness.desk.research.pitches()
    [reason] = harness.desk.research.block_reasons(pitch.id)
    assert reason.startswith("It could not be sized")
    assert harness.desk.research.symbols_studied_since(harness.now) == frozenset()


@pytest.mark.parametrize("days", [1, 8, 30])
def test_a_holding_that_stops_trading_does_not_stop_the_fund(
    harness: DailyHarness, days: int
) -> None:
    following = Listing(symbol="NEXT", name="Next", type_code="CS", exchange="XNYS")
    harness.market.listings += (following,)
    harness.run()
    [ticket] = harness.desk.tickets_since(harness.now)
    harness.desk.submit(ticket)
    harness.market.prices = {"NEXT": Decimal(5), "FUND": Decimal(50)}
    harness.market.listings = (following,)

    run = harness.run(after=timedelta(days=days))
    details = {step.name: step.detail for step in run.steps}
    assert details["account"] == "1 holdings"
    assert "ACME: No price since 2026-01-02" in details["position reviews"]
    assert run.status is not RunStatus.FAILED
    account = harness.desk_at(timedelta(days=days)).portfolio_snapshot()
    assert account is not None
    assert account.holdings[0].market_price == 20
