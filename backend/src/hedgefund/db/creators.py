"""The permanent log of what public creators said about stocks."""

import sqlite3
from datetime import date
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import Field, StringConstraints, model_validator

from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol, UtcDatetime

_COLUMNS = "id, creator, symbol, stance, said_on, link, entered_by, sponsorship, logged_at"


class Stance(StrEnum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


class CreatorCall(DomainModel):
    """One opinion, entered by a person from their own notes. Never scraped.

    `said_on` is when the creator said it. `logged_at` is when we could first
    have acted on it, so scoring starts there.
    """

    id: UUID = Field(default_factory=uuid4)
    creator: NonEmptyStr
    symbol: Symbol
    stance: Stance
    said_on: date
    link: Annotated[str, StringConstraints(pattern=r"^https?://\S+$")]
    entered_by: NonEmptyStr
    sponsorship: NonEmptyStr | None = None
    """What the creator disclosed. None means nothing was noted, not "unsponsored"."""
    logged_at: UtcDatetime

    @model_validator(mode="after")
    def _was_said_before_logging(self) -> Self:
        if self.said_on > self.logged_at.date():
            raise ValueError("a call cannot be logged before it was made")
        return self

    @property
    def creator_key(self) -> str:
        """Treats small differences in typing as the same creator."""
        return creator_key(self.creator)


def creator_key(name: str) -> str:
    return " ".join(name.casefold().split())


class CreatorCallRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def add(self, call: CreatorCall) -> bool:
        """Store a call, or return False if the same one is already logged."""
        row = call.model_dump(mode="json") | {"creator_key": call.creator_key}
        inserted = self._connection.execute(
            """
            INSERT INTO creator_calls
                (id, creator, creator_key, symbol, stance, said_on, link, entered_by,
                 sponsorship, logged_at)
            VALUES
                (:id, :creator, :creator_key, :symbol, :stance, :said_on, :link, :entered_by,
                 :sponsorship, :logged_at)
            ON CONFLICT (creator_key, symbol, stance, said_on, link) DO NOTHING
            """,
            row,
        )
        return inserted.rowcount == 1

    def by_creator(self, creator: str) -> tuple[CreatorCall, ...]:
        rows = self._connection.execute(
            f"SELECT {_COLUMNS} FROM creator_calls WHERE creator_key = ? ORDER BY said_on, id",  # noqa: S608
            (creator_key(creator),),
        )
        return tuple(CreatorCall.model_validate(dict(row)) for row in rows)

    def said_between(self, start: date, end: date) -> tuple[CreatorCall, ...]:
        """Every creator's calls in the range, including both ends."""
        rows = self._connection.execute(
            f"SELECT {_COLUMNS} FROM creator_calls WHERE said_on BETWEEN ? AND ? "  # noqa: S608
            "ORDER BY said_on, id",
            (start.isoformat(), end.isoformat()),
        )
        return tuple(CreatorCall.model_validate(dict(row)) for row in rows)
