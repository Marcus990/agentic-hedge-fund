"""What the team says about something the owner already holds."""

from enum import StrEnum
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import Field

from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol, UtcDatetime
from hedgefund.domain.research import Evidence


class CheckupStatus(StrEnum):
    STEADY = "steady"
    WATCH = "watch"
    """Something may matter, but it is not clear yet."""
    LOOK = "look"
    """Something happened that the owner should read about. Never an instruction to sell."""


class Subject(DomainModel):
    """One company or fund held, and all that an agent is told about the holding.

    How much is held, what it cost and in which account must never be added here.
    """

    symbol: Symbol
    name: NonEmptyStr
    is_fund: bool


class Checkup(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    symbol: Symbol
    created_at: UtcDatetime
    status: CheckupStatus
    headline: NonEmptyStr
    summary: NonEmptyStr
    evidence: tuple[Evidence, ...]
    watch_for: Annotated[tuple[NonEmptyStr, ...], Field(max_length=3)]
