"""Runs any analyst from its role definition."""

from collections.abc import Iterable

from hedgefund.agents.drafts import ScorecardDraft
from hedgefund.agents.roles import RoleDefinition
from hedgefund.agents.session import (
    Accepted,
    AgentSession,
    Assignment,
    Checked,
    Outcome,
    Skipped,
)
from hedgefund.agents.verification import verify_scorecard
from hedgefund.domain.records import ResearchRun
from hedgefund.domain.research import Fact, Scorecard


def run_analyst(
    session: AgentSession,
    role: RoleDefinition,
    run: ResearchRun,
    symbol: str,
    facts: Iterable[Fact],
) -> Outcome[Scorecard]:
    """Score one company from the facts this role may see.

    The inputs cannot carry another analyst's work, which keeps views separate.
    """
    visible = role.visible(facts, symbol, run.cutoff)
    if not role.can_report(visible):
        return Skipped(f"no facts for {role.agent}")
    task = Assignment(run, role.agent, role.prompt, symbol, tuple(visible.values()))

    def check(draft: ScorecardDraft) -> Checked[Scorecard]:
        scorecard = Scorecard(
            agent=role.agent,
            symbol=symbol,
            created_at=session.clock.now(),
            score=draft.score,
            confidence=draft.confidence,
            summary=draft.summary,
            evidence=tuple(item.finish() for item in draft.evidence),
            warnings=draft.warnings,
            unknowns=draft.unknowns,
        )
        problems = (
            *verify_scorecard(scorecard, visible, run.cutoff),
            *role.check_kinds(scorecard.evidence, visible),
        )
        return Checked(scorecard, problems)

    data = {
        "symbol": symbol,
        "as_of": run.cutoff,
        "allowed_evidence_kinds": sorted(role.evidence_kinds),
        "facts": role.describe(visible),
    }
    outcome = session.ask_until_sound(task, data, ScorecardDraft, check)
    if isinstance(outcome, Accepted):
        session.research.add_scorecard(run.id, outcome.record)
    return outcome
