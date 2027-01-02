import re
import sqlite3
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from agent_desk import FixedClock
from hedgefund.agents.fake import FakeLanguageModel, RecordedRequest
from hedgefund.agents.model import ModelTimeoutError, RateLimitedError
from hedgefund.db.daily_runs import DailyRunRepository
from hedgefund.domain.activity import ActivityState, AgentActivity, SourceActivity, TeamActivity
from hedgefund.domain.records import RunOutcome
from hedgefund.domain.research import AgentRole
from hedgefund.pipeline import daily
from hedgefund.pipeline.activity import STEP_SOURCES, TEAM
from hedgefund.pipeline.reports import StoredRuns
from hedgefund.pipeline.run_log import ABANDONED_AFTER
from pipeline_support import ANALYST_REPLIES, DailyHarness, memo


@pytest.fixture
def harness(database: sqlite3.Connection, now: datetime) -> DailyHarness:
    harness = DailyHarness(database, now)
    harness.deposit()
    return harness


def look(harness: DailyHarness, *, after: timedelta = timedelta(0)) -> TeamActivity:
    clock = FixedClock(harness.now + after)
    return StoredRuns(harness.database, harness.desk.research, clock).activity()


def agent(team: TeamActivity, role: AgentRole) -> AgentActivity:
    return next(item for item in team.agents if item.agent is role)


def source(team: TeamActivity, name: str) -> SourceActivity:
    return next(item for item in team.sources if item.source == name)


def test_the_team_is_known_before_its_first_run(harness: DailyHarness) -> None:
    team = look(harness)
    assert (team.outcome, team.current_step) == (None, None)
    assert {item.state for item in (*team.agents, *team.sources)} == {ActivityState.IDLE}
    assert len(team.agents) == len(TEAM)


def test_every_source_that_an_agent_reads_is_on_the_map(harness: DailyHarness) -> None:
    team = look(harness)
    known = {item.source for item in team.sources}
    assert {inflow.source for item in team.agents for inflow in item.reads} <= known


def test_every_step_with_a_source_exists() -> None:
    code = Path(daily.__file__).read_text()
    steps = set(re.findall(r"log\.(?:require|attempt)\(\s*\"([^\"]+)\"", code))
    assert set(STEP_SOURCES) <= steps
    assert {member.step for member in TEAM} <= steps


def test_a_finished_run_shows_what_flowed(harness: DailyHarness) -> None:
    harness.run()
    team = look(harness)
    assert team.outcome is RunOutcome.FINISHED
    fundamentals = agent(team, AgentRole.FUNDAMENTALS)
    assert (fundamentals.state, fundamentals.accepted) == (ActivityState.DONE, 1)
    facts = {inflow.source: inflow.facts for inflow in fundamentals.reads}
    assert (facts["sec"] or 0) > 0
    assert agent(team, AgentRole.CREATOR_CROWD).state is ActivityState.IDLE
    assert agent(team, AgentRole.SKEPTIC).hears
    manager = agent(team, AgentRole.PORTFOLIO_MANAGER)
    assert (manager.state, manager.reads) == (ActivityState.DONE, ())
    prices = source(team, "massive")
    assert prices.state is ActivityState.DONE
    assert prices.steps[0].name == "prices"


def test_a_manager_that_finds_nothing_has_still_done_its_work(harness: DailyHarness) -> None:
    harness.deciders = FakeLanguageModel((memo, {"ideas": []}))
    harness.run()
    manager = agent(look(harness), AgentRole.PORTFOLIO_MANAGER)
    assert (manager.state, manager.accepted) == (ActivityState.DONE, 0)


def test_shows_who_is_working_while_it_happens(harness: DailyHarness) -> None:
    seen: list[TeamActivity] = []

    def watched(request: RecordedRequest) -> Mapping[str, object]:
        seen.append(look(harness))
        return memo(request)

    harness.deciders = FakeLanguageModel((watched, {"ideas": []}))
    harness.run()
    [team] = seen
    assert (team.outcome, team.current_step) == (RunOutcome.RUNNING, "skeptic")
    skeptic = agent(team, AgentRole.SKEPTIC)
    assert (skeptic.state, skeptic.symbol) == (ActivityState.WORKING, "ACME")
    assert agent(team, AgentRole.FUNDAMENTALS).state is ActivityState.DONE
    assert agent(team, AgentRole.PORTFOLIO_MANAGER).state is ActivityState.WAITING


def test_shows_which_source_is_being_read(harness: DailyHarness) -> None:
    runs = DailyRunRepository(harness.database)
    run = runs.start(harness.now, abandoned_after=ABANDONED_AFTER)
    runs.update(run.model_copy(update={"current_step": "trends"}))
    team = look(harness)
    assert source(team, "steam").state is ActivityState.WORKING
    assert source(team, "sec").state is ActivityState.WAITING
    later = look(harness, after=ABANDONED_AFTER)
    assert later.current_step is None
    assert source(later, "steam").state is ActivityState.IDLE


def test_an_agent_without_a_usable_answer_has_failed(harness: DailyHarness) -> None:
    harness.analysts = FakeLanguageModel(
        (ANALYST_REPLIES[0], RateLimitedError(None), ANALYST_REPLIES[2])
    )
    harness.deciders = FakeLanguageModel((ModelTimeoutError("too long"),))
    harness.run()
    team = look(harness)
    catalyst = agent(team, AgentRole.CATALYST)
    assert (catalyst.state, catalyst.rejected) == (ActivityState.FAILED, 1)
    assert agent(team, AgentRole.SKEPTIC).state is ActivityState.FAILED
    assert agent(team, AgentRole.PORTFOLIO_MANAGER).state is ActivityState.IDLE


def test_a_failed_source_says_so(harness: DailyHarness) -> None:
    harness.market.fetch_listings = _broken  # type: ignore[method-assign]
    harness.run()
    massive = source(look(harness), "massive")
    assert massive.state is ActivityState.FAILED
    assert [step.name for step in massive.steps if step.failed] == ["listings"]


def _broken() -> tuple[object, ...]:
    raise RuntimeError("private")
