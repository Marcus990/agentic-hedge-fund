from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from hedgefund.collectors.sec.client import public_at
from hedgefund.collectors.sec.companies import Company
from hedgefund.collectors.sec.fundamentals import (
    Figure,
    Insufficient,
    Reason,
    Result,
    fundamental_facts,
)
from hedgefund.collectors.sec.xbrl import Observation, Period
from hedgefund.collectors.sec.yearly import YEARS, yearly_profits, yearly_results

KNOWN_BY = datetime(2026, 3, 1, tzinfo=UTC)
LATEST = 2025


def year(number: int) -> Period:
    return Period(date(number, 1, 1), date(number, 12, 31))


def filed(number: int) -> date:
    return date(number + 1, 2, 10)


def annual(
    tag: str, number: int, value: int, *, on: date | None = None, period: Period | None = None
) -> Observation:
    when = on or filed(number)
    return Observation(tag, period or year(number), Decimal(value), when, in_annual_report=True)


def revenues(first: int, *values: int) -> list[Observation]:
    return [annual("Revenues", first + offset, value) for offset, value in enumerate(values)]


def value(results: Mapping[str, Result], name: str) -> Decimal:
    figure = results[f"yearly.{name}"]
    assert isinstance(figure, Figure), figure
    return figure.value


def reason(results: Mapping[str, Result], name: str) -> Reason:
    missing = results[f"yearly.{name}"]
    assert isinstance(missing, Insufficient), missing
    return missing.reason


def test_years_come_newest_first_with_growth_and_margins() -> None:
    newest, before = yearly_results(
        [
            *revenues(2024, 200, 250),
            annual("OperatingIncomeLoss", 2024, -20),
            annual("OperatingIncomeLoss", 2025, 50),
        ],
        KNOWN_BY,
    )
    assert (value(newest, "revenue"), value(before, "revenue")) == (250, 200)
    assert value(newest, "revenue_growth") == Decimal("0.25")
    assert (value(newest, "operating_margin"), value(before, "operating_margin")) == (
        Decimal("0.2"),
        Decimal("-0.1"),
    )
    assert "yearly.revenue_growth" not in before


def test_each_figure_says_that_it_covers_a_fiscal_year() -> None:
    [only] = yearly_results(
        [
            *revenues(2025, 250),
            annual("LongTermDebt", 2025, 9, period=Period(*[year(2025).end] * 2)),
        ],
        KNOWN_BY,
    )
    revenue, debt = only["yearly.revenue"], only["yearly.debt"]
    assert isinstance(revenue, Figure)
    assert isinstance(debt, Figure)
    assert (revenue.name, revenue.basis, revenue.period) == (
        "yearly.revenue",
        "fiscal year",
        year(2025),
    )
    assert debt.basis == "balance at the end of a fiscal year"


def test_the_oldest_year_shown_still_has_its_growth() -> None:
    years = yearly_results(revenues(LATEST - YEARS - 2, *range(100, 1000, 100)), KNOWN_BY)
    assert len(years) == YEARS
    assert all(isinstance(results["yearly.revenue_growth"], Figure) for results in years)


def test_a_year_is_invisible_until_its_report_is_public() -> None:
    before = public_at(filed(2025)) - timedelta(seconds=1)
    [only] = yearly_results(revenues(2024, 200, 250), before)
    assert value(only, "revenue") == 200


def test_twelve_month_totals_in_quarterly_reports_are_not_fiscal_years() -> None:
    rolling = Period(date(2024, 10, 1), date(2025, 9, 30))
    quarterly = Observation("Revenues", rolling, Decimal(240), date(2025, 11, 1))
    assert len(yearly_results([*revenues(2024, 200, 250), quarterly], KNOWN_BY)) == 2


def test_a_mistyped_year_end_does_not_add_a_year() -> None:
    mistyped = Period(date(2025, 1, 1), date(2025, 12, 30))
    for wrong in (mistyped, Period(date(2025, 1, 3), date(2026, 1, 2))):
        observations = [
            *revenues(2025, 250),
            annual("NetIncomeLoss", 2025, 20),
            annual("GrossProfit", 2025, 90, period=wrong),
        ]
        [only] = yearly_results(observations, KNOWN_BY)
        assert (value(only, "revenue"), value(only, "net_income")) == (250, 20)


def test_growth_is_refused_when_it_could_mislead() -> None:
    newer = "RevenueFromContractWithCustomerExcludingAssessedTax"
    renamed = yearly_results([annual("Revenues", 2024, 200), annual(newer, 2025, 250)], KNOWN_BY)
    assert reason(renamed[0], "revenue_growth") is Reason.TAG_CHANGED
    gap = yearly_results([*revenues(2023, 200), *revenues(2025, 250)], KNOWN_BY)
    assert reason(gap[0], "revenue_growth") is Reason.PERIOD_MISMATCH
    from_nothing = yearly_results(revenues(2024, 0, 250), KNOWN_BY)
    assert reason(from_nothing[0], "revenue_growth") is Reason.NOT_POSITIVE


def test_growth_needs_revenue_in_both_years() -> None:
    profit = [annual("NetIncomeLoss", number, 10) for number in (2024, 2025)]
    for kept in (2024, 2025):
        newest, _ = yearly_results([*profit, annual("Revenues", kept, 200)], KNOWN_BY)
        assert reason(newest, "revenue_growth") is Reason.NOT_REPORTED


def test_a_restated_year_uses_the_newest_report() -> None:
    restated = annual("Revenues", 2024, 190, on=filed(2025))
    _, before = yearly_results([*revenues(2024, 200, 250), restated], KNOWN_BY)
    assert value(before, "revenue") == 190


def test_nothing_is_shown_without_a_recent_year() -> None:
    assert yearly_results([], KNOWN_BY) == ()
    assert yearly_results(revenues(2023, 200), KNOWN_BY) == ()


def test_profits_come_oldest_first_and_use_the_restated_year() -> None:
    company = Company(cik=1, symbol="ACME", name="Acme")
    observations = [
        annual("NetIncomeLoss", 2024, -20),
        annual("NetIncomeLoss", 2025, 50),
        *revenues(2024, 200, 250),
    ]
    restated = [*observations, annual("NetIncomeLoss", 2024, -30, on=filed(2025))]
    facts = [
        fact
        for known in (observations, restated)
        for results in yearly_results(known, KNOWN_BY)
        for fact in fundamental_facts(company, results, KNOWN_BY)
    ]
    assert [(item.year_ends_on, item.amount) for item in yearly_profits(facts)] == [
        (year(2024).end, -30),
        (year(2025).end, 50),
    ]
