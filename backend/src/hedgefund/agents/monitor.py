"""Checks on one company or fund that the owner already holds."""

import re
from collections.abc import Iterable, Mapping

from hedgefund.agents.drafts import CheckupDraft
from hedgefund.agents.roles import MONITOR
from hedgefund.agents.session import (
    Accepted,
    AgentSession,
    Assignment,
    Checked,
    Outcome,
    Skipped,
)
from hedgefund.agents.verification import verify_checkup
from hedgefund.domain.checkups import Checkup, CheckupStatus, Subject
from hedgefund.domain.records import ResearchRun
from hedgefund.domain.research import Direction, Fact

_ADVICE = re.compile(
    r"\b(you should|recommend\w*|(sell|buy|trim|reduce|exit|keep|hold) "
    r"(your|the|these|those|this|more|some|now|on to)( shares?| position| stock| fund)?)\b",
    re.IGNORECASE,
)
"""Only the owner decides what to do, so an answer that advises is not used."""


def run_monitor(
    session: AgentSession, run: ResearchRun, subject: Subject, facts: Iterable[Fact]
) -> Outcome[Checkup]:
    visible = MONITOR.visible(facts, subject.symbol, run.cutoff)
    if not MONITOR.can_report(visible):
        return Skipped("no facts to check")
    task = Assignment(run, MONITOR.agent, MONITOR.prompt, subject.symbol, tuple(visible.values()))

    def check(draft: CheckupDraft) -> Checked[Checkup]:
        checkup = Checkup(
            symbol=subject.symbol,
            created_at=session.clock.now(),
            status=draft.status,
            headline=draft.headline,
            summary=draft.summary,
            evidence=tuple(item.finish() for item in draft.evidence),
            watch_for=draft.watch_for,
        )
        return Checked(checkup, tuple(_problems(checkup, visible, run)))

    data: Mapping[str, object] = {
        **subject.model_dump(),
        "as_of": run.cutoff,
        "facts": MONITOR.describe(visible),
    }
    outcome = session.ask_until_sound(task, data, CheckupDraft, check)
    if isinstance(outcome, Accepted):
        session.research.checkups.add(run.id, outcome.record)
    return outcome


def _problems(checkup: Checkup, facts: Mapping[str, Fact], run: ResearchRun) -> Iterable[str]:
    yield from verify_checkup(checkup, facts, run.cutoff)
    yield from MONITOR.check_kinds(checkup.evidence, facts)
    worries = any(item.direction is Direction.OPPOSES for item in checkup.evidence)
    if checkup.status is not CheckupStatus.STEADY and not worries:
        yield f"the status {checkup.status} needs evidence that opposes owning it"
    statements = (item.statement for item in checkup.evidence)
    for text in (checkup.headline, checkup.summary, *checkup.watch_for, *statements):
        if advice := _ADVICE.search(text):
            yield f"{advice.group()!r} tells the owner what to do"
