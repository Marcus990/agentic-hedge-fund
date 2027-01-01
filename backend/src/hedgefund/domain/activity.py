"""Who in the team is doing what, and where its data comes from."""

from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import Field

from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol, UtcDatetime
from hedgefund.domain.records import RunOutcome
from hedgefund.domain.research import AgentRole


class AgentTask(DomainModel):
    """One question to an agent."""

    id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    agent: AgentRole
    symbol: Symbol | None
    """Empty if the question covers several stocks."""
    sources: dict[str, int]
    """How many facts the agent was given, by source."""
    started_at: UtcDatetime
    finished_at: UtcDatetime | None = None


class ActivityState(StrEnum):
    WAITING = "waiting"
    """Its turn in this run is still to come."""
    WORKING = "working"
    DONE = "done"
    FAILED = "failed"
    IDLE = "idle"
    """The run had nothing for it to do, or never got that far."""


class SourceStep(DomainModel):
    """One thing that the run did with a source."""

    name: NonEmptyStr
    detail: str
    failed: bool
    finished_at: UtcDatetime


class SourceActivity(DomainModel):
    source: NonEmptyStr
    state: ActivityState
    steps: tuple[SourceStep, ...]


class Inflow(DomainModel):
    """Data that an agent reads."""

    source: NonEmptyStr
    facts: int | None
    """How many it was given in this run. Empty if that was not recorded."""


class AgentActivity(DomainModel):
    agent: AgentRole
    state: ActivityState
    symbol: Symbol | None
    """What it is studying right now, if that is one stock."""
    accepted: int
    """Answers that passed every check."""
    rejected: int
    reads: tuple[Inflow, ...]
    hears: tuple[AgentRole, ...]
    """Agents whose finished work it is given."""


class TeamActivity(DomainModel):
    """The whole team in its latest run. Sources and agents are listed even before one."""

    outcome: RunOutcome | None
    """Empty before the first run."""
    started_at: UtcDatetime | None
    finished_at: UtcDatetime | None
    current_step: str | None
    """What the run is doing now."""
    sources: tuple[SourceActivity, ...]
    agents: tuple[AgentActivity, ...]
