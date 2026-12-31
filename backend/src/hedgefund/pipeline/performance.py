"""How the ideas did, whether or not they were bought."""

from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal

from hedgefund.api.readers import TrackRecord
from hedgefund.broker.fees import FeeSchedule
from hedgefund.clock import market_date
from hedgefund.db.orders import OrderRepository
from hedgefund.db.prices import PriceHistoryError, PriceRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.pipeline.dividends import DividendBook
from hedgefund.scoring.ideas import (
    Decision,
    Idea,
    IdeaScore,
    PriceBar,
    round_trip_cost,
    score_idea,
)
from hedgefund.scoring.results import PRIMARY_HORIZON, MissingReason, NotEnoughData

STANDARD_ORDER = Decimal(500)
"""US dollars. One size for every idea, so skipped ones carry a fair share of fees."""

_BEGINNING = datetime(2000, 1, 1, tzinfo=UTC)
_GROUPS: Mapping[str, Callable[[Idea], bool]] = {
    "Every idea": lambda _: True,
    "Ideas you approved": lambda idea: idea.decision is Decision.APPROVED,
    "Ideas you passed on": lambda idea: idea.decision is Decision.SKIPPED,
    "Ideas the rules blocked": lambda idea: idea.decision is Decision.REJECTED,
}

type Score = IdeaScore | NotEnoughData


class StoredPerformance:
    """Scores each pitch three months later against the index, after fees.

    Both sides include dividends after US tax.
    """

    def __init__(
        self,
        orders: OrderRepository,
        research: ResearchRepository,
        prices: PriceRepository,
        dividends: DividendBook,
        *,
        index_symbol: str,
    ) -> None:
        self._orders = orders
        self._research = research
        self._prices = prices
        self._dividends = dividends
        self._index_symbol = index_symbol

    def track_records(self) -> tuple[TrackRecord, ...]:
        scored = [(idea, self._score(idea)) for idea in self._ideas()]
        return tuple(
            _record(name, [score for idea, score in scored if belongs(idea)])
            for name, belongs in _GROUPS.items()
        )

    def _ideas(self) -> tuple[Idea, ...]:
        tickets = {ticket.pitch_id: ticket.id for ticket in self._orders.tickets_since(_BEGINNING)}
        filled = {fill.ticket_id for fill in self._orders.fills()}

        def decision(ticket_id: object) -> Decision:
            if ticket_id is None:
                return Decision.REJECTED
            return Decision.APPROVED if ticket_id in filled else Decision.SKIPPED

        return tuple(
            Idea(
                id=pitch.id,
                symbol=pitch.symbol,
                decision=decision(tickets.get(pitch.id)),
                decided_on=market_date(pitch.created_at),
            )
            for pitch in self._research.pitches()
        )

    def _score(self, idea: Idea) -> Score:
        stock = self._bars(idea.symbol, idea.decided_on)
        index = self._bars(self._index_symbol, idea.decided_on)
        cost = (
            round_trip_cost(
                FeeSchedule(),
                order_value=max(STANDARD_ORDER, stock[0].close),
                price=stock[0].close,
            )
            if stock
            else Decimal(0)
        )
        return score_idea(idea, stock, index, PRIMARY_HORIZON, cost=cost)

    def _bars(self, symbol: str, since: date) -> tuple[PriceBar, ...]:
        end = self._prices.latest_open_day()
        if end is None or end <= since:
            return ()
        try:
            closes = self._prices.closes(symbol, since, end)
        except PriceHistoryError:
            return ()
        paid = self._dividends.per_share(symbol, closes)
        return tuple(
            PriceBar(day=day, close=close, dividend=paid.get(day, Decimal(0)))
            for day, close in closes.items()
        )


def _record(name: str, results: list[Score]) -> TrackRecord:
    scores = [result for result in results if isinstance(result, IdeaScore)]
    unscored = sum(
        isinstance(result, NotEnoughData) and result.reason is MissingReason.MISSING_PRICES
        for result in results
    )
    if not scores:
        return TrackRecord(name=name, finished_ideas=0, unscored_ideas=unscored)
    return TrackRecord(
        name=name,
        finished_ideas=len(scores),
        unscored_ideas=unscored,
        average_return=_mean([score.idea_return - score.cost for score in scores]),
        index_return=_mean([score.benchmark_return for score in scores]),
    )


def _mean(values: list[Decimal]) -> Decimal:
    return (sum(values, Decimal(0)) / len(values)).quantize(Decimal("0.0001"))
