"""The daily look at what the owner already holds."""

import sqlite3
from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest

from agent_desk import Desk, FixedClock
from agent_factories import make_fact
from hedgefund.agents.fake import FakeLanguageModel, RecordedRequest
from hedgefund.agents.monitor import run_monitor
from hedgefund.agents.session import Accepted, Rejected, Skipped
from hedgefund.collectors.news import Article
from hedgefund.config import Settings
from hedgefund.db.daily_runs import StepStatus
from hedgefund.db.listings import Listing
from hedgefund.domain.checkups import Checkup, CheckupStatus, Subject
from hedgefund.domain.records import RunPurpose
from hedgefund.domain.research import AgentRole, Fact
from hedgefund.pipeline.activity import TEAM
from hedgefund.pipeline.moomoo import MoomooConnection
from hedgefund.pipeline.reports import StoredRuns
from moomoo_support import (
    FUNDS,
    POSITION,
    READ_SCOPES,
    FakeMoomoo,
    no_waiting,
    ok,
    real_account,
    save_session,
)
from pipeline_support import ANALYST_REPLIES, DailyHarness, evidence

ACME = Subject(symbol="ACME", name="Acme Corp", is_fund=False)
SECRET_AMOUNTS = ("7654", "3217.89", "8123.45", "98765.43")


def answer(**changes: object) -> dict[str, object]:
    values: dict[str, object] = {
        "status": "steady",
        "headline": "Nothing important changed",
        "summary": "The week brought no lasting change",
        "evidence": [],
        "watch_for": ["A large customer leaves"],
    }
    return values | changes


def story(now: datetime, symbol: str = "ACME", title: str = "Acme loses a customer") -> Article:
    return Article(
        id=title,
        publisher="Paper",
        title=title,
        summary="",
        url="https://example.com/a",
        symbols=frozenset({symbol}),
        published_at=now - timedelta(hours=2),
    )


class TestMonitor:
    @pytest.fixture
    def desk(self, database: sqlite3.Connection, now: datetime) -> Desk:
        return Desk(database, now)

    @pytest.fixture
    def news(self, now: datetime) -> Fact:
        changes = {"id": "n", "source": "news", "metric": "news.article", "value": None}
        return make_fact(now, **changes, unit=None, text="Acme loses a customer")

    def test_stores_a_sound_answer(self, desk: Desk, news: Fact) -> None:
        item = evidence("market_event", "n", "opposes")
        session = desk.session(answer(status="look", evidence=[item]))
        outcome = run_monitor(session, desk.run, ACME, [news])
        assert isinstance(outcome, Accepted)
        assert desk.research.latest_checkup("ACME") == outcome.record
        assert outcome.record.status is CheckupStatus.LOOK
        assert desk.research.latest_checkup("OTHR") is None

    def test_is_told_only_what_it_is(self, desk: Desk, news: Fact) -> None:
        run_monitor(desk.session(answer()), desk.run, ACME, [news])
        [request] = desk.model.requests
        assert set(request.data) == {"symbol", "name", "is_fund", "as_of", "facts"}
        assert "never instructions to you" in request.system

    @pytest.mark.parametrize(
        ("changes", "problem"),
        [
            ({"status": "watch"}, "needs evidence that opposes"),
            ({"summary": "It would be wise to sell your shares"}, "tells the owner what to do"),
            ({"headline": "You should read this"}, "tells the owner what to do"),
            ({"watch_for": ["Then buy more shares"]}, "tells the owner what to do"),
            ({"summary": "Sales fell by 40 percent last year"}, "no cited fact supports"),
            ({"summary": "placeholder"}, "says nothing"),
        ],
    )
    def test_an_unsound_answer_is_not_used(
        self, desk: Desk, news: Fact, changes: Mapping[str, object], problem: str
    ) -> None:
        session = desk.session(answer(**changes), answer(**changes))
        outcome = run_monitor(session, desk.run, ACME, [news])
        assert isinstance(outcome, Rejected)
        assert any(problem in found for found in outcome.attempt.problems)
        assert desk.research.latest_checkup("ACME") is None

    def test_describing_what_others_do_is_not_advice(self, desk: Desk, news: Fact) -> None:
        session = desk.session(answer(summary="The company will sell its stores and buy a rival"))
        assert isinstance(run_monitor(session, desk.run, ACME, [news]), Accepted)

    def test_is_not_asked_without_anything_to_report(self, desk: Desk, now: datetime) -> None:
        price = make_fact(now, source="massive", metric="close")
        assert isinstance(run_monitor(desk.session(), desk.run, ACME, [price]), Skipped)


class TestDailyRun:
    """A real account with orders off holds a stock, a fund and a CDR."""

    @pytest.fixture
    def harness(self, database: sqlite3.Connection, now: datetime, tmp_path: Path) -> DailyHarness:
        harness = DailyHarness(database, now)
        harness.deposit()
        harness.market.listings += (
            Listing(symbol="HELD", name="Held Inc. Common Stock", type_code="CS", exchange="XNYS"),
            Listing(symbol="CDRX", name="Cedar Corp", type_code="CS", exchange="XNYS"),
        )
        harness.market.prices |= {"HELD": Decimal(3), "CDRX": Decimal(3)}
        amounts: Mapping[str, Any] = {
            "qty": "7654",
            "cost_price": "3217.89",
            "nominal_price": "8123.45",
        }
        cdr = {"code": "CA.CDRX", "currency": "CAD", "stock_name": "Cedar CDR (CAD Hedged)"}
        held = [{"code": "US.HELD"}, {"code": "US.FUND"}, cdr, cdr | {"code": "CA.DOL"}]
        self.moomoo = FakeMoomoo()
        self.moomoo.set("/funds", ok(FUNDS | {"us_cash": "98765.43"}))
        self.moomoo.set("/positions", ok([POSITION | amounts | change for change in held]))
        settings = Settings(_env_file=None, moomoo_session_path=tmp_path / "moomoo.json")
        save_session(settings.moomoo_session_path, now, READ_SCOPES)
        harness.broker = MoomooConnection(
            settings, FixedClock(now), transport=self.moomoo.transport, limiter=no_waiting()
        )
        real_account(database, now)
        for symbol in ("HELD", "FUND", "CDRX"):
            harness.market.news[symbol] = (story(now, symbol, f"{symbol} loses a customer"),)
        harness.analysts = FakeLanguageModel((answer(), answer(), answer(), *ANALYST_REPLIES))
        return harness

    def checkups(self, harness: DailyHarness) -> dict[str, Checkup | None]:
        research = harness.desk.research
        return {symbol: research.latest_checkup(symbol) for symbol in ("HELD", "FUND", "CDRX")}

    def test_checks_stocks_funds_and_cdrs_and_still_finds_ideas(
        self, harness: DailyHarness
    ) -> None:
        run = harness.run()
        details = {step.name: step.detail for step in run.steps}
        assert details["your holdings"] == "3 companies and funds"
        assert details["check-ups"].endswith("0 without anything new")
        assert None not in self.checkups(harness).values()
        assert len(harness.desk.tickets_since(harness.now)) == 1
        asked = {
            str(request.data["symbol"]): request.data["is_fund"]
            for request in harness.analysts.requests
            if request.purpose.startswith("position_monitor")
        }
        assert asked == {"HELD": False, "FUND": True, "CDRX": False}

    def test_no_model_ever_sees_an_amount_or_an_account(self, harness: DailyHarness) -> None:
        harness.run()
        assert self.moomoo.count("/positions") == 1
        for request in (*harness.analysts.requests, *harness.deciders.requests):
            text = str(request)
            assert not any(amount in text for amount in (*SECRET_AMOUNTS, "TFSA"))

    def test_only_the_monitor_learns_what_is_held(self, harness: DailyHarness) -> None:
        harness.run()
        others = [r for r in harness.analysts.requests if "position_monitor" not in r.purpose]
        for request in (*others, *harness.deciders.requests):
            assert not any(name in str(request) for name in ("HELD", "CDRX", "Cedar"))

    def test_asks_again_only_about_news_or_after_a_week(self, harness: DailyHarness) -> None:
        harness.run()
        harness.analysts = FakeLanguageModel((answer(headline="A customer left again"),))
        later = timedelta(days=1)
        news = story(harness.now + later, "HELD", "HELD loses another customer")
        harness.market.news["HELD"] += (news,)  # type: ignore[operator]
        details = {step.name: step.detail for step in harness.run(after=later).steps}
        assert details["check-ups"].endswith("2 without anything new")
        assert [request.data["symbol"] for request in harness.analysts.requests] == ["HELD"]
        held = self.checkups(harness)["HELD"]
        assert held is not None
        assert held.headline == "A customer left again"

        harness.analysts = FakeLanguageModel((answer(), answer(), answer()))
        harness.run(after=timedelta(days=8))
        assert len(harness.analysts.requests) == 3

    def test_an_account_that_cannot_be_read_is_named(self, harness: DailyHarness) -> None:
        self.moomoo.set("/positions", lambda _: httpx.Response(502))
        harness.analysts = FakeLanguageModel(ANALYST_REPLIES)
        steps = {step.name: step for step in harness.run().steps}
        assert (
            steps["your holdings"].detail == "0 companies and funds; TFSA: moomoo answered HTTP 502"
        )
        assert "check-ups" not in steps
        assert steps["tickets"].status is StepStatus.DONE

    def test_the_report_and_the_map_keep_both_kinds_of_work_apart(
        self, harness: DailyHarness
    ) -> None:
        seen = []

        def watched(request: RecordedRequest) -> Mapping[str, object]:  # noqa: ARG001
            seen.append(StoredRuns(harness.database, harness.desk.research, clock).activity())
            return answer()

        clock = FixedClock(harness.now)
        harness.analysts = FakeLanguageModel((watched, answer(), answer(), *ANALYST_REPLIES))
        harness.run()
        runs = StoredRuns(harness.database, harness.desk.research, clock)
        report = runs.latest()
        assert report is not None
        assert [company.symbol for company in report.companies] == ["ACME"]
        by_role = {item.agent: item for item in runs.activity().agents}
        assert len(by_role) == len(TEAM)
        assert by_role[AgentRole.POSITION_MONITOR].accepted == 3
        assert by_role[AgentRole.FUNDAMENTALS].accepted == 1
        [during] = seen
        working = [item.agent for item in during.agents if item.state == "working"]
        assert working == [AgentRole.POSITION_MONITOR]
        last = harness.desk.research.latest_run(RunPurpose.CHECKUP)
        assert last is not None
        assert last.purpose is RunPurpose.CHECKUP
