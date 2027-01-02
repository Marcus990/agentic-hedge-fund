import sqlite3
from datetime import datetime
from typing import Any

import pytest

from agent_desk import Desk
from agent_factories import make_fact, make_scorecard
from hedgefund.agents.session import Accepted, Outcome, Rejected, Skipped
from hedgefund.agents.skeptic import run_skeptic
from hedgefund.domain.records import RejectionReason
from hedgefund.domain.research import Fact, SkepticMemo


@pytest.fixture
def desk(database: sqlite3.Connection, now: datetime) -> Desk:
    return Desk(database, now)


def facts(now: datetime) -> list[Fact]:
    return [
        make_fact(now, source="sec", metric="fundamentals.revenue"),
        make_fact(now, id="short", source="finra", metric="short_interest", value="5000"),
    ]


def rebuttal(**changes: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "headline": "Demand may not last",
        "strongest_case": "Short sellers are active",
        "evidence": [
            {
                "kind": "market_event",
                "direction": "opposes",
                "statement": "Traders are short 5,000 shares",
                "fact_ids": ["short"],
                "numbers": [{"fact_id": "short", "value": "5000"}],
            }
        ],
        "missing_evidence": ["Customer contracts"],
        "kill_criteria": ["Revenue shrinks"],
    }
    return values | changes


def challenge(desk: Desk, now: datetime, reply: dict[str, Any]) -> Outcome[SkepticMemo]:
    desk.research.add_scorecard(desk.run.id, make_scorecard(now))
    """The reply is repeated if the skeptic is asked to correct it."""
    return run_skeptic(desk.session(reply, reply), desk.run, "ACME", facts(now))


def test_memo_is_stored_after_one_call(desk: Desk, now: datetime) -> None:
    outcome = challenge(desk, now, rebuttal())
    assert isinstance(outcome, Accepted)
    assert desk.research.memo(desk.run.id, "ACME") == outcome.record
    [request] = desk.model.requests
    assert "A steady business" in request.rendered
    assert "short_interest" in request.rendered


def test_nothing_to_challenge_means_no_call(desk: Desk, now: datetime) -> None:
    assert isinstance(run_skeptic(desk.session(), desk.run, "ACME", facts(now)), Skipped)
    desk.research.add_scorecard(desk.run.id, make_scorecard(now))
    assert isinstance(run_skeptic(desk.session(), desk.run, "ACME", []), Skipped)
    assert desk.model.requests == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"headline": "Demand may not last", "strongest_case": "Sales will fall 30%"}, "30%"),
        ({"strongest_case": "placeholder"}, "says nothing"),
        ({"evidence": [rebuttal()["evidence"][0] | {"direction": "supports"}]}, "supporting"),
        ({"evidence": [rebuttal()["evidence"][0] | {"kind": "fundamentals"}]}, "cannot back"),
    ],
)
def test_bad_memo_is_blocked(
    desk: Desk, now: datetime, changes: dict[str, Any], problem: str
) -> None:
    outcome = challenge(desk, now, rebuttal(**changes))
    assert isinstance(outcome, Rejected)
    assert problem in outcome.attempt.problems[0]
    assert desk.research.memo(desk.run.id, "ACME") is None


def test_a_memo_may_be_corrected_once(desk: Desk, now: datetime) -> None:
    desk.research.add_scorecard(desk.run.id, make_scorecard(now))
    wrong = rebuttal(evidence=[rebuttal()["evidence"][0] | {"kind": "fundamentals"}])
    outcome = run_skeptic(desk.session(wrong, rebuttal()), desk.run, "ACME", facts(now))
    assert isinstance(outcome, Accepted)
    assert desk.research.memo(desk.run.id, "ACME") == outcome.record
    assert "cannot back" in str(desk.model.requests[1].data["problems"])


def test_memo_needs_a_way_to_be_proved_wrong(desk: Desk, now: datetime) -> None:
    outcome = challenge(desk, now, rebuttal(kill_criteria=[]))
    assert isinstance(outcome, Rejected)
    assert outcome.attempt.reason is RejectionReason.INVALID_OUTPUT
