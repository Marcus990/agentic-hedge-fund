"""Compares finished research and proposes at most a few pitches."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from hedgefund.agents.drafts import DecisionDraft, IdeaDraft
from hedgefund.agents.prompts import Prompt
from hedgefund.agents.session import AgentSession, Assignment, Rejected
from hedgefund.agents.verification import verify_pitch
from hedgefund.domain.portfolio import PortfolioSnapshot, RiskLimits
from hedgefund.domain.records import RejectedAttempt, RejectionReason, ResearchRun
from hedgefund.domain.research import AgentRole, Evidence, Fact, Pitch, Scorecard, SkepticMemo

PROMPT = Prompt(("portfolio_manager.v1", "pitch_evidence.v1"))
REVIEW_AFTER = timedelta(days=90)
_WEIGHT_PLACES = Decimal("0.0001")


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
        views = [card.model_dump(exclude=hidden | {"evidence"}) for card in self.scorecards]
        return {
            "symbol": self.candidate.symbol,
            "company_name": self.candidate.company_name,
            "scorecards": [
                card.model_dump(exclude=hidden | {"evidence"}) for card in self.scorecards
            ],
            "evidence": [
                {"ref": ref, **item.model_dump(exclude={"fact_ids"})}
                for ref, item in self.evidence.items()
            ],
            "skeptic": self.memo.model_dump(exclude=hidden),
        }


def run_manager(
    session: AgentSession,
    run: ResearchRun,
    candidates: Iterable[Candidate],
    facts: Iterable[Fact],
    *,
    portfolio: PortfolioSnapshot,
    limits: RiskLimits,
) -> Decision:
    """Turn stored research into verified pitches.

    A candidate needs a scorecard and a skeptic memo, because the manager must
    answer the skeptic. Each idea is checked alone, so one bad idea does not
    discard the others.
    """
    cases = {case.candidate.symbol: case for case in _cases(session, run, candidates)}
    if not cases or portfolio.total_value <= 0:
        return Decision()
    draft = session.ask(
        Assignment(run, AgentRole.PORTFOLIO_MANAGER, PROMPT),
        {
            "as_of": run.cutoff,
            "candidates": [case.describe() for case in cases.values()],
            "portfolio": _describe_portfolio(portfolio),
            "limits": limits.model_dump(),
        },
        DecisionDraft,
    )
    if isinstance(draft, Rejected):
        return Decision(rejected=(draft.attempt,))

    known = {fact.id: fact for fact in facts}
    mentions = Counter(idea.symbol for idea in draft.ideas)
    pitches: list[Pitch] = []
    rejected: list[RejectedAttempt] = []
    for idea in draft.ideas:
        case = cases.get(idea.symbol)
        problems = _check_idea(idea, case, limits)
        if mentions[idea.symbol] > 1:
            problems.append(f"{idea.symbol} was proposed more than once")
        pitch = None
        if case is not None and not problems:
            pitch = _to_pitch(session, idea, case)
            problems += verify_pitch(pitch, known, run.cutoff)
        if pitch is None or problems:
            task = Assignment(run, AgentRole.PORTFOLIO_MANAGER, PROMPT, idea.symbol)
            blocked = session.reject(task, RejectionReason.FAILED_CHECKS, tuple(problems), idea)
            rejected.append(blocked.attempt)
        else:
            session.research.add_pitch(run.id, pitch)
            pitches.append(pitch)
    return Decision(tuple(pitches), tuple(rejected))


def _cases(
    session: AgentSession, run: ResearchRun, candidates: Iterable[Candidate]
) -> Iterable[_Case]:
    for candidate in candidates:
        scorecards = session.research.scorecards(run.id, candidate.symbol)
        memo = session.research.memo(run.id, candidate.symbol)
        if scorecards and memo is not None:
            yield _Case(candidate, scorecards, memo)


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
