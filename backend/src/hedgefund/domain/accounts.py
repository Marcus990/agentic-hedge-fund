"""The accounts that hold money, real or not."""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import Field, PlainSerializer, StringConstraints, model_validator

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


LimitAmount = Annotated[
    Decimal,
    Field(gt=0, le=1_000_000, decimal_places=2, allow_inf_nan=False),
    PlainSerializer(lambda value: f"{value.normalize():f}", return_type=str),
]
"""US dollars, always written the same way, because the owner signs it."""


class LiveLimits(DomainModel):
    """The most that one real order, and all of one market day, may be worth.

    They cap what a mistake can cost, on top of the normal risk rules.
    """

    largest_order: LimitAmount
    largest_day: LimitAmount

    @model_validator(mode="after")
    def _one_order_fits_in_a_day(self) -> Self:
        if self.largest_order > self.largest_day:
            raise ValueError("one order cannot be larger than a whole day")
        return self
