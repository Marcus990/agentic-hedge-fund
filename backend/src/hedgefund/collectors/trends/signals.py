"""Turns unusual trends into sourced facts and, for mapped products, stock leads."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from hedgefund.collectors.trends.changes import (
    Change,
    ChangeRules,
    DailyValue,
    NotEnoughHistory,
    detect_change,
)
from hedgefund.collectors.trends.products import Product, ProductMap
from hedgefund.db.trends import ItemDay, TrendRepository
from hedgefund.domain.research import Fact
from hedgefund.screener.models import Lead

_SAME_TIME = timedelta(hours=2)
_DAY = timedelta(days=1)
_CENT = Decimal("0.01")


def reported_values(history: Sequence[ItemDay]) -> tuple[DailyValue, ...]:
    """Use values as stored. A day without one stays missing."""
    return tuple(DailyValue(d.day, d.value) for d in history if d.value is not None)


def chart_strength(history: Sequence[ItemDay]) -> tuple[DailyValue, ...]:
    """Places above the end of the chart, so higher is better and absence is zero.

    Absence is a real observation here: the whole chart was saved without the app.
    """
    return tuple(
        DailyValue(d.day, Decimal(0) if d.value is None else d.snapshot_size + 1 - d.value)
        for d in history
    )


def same_time_values(history: Sequence[ItemDay]) -> tuple[DailyValue, ...]:
    """Keep readings taken near the latest one's time of day.

    Player counts follow a daily cycle, so a late run would look like a change.
    """
    if not history:
        return ()
    latest = history[-1].observed_at

    def is_comparable(observed_at: datetime) -> bool:
        apart = (latest - observed_at) % _DAY
        return min(apart, _DAY - apart) <= _SAME_TIME

    return reported_values([d for d in history if is_comparable(d.observed_at)])


@dataclass(frozen=True, slots=True, kw_only=True)
class TrendMeasure:
    """How to read and describe one source.

    `series` is None when each item is its own series. `lag_days` is how long
    after a day ends its value appears.
    """

    source: str
    description: str
    unit: str
    url: str
    rules: ChangeRules
    values: Callable[[Sequence[ItemDay]], tuple[DailyValue, ...]]
    series: tuple[str, ...] | None = None
    lag_days: int = 0


MEASURES = (
    TrendMeasure(
        source="apple_charts",
        description="App Store chart strength",
        unit="places above the end of the chart",
        url="https://apps.apple.com/us/app/id{item}",
        rules=ChangeRules(min_absolute=Decimal(10)),
        values=chart_strength,
        series=("top-free", "top-paid"),
    ),
    TrendMeasure(
        source="steam",
        description="Steam players",
        unit="players online",
        url="https://store.steampowered.com/app/{item}",
        rules=ChangeRules(min_absolute=Decimal(500)),
        values=same_time_values,
    ),
    TrendMeasure(
        source="wikipedia",
        description="Wikipedia page views",
        unit="views per day",
        url="https://en.wikipedia.org/wiki/{item}",
        rules=ChangeRules(min_absolute=Decimal(500)),
        values=reported_values,
        lag_days=1,
    ),
)


@dataclass(frozen=True, slots=True)
class TrendTarget:
    """One tracked item in one series. `product` is None without a usable link."""

    measure: TrendMeasure
    series: str
    item: str
    product: Product | None


@dataclass(frozen=True, slots=True)
class TrendResult:
    """`facts` and `lead` are filled only for an unusual change in a mapped product.

    A fact without a symbol applies to every company, so an unmapped product
    gets none. Otherwise its trend could be cited for an unrelated stock.
    """

    target: TrendTarget
    outcome: Change | NotEnoughHistory
    facts: tuple[Fact, ...] = ()
    lead: Lead | None = None


def find_trends(
    repository: TrendRepository,
    products: ProductMap,
    *,
    today: date,
    measures: Sequence[TrendMeasure] = MEASURES,
) -> tuple[TrendResult, ...]:
    """Check every tracked product, including those whose link has expired."""
    results = []
    for measure in measures:
        day = today - timedelta(days=measure.lag_days)
        for item in products.items(measure.source):
            product = products.find(measure.source, item, on=today)
            for series in measure.series or (item,):
                history = repository.history(
                    measure.source, series, item, start=measure.rules.first_day(day), end=day
                )
                results.append(assess(TrendTarget(measure, series, item, product), history, day))
    return tuple(results)


def assess(target: TrendTarget, history: Sequence[ItemDay], day: date) -> TrendResult:
    """Judge one item. Only a rise in a mapped product suggests a stock.

    A fall still becomes facts, which matter if the company is already held.
    """
    outcome = detect_change(target.measure.values(history), day, target.measure.rules)
    product = target.product
    if isinstance(outcome, NotEnoughHistory) or not outcome.is_unusual or product is None:
        return TrendResult(target, outcome)
    return TrendResult(
        target,
        outcome,
        facts=_facts(target, product, history, outcome),
        lead=_lead(target.measure, outcome, product) if outcome.is_rise else None,
    )


def _facts(
    target: TrendTarget, product: Product, history: Sequence[ItemDay], change: Change
) -> tuple[Fact, ...]:
    """The value and symbol are part of the id.

    If a gap is filled or a link is corrected later, the result becomes a new
    fact instead of conflicting with the old one.
    """
    measure = target.measure
    subject = f"trend:{measure.source}:{target.series}:{target.item}:{product.symbol}"
    metric = measure.description.lower().replace(" ", "_")
    figures = (("7_day_average", change.recent), ("expected_average", change.expected))
    return tuple(
        Fact(
            id=f"{subject}:{name}:{change.as_of}:{value:f}",
            symbol=product.symbol,
            source=measure.source,
            source_url=measure.url.format(item=target.item),
            metric=f"{metric}_{name}",
            value=value,
            text=f"as of {change.as_of}",
            unit=measure.unit,
            published_at=history[-1].observed_at,
            retrieved_at=max(entry.observed_at for entry in history),
        )
        for name, value in ((name, value.quantize(_CENT)) for name, value in figures)
    )


def _lead(measure: TrendMeasure, change: Change, product: Product) -> Lead:
    return Lead(
        symbol=product.symbol,
        reason=(
            f"{measure.description} for {product.name} ({product.company}) averaged "
            f"{change.recent:,.0f} {measure.unit} in the week to {change.as_of}, "
            f"against {change.expected:,.0f} expected from earlier weeks. "
            "Its share of company revenue is unknown."
        ),
    )
