"""Compares finished research and proposes at most a few pitches."""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import timedelta
from decimal import Decimal

from hedgefund.agents.drafts import DecisionDraft, IdeaDraft
from hedgefund.agents.prompts import Prompt
from hedgefund.agents.session import AgentSession, Assignment, Rejected
from hedgefund.agents.verification import verify_pitch
from hedgefund.domain.influence import NEUTRAL_SCORE, Influence
from hedgefund.domain.portfolio import PortfolioSnapshot, RiskLimits
from hedgefund.domain.records import RejectedAttempt, RejectionReason, ResearchRun
from hedgefund.domain.research import AgentRole, Evidence, Fact, Pitch, Scorecard, SkepticMemo

PROMPT = Prompt(("portfolio_manager.v3", "pitch_evidence.v1"))
REVIEW_AFTER = timedelta(days=90)
_WEIGHT_PLACES = Decimal("0.0001")
_SHARE_PLACES = Decimal("0.01")


@dataclass(frozen=True)
class Candidate:
    symbol: str
    company_name: str


@dataclass(frozen=True)
class Decision:
    """No pitches is the normal result."""

    pitches: tuple[Pitch, ...] = ()
    rejected: tuple[RejectedAttempt, ...] = ()


@dataclass(frozen=True)
class _Case:
    """One candidate with its finished research."""

    candidate: Candidate
    scorecards: tuple[Scorecard, ...]
    memo: SkepticMemo
    shares: Mapping[AgentRole, Decimal]
    team_score: Decimal

    @property
    def evidence(self) -> Mapping[str, Evidence]:
        """What a pitch may rely on, by a reference that code assigns."""
        return {
            f"{card.agent}-{position}": item
            for card in self.scorecards
            for position, item in enumerate(card.evidence, start=1)
        }

    def describe(self) -> dict[str, object]:
        hidden = {"id", "created_at", "symbol"}
        views = [
            {
                **card.model_dump(exclude=hidden | {"evidence"}),
                "influence": self.shares[card.agent].quantize(_SHARE_PLACES),
            }
            for card in self.scorecards
        ]
        return {
            "symbol": self.candidate.symbol,
            "company_name": self.candidate.company_name,
            "team_score": self.team_score,
            "scorecards": views,
            "evidence": [
                {"ref": ref, **item.model_dump(exclude={"fact_ids"})}
                for ref, item in self.evidence.items()
            ],
            "skeptic": self.memo.model_dump(exclude=hidden),
        }


type _Failure = tuple[IdeaDraft, tuple[str, ...]]


@dataclass(frozen=True)
class _Review:
    """Ideas sorted by whether they passed every check."""

    pitches: list[Pitch] = field(default_factory=list)
    failed: list[_Failure] = field(default_factory=list)


def run_manager(
    session: AgentSession,
    run: ResearchRun,
    candidates: Iterable[Candidate],
    facts: Iterable[Fact],
    *,
    portfolio: PortfolioSnapshot,
    limits: RiskLimits,
    influence: Influence,
) -> Decision:
    """Turn stored research into verified pitches.

    A candidate needs a scorecard and a skeptic memo, because the manager must
    answer the skeptic. One that the team leans against, by the owner's own weights, is
    left out. Each idea is checked alone, so one bad idea does not
    discard the others. Only the bad ones are sent back, once, to be corrected.
    """
    known = {fact.id: fact for fact in facts}
    cases = {
        case.candidate.symbol: case for case in _cases(session, run, candidates, known, influence)
    }
    if not cases or portfolio.total_value <= 0:
        return Decision()
    task = Assignment(run, AgentRole.PORTFOLIO_MANAGER, PROMPT)
    data = {
        "as_of": run.cutoff,
        "candidates": [case.describe() for case in cases.values()],
        "portfolio": _describe_portfolio(portfolio),
        "limits": limits.model_dump(),
    }

    def review(ideas: Sequence[IdeaDraft]) -> _Review:
        """Keep the sound ideas, and say what is wrong with the others."""
        mentions = Counter(idea.symbol for idea in ideas)
        result = _Review()
        for idea in ideas:
            case = cases.get(idea.symbol)
            problems = _check_idea(idea, case, limits)
            if mentions[idea.symbol] > 1:
                problems.append(f"{idea.symbol} was proposed more than once")
            pitch = None
            if case is not None and not problems:
                pitch = _to_pitch(session, idea, case)
                problems += verify_pitch(pitch, known, run.cutoff)
            if pitch is None or problems:
                result.failed.append((idea, tuple(problems)))
            else:
                session.research.add_pitch(run.id, pitch)
                result.pitches.append(pitch)
        return result

    def reject(failed: Iterable[_Failure], *, retried: bool) -> tuple[RejectedAttempt, ...]:
        return tuple(
            session.reject(
                replace(task, symbol=idea.symbol),
                RejectionReason.FAILED_CHECKS,
                problems,
                idea,
                retried=retried,
            ).attempt
            for idea, problems in failed
        )

    draft = session.ask(task, data, DecisionDraft)
    if isinstance(draft, Rejected):
        return Decision(rejected=(draft.attempt,))
    first = review(draft.ideas)
    if not first.failed:
        return Decision(tuple(first.pitches))

    reject(first.failed, retried=True)
    wrong = DecisionDraft(ideas=tuple(idea for idea, _ in first.failed))
    problems = tuple(
        f"{idea.symbol}: {problem}" for idea, found in first.failed for problem in found
    )
    corrected = session.correct(task, data, wrong, problems)
    if isinstance(corrected, Rejected):
        return Decision(tuple(first.pitches), (corrected.attempt,))
    # Only a rejected idea may come back. Repeated good ideas and new ones are ignored.
    open_symbols = {idea.symbol for idea in wrong.ideas}
    second = review([idea for idea in corrected.ideas if idea.symbol in open_symbols])
    return Decision(
        (*first.pitches, *second.pitches),
        reject(second.failed, retried=False),
    )


def _cases(
    session: AgentSession,
    run: ResearchRun,
    candidates: Iterable[Candidate],
    facts: Mapping[str, Fact],
    influence: Influence,
) -> Iterable[_Case]:
    for candidate in candidates:
        scorecards = session.research.scorecards(run.id, candidate.symbol)
        memo = session.research.memo(run.id, candidate.symbol)
        score = influence.team_score(scorecards, facts)
        if score is not None and score >= NEUTRAL_SCORE and memo is not None:
            yield _Case(candidate, scorecards, memo, influence.weigh(scorecards, facts), score)


def _describe_portfolio(portfolio: PortfolioSnapshot) -> dict[str, object]:
    """Shares of the account rather than dollar amounts, which the manager does not need."""

    def share(value: Decimal) -> Decimal:
        return (value / portfolio.total_value).quantize(_WEIGHT_PLACES)

    return {
        "cash": share(portfolio.cash),
        "holdings": [
            {
                "symbol": holding.symbol,
                "kind": holding.kind,
                "sector": holding.sector,
                "weight": share(holding.market_value),
            }
            for holding in portfolio.holdings
        ],
    }


def _check_idea(idea: IdeaDraft, case: _Case | None, limits: RiskLimits) -> list[str]:
    if case is None:
        return [f"{idea.symbol} was not a candidate"]
    problems = [
        f"evidence {ref!r} does not exist" for ref in idea.evidence_refs if ref not in case.evidence
    ]
    if not 0 < idea.suggested_weight <= limits.max_position:
        problems.append(
            f"weight {idea.suggested_weight} is not above 0 and at most {limits.max_position}"
        )
    return problems


def _to_pitch(session: AgentSession, idea: IdeaDraft, case: _Case) -> Pitch:
    now = session.clock.now()
    chosen = (case.evidence[ref] for ref in idea.evidence_refs)
    return Pitch(
        symbol=idea.symbol,
        company_name=case.candidate.company_name,
        created_at=now,
        business=idea.business,
        variant_view=idea.variant_view,
        # The case against always travels with the pitch, in the skeptic's own words.
        evidence=tuple(dict.fromkeys((*chosen, *case.memo.evidence))),
        bear_case=case.memo.strongest_case,
        response_to_skeptic=idea.response_to_skeptic,
        catalysts=tuple(item.finish() for item in idea.catalysts),
        kill_criteria=idea.kill_criteria,
        review_on=(now + REVIEW_AFTER).date(),
        suggested_weight=idea.suggested_weight,
        unknowns=idea.unknowns,
    )
