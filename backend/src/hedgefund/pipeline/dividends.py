"""What dividends add to the paper account and to measured results."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, Decimal
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from hedgefund.clock import market_date
from hedgefund.db.dividends import Dividend, DividendRepository
from hedgefund.db.orders import Fill, replay
from hedgefund.db.prices import PriceRepository

KEPT_AFTER_TAX = Decimal("0.85")
"""The United States keeps 15% of dividends paid to Canadians, also inside a TFSA."""

_CENT = Decimal("0.01")


@dataclass(frozen=True)
class Payment:
    """One dividend on the shares that the paper account held."""

    dividend: Dividend
    paid_on: date
    amount: Decimal
    """After tax."""

    @property
    def id(self) -> UUID:
        """The same for the same dividend, so it can be paid only once."""
        return uuid5(NAMESPACE_URL, f"dividend:{self.dividend.id}")


class FillHistory(Protocol):
    def fills(self) -> tuple[Fill, ...]:
        """Everything that changed a position, in the order it happened."""
        ...


class DividendBook:
    def __init__(
        self, dividends: DividendRepository, orders: FillHistory, prices: PriceRepository
    ) -> None:
        self._dividends = dividends
        self._orders = orders
        self._prices = prices

    def payments(self, through: date) -> tuple[Payment, ...]:
        """Every dividend paid to the account by a day. Those without a date still wait."""
        fills, splits = self._orders.fills(), self._prices.splits()
        found = []
        for dividend in self._dividends.all():
            if dividend.pay_date is None or dividend.pay_date > through:
                continue
            before = [fill for fill in fills if market_date(fill.filled_at) < dividend.ex_date]
            held = replay(before, splits, through=dividend.ex_date).get(dividend.symbol)
            if held is None:
                continue
            amount = (held.quantity * dividend.amount * KEPT_AFTER_TAX).quantize(_CENT, ROUND_DOWN)
            if amount:
                found.append(Payment(dividend, dividend.pay_date, amount))
        return tuple(found)

    def per_share(self, symbol: str, closes: Mapping[date, Decimal]) -> dict[date, Decimal]:
        """Dividends after tax by day, on the share basis of `closes`.

        One on the first day does not count, because a buyer at that close is too late.
        """
        found: defaultdict[date, Decimal] = defaultdict(Decimal)
        days = sorted(closes)
        for dividend in self._dividends.for_symbol(symbol):
            day = next((day for day in days if day >= dividend.ex_date), None)
            if day is None or dividend.ex_date <= days[0]:
                continue
            last = self._prices.last_close(symbol, day)
            assert last is not None  # noqa: S101 - `closes` has this day
            found[day] += dividend.amount * KEPT_AFTER_TAX * closes[day] / last[1]
        return dict(found)

    def reinvested(self, symbol: str, closes: Mapping[date, Decimal]) -> dict[date, Decimal]:
        """Closes as if every dividend had bought more of the same."""
        dividends, shares, found = self.per_share(symbol, closes), Decimal(1), {}
        for day in sorted(closes):
            shares *= 1 + dividends.get(day, Decimal(0)) / closes[day]
            found[day] = closes[day] * shares
        return found
