"""How research is grouped, and what happened to work that was not accepted."""

from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol, UtcDatetime
from hedgefund.domain.research import AgentRole, Pitch, Scorecard, SkepticMemo


class ResearchRun(DomainModel):
    """One pass of the research team. Agents may only use facts known by `cutoff`."""

    id: UUID = Field(default_factory=uuid4)
    started_at: UtcDatetime
    cutoff: UtcDatetime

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


class PitchResearch(DomainModel):
    """A pitch with the separate work behind it."""

    pitch: Pitch
    scorecards: tuple[Scorecard, ...]
    skeptic_memo: SkepticMemo | None
