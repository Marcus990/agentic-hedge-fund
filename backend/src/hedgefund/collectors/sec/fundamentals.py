"""Turns reported values into comparable figures, or says why it cannot."""

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from hedgefund.collectors.sec.client import SOURCE, public_at
from hedgefund.collectors.sec.companies import Company
from hedgefund.collectors.sec.metrics import METRIC_RULES, Measure, Metric, MetricRule
from hedgefund.collectors.sec.xbrl import (
    Amount,
    History,
    Observation,
    Period,
    company_facts_url,
    history_as_of,
)
from hedgefund.db.prices import SplitHistory
from hedgefund.domain.research import Fact

YEAR_DAYS = range(350, 381)  # 52 or 53 weeks, or a calendar year.
_REPORT_DAYS = range(70, 381)  # From a 12-week quarter to a full year.
CALENDAR_SLACK = 10  # Fiscal periods ending on a weekday move by up to a week.
MAX_AGE = timedelta(days=200)  # A third quarter stays current until a late annual report.
RATIO_PLACES = Decimal("0.000001")


class Reason(StrEnum):
    NOT_REPORTED = "not reported for the latest period"
    INCOMPLETE_YEAR = "the reported periods do not add up to twelve months"
    RESTATED = "part of the year was restated and the rest was not"
    STALE = "the latest report is too old"
    PERIOD_MISMATCH = "the inputs cover different periods"
    TAG_CHANGED = "the company reported it under another name the year before"
    IMPLAUSIBLE = "the share count does not fit the company's profit"
    NOT_POSITIVE = "the denominator is zero or negative"


@dataclass(frozen=True)
class Insufficient:
    """An explicit gap. It is never treated as zero."""

    name: str
    reason: Reason


@dataclass(frozen=True)
class Figure:
    name: str
    value: Decimal
    unit: str
    basis: str
    period: Period
    filed: date
    """The newest filing day among the inputs, so the figure was not knowable before it."""
    tags: tuple[str, ...]


Result = Figure | Insufficient


@dataclass(frozen=True)
class RatioRule:
    name: str
    numerator: str
    denominator: str


FREE_CASH_FLOW = "free_cash_flow"
RATIO_RULES = (
    RatioRule("gross_margin", Metric.GROSS_PROFIT, Metric.REVENUE),
    RatioRule("operating_margin", Metric.OPERATING_INCOME, Metric.REVENUE),
    RatioRule("net_margin", Metric.NET_INCOME, Metric.REVENUE),
    RatioRule("free_cash_flow_margin", FREE_CASH_FLOW, Metric.REVENUE),
    RatioRule("return_on_assets", Metric.NET_INCOME, Metric.ASSETS),
    RatioRule("return_on_equity", Metric.NET_INCOME, Metric.EQUITY),
    RatioRule("debt_to_equity", Metric.DEBT, Metric.EQUITY),
)


def fundamentals_as_of(
    observations: Iterable[Observation], known_by: datetime
) -> Mapping[str, Result]:
    """Every standard metric and ratio as a reader could have computed it at `known_by`.

    All figures describe the latest balance sheet date, so none mixes an old period with
    a new one.
    """
    history = history_as_of(observations, known_by)
    end = max((period.end for period in history.get("Assets", {})), default=None)
    if end is None:
        return _with_ratios({name: Insufficient(name, Reason.NOT_REPORTED) for name in Metric})
    if known_by.date() - end > MAX_AGE:
        return _with_ratios({name: Insufficient(name, Reason.STALE) for name in Metric})
    return results_at(history, end)


def results_at(history: History, end: date) -> Mapping[str, Result]:
    """Every standard metric and ratio for the period ending on `end`."""
    return _with_ratios(
        {metric: measure(history, metric, rule, end) for metric, rule in METRIC_RULES.items()}
    )


def _with_ratios(metrics: Mapping[Metric, Result]) -> Mapping[str, Result]:
    results: dict[str, Result] = {str(name): result for name, result in metrics.items()}
    results[FREE_CASH_FLOW] = subtract(
        FREE_CASH_FLOW, results[Metric.OPERATING_CASH_FLOW], results[Metric.CAPITAL_SPENDING]
    )
    for ratio in RATIO_RULES:
        results[ratio.name] = divide(
            ratio.name, results[ratio.numerator], results[ratio.denominator]
        )
    return results


def measure(history: History, name: str, rule: MetricRule, end: date) -> Result:
    """Use the first alternative that has enough data for the period ending on `end`."""
    reason = Reason.NOT_REPORTED
    for tags in rule.alternatives:
        found = _MEASURES[rule.measure](_sum_tags(history, tags), end)
        if not isinstance(found, Reason):
            period, amount = found
            return Figure(name, amount.value, rule.unit, rule.measure, period, amount.filed, tags)
        if reason is Reason.NOT_REPORTED:
            reason = found
    return Insufficient(name, reason)


def _sum_tags(history: History, tags: tuple[str, ...]) -> dict[Period, Amount]:
    reported = [history.get(tag, {}) for tag in tags]
    shared = set(reported[0]).intersection(*reported[1:])
    return {period: _add([amounts[period] for amounts in reported]) for period in shared}


def _add(amounts: list[Amount]) -> Amount:
    return Amount(
        sum((amount.value for amount in amounts), Decimal(0)),
        max(amount.filed for amount in amounts),
        any(amount.restated for amount in amounts),
    )


_Found = tuple[Period, Amount] | Reason


def _balance(amounts: Mapping[Period, Amount], end: date) -> _Found:
    day = Period(end, end)
    return (day, amounts[day]) if day in amounts else Reason.NOT_REPORTED


def _average(amounts: Mapping[Period, Amount], end: date) -> _Found:
    """The shortest period is the most recent view, for example the last quarter."""
    ending = [p for p in amounts if p.end == end and p.days in _REPORT_DAYS]
    if not ending:
        return Reason.NOT_REPORTED
    period = min(ending, key=lambda candidate: candidate.days)
    return period, amounts[period]


def _trailing_year(amounts: Mapping[Period, Amount], end: date) -> _Found:
    """Last fiscal year, plus this year so far, minus the same part of last year.

    Reports give year-to-date totals, and never the fourth quarter alone, so adding up
    four quarters would not work.
    """
    ending = [p for p in amounts if p.end == end and p.days in _REPORT_DAYS]
    if not ending:
        return Reason.NOT_REPORTED
    to_date = max(ending, key=lambda candidate: candidate.days)
    if to_date.days in YEAR_DAYS:
        return to_date, amounts[to_date]
    year = _closest(
        (p for p in amounts if p.days in YEAR_DAYS), end=to_date.start - timedelta(days=1)
    )
    if year is None:
        return Reason.INCOMPLETE_YEAR
    prior = _closest(
        (p for p in amounts if abs((p.start - year.start).days) <= CALENDAR_SLACK),
        end=year.start + timedelta(days=to_date.days - 1),
    )
    if prior is None:
        return Reason.INCOMPLETE_YEAR
    last_year, so_far, same_part = amounts[year], amounts[to_date], amounts[prior]
    if (same_part.restated and same_part.filed > last_year.filed) or (
        last_year.restated and last_year.filed > so_far.filed
    ):
        return Reason.RESTATED
    return (
        Period(prior.end + timedelta(days=1), end),
        Amount(
            last_year.value + so_far.value - same_part.value,
            max(last_year.filed, so_far.filed, same_part.filed),
        ),
    )


def _closest(periods: Iterable[Period], *, end: date) -> Period | None:
    near = [p for p in periods if abs((p.end - end).days) <= CALENDAR_SLACK]
    return min(near, key=lambda p: (abs((p.end - end).days), p), default=None)


_MEASURES = {
    Measure.FLOW: _trailing_year,
    Measure.BALANCE: _balance,
    Measure.AVERAGE: _average,
}


def subtract(name: str, left: Result, right: Result) -> Result:
    checked = _comparable(name, left, right)
    if isinstance(checked, Insufficient):
        return checked
    left, right = checked
    return _derive(name, left.value - right.value, left.unit, left, right)


def divide(name: str, numerator: Result, denominator: Result) -> Result:
    """A ratio, refused when a zero or negative denominator would make it meaningless."""
    checked = _comparable(name, numerator, denominator)
    if isinstance(checked, Insufficient):
        return checked
    top, bottom = checked
    if bottom.value <= 0:
        return Insufficient(name, Reason.NOT_POSITIVE)
    return _derive(name, (top.value / bottom.value).quantize(RATIO_PLACES), "ratio", top, bottom)


def _comparable(name: str, left: Result, right: Result) -> tuple[Figure, Figure] | Insufficient:
    if isinstance(left, Insufficient):
        return Insufficient(name, left.reason)
    if isinstance(right, Insufficient):
        return Insufficient(name, right.reason)
    if left.period.end != right.period.end:
        return Insufficient(name, Reason.PERIOD_MISMATCH)
    return left, right


def _derive(name: str, value: Decimal, unit: str, left: Figure, right: Figure) -> Figure:
    return Figure(
        name=name,
        value=value,
        unit=unit,
        basis=left.basis,
        period=left.period,
        filed=max(left.filed, right.filed),
        tags=tuple(dict.fromkeys(left.tags + right.tags)),
    )


def restate_shares(results: Mapping[str, Result], splits: SplitHistory) -> Mapping[str, Result]:
    """Put the share count on the same basis as the latest price.

    Reports restate shares for splits up to the day they are filed, so only later
    ones matter. A count whose later splits are unknown is left out, because beside
    a price it would give a wrong value for the company.
    """
    shares = results.get(Metric.DILUTED_SHARES)
    if not isinstance(shares, Figure):
        return results
    others = {name: result for name, result in results.items() if name != Metric.DILUTED_SHARES}
    factor = splits.share_factor(shares.filed)
    if factor is None:
        return others
    if factor == 1:
        return results
    restated = replace(
        shares,
        value=(shares.value * factor).quantize(Decimal(1)),
        basis=f"{shares.basis}, restated here for a stock split after the report",
    )
    return others | {Metric.DILUTED_SHARES: restated}


def period_end(fact: Fact) -> date:
    """The last day that a fact made by `fundamental_facts` covers."""
    _, _, _, _, end, _ = fact.id.split(":")
    return date.fromisoformat(end)


def fundamental_facts(
    company: Company, results: Mapping[str, Result], retrieved_at: datetime
) -> tuple[Fact, ...]:
    """One fact per available figure. The id covers the content, so a restatement is new."""
    facts = []
    for figure in results.values():
        if isinstance(figure, Insufficient):
            continue
        text = (
            f"{figure.basis}, {figure.period.start} to {figure.period.end}, "
            f"from {' and '.join(figure.tags)}"
        )
        content = f"{figure.value}|{figure.unit}|{figure.filed}|{text}"
        digest = hashlib.sha256(content.encode()).hexdigest()[:16]
        facts.append(
            Fact(
                id=f"sec:fundamentals:{company.symbol}:{figure.name}:{figure.period.end}:{digest}",
                symbol=company.symbol,
                source=SOURCE,
                source_url=company_facts_url(company),
                metric=f"fundamentals.{figure.name}",
                value=figure.value,
                text=text,
                unit=figure.unit,
                published_at=public_at(figure.filed),
                retrieved_at=retrieved_at,
            )
        )
    return tuple(facts)
