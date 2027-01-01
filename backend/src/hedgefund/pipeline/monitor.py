"""Watches the picks after they are bought.

It never sells. It says which holdings the owner should look at again and why, and
measures how far the picks are behind the index, which can pause new ones.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from hedgefund.broker.base import SecurityDirectory
from hedgefund.clock import Clock, market_date
from hedgefund.db.orders import Fill
from hedgefund.db.prices import PriceHistoryError, PriceRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.portfolio import Holding, OrderSide, OrderTicket, PortfolioSnapshot
from hedgefund.market_days import closed_at
from hedgefund.pipeline.dividends import DividendBook, FillHistory
from hedgefund.risk.context import RiskPolicy

LOSS_TO_REVIEW = Decimal("0.20")
GAP_TO_REVIEW = Decimal("0.15")

_BEFORE_FIRST_FILL = timedelta(days=10)
"""Far enough back to find a close before the first purchase, over any holiday."""


@dataclass(frozen=True)
class IndexGap:
    """The same money moved on the same days, in the picks and in the index."""

    bought: Decimal
    value: Decimal
    index_value: Decimal

    @property
    def fraction(self) -> Decimal:
        """Negative when the picks are behind, as a part of everything ever bought."""
        return (self.value - self.index_value) / self.bought


def compare_with_index(
    fills: Sequence[Fill], value: Decimal, index: Mapping[date, Decimal]
) -> IndexGap | None:
    """Pretend every purchase and sale after fees was made in the index instead.

    Each uses the last index close known at that moment, as paper fills do. None means
    that there were no purchases, or that a needed index price is missing.
    """
    bought = sum((-f.cash_change for f in fills if f.side is OrderSide.BUY), Decimal(0))
    if not bought or not index:
        return None
    units = Decimal(0)
    for fill in fills:
        known = [day for day in index if closed_at(day) <= fill.filled_at]
        if not known:
            return None
        units -= fill.cash_change / index[max(known)]
    return IndexGap(bought=bought, value=value, index_value=units * index[max(index)])


class TradeBook(FillHistory, Protocol):
    def get_ticket(self, ticket_id: UUID) -> OrderTicket | None: ...


class PositionMonitor:
    def __init__(
        self,
        orders: TradeBook,
        research: ResearchRepository,
        prices: PriceRepository,
        directory: SecurityDirectory,
        clock: Clock,
        *,
        dividends: DividendBook,
        policy: RiskPolicy,
        index_symbol: str,
    ) -> None:
        self._orders = orders
        self._research = research
        self._prices = prices
        self._dividends = dividends
        self._directory = directory
        self._clock = clock
        self._policy = policy
        self._index_symbol = index_symbol

    def pick_gap(self, account: PortfolioSnapshot) -> Decimal | None:
        """How far all picks, also sold ones, are ahead of the index. None if unknown."""
        fills = self._pick_fills()
        if not fills:
            return Decimal(0)
        held = sum((item.market_value for item in self._picks(account)), Decimal(0))
        held += self._received({fill.symbol for fill in fills})
        gap = compare_with_index(fills, held, self._index_since(fills[0].filled_at))
        return None if gap is None else gap.fraction

    def reviews(self, account: PortfolioSnapshot) -> dict[str, tuple[str, ...]]:
        """Reasons to look at a pick again, for each pick that has any."""
        fills = self._pick_fills()
        if not fills:
            return {}
        index = self._index_since(fills[0].filled_at)
        found = {
            item.symbol: self._reasons(item, [f for f in fills if f.symbol == item.symbol], index)
            for item in self._picks(account)
        }
        return {symbol: reasons for symbol, reasons in found.items() if reasons}

    def _reasons(
        self, holding: Holding, fills: Sequence[Fill], index: Mapping[date, Decimal]
    ) -> tuple[str, ...]:
        reasons = [*self._missing_price(holding.symbol)]
        change = holding.market_price / holding.average_cost - 1
        if change <= -LOSS_TO_REVIEW:
            reasons.append(f"Down {-change:.0%} from what you paid.")
        current = [f for f in fills if holding.opened_at and f.filled_at >= holding.opened_at]
        since = None if holding.opened_at is None else market_date(holding.opened_at)
        value = holding.market_value + self._received({holding.symbol}, since)
        gap = compare_with_index(current, value, index)
        if gap is None:
            reasons.append(f"It could not be compared with {self._index_symbol}.")
        elif gap.fraction <= -GAP_TO_REVIEW:
            reasons.append(f"{-gap.fraction:.0%} behind the same money in {self._index_symbol}.")
        return (*reasons, *self._planned_review(current))

    def _received(self, symbols: Collection[str], since: date | None = None) -> Decimal:
        """Dividends paid on these, after tax. The index grows by its own."""
        paid = [
            payment.amount
            for payment in self._dividends.payments(market_date(self._clock.now()))
            if payment.dividend.symbol in symbols
            and (since is None or payment.dividend.ex_date > since)
        ]
        return sum(paid, Decimal(0))

    def _missing_price(self, symbol: str) -> tuple[str, ...]:
        newest = self._prices.latest_open_day()
        last = None if newest is None else self._prices.last_close(symbol, newest)
        if last is None or last[0] == newest:
            return ()
        return (
            f"No price since {last[0]}. Trading may be halted, or the company may have "
            "been bought, renamed or delisted.",
        )

    def _planned_review(self, fills: Sequence[Fill]) -> tuple[str, ...]:
        """The date and the reasons to sell that the latest pitch promised."""
        for fill in reversed(fills):
            ticket = self._orders.get_ticket(fill.ticket_id)
            pitch_id = None if ticket is None else ticket.pitch_id
            pitch = None if pitch_id is None else self._research.get_pitch(pitch_id)
            if pitch is None:
                continue
            if market_date(self._clock.now()) < pitch.review_on:
                return ()
            checks = " ".join(pitch.kill_criteria)
            return (f"Its review was planned for {pitch.review_on}. Reasons to sell: {checks}",)
        return ()

    def _picks(self, account: PortfolioSnapshot) -> tuple[Holding, ...]:
        return tuple(h for h in account.holdings if not self._policy.is_core(h.symbol, h.kind))

    def _pick_fills(self) -> tuple[Fill, ...]:
        fills = self._orders.fills()
        profiles = self._directory.profiles({fill.symbol for fill in fills}) if fills else {}
        core = {
            symbol
            for symbol, profile in profiles.items()
            if self._policy.is_core(symbol, profile.kind)
        }
        return tuple(fill for fill in fills if fill.symbol not in core)

    def _index_since(self, first: datetime) -> Mapping[date, Decimal]:
        end = self._prices.latest_open_day()
        if end is None:
            return {}
        start = market_date(first) - _BEFORE_FIRST_FILL
        try:
            closes = self._prices.closes(self._index_symbol, start, end)
        except PriceHistoryError:
            return {}
        return self._dividends.reinvested(self._index_symbol, closes)
