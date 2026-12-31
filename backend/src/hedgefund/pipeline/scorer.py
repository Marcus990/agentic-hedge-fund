"""Scores ideas with the stored prices and dividends."""

from datetime import date, timedelta
from decimal import Decimal

from hedgefund.broker.fees import FeeSchedule
from hedgefund.db.prices import PriceHistoryError, PriceRepository
from hedgefund.pipeline.dividends import DividendBook
from hedgefund.scoring.ideas import (
    Idea,
    IdeaScore,
    PriceBar,
    add_months,
    round_trip_cost,
    score_idea,
)
from hedgefund.scoring.results import PRIMARY_HORIZON, NotEnoughData

STANDARD_ORDER = Decimal(500)
"""US dollars. One size for every idea, so skipped ones carry a fair share of fees."""

_SPARE = timedelta(days=21)
"""More than the gaps that scoring allows around the first and the last day."""

type Score = IdeaScore | NotEnoughData


class StoredScorer:
    """Compares ideas with the index after three months, with dividends after US tax.

    It remembers the prices it read, so make a new one for each request.
    """

    def __init__(
        self, prices: PriceRepository, dividends: DividendBook, *, index_symbol: str
    ) -> None:
        self._prices = prices
        self._dividends = dividends
        self._index_symbol = index_symbol
        self._latest = prices.latest_open_day()
        self._read: dict[tuple[str, date], tuple[PriceBar, ...]] = {}

    def score(self, idea: Idea, *, with_fees: bool) -> Score:
        """Fees belong to ideas that could be bought, not to opinions."""
        stock = self._bars(idea.symbol, idea.decided_on)
        index = self._bars(self._index_symbol, idea.decided_on)
        cost = _fees(stock[0].close) if with_fees and stock else Decimal(0)
        return score_idea(idea, stock, index, PRIMARY_HORIZON, cost=cost)

    def _bars(self, symbol: str, since: date) -> tuple[PriceBar, ...]:
        key = symbol, since
        if key not in self._read:
            self._read[key] = self._read_bars(symbol, since)
        return self._read[key]

    def _read_bars(self, symbol: str, since: date) -> tuple[PriceBar, ...]:
        if self._latest is None or self._latest <= since:
            return ()
        end = min(self._latest, add_months(since, PRIMARY_HORIZON) + _SPARE)
        try:
            closes = self._prices.closes(symbol, since, end)
        except PriceHistoryError:
            return ()
        paid = self._dividends.per_share(symbol, closes)
        return tuple(
            PriceBar(day=day, close=close, dividend=paid.get(day, Decimal(0)))
            for day, close in closes.items()
        )


def _fees(price: Decimal) -> Decimal:
    return round_trip_cost(FeeSchedule(), order_value=max(STANDARD_ORDER, price), price=price)
