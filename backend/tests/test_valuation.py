"""Price beside earnings. Acme's figures end in September and the price is from December."""

import sqlite3
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from hedgefund.agents.numbers import known_fact_dates
from hedgefund.collectors.massive import final_at
from hedgefund.collectors.sec.fundamentals import (
    FREE_CASH_FLOW,
    Figure,
    Insufficient,
    Reason,
    Result,
)
from hedgefund.collectors.sec.metrics import Metric
from hedgefund.collectors.sec.xbrl import Period
from hedgefund.db.facts import FactRepository
from hedgefund.domain.research import Fact
from hedgefund.screener.models import ScreenConfig
from hedgefund.screener.screen import MIN_COMPANIES, TypicalPrice, typical_price
from hedgefund.screener.valuation import typical_price_fact, valuation, valuation_facts
from screener_builders import KNOWN_BY, PRICE_DAY, make_fundamentals, make_summary
from sec_support import ACME

YEAR = Period(date(2024, 10, 1), date(2025, 9, 30))
FILED = date(2025, 11, 14)
CLOSE = Decimal(20)


def figure(name: str, value: int, period: Period = YEAR) -> Figure:
    unit = "shares" if name == Metric.DILUTED_SHARES else "USD"
    return Figure(name, Decimal(value), unit, "trailing twelve months", period, FILED, (name,))


def figures(**changes: int | None) -> dict[str, Result]:
    """A company worth 2,000 with debt of 300 and cash of 100. None means not reported."""
    values: dict[str, int | None] = {
        Metric.DILUTED_SHARES: 100,
        Metric.NET_INCOME: 100,
        Metric.REVENUE: 1000,
        Metric.EQUITY: 500,
        Metric.OPERATING_INCOME: 220,
        Metric.DEBT: 300,
        Metric.CASH: 100,
        FREE_CASH_FLOW: 80,
    }
    return {
        name: Insufficient(name, Reason.NOT_REPORTED) if value is None else figure(name, value)
        for name, value in (values | changes).items()
    }


def years(*profits: int | None) -> list[dict[str, Result]]:
    """Newest first, like the real ones."""
    found: list[dict[str, Result]] = []
    for age, profit in enumerate(profits):
        name = "yearly.net_income"
        period = Period(date(2024 - age, 10, 1), date(2025 - age, 9, 30))
        missing = Insufficient(name, Reason.NOT_REPORTED)
        found.append({name: missing if profit is None else figure(name, profit, period)})
    return found


def measures(
    past: list[dict[str, Result]] | None = None, **changes: int | None
) -> dict[str, Result]:
    results = valuation(figures(**changes), past or [], CLOSE)
    return {result.name: result for result in results}


def value(result: Result) -> Decimal:
    assert isinstance(result, Figure), result
    return result.value


def reason(result: Result) -> Reason:
    assert isinstance(result, Insufficient), result
    return result.reason


def test_each_ratio_compares_the_price_with_filed_figures() -> None:
    found = measures(years(100, 50, 30))
    assert {name: value(result) for name, result in found.items()} == {
        "market_cap": 2000,
        "price_to_earnings": 20,
        "price_to_sales": 2,
        "price_to_book": 4,
        "enterprise_value_to_operating_income": 10,
        "free_cash_flow_yield": Decimal("0.04"),
        "price_to_average_earnings": Decimal("33.333333"),
    }


@pytest.mark.parametrize(
    ("name", "changes"),
    [
        ("price_to_earnings", {"net_income": -100}),
        ("price_to_book", {"equity": -1}),
        ("enterprise_value_to_operating_income", {"operating_income": 0}),
        ("enterprise_value_to_operating_income", {"cash": 2300}),
    ],
    ids=["loss", "negative equity", "no operating income", "worth less than its cash"],
)
def test_a_ratio_without_meaning_is_left_out(name: str, changes: dict[str, int]) -> None:
    assert reason(measures(**changes)[name]) is Reason.NOT_POSITIVE


def test_burning_cash_gives_a_negative_yield() -> None:
    assert value(measures(free_cash_flow=-80)["free_cash_flow_yield"]) == Decimal("-0.04")


def test_unknown_debt_is_not_taken_for_none() -> None:
    found = measures(debt=None)
    assert reason(found["enterprise_value_to_operating_income"]) is Reason.NOT_REPORTED
    assert value(found["price_to_earnings"]) == 20


@pytest.mark.parametrize("profit", [3000, -3000])
def test_a_share_count_that_cannot_be_right_gives_no_ratio(profit: int) -> None:
    found = measures(years(100, 50, 30), net_income=profit)
    assert {reason(result) for result in found.values()} == {Reason.IMPLAUSIBLE}


def test_an_unusable_share_count_gives_no_ratio() -> None:
    known = figures()
    del known[Metric.DILUTED_SHARES]  # as `restate_shares` does after an unknown split
    assert not [r for r in valuation(known, [], CLOSE) if isinstance(r, Figure)]


@pytest.mark.parametrize(
    ("profits", "why"),
    [
        ((100, 50), Reason.NOT_REPORTED),
        ((100, None, 50, 30), Reason.NOT_REPORTED),
        ((100, -200, 50), Reason.NOT_POSITIVE),
    ],
    ids=["two years", "a gap", "losses outweigh profits"],
)
def test_average_profit_needs_enough_whole_years(
    profits: tuple[int | None, ...], why: Reason
) -> None:
    assert reason(measures(years(*profits))["price_to_average_earnings"]) is why


def facts(filed: date = FILED) -> tuple[Fact, ...]:
    results = [
        replace(result, filed=filed) if isinstance(result, Figure) else result
        for result in valuation(figures(), years(100, 50, 30), CLOSE)
    ]
    return valuation_facts(ACME, results, make_summary(), KNOWN_BY)


def test_facts_name_the_day_of_the_price_and_of_the_figures() -> None:
    found = facts()
    assert len(found) == len({fact.id for fact in found}) == 7
    for fact in found:
        assert {PRICE_DAY, YEAR.end} <= known_fact_dates([fact])
        assert fact.published_at == final_at(PRICE_DAY)


def test_a_report_filed_after_the_price_dates_the_fact() -> None:
    assert all(fact.published_at > final_at(PRICE_DAY) for fact in facts(date(2026, 1, 2)))


def test_the_typical_price_is_the_median_of_profitable_companies() -> None:
    companies = [f"A{chr(65 + n // 26)}{chr(65 + n % 26)}" for n in range(MIN_COMPANIES)]
    profits = [200 if n % 3 else 50 for n in range(MIN_COMPANIES)]
    fundamentals = [
        make_fundamentals(symbol, net_income=Decimal(profit))
        for symbol, profit in zip(companies, profits, strict=True)
    ]
    fundamentals.append(make_fundamentals("LOSS", net_income=Decimal(-100)))
    summaries = [make_summary(symbol) for symbol in (*companies, "LOSS", "UNKNOWN")]
    config = ScreenConfig()
    found = typical_price(summaries, fundamentals, known_by=KNOWN_BY, config=config)
    assert found == TypicalPrice(Decimal(10), MIN_COMPANIES, KNOWN_BY)
    assert typical_price(summaries[1:], fundamentals, known_by=KNOWN_BY, config=config) is None

    fact = typical_price_fact("ACME", found, make_summary())
    assert (fact.value, fact.metric) == (10, "market.typical_price_to_earnings")
    assert PRICE_DAY in known_fact_dates([fact])


def test_the_typical_price_can_be_worked_out_twice_in_a_day(database: sqlite3.Connection) -> None:
    found = TypicalPrice(Decimal(10), MIN_COMPANIES, KNOWN_BY)
    later = replace(found, known_by=KNOWN_BY + timedelta(hours=3))
    facts = [typical_price_fact("ACME", item, make_summary()) for item in (found, later)]
    assert FactRepository(database).add_many([*facts, *facts]) == 2
