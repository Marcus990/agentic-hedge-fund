"""Gives several models the same finished research to repeat, and compares how they do.

This measures reliability, cost and speed. It cannot tell which model picks better
stocks: only months of finished ideas can.
"""

import sqlite3
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from hedgefund.agents.analyst import run_analyst
from hedgefund.agents.model import LanguageModel, RunBlockedError
from hedgefund.agents.roles import ANALYSTS
from hedgefund.agents.session import Accepted, AgentSession, Outcome, Rejected
from hedgefund.agents.skeptic import run_skeptic
from hedgefund.clock import Clock
from hedgefund.db.connection import connect
from hedgefund.db.facts import FactRepository
from hedgefund.db.migrate import migrate
from hedgefund.db.model_calls import ModelCallRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.records import RejectionReason, ResearchRun
from hedgefund.domain.research import Fact

_EVENT_AGE = timedelta(days=120)


@dataclass(frozen=True)
class Case:
    """One company as the team could see it when it was first studied."""

    run: ResearchRun
    symbol: str
    facts: tuple[Fact, ...]


@dataclass
class ModelScore:
    model: str
    accepted: int = 0
    rejected: Counter[RejectionReason] = field(default_factory=Counter)
    problems: list[str] = field(default_factory=list)
    cost_usd: Decimal = Decimal(0)
    seconds: float = 0.0
    stopped: str | None = None
    """Why it did not finish. Its numbers then cover only part of the work."""

    @property
    def answers(self) -> int:
        return self.accepted + self.rejected.total()


def saved_cases(connection: sqlite3.Connection, limit: int) -> tuple[Case, ...]:
    """The companies studied most recently, each from its latest finished study."""
    research, facts = ResearchRepository(connection), FactRepository(connection)
    return tuple(
        Case(run, symbol, _as_seen(facts.for_symbol(symbol, known_by=run.cutoff), run))
        for run, symbol in research.latest_studies(limit)
    )


def _as_seen(facts: Sequence[Fact], run: ResearchRun) -> tuple[Fact, ...]:
    """Recent filings, and the newest value of everything else, much like a daily run."""
    newest = {(fact.source, fact.metric): fact.published_at for fact in facts}
    return tuple(
        fact
        for fact in facts
        if (
            run.cutoff - fact.published_at <= _EVENT_AGE
            if fact.metric.startswith("sec.")
            else fact.published_at == newest[fact.source, fact.metric]
        )
    )


class Benchmark:
    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        *,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._calls = ModelCallRepository(connection)
        self._clock = clock
        self._monotonic = monotonic

    def compare(
        self, models: Mapping[str, LanguageModel], cases: Sequence[Case]
    ) -> tuple[ModelScore, ...]:
        """Every model does all the work alone, so none sees another's answers."""
        return tuple(self._score(name, model, cases) for name, model in models.items())

    def _score(self, name: str, model: LanguageModel, cases: Sequence[Case]) -> ModelScore:
        score = ModelScore(name)
        earlier = {call.id for call in self._calls.since(self._clock.now())}
        started_at, start = self._clock.now(), self._monotonic()
        with closing(connect(":memory:")) as scratch:
            migrate(scratch)
            research = ResearchRepository(scratch)
            for run in {case.run.id: case.run for case in cases}.values():
                research.add_run(run)
            session = AgentSession(model, research, self._clock)
            try:
                for case in cases:
                    self._study(session, case, score)
            except RunBlockedError as error:
                score.stopped = str(error)
        score.seconds = self._monotonic() - start
        score.cost_usd = sum(
            (
                call.cost_usd
                for call in self._calls.since(started_at)
                if call.model == name and call.id not in earlier
            ),
            Decimal(0),
        )
        return score

    def _study(self, session: AgentSession, case: Case, score: ModelScore) -> None:
        for role in ANALYSTS:
            _count(score, case, run_analyst(session, role, case.run, case.symbol, case.facts))
        _count(score, case, run_skeptic(session, case.run, case.symbol, case.facts))


def _count(score: ModelScore, case: Case, outcome: Outcome[object]) -> None:
    match outcome:
        case Accepted():
            score.accepted += 1
        case Rejected(attempt):
            score.rejected[attempt.reason] += 1
            score.problems += [
                f"{attempt.agent} on {case.symbol}: {problem}" for problem in attempt.problems
            ]


_COLUMNS = (
    ("made a claim that failed the checks", RejectionReason.FAILED_CHECKS),
    ("used the wrong format", RejectionReason.INVALID_OUTPUT),
    ("cut off", RejectionReason.TRUNCATED),
    ("refused", RejectionReason.REFUSED),
    ("no answer", RejectionReason.MODEL_UNAVAILABLE),
)
_PROBLEMS_SHOWN = 5


def describe(scores: Sequence[ModelScore]) -> str:
    """A plain report, in the order the models were given."""
    return "\n\n".join(map(_describe, scores))


def _describe(score: ModelScore) -> str:
    lines = [score.model]
    if score.stopped is not None:
        lines.append(f"  STOPPED EARLY, so do not compare it: {score.stopped}")
    if score.answers:
        lines += [
            f"  {score.accepted} of {score.answers} answers passed every check",
            *(
                f"  {score.rejected[reason]} {words}"
                for words, reason in _COLUMNS
                if score.rejected[reason]
            ),
            f"  US${score.cost_usd:.4f} in total, US${score.cost_usd / score.answers:.4f} "
            f"and {score.seconds / score.answers:.1f} seconds per answer",
        ]
    lines += [f"    - {problem}" for problem in score.problems[:_PROBLEMS_SHOWN]]
    hidden = len(score.problems) - _PROBLEMS_SHOWN
    if hidden > 0:
        lines.append(f"    and {hidden} more problems")
    return "\n".join(lines)
