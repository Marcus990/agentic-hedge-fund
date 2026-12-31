"""How a creator's calls did against a benchmark, once there are enough to judge.

Prices are supplied by the caller. Returns come from `hedgefund.scoring`, so
creators and the fund's own ideas are measured the same way.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from hedgefund.db.creators import CreatorCall, Stance
from hedgefund.domain.base import DomainModel, Fraction, NonEmptyStr
from hedgefund.scoring.ideas import Decision, Idea, IdeaScore, PriceBar, score_idea
from hedgefund.scoring.results import Horizon, MissingReason, NotEnoughData

CREATOR_HORIZONS = (Horizon.ONE_MONTH, Horizon.THREE_MONTHS, Horizon.SIX_MONTHS)
MIN_FINISHED_CALLS = 30
_MARKET_TIME = ZoneInfo("America/New_York")
# Shortened sessions close at 13:00. Prices carry no time, so a call logged later
# starts from the next close and can never use one that was already known.
_EARLIEST_CLOSE = time(13)


class CreatorRecord(DomainModel):
    """Averages over finished calls. `beat_rate` is the share that were right."""

    creator: NonEmptyStr
    horizon: Horizon
    finished_calls: int
    distinct_symbols: int
    """Many calls on a few stocks say less than the call count suggests."""
    missing_prices: int
    """Calls left out for lack of prices, which can hide large losses."""
    average_advantage: Decimal
    beat_rate: Fraction


def call_advantage(score: IdeaScore, stance: Stance) -> Decimal:
    """Return beyond the benchmark in the direction the creator called."""
    return -score.excess_return if stance is Stance.BEARISH else score.excess_return


def score_call(
    call: CreatorCall,
    prices: Sequence[PriceBar],
    benchmark: Sequence[PriceBar],
    horizon: Horizon,
) -> IdeaScore | NotEnoughData:
    """Compare a call with the benchmark from the first close after it was logged.

    No trading cost is charged, because this judges the opinion, not a trade.
    """
    logged = call.logged_at.astimezone(_MARKET_TIME)
    known_on = _day_before_first_close(logged)
    idea = Idea(id=call.id, symbol=call.symbol, decision=Decision.SKIPPED, decided_on=known_on)
    return score_idea(idea, prices, benchmark, horizon, cost=Decimal(0))


def track_record(
    calls: Sequence[CreatorCall],
    prices: Mapping[str, Sequence[PriceBar]],
    benchmark: Sequence[PriceBar],
    horizon: Horizon,
) -> CreatorRecord | NotEnoughData:
    """One creator's record, or why there is none yet. Neutral calls predict nothing."""
    if len({call.creator_key for call in calls}) > 1:
        raise ValueError("a track record covers one creator")
    finished: list[tuple[CreatorCall, Decimal]] = []
    missing = 0
    for call in calls:
        if call.stance is Stance.NEUTRAL:
            continue
        result = score_call(call, prices.get(call.symbol, ()), benchmark, horizon)
        if isinstance(result, IdeaScore):
            finished.append((call, call_advantage(result, call.stance)))
        elif result.reason is MissingReason.MISSING_PRICES:
            missing += 1
    if len(finished) < MIN_FINISHED_CALLS:
        return NotEnoughData(
            reason=MissingReason.TOO_FEW_IDEAS,
            detail=f"{len(finished)} finished calls; {MIN_FINISHED_CALLS} are needed.",
            missing_prices=missing,
        )
    advantages = [advantage for _, advantage in finished]
    return CreatorRecord(
        creator=calls[0].creator,
        horizon=horizon,
        finished_calls=len(finished),
        distinct_symbols=len({call.symbol for call, _ in finished}),
        missing_prices=missing,
        average_advantage=sum(advantages, Decimal(0)) / len(advantages),
        beat_rate=Decimal(sum(value > 0 for value in advantages)) / len(advantages),
    )


def _day_before_first_close(logged: datetime) -> date:
    """`score_idea` starts the day after this, so a morning call can use that day's close."""
    return logged.date() - timedelta(days=1 if logged.time() < _EARLIEST_CLOSE else 0)
