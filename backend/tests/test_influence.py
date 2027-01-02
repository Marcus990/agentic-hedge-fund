import sqlite3
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent_factories import make_evidence, make_fact, make_scorecard
from hedgefund.agents.fake import FakeLanguageModel
from hedgefund.agents.roles import ANALYSTS
from hedgefund.domain.influence import (
    AGENT_DIALS,
    SOURCE_DIALS,
    Influence,
    Level,
)
from hedgefund.domain.research import AgentRole, Fact, Scorecard
from pipeline_support import ANALYST_REPLIES, DailyHarness, decision, memo


@pytest.fixture
def facts(now: datetime) -> dict[str, Fact]:
    return {name: make_fact(now, id=name, source=name) for name in ("sec", "news", "steam", "new")}


def card(now: datetime, agent: AgentRole, score: int, *cited: str) -> Scorecard:
    evidence = (make_evidence(fact_ids=cited, numbers=()),) if cited else ()
    return make_scorecard(now, agent=agent, score=score, evidence=evidence)


def test_every_analyst_and_every_source_it_reads_has_a_dial() -> None:
    assert {role.agent for role in ANALYSTS} == set(AGENT_DIALS)
    assert {source for role in ANALYSTS for source in role.sources} == set(SOURCE_DIALS)


def test_every_study_is_named_in_the_docs() -> None:
    text = (Path(__file__).parents[2] / "docs" / "INFLUENCE.md").read_text()
    studies = {dial.study for dial in (*AGENT_DIALS.values(), *SOURCE_DIALS.values())} - {None}
    assert all(f"({study})" in text for study in studies)


def test_an_analyst_counts_by_its_level_and_its_sources(
    now: datetime, facts: dict[str, Fact]
) -> None:
    cards = (
        card(now, AgentRole.FUNDAMENTALS, 5, "sec"),
        card(now, AgentRole.CATALYST, 2, "sec", "news"),
        card(now, AgentRole.TREND_SCOUT, 1, "steam"),
    )
    shares = Influence().weigh(cards, facts)
    # Levels 3, 2 and 1 times source averages 3, 2 and 1.
    assert shares == {
        AgentRole.FUNDAMENTALS: Decimal(9) / 14,
        AgentRole.CATALYST: Decimal(4) / 14,
        AgentRole.TREND_SCOUT: Decimal(1) / 14,
    }
    assert Influence().team_score(cards, facts) == Decimal("3.86")


def test_turning_a_source_up_gives_who_cites_it_more_say(
    now: datetime, facts: dict[str, Fact]
) -> None:
    cards = (
        card(now, AgentRole.FUNDAMENTALS, 5, "sec"),
        card(now, AgentRole.TREND_SCOUT, 1, "steam"),
    )
    usual = Influence().team_score(cards, facts)
    louder = Influence(sources={"steam": Level.HIGH}).team_score(cards, facts)
    assert usual is not None
    assert louder is not None
    assert louder < usual


def test_a_score_without_evidence_counts_little(now: datetime, facts: dict[str, Fact]) -> None:
    cards = (card(now, AgentRole.FUNDAMENTALS, 5), card(now, AgentRole.FILINGS, 1, "sec"))
    assert Influence().weigh(cards, facts)[AgentRole.FUNDAMENTALS] == Decimal("0.25")


def test_an_unknown_source_counts_as_normal(facts: dict[str, Fact]) -> None:
    assert Influence().of_source("new") is Level.NORMAL
    assert Influence().usable(facts.values()) == tuple(facts.values())


def test_nobody_who_counts_means_no_score(now: datetime, facts: dict[str, Fact]) -> None:
    cards = (card(now, AgentRole.TREND_SCOUT, 5, "steam"),)
    influence = Influence(agents={AgentRole.TREND_SCOUT: Level.OFF})
    assert influence.team_score(cards, facts) is None


@pytest.mark.parametrize(
    "levels",
    [
        {"sources": {"sec": "off"}},
        {"agents": {"fundamentals": "off", "filings": "off"}},
        {"agents": {"skeptic": "off"}},
        {"agents": {"portfolio_manager": "high"}},
        {"sources": {"made_up": "low"}},
        {"sources": {"news": "extreme"}},
    ],
)
def test_what_keeps_ideas_honest_cannot_be_turned_off(levels: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Influence.model_validate(levels)


class TestDailyRun:
    @pytest.fixture
    def harness(self, database: sqlite3.Connection, now: datetime) -> DailyHarness:
        harness = DailyHarness(database, now)
        harness.deposit()
        return harness

    def set(self, harness: DailyHarness, influence: Influence) -> None:
        """The levels of a phone that is paired."""
        harness.database.execute("PRAGMA foreign_keys = OFF")
        body = influence.model_dump_json()
        harness.database.execute(
            "INSERT INTO influence_changes (body, changed_at, device_id) VALUES (?, ?, 'phone')",
            (body, harness.now.isoformat()),
        )

    def test_an_analyst_that_is_off_is_not_asked(self, harness: DailyHarness) -> None:
        self.set(harness, Influence(agents={AgentRole.CATALYST: Level.OFF}))
        harness.analysts = FakeLanguageModel((ANALYST_REPLIES[0], ANALYST_REPLIES[2]))
        harness.deciders = FakeLanguageModel((memo, {"ideas": []}))
        harness.run()
        assert len(harness.analysts.requests) == 2

    def test_a_source_that_is_off_reaches_only_the_skeptic(self, harness: DailyHarness) -> None:
        self.set(harness, Influence(sources={"massive": Level.OFF}))
        harness.run()
        assert harness.analysts.requests
        assert not any("massive:" in str(request) for request in harness.analysts.requests)
        assert "massive:" in str(harness.deciders.requests[0])

    def test_no_level_replaces_the_evidence_an_idea_needs(self, harness: DailyHarness) -> None:
        self.set(
            harness,
            Influence(
                agents={AgentRole.CATALYST: Level.HIGH, AgentRole.FUNDAMENTALS: Level.OFF},
                sources={"news": Level.HIGH},
            ),
        )
        harness.analysts = FakeLanguageModel(ANALYST_REPLIES[1:])
        only_events = decision("catalyst-1")
        harness.deciders = FakeLanguageModel((memo, only_events, only_events))
        harness.run()
        assert len(harness.desk.tickets_since(harness.now)) == 0
