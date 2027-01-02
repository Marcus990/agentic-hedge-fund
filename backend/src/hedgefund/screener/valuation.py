"""What a company costs today, compared with what it earns and owns.

Every ratio comes from filed figures and the latest close, so nothing depends on a
ratio that somebody else calculated.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal

from hedgefund.collectors.massive import final_at
from hedgefund.collectors.sec.client import public_at
from hedgefund.collectors.sec.companies import Company
from hedgefund.collectors.sec.fundamentals import (
    FREE_CASH_FLOW,
    RATIO_PLACES,
    Figure,
    Insufficient,
    Reason,
    Result,
    divide,
    subtract,
)
from hedgefund.collectors.sec.metrics import Metric
from hedgefund.collectors.sec.xbrl import company_facts_url
from hedgefund.db.prices import PriceSummary
from hedgefund.domain.research import Fact
from hedgefund.screener.screen import TypicalPrice
from hedgefund.screener.signals import is_plausible_value

SOURCE = "valuation"
MIN_YEARS = 3
"""Fewer years cannot show whether the latest profit is normal."""

MARKET_CAP = "market_cap"
ENTERPRISE_VALUE = "enterprise_value"
AVERAGE_EARNINGS = "price_to_average_earnings"
TYPICAL_PRICE = "market.typical_price_to_earnings"


@dataclass(frozen=True)
class _RatioRule:
    name: str
    numerator: str
    denominator: str
    meaning: str


_RATIOS = (
    _RatioRule(
        "price_to_earnings",
        MARKET_CAP,
        Metric.NET_INCOME,
        "market value divided by net income of the trailing twelve months",
    ),
    _RatioRule(
        "price_to_sales",
        MARKET_CAP,
        Metric.REVENUE,
        "market value divided by revenue of the trailing twelve months",
    ),
    _RatioRule(
        "price_to_book", MARKET_CAP, Metric.EQUITY, "market value divided by shareholders' equity"
    ),
    _RatioRule(
        "enterprise_value_to_operating_income",
        ENTERPRISE_VALUE,
        Metric.OPERATING_INCOME,
        "market value plus debt minus cash, divided by operating income of the trailing "
        "twelve months",
    ),
    _RatioRule(
        "free_cash_flow_yield",
        FREE_CASH_FLOW,
        MARKET_CAP,
        "free cash flow of the trailing twelve months divided by market value",
    ),
)


def valuation(
    figures: Mapping[str, Result], years: Sequence[Mapping[str, Result]], close: Decimal
) -> tuple[Result, ...]:
    """Each measure, or why it cannot be known. A loss gives no price to earnings.

    `figures` must already count shares on the same basis as `close`.
    """
    value = _market_cap(figures, close)
    known = {**figures, MARKET_CAP: value, ENTERPRISE_VALUE: _enterprise_value(value, figures)}
    ratios = (
        _explained(divide(rule.name, known[rule.numerator], known[rule.denominator]), rule.meaning)
        for rule in _RATIOS
    )
    return (value, *ratios, _price_to_average_earnings(value, years))


def _market_cap(figures: Mapping[str, Result], close: Decimal) -> Result:
    shares = figures.get(Metric.DILUTED_SHARES)
    if not isinstance(shares, Figure):
        return Insufficient(MARKET_CAP, Reason.NOT_REPORTED if shares is None else shares.reason)
    value, income = shares.value * close, figures[Metric.NET_INCOME]
    if not is_plausible_value(value, income.value if isinstance(income, Figure) else None):
        return Insufficient(MARKET_CAP, Reason.IMPLAUSIBLE)
    return replace(
        shares,
        name=MARKET_CAP,
        value=value.quantize(Decimal(1)),
        unit="USD",
        basis="market value, from the average diluted shares",
    )


def _enterprise_value(value: Result, figures: Mapping[str, Result]) -> Result:
    spare_cash = subtract("spare_cash", figures[Metric.CASH], figures[Metric.DEBT])
    found = subtract(ENTERPRISE_VALUE, value, spare_cash)
    if isinstance(found, Figure) and found.value <= 0:
        return Insufficient(ENTERPRISE_VALUE, Reason.NOT_POSITIVE)
    return found


def _price_to_average_earnings(value: Result, years: Sequence[Mapping[str, Result]]) -> Result:
    """The price beside normal profit, because profit at a peak makes a company look cheap."""
    if isinstance(value, Insufficient):
        return Insufficient(AVERAGE_EARNINGS, value.reason)
    profits = [year[f"yearly.{Metric.NET_INCOME}"] for year in years]
    known = [profit for profit in profits if isinstance(profit, Figure)]
    if len(known) < max(MIN_YEARS, len(profits)):
        return Insufficient(AVERAGE_EARNINGS, Reason.NOT_REPORTED)
    average = sum((profit.value for profit in known), Decimal(0)) / len(known)
    if average <= 0:
        return Insufficient(AVERAGE_EARNINGS, Reason.NOT_POSITIVE)
    first, last = known[-1].period.start, known[0].period.end
    return replace(
        value,
        name=AVERAGE_EARNINGS,
        value=(value.value / average).quantize(RATIO_PLACES),
        unit="ratio",
        basis=f"market value divided by average yearly net income from {first} to {last}",
        filed=max(value.filed, *(profit.filed for profit in known)),
    )


def _explained(result: Result, meaning: str) -> Result:
    return replace(result, basis=meaning) if isinstance(result, Figure) else result


def valuation_facts(
    company: Company, results: Sequence[Result], summary: PriceSummary, retrieved_at: datetime
) -> tuple[Fact, ...]:
    """One fact per known measure. The text names both days that it depends on."""
    day = summary.as_of
    return tuple(
        _fact(
            company.symbol,
            f"{SOURCE}.{result.name}",
            day,
            value=result.value,
            unit=result.unit,
            text=f"{result.basis}. Share price on {day}, "
            f"company figures through {result.period.end}",
            published_at=max(final_at(day), public_at(result.filed)),
            retrieved_at=retrieved_at,
            source_url=company_facts_url(company),
        )
        for result in results
        if isinstance(result, Figure)
    )


def typical_price_fact(symbol: str, typical: TypicalPrice, summary: PriceSummary) -> Fact:
    """A yardstick, because a ratio alone does not say whether it is high."""
    text = (
        f"median price to earnings of {typical.companies} US-listed companies with a profit, "
        f"at prices on {summary.as_of}"
    )
    return _fact(
        symbol,
        TYPICAL_PRICE,
        summary.as_of,
        value=typical.price_to_earnings.quantize(RATIO_PLACES),
        unit="ratio",
        text=text,
        published_at=typical.known_by,
        retrieved_at=typical.known_by,
    )


def _fact(
    symbol: str,
    metric: str,
    day: date,
    *,
    value: Decimal,
    unit: str,
    text: str,
    published_at: datetime,
    retrieved_at: datetime,
    source_url: str | None = None,
) -> Fact:
    # A yardstick worked out again later is a new fact, even if its value is the same.
    content = f"{value}|{text}|{published_at.isoformat()}"
    digest = hashlib.sha256(content.encode()).hexdigest()[:16]
    return Fact(
        id=f"{SOURCE}:{symbol}:{metric}:{day}:{digest}",
        symbol=symbol,
        source=SOURCE,
        source_url=source_url,
        metric=metric,
        value=value,
        text=text,
        unit=unit,
        published_at=published_at,
        retrieved_at=retrieved_at,
    )
