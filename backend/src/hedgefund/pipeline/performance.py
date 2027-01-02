"""How the ideas did, whether or not they were bought."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal

from hedgefund.api.readers import AgentRecord, Results, TrackRecord
from hedgefund.clock import market_date
from hedgefund.db.orders import OrderRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.research import AgentRole, Pitch, Scorecard
from hedgefund.pipeline.scorer import Score, StoredScorer
from hedgefund.scoring.ideas import Decision, Idea, IdeaScore, add_months
from hedgefund.scoring.results import PRIMARY_HORIZON, MissingReason

FORECASTERS = (
    AgentRole.FUNDAMENTALS,
    AgentRole.FILINGS,
    AgentRole.CATALYST,
    AgentRole.REGULATORY,
    AgentRole.STREET,
    AgentRole.TECHNICAL,
    AgentRole.TREND_SCOUT,
)
"""Agents whose score says how they expect a stock to do.

The score for online attention says only whether that attention looks healthy, the skeptic
gives no score, and the portfolio manager is judged by the ideas themselves.
"""
_NEUTRAL = 3

_BEGINNING = datetime(2000, 1, 1, tzinfo=UTC)
_GROUPS: Mapping[str, Callable[[Idea], bool]] = {
    "Every idea": lambda _: True,
    "Ideas you approved": lambda idea: idea.decision is Decision.APPROVED,
    "Ideas you passed on": lambda idea: idea.decision is Decision.SKIPPED,
    "Ideas the rules blocked": lambda idea: idea.decision is Decision.REJECTED,
}


class StoredPerformance:
    """Judges each idea, and each analyst's opinion, three months later."""

    def __init__(
        self,
        orders: Sequence[OrderRepository],
        research: ResearchRepository,
        scorer: StoredScorer,
    ) -> None:
        self._orders = orders
        self._research = research
        self._scorer = scorer

    def track_records(self) -> tuple[TrackRecord, ...]:
        scored = [(idea, self._scorer.score(idea, with_fees=True)) for idea in self._ideas()]
        return tuple(
            TrackRecord(
                name=name,
                **dict(_results(score for idea, score in scored if belongs(idea))),
            )
            for name, belongs in _GROUPS.items()
        )

    def agent_records(self) -> tuple[AgentRecord, ...]:
        """A useful analyst's favorites do better than the stocks it doubted."""
        cards = self._research.all_scorecards()

        def judge(agent: AgentRole, likes: Callable[[int], bool]) -> Results:
            chosen = (card for card in cards if card.agent is agent and likes(card.score))
            return _results(
                self._scorer.score(opinion, with_fees=False) for opinion in _separate(chosen)
            )

        return tuple(
            AgentRecord(
                agent=agent,
                liked=judge(agent, lambda score: score > _NEUTRAL),
                doubted=judge(agent, lambda score: score < _NEUTRAL),
            )
            for agent in FORECASTERS
        )

    def _ideas(self) -> tuple[Idea, ...]:
        """An idea bought in any account counts as approved."""
        ordered, bought = set(), set()
        for orders in self._orders:
            filled = {fill.ticket_id for fill in orders.fills()}
            for ticket in orders.tickets_since(_BEGINNING):
                ordered.add(ticket.pitch_id)
                if ticket.id in filled:
                    bought.add(ticket.pitch_id)

        def decision(pitch: Pitch) -> Decision:
            if pitch.id not in ordered:
                return Decision.REJECTED
            return Decision.APPROVED if pitch.id in bought else Decision.SKIPPED

        return tuple(
            Idea(
                id=pitch.id,
                symbol=pitch.symbol,
                decision=decision(pitch),
                decided_on=market_date(pitch.created_at),
            )
            for pitch in self._research.pitches()
        )


def _separate(cards: Iterable[Scorecard]) -> Iterable[Idea]:
    """Opinions, oldest first, without repeats while the first is still being measured.

    Saying the same about a stock every few weeks is one good or bad call, not several.
    """
    measured_until: dict[str, date] = {}
    for card in cards:
        day = market_date(card.created_at)
        if day < measured_until.get(card.symbol, day):
            continue
        measured_until[card.symbol] = add_months(day, PRIMARY_HORIZON)
        # Nobody decides about an opinion, so its label means nothing.
        yield Idea(id=card.id, symbol=card.symbol, decision=Decision.SKIPPED, decided_on=day)


def _results(results: Iterable[Score]) -> Results:
    scores, unscored = [], 0
    for result in results:
        if isinstance(result, IdeaScore):
            scores.append(result)
        elif result.reason is MissingReason.MISSING_PRICES:
            unscored += 1
    if not scores:
        return Results(finished_ideas=0, unscored_ideas=unscored)
    return Results(
        finished_ideas=len(scores),
        unscored_ideas=unscored,
        average_return=_mean([score.idea_return - score.cost for score in scores]),
        index_return=_mean([score.benchmark_return for score in scores]),
    )


def _mean(values: list[Decimal]) -> Decimal:
    return (sum(values, Decimal(0)) / len(values)).quantize(Decimal("0.0001"))
