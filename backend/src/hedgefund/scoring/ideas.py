"""Scores one idea against a benchmark over the same dates."""

import calendar
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from hedgefund.broker.fees import FeeSchedule
from hedgefund.domain.base import DomainModel, Money, Price, Symbol
from hedgefund.scoring.results import Horizon, MissingReason, NotEnoughData

_MAX_GAP = timedelta(days=7)
"""How far a price may be from its target date. Covers weekends and holidays."""


class Decision(StrEnum):
    APPROVED = "approved"
    SKIPPED = "skipped"
    REJECTED = "rejected"


class Idea(DomainModel):
    """A pitch and what happened to it. The decision is a label and never affects the score."""

    id: UUID
    symbol: Symbol
    decision: Decision
    decided_on: date


class PriceBar(DomainModel):
    """A split-adjusted close, and any dividend with this ex-dividend date."""

    day: date
    close: Price
    dividend: Money = Decimal(0)


class IdeaScore(DomainModel):
    idea: Idea
    horizon: Horizon
    start: date
    end: date
    idea_return: Decimal
    benchmark_return: Decimal
    cost: Money

    @property
    def excess_return(self) -> Decimal:
        return self.idea_return - self.benchmark_return - self.cost


def round_trip_cost(fees: FeeSchedule, *, order_value: Decimal, price: Decimal) -> Decimal:
    """Fees to buy and later sell, as a fraction of the shares bought.

    Use one standard order value for every idea. Skipped and rejected ideas have no
    real order, and a different size would make their costs incomparable.
    """
    quantity = int(order_value // price)
    if quantity < 1:
        raise ValueError("the order value must buy at least one share")
    return 2 * fees.fee(quantity) / (quantity * price)


def score_idea(
    idea: Idea,
    prices: Sequence[PriceBar],
    benchmark: Sequence[PriceBar],
    horizon: Horizon,
    *,
    cost: Decimal,
) -> IdeaScore | NotEnoughData:
    """Compare total returns, with dividends reinvested, from the first close after the decision.

    Starting after the decision day means a score can never use a price that was
    already known when the decision was made.
    """
    stock, index = _by_day(prices), _by_day(benchmark)
    start = _first_shared_day(stock, index, idea.decided_on + timedelta(days=1))
    if isinstance(start, NotEnoughData):
        return start
    end = _first_shared_day(stock, index, add_months(start, horizon))
    if isinstance(end, NotEnoughData):
        return end
    return IdeaScore(
        idea=idea,
        horizon=horizon,
        start=start,
        end=end,
        idea_return=_total_return(stock, start, end),
        benchmark_return=_total_return(index, start, end),
        cost=cost,
    )


def add_months(day: date, months: int) -> date:
    """The same day of a later month, or that month's last day if it is shorter."""
    years, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + years, month + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _by_day(bars: Sequence[PriceBar]) -> dict[date, PriceBar]:
    found = {bar.day: bar for bar in bars}
    if len(found) != len(bars):
        raise ValueError("a price series may contain each day only once")
    return found


def _first_shared_day(
    stock: dict[date, PriceBar], index: dict[date, PriceBar], target: date
) -> date | NotEnoughData:
    """The benchmark shows whether time has passed, so a vanished stock is noticed."""
    if not any(day >= target for day in index):
        return NotEnoughData(
            reason=MissingReason.NOT_FINISHED, detail=f"No market prices yet for {target}."
        )
    shared = [day for day in stock.keys() & index.keys() if target <= day <= target + _MAX_GAP]
    if not shared:
        return NotEnoughData(
            reason=MissingReason.MISSING_PRICES,
            detail=f"No shared price within {_MAX_GAP.days} days after {target}.",
        )
    return min(shared)


def _total_return(bars: dict[date, PriceBar], start: date, end: date) -> Decimal:
    shares = Decimal(1)
    for day, bar in bars.items():
        if start < day <= end:
            shares *= 1 + bar.dividend / bar.close
    return shares * bars[end].close / bars[start].close - 1
