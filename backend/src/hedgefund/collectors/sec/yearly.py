"""Several fiscal years of results, which show whether the latest ones are normal."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta
from itertools import pairwise

from hedgefund.collectors.sec.fundamentals import (
    CALENDAR_SLACK,
    FREE_CASH_FLOW,
    MAX_AGE,
    RATIO_PLACES,
    YEAR_DAYS,
    Figure,
    Insufficient,
    Reason,
    Result,
    period_end,
    results_at,
)
from hedgefund.collectors.sec.metrics import METRIC_RULES, Measure, Metric
from hedgefund.collectors.sec.xbrl import History, Observation, history_as_of
from hedgefund.domain.records import YearlyAmount
from hedgefund.domain.research import Fact

YEARS = 6
_YEAR = timedelta(days=365)
_BASIS = {Measure.FLOW: "fiscal year", Measure.BALANCE: "balance at the end of a fiscal year"}
_SHOWN = (
    Metric.REVENUE,
    "gross_margin",
    "operating_margin",
    Metric.NET_INCOME,
    Metric.OPERATING_CASH_FLOW,
    FREE_CASH_FLOW,
    Metric.DEBT,
    "return_on_equity",
)
"""Enough to judge a cycle. Share counts are left out, because old ones ignore later splits."""
_FLOW_TAGS = frozenset(
    tag
    for rule in METRIC_RULES.values()
    if rule.measure is Measure.FLOW
    for tags in rule.alternatives
    for tag in tags
)


def yearly_results(
    observations: Iterable[Observation], known_by: datetime
) -> tuple[Mapping[str, Result], ...]:
    """The latest fiscal years as known at `known_by`, newest first.

    Empty if even the latest year is too old to say anything about the company today.
    """
    annual = (observation for observation in observations if observation.in_annual_report)
    history = history_as_of(annual, known_by)
    # One year more than is shown, so that the oldest one has a growth rate too.
    ends = _year_ends(history)[: YEARS + 1]
    if not ends or known_by.date() - ends[0] > _YEAR + MAX_AGE:
        return ()
    years = [results_at(history, end) for end in ends]
    shown = [
        _yearly({name: year[name] for name in _SHOWN} | {"revenue_growth": _growth(year, before)})
        for year, before in pairwise(years)
    ]
    if len(years) <= YEARS:
        shown.append(_yearly({name: years[-1][name] for name in _SHOWN}))
    return tuple(shown)


def yearly_profits(facts: Iterable[Fact]) -> tuple[YearlyAmount, ...]:
    """Net income by fiscal year, oldest first. A restated year counts as restated."""
    metric = f"fundamentals.yearly.{Metric.NET_INCOME}"
    latest: dict[date, int] = {}
    for fact in sorted(facts, key=lambda fact: fact.published_at):
        if fact.metric == metric and fact.unit == "USD" and fact.value is not None:
            latest[period_end(fact)] = int(fact.value)
    return tuple(YearlyAmount(year_ends_on=end, amount=latest[end]) for end in sorted(latest))


def _year_ends(history: History) -> list[date]:
    """Newest first. Of nearly equal days, the one that most figures use is the real one."""
    counts = Counter(
        period.end
        for tag, amounts in history.items()
        if tag in _FLOW_TAGS
        for period in amounts
        if period.days in YEAR_DAYS
    )
    ends: list[date] = []
    for end in sorted(counts, reverse=True):
        if not ends or (ends[-1] - end).days > CALENDAR_SLACK:
            ends.append(end)
        elif counts[end] > counts[ends[-1]]:
            ends[-1] = end
    return ends


def _growth(year: Mapping[str, Result], before: Mapping[str, Result]) -> Result:
    """Refused when the company changed what it reports, which would look like growth."""
    name = "revenue_growth"
    new, old = year[Metric.REVENUE], before[Metric.REVENUE]
    if isinstance(new, Insufficient):
        return Insufficient(name, new.reason)
    if isinstance(old, Insufficient):
        return Insufficient(name, old.reason)
    if abs((new.period.start - old.period.end).days - 1) > CALENDAR_SLACK:
        return Insufficient(name, Reason.PERIOD_MISMATCH)
    if new.tags != old.tags:
        return Insufficient(name, Reason.TAG_CHANGED)
    if old.value <= 0:
        return Insufficient(name, Reason.NOT_POSITIVE)
    return replace(
        new,
        name=name,
        value=(new.value / old.value - 1).quantize(RATIO_PLACES),
        unit="ratio",
        basis=f"{new.basis}, compared with the year before",
        filed=max(new.filed, old.filed),
    )


def _yearly(results: Mapping[str, Result]) -> Mapping[str, Result]:
    """Name them apart from the current figures, so that nobody takes an old year for today."""
    return {f"yearly.{name}": _rename(result) for name, result in results.items()}


def _rename(result: Result) -> Result:
    name = f"yearly.{result.name}"
    if not isinstance(result, Figure):
        return replace(result, name=name)
    basis = result.basis
    for measure, text in _BASIS.items():
        basis = basis.replace(measure, text)
    return replace(result, name=name, basis=basis)
