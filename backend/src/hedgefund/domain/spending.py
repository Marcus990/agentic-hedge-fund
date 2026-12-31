"""What model calls use and cost."""

from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import Field

from hedgefund.domain.base import DomainModel, Money, NonEmptyStr, UtcDatetime

TokenCount = Annotated[int, Field(ge=0)]


class TokenUsage(DomainModel):
    """Tokens in each billing category. The input categories never overlap."""

    input: TokenCount = 0
    cache_write: TokenCount = 0
    cache_read: TokenCount = 0
    output: TokenCount = 0

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            input=self.input + other.input,
            cache_write=self.cache_write + other.cache_write,
            cache_read=self.cache_read + other.cache_read,
            output=self.output + other.output,
        )


class ModelCall(DomainModel):
    """One request to a model.

    Until `settled_at` is set, `cost_usd` is the most the call could cost, so a
    crash or timeout can never make spending look smaller than it was.
    """

    id: UUID = Field(default_factory=uuid4)
    model: NonEmptyStr
    purpose: NonEmptyStr
    created_at: UtcDatetime
    settled_at: UtcDatetime | None = None
    usage: TokenUsage
    cost_usd: Money


class BudgetWindow(DomainModel):
    """The most that may be spent on calls created at or after `since`."""

    name: NonEmptyStr
    since: UtcDatetime
    limit_usd: Money

    def allows(self, spent_usd: Decimal, next_usd: Decimal) -> bool:
        return spent_usd + next_usd <= self.limit_usd
