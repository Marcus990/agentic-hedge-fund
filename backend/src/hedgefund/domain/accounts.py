"""The accounts that hold money, real or not."""

from enum import StrEnum
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import Field, StringConstraints

from hedgefund.domain.base import DomainModel, UtcDatetime

PRACTICE_ACCOUNT_ID = UUID("00000000-0000-4000-8000-000000000001")
"""The paper account that every installation starts with."""

AccountName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=40, pattern=r"^[^\x00-\x1f]*$"
    ),
]


class AccountMode(StrEnum):
    PAPER = "paper"
    LIVE = "live"


class Account(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    name: AccountName
    mode: AccountMode
    """Never changes, so a paper account cannot turn into a real one."""
    created_at: UtcDatetime
