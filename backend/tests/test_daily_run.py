import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from agent_desk import FixedClock
from hedgefund.agents.fake import FakeLanguageModel
from hedgefund.agents.model import BudgetExceededError, ModelTimeoutError
from hedgefund.approvals.accounts import AccountService
from hedgefund.collectors.http import SourceError
from hedgefund.collectors.news import Article
from hedgefund.collectors.sec.xbrl import company_facts_url
from hedgefund.config import Settings
from hedgefund.db.daily_runs import DailyRun, RunStatus, StepStatus
from hedgefund.db.listings import Listing
from hedgefund.db.prices import PriceRepository
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID, AccountMode, LiveLimits
from hedgefund.domain.portfolio import AssetKind, OrderSide, OrderTicket
from hedgefund.pipeline.desks import UnknownAccountError
from hedgefund.pipeline.moomoo import MoomooConnection
from moomoo_support import (
    FUNDS,
    POSITION,
    READ_SCOPES,
    FakeMoomoo,
    FakeOrderBook,
    no_waiting,
    ok,
    real_account,
    save_session,
)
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
    assert set(failures(run)) == {"big funds", "economy", "short interest"}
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
    assert failures(run) == {"account": "every account is empty; add practice money first"}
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
    assert set(failures(run)) == {"company figures", "big funds", "economy"}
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
    harness.deciders = FakeLanguageModel((memo, decision("fundamentals-1", "catalyst-1")))
    harness.run(after=timedelta(minutes=30))
    assert len(harness.desk.tickets_since(harness.now)) == 1


@pytest.mark.parametrize("silent", ["analysts", "skeptic"])
def test_a_silent_agent_is_reported(harness: DailyHarness, silent: str) -> None:
    if silent == "analysts":
        harness.analysts = FakeLanguageModel([out_of_order] * 4)
    else:
        harness.deciders = FakeLanguageModel([out_of_order])
    assert "no answer from the model" in failures(harness.run())[silent]
    assert harness.desk.research.symbols_studied_since(harness.now) == frozenset()


def test_an_answer_that_fails_the_checks_is_still_an_answer(harness: DailyHarness) -> None:
    unfounded = scorecard("insider_activity", "fundamentals.")
    harness.analysts = FakeLanguageModel((unfounded, unfounded, out_of_order, out_of_order))
    run = harness.run()
    assert "analysts" not in failures(run)
    [step] = [step for step in run.steps if step.name == "analysts"]
    assert step.detail.startswith("1 rejected by checks, ")
    assert step.detail.endswith(", 2 unanswered")
    assert harness.desk.research.symbols_studied_since(harness.now) == frozenset()


def test_a_pitch_without_a_price_is_not_lost(harness: DailyHarness) -> None:
    def halt(request: object) -> Mapping[str, object]:  # noqa: ARG001
        harness.database.execute("DELETE FROM price_bars WHERE symbol = 'ACME'")
        return decision("fundamentals-1", "catalyst-1")

    harness.deciders = FakeLanguageModel((memo, halt))
    run = harness.run()
    assert "ACME: not sized" in run.steps[-1].detail
    [pitch] = harness.desk.research.pitches()
    [reason] = harness.desk.research.block_reasons(PRACTICE_ACCOUNT_ID, pitch.id)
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
    assert details["account"] == "Practice: 1 holdings"
    assert "ACME: No price since 2026-01-02" in details["position reviews"]
    assert run.status is not RunStatus.FAILED
    account = harness.desk_at(timedelta(days=days)).portfolio_snapshot()
    assert account is not None
    assert account.holdings[0].market_price == 20


def test_every_account_with_money_gets_its_own_order(
    harness: DailyHarness, database: sqlite3.Connection
) -> None:
    accounts = AccountService(database, FixedClock(harness.now))
    small = accounts.create_paper("Small", Decimal(100))
    half = accounts.create_paper("Half", Decimal(10_000))
    run = harness.run()
    desks = harness.desks_at(timedelta(0))
    [full_order] = harness.desk.tickets_since(harness.now)
    [half_order] = desks.of(half.id).tickets_since(harness.now)
    assert (full_order.account_id, half_order.account_id) == (PRACTICE_ACCOUNT_ID, half.id)
    assert half_order.quantity < full_order.quantity
    assert desks.of(small.id).tickets_since(harness.now) == ()
    assert full_order.pitch_id is not None
    assert desks.research.block_reasons(small.id, full_order.pitch_id)
    assert desks.research.block_reasons(half.id, full_order.pitch_id) == ()
    details = {step.name: step.detail for step in run.steps}
    assert "Small, ACME" in details["tickets"]


def test_an_order_is_judged_and_filled_only_in_its_own_account(
    harness: DailyHarness, database: sqlite3.Connection
) -> None:
    harness.deposit()
    other = AccountService(database, FixedClock(harness.now)).create_paper("Other", Decimal(10_000))
    harness.run()
    desks = harness.desks_at(timedelta(0))
    [order] = desks.of(other.id).tickets_since(harness.now)
    assert desks.find(order.id) is None
    assert desks.recheck(order).allowed
    receipt = desks.submit(order)
    assert desks.find(order.id) == receipt
    assert desks.of(other.id).holds("ACME")
    assert not harness.desk.holds("ACME")
    with pytest.raises(UnknownAccountError):
        desks.submit(order.model_copy(update={"account_id": uuid4()}))
    assert desks.find(uuid4()) is None


def test_an_account_that_cannot_be_valued_does_not_stop_the_others(
    harness: DailyHarness, database: sqlite3.Connection
) -> None:
    AccountService(database, FixedClock(harness.now)).create_paper("Other", Decimal(10_000))
    gone = OrderTicket(
        account_id=PRACTICE_ACCOUNT_ID,
        symbol="GONE",
        side=OrderSide.BUY,
        quantity=1,
        limit_price=Decimal(10),
        created_at=harness.now,
        expires_at=harness.now + timedelta(hours=1),
    )
    harness.desk.orders.add_ticket(gone)
    harness.desk.orders.record_fill(
        gone.id, price=Decimal(10), fees=Decimal(0), filled_at=harness.now
    )
    details = {step.name: step.detail for step in harness.run().steps}
    assert details["account"] == "Other: 0 holdings; Practice: no price for GONE"


def test_news_reaches_the_agents(harness: DailyHarness) -> None:
    article = Article(
        id="story",
        publisher="Paper",
        title="Acme wins a deal",
        summary="",
        url=None,
        symbols=frozenset({"ACME"}),
        published_at=harness.now - timedelta(days=1),
    )
    harness.market.news["ACME"] = (article,)
    details = {step.name: step.detail for step in harness.run().steps}
    assert details["news"] == "1 recent articles"
    assert any("Acme wins a deal" in str(request) for request in harness.analysts.requests)


@pytest.mark.parametrize(("status", "outcome"), [(404, StepStatus.DONE), (403, StepStatus.FAILED)])
def test_missing_news_stops_nothing_else(
    harness: DailyHarness, status: int, outcome: StepStatus
) -> None:
    harness.market.news["ACME"] = SourceError(httpx.URL("https://x.test"), "no", status=status)
    run = harness.run()
    assert next(step for step in run.steps if step.name == "news").status is outcome
    assert run.status is not RunStatus.FAILED


class TestRealAccount:
    """A real account gets the same ideas, sized and capped for itself."""

    @pytest.fixture
    def moomoo(self, harness: DailyHarness, tmp_path: Path) -> FakeMoomoo:
        moomoo = FakeMoomoo()
        self.book = FakeOrderBook(moomoo)
        moomoo.set("/funds", ok(FUNDS | {"us_cash": "10000"}))
        moomoo.set("/positions", ok([POSITION | {"code": "US.OWNED"}]))
        settings = Settings(_env_file=None, moomoo_session_path=tmp_path / "moomoo.json")
        save_session(settings.moomoo_session_path, harness.now, f"{READ_SCOPES} trade:write")
        harness.broker = MoomooConnection(
            settings, FixedClock(harness.now), transport=moomoo.transport, limiter=no_waiting()
        )
        return moomoo

    def test_gets_an_order_within_its_own_limit(
        self, harness: DailyHarness, moomoo: FakeMoomoo
    ) -> None:
        limits = LiveLimits(largest_order=Decimal(480), largest_day=Decimal(800))
        account = real_account(harness.database, harness.now, limits)
        run = harness.run()
        assert "TFSA, ACME: 9 shares await approval" in run.steps[-1].detail
        desks = harness.desks_at(timedelta(0))
        (ticket,) = desks.live(account).tickets_since(harness.now)
        assert (ticket.mode, ticket.limit_price) == (AccountMode.LIVE, Decimal("50.5"))
        assert desks.recheck(ticket).allowed
        assert len(harness.desk.tickets_since(harness.now)) == 1
        assert self.book.sent == []  # only a signature sends it
        assert moomoo.count("/positions") > 0
        asked = [*harness.analysts.requests, *harness.deciders.requests]
        assert asked
        assert not any("OWNED" in str(request) for request in asked)

    def test_a_cdr_of_a_company_is_not_bought_again(
        self, harness: DailyHarness, moomoo: FakeMoomoo
    ) -> None:
        cdr = {"code": "CA.ACME", "currency": "CAD", "stock_name": "Acme CDR (CAD Hedged)"}
        moomoo.set("/positions", ok([POSITION | cdr]))
        limits = LiveLimits(largest_order=Decimal(480), largest_day=Decimal(800))
        real_account(harness.database, harness.now, limits)
        shortlist = next(step for step in harness.run().steps if step.name == "shortlist")
        assert "ACME" not in shortlist.detail

    def test_a_broken_connection_stops_nothing_else(
        self, harness: DailyHarness, moomoo: FakeMoomoo
    ) -> None:
        limits = LiveLimits(largest_order=Decimal(480), largest_day=Decimal(800))
        real_account(harness.database, harness.now, limits)
        moomoo.set("/funds", lambda _: httpx.Response(502))
        run = harness.run()
        assert "TFSA" not in run.steps[-1].detail
        assert len(harness.desk.tickets_since(harness.now)) == 1

    def test_is_only_read_while_real_orders_are_off(
        self, harness: DailyHarness, moomoo: FakeMoomoo
    ) -> None:
        account = real_account(harness.database, harness.now)
        harness.run()
        paths = {request.url.path.rsplit("/", 1)[-1] for request in moomoo.requests}
        assert paths == {"funds", "positions"}
        assert self.book.sent == []
        (ticket,) = harness.desk.tickets_since(harness.now)
        assert ticket.pitch_id is not None
        reasons = harness.desk.research.block_reasons(account.id, ticket.pitch_id)
        assert reasons == ("Real orders were off for this account when the team decided.",)
