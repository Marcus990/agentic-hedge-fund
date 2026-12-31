"""Leads and hype warnings from creator calls.

Facts from this module use the source `creator`. They can only back
`CREATOR_ATTENTION` evidence, which `COUNTABLE_EVIDENCE` leaves out, so no
amount of creator interest can help a pitch qualify.
"""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated

from pydantic import Field

from hedgefund.db.creators import CreatorCall, Stance
from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol, UtcDatetime
from hedgefund.domain.research import Fact
from hedgefund.screener.models import Lead

SOURCE = "creator"


class CrowdingRules(DomainModel):
    """Starting judgements, not proven optimums."""

    min_creators: Annotated[int, Field(ge=2)] = 3
    window_days: Annotated[int, Field(ge=1)] = 14


class CrowdingWarning(DomainModel):
    """Many creators are pitching one stock at once, a common sign of hype."""

    symbol: Symbol
    as_of: UtcDatetime
    window_days: int
    creators: tuple[NonEmptyStr, ...]
    sponsored_calls: int


def creator_lead(call: CreatorCall) -> Lead | None:
    """A name to research. Only bullish calls count, since the fund never sells short."""
    if call.stance is not Stance.BULLISH:
        return None
    return Lead(
        symbol=call.symbol,
        reason=(
            f"{call.creator} was bullish on {call.said_on}. {_sponsorship(call)} "
            "This is an idea to check, not evidence."
        ),
    )


def crowding_warnings(
    calls: Iterable[CreatorCall], as_of: datetime, rules: CrowdingRules | None = None
) -> tuple[CrowdingWarning, ...]:
    """Stocks that enough different creators pitched in the days up to `as_of`."""
    rules = rules or CrowdingRules()
    after = as_of.date() - timedelta(days=rules.window_days)
    pitches: defaultdict[str, list[CreatorCall]] = defaultdict(list)
    for call in calls:
        is_recent = after < call.said_on <= as_of.date() and call.logged_at <= as_of
        if call.stance is Stance.BULLISH and is_recent:
            pitches[call.symbol].append(call)
    warnings = []
    for symbol, found in sorted(pitches.items()):
        creators = {call.creator_key: call.creator for call in found}
        if len(creators) >= rules.min_creators:
            warnings.append(
                CrowdingWarning(
                    symbol=symbol,
                    as_of=as_of,
                    window_days=rules.window_days,
                    creators=tuple(creators[key] for key in sorted(creators)),
                    sponsored_calls=sum(call.sponsorship is not None for call in found),
                )
            )
    return tuple(warnings)


def call_fact(call: CreatorCall) -> Fact:
    """Lets the creator analyst cite a call."""
    return Fact(
        id=f"{SOURCE}:{call.symbol}:call:{call.id}",
        symbol=call.symbol,
        source=SOURCE,
        source_url=call.link,
        metric="creator.call",
        text=f"{call.creator} was {call.stance} on {call.said_on}. {_sponsorship(call)}",
        published_at=call.logged_at,
        retrieved_at=call.logged_at,
    )


def crowding_fact(warning: CrowdingWarning) -> Fact:
    """Lets the creator analyst cite a warning."""
    count = len(warning.creators)
    return Fact(
        id=f"{SOURCE}:{warning.symbol}:crowding:{warning.as_of.isoformat()}:{count}",
        symbol=warning.symbol,
        source=SOURCE,
        metric="creator.crowding",
        value=Decimal(count),
        text=(
            f"Hype warning: {count} creators were bullish within {warning.window_days} days, "
            f"with {warning.sponsored_calls} calls noted as sponsored."
        ),
        unit="creators",
        published_at=warning.as_of,
        retrieved_at=warning.as_of,
    )


def _sponsorship(call: CreatorCall) -> str:
    if call.sponsorship is None:
        return "No sponsorship was noted."
    return f"Disclosed sponsorship: {call.sponsorship}."
