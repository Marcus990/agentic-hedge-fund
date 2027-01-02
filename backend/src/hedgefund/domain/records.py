"""How research is grouped, and what happened to work that was not accepted."""

from datetime import date
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol, UtcDatetime
from hedgefund.domain.research import AgentRole, Pitch, Scorecard, SkepticMemo


class RunPurpose(StrEnum):
    IDEAS = "ideas"
    CHECKUP = "checkup"
    """Looks only at what the owner already holds."""


class ResearchRun(DomainModel):
    """One pass of the research team. Agents may only use facts known by `cutoff`."""

    id: UUID = Field(default_factory=uuid4)
    started_at: UtcDatetime
    cutoff: UtcDatetime
    purpose: RunPurpose = RunPurpose.IDEAS

    @model_validator(mode="after")
    def _cutoff_is_not_in_the_future(self) -> Self:
        if self.cutoff > self.started_at:
            raise ValueError("the cutoff must not be after the start of the run")
        return self


class RejectionReason(StrEnum):
    REFUSED = "refused"
    TRUNCATED = "truncated"
    INVALID_OUTPUT = "invalid_output"
    FAILED_CHECKS = "failed_checks"
    MODEL_UNAVAILABLE = "model_unavailable"


class RejectedAttempt(DomainModel):
    """Agent work that was blocked. It is kept for review and never used."""

    id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    agent: AgentRole
    symbol: Symbol | None
    created_at: UtcDatetime
    reason: RejectionReason
    problems: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]
    output: str | None = None
    """What the agent answered, as JSON, if it gave a readable answer."""
    retried: bool = False
    """The agent was asked to correct this, so its next answer counts instead."""


class PitchResearch(DomainModel):
    """A pitch with the separate work behind it."""

    pitch: Pitch
    scorecards: tuple[Scorecard, ...]
    skeptic_memo: SkepticMemo | None


class Gap(DomainModel):
    """An agent that gave no usable answer, and why."""

    agent: AgentRole
    reason: RejectionReason


class YearlyAmount(DomainModel):
    """Whole US dollars in one fiscal year. Negative for a loss."""

    year_ends_on: date
    amount: int


class CompanyStudy(DomainModel):
    """What the team found out about one company in one run."""

    symbol: Symbol
    company_name: str | None = None
    """Empty if the company is no longer on the list of US stocks."""
    scorecards: tuple[Scorecard, ...]
    skeptic_memo: SkepticMemo | None
    gaps: tuple[Gap, ...]
    yearly_profits: tuple[YearlyAmount, ...] = ()
    """What the team knew at the time, oldest first. Empty if it had no yearly reports."""

    @property
    def reached_a_decision(self) -> bool:
        """The portfolio manager considers only a company that the skeptic has challenged."""
        return bool(self.scorecards) and self.skeptic_memo is not None


class RunOutcome(StrEnum):
    RUNNING = "running"
    FINISHED = "finished"
    CUT_SHORT = "cut_short"
    """Finished, but at least one company never reached a decision."""
    STOPPED = "stopped"
    """Failed or crashed before the end."""


class RunReport(DomainModel):
    """The latest daily run, as the owner sees it."""

    started_at: UtcDatetime
    finished_at: UtcDatetime | None
    outcome: RunOutcome
    stopped_at: str | None
    """The step that failed, if one stopped the run."""
    stopped_because: str | None
    companies: tuple[CompanyStudy, ...]
