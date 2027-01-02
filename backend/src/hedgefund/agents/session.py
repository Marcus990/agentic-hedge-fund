"""Asks an agent one question and keeps a record of anything that fails."""

from collections import Counter
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace

from pydantic import BaseModel

from hedgefund.agents.model import (
    InvalidOutputError,
    LanguageModel,
    ModelError,
    RefusedError,
    TruncatedOutputError,
)
from hedgefund.agents.prompts import Prompt
from hedgefund.clock import Clock
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.activity import AgentTask
from hedgefund.domain.records import RejectedAttempt, RejectionReason, ResearchRun
from hedgefund.domain.research import AgentRole, Fact

_CORRECTION = "correction.v1"


@dataclass(frozen=True)
class Assignment:
    """Which agent is working on what. `symbol` is empty if it covers several stocks."""

    run: ResearchRun
    agent: AgentRole
    prompt: Prompt
    symbol: str | None = None
    facts: Collection[Fact] = ()
    """What the agent is given to read."""


@dataclass(frozen=True)
class Accepted[Record]:
    """The record passed every check and was stored."""

    record: Record


@dataclass(frozen=True)
class Skipped:
    """There was nothing to ask, so no model was called."""

    reason: str


@dataclass(frozen=True)
class Rejected:
    """The attempt was blocked and stored for review."""

    attempt: RejectedAttempt


type Outcome[Record] = Accepted[Record] | Skipped | Rejected


@dataclass(frozen=True)
class Checked[Record]:
    """A record made from an answer, with everything the checks found wrong with it."""

    record: Record
    problems: tuple[str, ...]


class AgentSession:
    """`RunBlockedError` passes through, because later calls would fail too."""

    def __init__(self, model: LanguageModel, research: ResearchRepository, clock: Clock) -> None:
        self.research = research
        self.clock = clock
        self._model = model

    def ask[Output: BaseModel](
        self,
        task: Assignment,
        data: Mapping[str, object],
        output_type: type[Output],
    ) -> Output | Rejected:
        question = AgentTask(
            run_id=task.run.id,
            agent=task.agent,
            symbol=task.symbol,
            sources=Counter(fact.source for fact in task.facts),
            started_at=self.clock.now(),
        )
        self.research.tasks.start(question)
        try:
            return self._model.generate(
                purpose=task.prompt.name,
                system=task.prompt.text,
                data=data,
                output_type=output_type,
            ).output
        except ModelError as error:
            return self.reject(task, _reason(error), (str(error),))
        finally:
            self.research.tasks.finish(question.id, self.clock.now())

    def correct[Output: BaseModel](
        self,
        task: Assignment,
        data: Mapping[str, object],
        rejected: Output,
        problems: tuple[str, ...],
    ) -> Output | Rejected:
        """Ask once more, with the rejected answer and the reasons.

        Both travel as untrusted data, because an answer may repeat text from outside.
        """
        # The facts are the same ones, so they are not counted as read again.
        again = replace(task, prompt=Prompt((*task.prompt.parts, _CORRECTION)), facts=())
        return self.ask(
            again, {**data, "rejected_answer": rejected, "problems": problems}, type(rejected)
        )

    def ask_until_sound[Output: BaseModel, Record](
        self,
        task: Assignment,
        data: Mapping[str, object],
        output_type: type[Output],
        check: Callable[[Output], Checked[Record]],
    ) -> Accepted[Record] | Rejected:
        """Accept an answer that passes `check`, after at most one correction.

        The caller stores the record.
        """
        draft = self.ask(task, data, output_type)
        if isinstance(draft, Rejected):
            return draft
        checked = check(draft)
        if checked.problems:
            self.reject(task, RejectionReason.FAILED_CHECKS, checked.problems, draft, retried=True)
            draft = self.correct(task, data, draft, checked.problems)
            if isinstance(draft, Rejected):
                return draft
            checked = check(draft)
        if checked.problems:
            return self.reject(task, RejectionReason.FAILED_CHECKS, checked.problems, draft)
        return Accepted(checked.record)

    def reject(
        self,
        task: Assignment,
        reason: RejectionReason,
        problems: tuple[str, ...],
        output: BaseModel | None = None,
        *,
        retried: bool = False,
    ) -> Rejected:
        attempt = RejectedAttempt(
            run_id=task.run.id,
            agent=task.agent,
            symbol=task.symbol,
            created_at=self.clock.now(),
            reason=reason,
            problems=problems,
            output=None if output is None else output.model_dump_json(),
            retried=retried,
        )
        self.research.add_rejection(attempt)
        return Rejected(attempt)


def _reason(error: ModelError) -> RejectionReason:
    match error:
        case RefusedError():
            return RejectionReason.REFUSED
        case TruncatedOutputError():
            return RejectionReason.TRUNCATED
        case InvalidOutputError():
            return RejectionReason.INVALID_OUTPUT
        case _:
            return RejectionReason.MODEL_UNAVAILABLE
