"""Results that are either a real number or an explicit "not enough data"."""

from enum import IntEnum, StrEnum
from typing import Annotated

from pydantic import Field

from hedgefund.domain.base import DomainModel, NonEmptyStr


class Horizon(IntEnum):
    """Fixed checkpoints, in months. Choosing them in advance prevents cherry-picking."""

    ONE_MONTH = 1
    THREE_MONTHS = 3
    SIX_MONTHS = 6
    TWELVE_MONTHS = 12


PRIMARY_HORIZON = Horizon.THREE_MONTHS


class MissingReason(StrEnum):
    NOT_FINISHED = "not_finished"
    """The horizon has not passed yet. Normal for recent ideas."""
    MISSING_PRICES = "missing_prices"
    """The horizon has passed but the stock has no price, for example after a delisting."""
    TOO_FEW_IDEAS = "too_few_ideas"
    NO_VARIATION = "no_variation"


class NotEnoughData(DomainModel):
    reason: MissingReason
    detail: NonEmptyStr
    missing_prices: Annotated[int, Field(ge=0)] = 0
    """Finished ideas that could not be scored. Many of these make any average suspect."""
