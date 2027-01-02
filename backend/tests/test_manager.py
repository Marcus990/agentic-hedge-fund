import sqlite3
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest

from agent_desk import Desk
from agent_factories import make_evidence, make_fact, make_memo, make_scorecard
from hedgefund.agents.fake import Reply
from hedgefund.agents.manager import Candidate, Decision, run_manager
from hedgefund.agents.model import RefusedError
from hedgefund.domain.influence import Influence, Level
from hedgefund.domain.portfolio import AssetKind, Holding, PortfolioSnapshot, RiskLimits
from hedgefund.domain.records import RejectionReason
from hedgefund.domain.research import AgentRole, Direction

SYMBOLS = ("ACME", "BETA", "CORP", "DELTA")


@pytest.fixture
def desk(database: sqlite3.Connection, now: datetime) -> Desk:
    """A desk with finished research on every symbol."""
    desk = Desk(database, now)
    for symbol in SYMBOLS:
        evidence = make_evidence(fact_ids=(symbol,), numbers=())
        against = make_evidence(
            fact_ids=(symbol,), numbers=(), direction=Direction.OPPOSES, statement="Sales may slow"
        )
        desk.research.add_scorecard(
            desk.run.id, make_scorecard(now, symbol=symbol, evidence=(evidence,))
        )
        desk.research.add_memo(desk.run.id, make_memo(now, symbol=symbol, evidence=(against,)))
    return desk


def decide(
    desk: Desk, now: datetime, reply: Reply, correction: Reply | None = None, **changes: Any
) -> Decision:
    """Without a `correction`, the manager repeats itself when asked for one."""
    holding = Holding(
        symbol="INDEX",
        kind=AssetKind.ETF,
        quantity=Decimal(9),
        average_cost=Decimal(1),
        market_price=Decimal(123456),
    )
    values: dict[str, Any] = {
        "candidates": [Candidate(symbol, f"{symbol} Inc") for symbol in SYMBOLS],
        "facts": [make_fact(now, id=symbol, symbol=symbol) for symbol in SYMBOLS],
        "portfolio": PortfolioSnapshot(as_of=now, cash=Decimal(123456), holdings=(holding,)),
        "limits": RiskLimits(),
        "influence": Influence(),
    }
    return run_manager(desk.session(reply, correction or reply), desk.run, **(values | changes))


def idea(symbol: str = "ACME", **changes: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "symbol": symbol,
        "evidence_refs": ["fundamentals-1"],
        "business": "Makes anvils",
        "variant_view": "Demand is underestimated",
        "response_to_skeptic": "Contracts are long, but I cannot rule out a slowdown",
        "catalysts": [{"description": "Next results", "expected_on": None}],
        "kill_criteria": ["Revenue shrinks"],
        "unknowns": ["Customer mix"],
        "suggested_weight": "0.05",
    }
    return values | changes


def test_no_ideas_is_a_normal_result(desk: Desk, now: datetime) -> None:
    assert decide(desk, now, {"ideas": []}) == Decision()
    assert desk.research.rejections(desk.run.id) == ()


def test_code_fills_in_everything_the_model_may_not_choose(desk: Desk, now: datetime) -> None:
    decision = decide(desk, now, {"ideas": [idea()]})
    [pitch] = decision.pitches
    assert pitch.company_name == "ACME Inc"
    assert pitch.created_at == now
    assert pitch.review_on == date(2026, 4, 5)
    assert pitch.bear_case == "Demand may be temporary"
    assert [item.direction for item in pitch.evidence] == [Direction.SUPPORTS, Direction.OPPOSES]
    assert pitch.valuation is None
    research = desk.research.research_for_pitch(pitch.id)
    assert research is not None
    assert research.pitch == pitch
    assert research.skeptic_memo is not None


def test_three_ideas_are_allowed_but_not_four(desk: Desk, now: datetime) -> None:
    decision = decide(desk, now, {"ideas": [idea(symbol) for symbol in SYMBOLS]})
    assert decision.pitches == ()
    assert decision.rejected[0].reason is RejectionReason.INVALID_OUTPUT
    assert len(decide(desk, now, {"ideas": [idea(s) for s in SYMBOLS[:3]]}).pitches) == 3


@pytest.mark.parametrize(
    "changes",
    [
        {"response_to_skeptic": " "},
        {"order_quantity": 100},
        {"digest": "abc"},
        {"created_at": "2020-01-01T00:00:00Z"},
        {"review_on": "2030-01-01"},
        {"max_position": "1"},
        {"evidence_refs": []},
    ],
)
def test_output_type_blocks_missing_answers_and_extra_powers(
    desk: Desk, now: datetime, changes: dict[str, Any]
) -> None:
    decision = decide(desk, now, {"ideas": [idea(**changes)]})
    assert decision.pitches == ()
    assert decision.rejected[0].reason is RejectionReason.INVALID_OUTPUT


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"symbol": "OTHER"}, "not a candidate"),
        ({"evidence_refs": ["invented-1"]}, "does not exist"),
        ({"suggested_weight": "0.0501"}, "weight"),
        ({"suggested_weight": "0"}, "weight"),
        ({"variant_view": "Sales will grow 40%"}, "40%"),
        ({"variant_view": "placeholder"}, "says nothing"),
        ({"response_to_skeptic": "TBD"}, "says nothing"),
        (
            {"catalysts": [{"description": "Results", "expected_on": "2026-02-03"}]},
            "catalyst date",
        ),
    ],
)
def test_bad_idea_is_blocked_without_discarding_good_ones(
    desk: Desk, now: datetime, changes: dict[str, Any], problem: str
) -> None:
    decision = decide(desk, now, {"ideas": [idea(**changes), idea("BETA")]})
    assert [pitch.symbol for pitch in decision.pitches] == ["BETA"]
    [attempt] = decision.rejected
    assert problem in attempt.problems[0]
    assert desk.research.rejections(desk.run.id) == (attempt,)


def test_only_rejected_ideas_are_sent_back(desk: Desk, now: datetime) -> None:
    wrong = idea(variant_view="Sales will grow 40%")
    first = {"ideas": [wrong, idea("BETA")]}
    # It also repeats a finished idea and slips in a new one.
    second = {"ideas": [idea(), idea("BETA"), idea("CORP")]}
    decision = decide(desk, now, first, second)
    assert [pitch.symbol for pitch in decision.pitches] == ["BETA", "ACME"]
    assert decision.rejected == desk.research.rejections(desk.run.id) == ()
    assert [item.symbol for item in desk.research.first_tries(desk.run.id)] == ["ACME"]
    request = desk.model.requests[1]
    assert "40%" in str(request.data["problems"])
    assert "BETA" not in str(request.data["rejected_answer"])


def test_an_idea_may_be_withdrawn(desk: Desk, now: datetime) -> None:
    decision = decide(desk, now, {"ideas": [idea(suggested_weight="0")]}, {"ideas": []})
    assert decision == Decision()


def test_good_ideas_survive_a_failed_correction(desk: Desk, now: datetime) -> None:
    first = {"ideas": [idea(suggested_weight="0"), idea("BETA")]}
    decision = decide(desk, now, first, RefusedError(None))
    assert [pitch.symbol for pitch in decision.pitches] == ["BETA"]
    assert [item.reason for item in decision.rejected] == [RejectionReason.REFUSED]


def test_repeated_symbol_is_ambiguous_so_both_are_blocked(desk: Desk, now: datetime) -> None:
    decision = decide(desk, now, {"ideas": [idea(), idea(suggested_weight="0.01")]})
    assert decision.pitches == ()
    assert len(decision.rejected) == 2


def test_candidates_need_finished_research(desk: Desk, now: datetime) -> None:
    desk.research.add_scorecard(desk.run.id, make_scorecard(now, symbol="NOMEMO"))
    unfinished = [Candidate("NOMEMO", "No Memo"), Candidate("NONE", "None")]
    assert decide(desk, now, {"ideas": []}, candidates=unfinished) == Decision()
    assert desk.model.requests == []


def test_an_empty_account_makes_no_call(desk: Desk, now: datetime) -> None:
    empty = PortfolioSnapshot(as_of=now, cash=Decimal(0))
    assert decide(desk, now, {"ideas": []}, portfolio=empty) == Decision()
    assert desk.model.requests == []


def test_manager_sees_shares_and_limits_but_no_amounts(desk: Desk, now: datetime) -> None:
    decide(desk, now, {"ideas": []})
    [request] = desk.model.requests
    assert request.data["portfolio"] == {
        "cash": Decimal("0.1000"),
        "holdings": [
            {"symbol": "INDEX", "kind": "etf", "sector": None, "weight": Decimal("0.9000")}
        ],
    }
    assert request.data["limits"] == RiskLimits().model_dump()
    assert "123456" not in request.rendered


def test_model_failure_gives_no_pitches(desk: Desk, now: datetime) -> None:
    decision = decide(desk, now, RefusedError(None))
    assert decision.pitches == ()
    assert decision.rejected[0].reason is RejectionReason.REFUSED
    assert decision.rejected[0].symbol is None


class TestInfluence:
    def doubt(self, desk: Desk, now: datetime, agent: AgentRole = AgentRole.CATALYST) -> None:
        against = make_evidence(fact_ids=("ACME",), numbers=(), direction=Direction.OPPOSES)
        card = make_scorecard(now, agent=agent, score=1, evidence=(against,))
        desk.research.add_scorecard(desk.run.id, card)

    def seen(self, desk: Desk) -> dict[str, Any]:
        [request] = desk.model.requests
        candidates: Any = request.data["candidates"]
        return {item["symbol"]: item for item in candidates}

    def test_the_manager_sees_how_much_each_analyst_counts(self, desk: Desk, now: datetime) -> None:
        self.doubt(desk, now)
        decide(
            desk, now, {"ideas": []}, influence=Influence(agents={AgentRole.CATALYST: Level.LOW})
        )
        acme = self.seen(desk)["ACME"]
        assert acme["team_score"] == Decimal("3.25")
        shares = {card["agent"]: card["influence"] for card in acme["scorecards"]}
        assert shares == {"fundamentals": Decimal("0.75"), "catalyst": Decimal("0.25")}

    def test_a_company_the_team_leans_against_is_left_out(self, desk: Desk, now: datetime) -> None:
        self.doubt(desk, now)
        decision = decide(desk, now, {"ideas": [idea()]})
        assert decision.pitches == ()
        assert decision.rejected[-1].problems == ("ACME was not a candidate",)

    def test_nobody_is_asked_when_no_company_is_left(self, desk: Desk, now: datetime) -> None:
        self.doubt(desk, now)
        only = [Candidate("ACME", "ACME Inc")]
        assert decide(desk, now, {"ideas": []}, candidates=only) == Decision()
        assert desk.model.requests == []
