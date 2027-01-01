"""Writes one structured case against a company."""

from collections.abc import Iterable

from hedgefund.agents.drafts import SkepticMemoDraft
from hedgefund.agents.roles import SKEPTIC
from hedgefund.agents.session import (
    Accepted,
    AgentSession,
    Assignment,
    Outcome,
    Rejected,
    Skipped,
)
from hedgefund.agents.verification import verify_memo
from hedgefund.domain.records import RejectionReason, ResearchRun
from hedgefund.domain.research import Direction, Fact, SkepticMemo


def run_skeptic(
    session: AgentSession, run: ResearchRun, symbol: str, facts: Iterable[Fact]
) -> Outcome[SkepticMemo]:
    """Challenge the stored scorecards for one company, once every analyst is done."""
    scorecards = session.research.scorecards(run.id, symbol)
    visible = SKEPTIC.visible(facts, symbol, run.cutoff)
    if not scorecards or not visible:
        return Skipped("no finished research to challenge")
    task = Assignment(run, SKEPTIC.agent, SKEPTIC.prompt, symbol, tuple(visible.values()))
    draft = session.ask(
        task,
        {
            "symbol": symbol,
            "as_of": run.cutoff,
            "facts": SKEPTIC.describe(visible),
            "scorecards": [card.model_dump(exclude={"id", "created_at"}) for card in scorecards],
        },
        SkepticMemoDraft,
    )
    if isinstance(draft, Rejected):
        return draft
    memo = SkepticMemo(
        symbol=symbol,
        created_at=session.clock.now(),
        headline=draft.headline,
        strongest_case=draft.strongest_case,
        evidence=tuple(item.finish() for item in draft.evidence),
        missing_evidence=draft.missing_evidence,
        kill_criteria=draft.kill_criteria,
    )
    problems = [
        *verify_memo(memo, visible, run.cutoff),
        *SKEPTIC.check_kinds(memo.evidence, visible),
    ]
    # This evidence joins the pitch, where support would count toward buying.
    if any(item.direction is Direction.SUPPORTS for item in memo.evidence):
        problems.append("the skeptic may not supply supporting evidence")
    if problems:
        return session.reject(task, RejectionReason.FAILED_CHECKS, tuple(problems), draft)
    session.research.add_memo(run.id, memo)
    return Accepted(memo)
