"""Ranks the whole market and returns a short research list.

Symbols that pass the price and liquidity filters are ranked against each other
on each component. The score is the weighted sum of those percentiles, minus a
fixed penalty for each flag. Missing data earns nothing and is listed.
"""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from statistics import median

from hedgefund.clock import market_date
from hedgefund.collectors.massive import final_at
from hedgefund.db.prices import PriceSummary
from hedgefund.screener.models import (
    Candidate,
    Component,
    ComponentRank,
    Exclusion,
    Flag,
    Fundamentals,
    Lead,
    RejectedLead,
    ScreenConfig,
    ScreenResult,
)
from hedgefund.screener.signals import Signals, measure

_PERCENTILE_STEP = Decimal("0.0001")
_LABELS = {
    Component.MOMENTUM: "12-month return excluding the latest month",
    Component.PROFITABILITY: "operating income to assets",
    Component.VALUE: "earnings to market value",
}


MIN_COMPANIES = 100
"""Fewer than this is no yardstick for the market."""


class UnusableMarketDataError(ValueError):
    """Prices are missing, stale, mixed or not yet final."""


@dataclass(frozen=True, slots=True)
class _Scored:
    symbol: str
    score: Decimal
    components: tuple[ComponentRank, ...]
    flags: tuple[Flag, ...]
    notes: tuple[str, ...]


def screen(
    summaries: Sequence[PriceSummary],
    fundamentals: Iterable[Fundamentals],
    *,
    known_by: datetime,
    leads: Iterable[Lead] = (),
    config: ScreenConfig | None = None,
) -> ScreenResult:
    """Return at most `max_candidates` names, best first, using only data public by `known_by`.

    Leads must pass the same price and liquidity filters. They may enter with
    missing company data, because finding it is what the research is for.
    """
    config = config or ScreenConfig()
    price_day = _price_day(summaries, known_by, config)
    companies = _by_symbol(fundamentals)
    lead_reasons = _lead_reasons(leads)

    exclusions: dict[str, Exclusion] = {}
    signals: dict[str, Signals] = {}
    notes: dict[str, tuple[str, ...]] = {}
    for summary in summaries:
        exclusion = _filter(summary, config)
        if exclusion is not None:
            exclusions[summary.symbol] = exclusion
            continue
        company, problem = _usable(companies.get(summary.symbol), known_by, config)
        signals[summary.symbol] = measure(summary, company, config)
        notes[summary.symbol] = () if problem is None else (problem,)

    ranked = {symbol for symbol, found in signals.items() if _enough_known(found, config)}
    exclusions |= dict.fromkeys(signals.keys() - ranked, Exclusion.TOO_LITTLE_DATA)
    populations = {
        component: sorted(
            value for symbol in ranked if (value := signals[symbol].values[component]) is not None
        )
        for component in Component
    }
    scored = sorted(
        (
            _score(symbol, signals[symbol], notes[symbol], populations, config)
            for symbol in signals
            if symbol in ranked or symbol in lead_reasons
        ),
        key=lambda item: (-item.score, item.symbol),
    )
    chosen = _choose(scored, ranked, lead_reasons.keys(), config)
    listed = {item.symbol for item in chosen}
    return ScreenResult(
        price_day=price_day,
        known_by=known_by,
        candidates=tuple(
            _candidate(rank, item, lead_reasons.get(item.symbol, ()))
            for rank, item in enumerate(chosen, start=1)
        ),
        rejected_leads=_rejected_leads(lead_reasons, listed, signals.keys(), exclusions),
        excluded=dict(Counter(why for symbol, why in exclusions.items() if symbol not in listed)),
    )


@dataclass(frozen=True, slots=True)
class TypicalPrice:
    price_to_earnings: Decimal
    companies: int
    known_by: datetime


def typical_price(
    summaries: Iterable[PriceSummary],
    fundamentals: Iterable[Fundamentals],
    *,
    known_by: datetime,
    config: ScreenConfig,
) -> TypicalPrice | None:
    """The median price to earnings of tradable companies with a profit, if enough are known."""
    companies = _by_symbol(fundamentals)
    yields = []
    for summary in summaries:
        company, _ = _usable(companies.get(summary.symbol), known_by, config)
        if company is None or _filter(summary, config) is not None:
            continue
        earnings = measure(summary, company, config).values[Component.VALUE]
        if earnings is not None and earnings > 0:
            yields.append(earnings)
    if len(yields) < MIN_COMPANIES:
        return None
    return TypicalPrice(1 / median(yields), len(yields), known_by)


def percentile(value: Decimal, population: Sequence[Decimal]) -> Decimal | None:
    """Share of a sorted population below `value`, counting ties as half."""
    if not population:
        return None
    below, through = bisect_left(population, value), bisect_right(population, value)
    return (Decimal(below + through) / (2 * len(population))).quantize(_PERCENTILE_STEP)


def _price_day(summaries: Sequence[PriceSummary], known_by: datetime, config: ScreenConfig) -> date:
    days = {summary.as_of for summary in summaries}
    if len(days) != 1:
        raise UnusableMarketDataError(f"need prices from exactly one day, got {len(days)}")
    if len({summary.symbol for summary in summaries}) != len(summaries):
        raise UnusableMarketDataError("a symbol has two price summaries")
    (day,) = days
    if final_at(day) > known_by:
        raise UnusableMarketDataError(f"prices for {day} are not final yet")
    if (market_date(known_by) - day).days > config.max_price_age_days:
        raise UnusableMarketDataError(f"prices for {day} are stale")
    return day


def _by_symbol(fundamentals: Iterable[Fundamentals]) -> dict[str, Fundamentals]:
    found: dict[str, Fundamentals] = {}
    for item in fundamentals:
        if item.symbol in found:
            raise ValueError(f"{item.symbol} has two sets of fundamentals")
        found[item.symbol] = item
    return found


def _lead_reasons(leads: Iterable[Lead]) -> dict[str, tuple[str, ...]]:
    found: defaultdict[str, tuple[str, ...]] = defaultdict(tuple)
    for lead in leads:
        if lead.reason not in found[lead.symbol]:
            found[lead.symbol] += (lead.reason,)
    return dict(found)


def _filter(summary: PriceSummary, config: ScreenConfig) -> Exclusion | None:
    if summary.close < config.min_price:
        return Exclusion.PRICE_TOO_LOW
    if summary.average_dollar_volume < config.min_average_dollar_volume:
        return Exclusion.TOO_ILLIQUID
    return None


def _usable(
    company: Fundamentals | None, known_by: datetime, config: ScreenConfig
) -> tuple[Fundamentals | None, str | None]:
    """Drop figures that are too old or not public yet, and say why."""
    if company is None:
        return None, "no company figures"
    if company.published_at > known_by:
        return None, "company figures were not public yet"
    if (known_by.date() - company.period_end).days > config.max_fundamentals_age_days:
        return None, f"company figures from {company.period_end} are too old"
    return company, None


def _enough_known(signals: Signals, config: ScreenConfig) -> bool:
    known = sum(
        weight
        for component, weight in config.weights.items()
        if signals.values[component] is not None
    )
    return known >= config.min_known_weight


def _score(
    symbol: str,
    signals: Signals,
    notes: tuple[str, ...],
    populations: Mapping[Component, Sequence[Decimal]],
    config: ScreenConfig,
) -> _Scored:
    components = []
    for component, weight in config.weights.items():
        value = signals.values[component]
        place = None if value is None else percentile(value, populations[component])
        components.append(
            ComponentRank(
                component=component,
                value=value,
                percentile=place,
                weight=weight,
                contribution=weight * (place or Decimal(0)),
            )
        )
    earned = sum((item.contribution for item in components), Decimal(0))
    score = earned - config.flag_penalty * len(signals.flags)
    return _Scored(symbol, score, tuple(components), signals.flags, notes)


def _choose(
    scored: Sequence[_Scored],
    ranked: Iterable[str],
    leads: Iterable[str],
    config: ScreenConfig,
) -> list[_Scored]:
    """Hold places for the best leads, fill the rest by score, and keep score order."""
    lead_symbols, ranked_symbols = set(leads), set(ranked)
    held = [item.symbol for item in scored if item.symbol in lead_symbols][: config.lead_slots]
    others = [
        item.symbol for item in scored if item.symbol in ranked_symbols and item.symbol not in held
    ]
    chosen = {*held, *others[: config.max_candidates - len(held)]}
    return [item for item in scored if item.symbol in chosen]


def _rejected_leads(
    lead_reasons: Mapping[str, tuple[str, ...]],
    listed: Collection[str],
    eligible: Iterable[str],
    exclusions: Mapping[str, Exclusion],
) -> tuple[RejectedLead, ...]:
    passed_filters = set(eligible)
    return tuple(
        RejectedLead(
            symbol=symbol,
            lead_reasons=reasons,
            exclusion=Exclusion.NO_ROOM
            if symbol in passed_filters
            else exclusions.get(symbol, Exclusion.NO_PRICE),
        )
        for symbol, reasons in sorted(lead_reasons.items())
        if symbol not in listed
    )


def _candidate(rank: int, item: _Scored, lead_reasons: tuple[str, ...]) -> Candidate:
    reasons = [_explain(component) for component in item.components]
    reasons += (f"flag: {flag.replace('_', ' ')}" for flag in item.flags)
    return Candidate(
        rank=rank,
        symbol=item.symbol,
        score=item.score,
        components=item.components,
        flags=item.flags,
        reasons=(*reasons, *item.notes),
        lead_reasons=lead_reasons,
    )


def _explain(item: ComponentRank) -> str:
    label = _LABELS[item.component]
    if item.value is None or item.percentile is None:
        return f"{label}: unknown, scored as zero"
    return f"{label}: {item.value:.1%}, ahead of {item.percentile:.0%} of ranked stocks"
