from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from hedgefund.collectors.sec.client import public_at
from hedgefund.collectors.sec.fundamentals import (
    Figure,
    Insufficient,
    Reason,
    Result,
    divide,
    fundamental_facts,
    fundamentals_as_of,
    restate_shares,
)
from hedgefund.collectors.sec.metrics import Measure, Metric
from hedgefund.collectors.sec.xbrl import (
    Observation,
    Period,
)
from hedgefund.db.prices import Split, SplitHistory
from sec_support import ACME

# Acme's fiscal year ends on September 30, so "Q1" is October to December.
YEAR = Period(date(2024, 10, 1), date(2025, 9, 30))
PRIOR_Q1 = Period(date(2024, 10, 1), date(2024, 12, 31))
Q1 = Period(date(2025, 10, 1), date(2025, 12, 31))
FILED_PRIOR_Q1 = date(2025, 2, 3)
FILED_YEAR = date(2025, 11, 14)
FILED_Q1 = date(2026, 2, 2)
KNOWN_BY = datetime(2026, 2, 10, tzinfo=UTC)
Q1_END = Period(Q1.end, Q1.end)


def observe(tag: str, period: Period, value: int, filed: date) -> Observation:
    return Observation(tag, period, Decimal(value), filed)


def flow(tag: str, year: int, prior: int, current: int) -> list[Observation]:
    """A year, then a first quarter that repeats last year's figure beside its own."""
    return [
        observe(tag, PRIOR_Q1, prior, FILED_PRIOR_Q1),
        observe(tag, YEAR, year, FILED_YEAR),
        observe(tag, PRIOR_Q1, prior, FILED_Q1),
        observe(tag, Q1, current, FILED_Q1),
    ]


ASSETS = observe("Assets", Q1_END, 1000, FILED_Q1)
REVENUE = flow("Revenues", 400, 90, 130)


def results(*observations: Observation, known_by: datetime = KNOWN_BY) -> dict[str, Result]:
    return dict(fundamentals_as_of(observations, known_by))


def figure(result: Result) -> Figure:
    assert isinstance(result, Figure), result
    return result


def reason(result: Result) -> Reason:
    assert isinstance(result, Insufficient), result
    return result.reason


def test_trailing_year_replaces_last_years_quarter_with_this_years() -> None:
    revenue = figure(results(ASSETS, *REVENUE)["revenue"])
    assert revenue.value == 440
    assert revenue.period == Period(date(2025, 1, 1), Q1.end)
    assert revenue.filed == FILED_Q1


def test_year_end_uses_the_annual_figure() -> None:
    year_end = Period(YEAR.end, YEAR.end)
    revenue = figure(
        results(
            observe("Assets", year_end, 900, FILED_YEAR),
            *REVENUE,
            known_by=public_at(FILED_YEAR),
        )["revenue"]
    )
    assert (revenue.value, revenue.period) == (400, YEAR)


def test_a_filing_is_invisible_until_its_day_has_ended() -> None:
    before = public_at(FILED_Q1) - timedelta(seconds=1)
    assert reason(results(ASSETS, *REVENUE, known_by=before)["assets"]) is Reason.NOT_REPORTED
    assert figure(results(ASSETS, *REVENUE, known_by=public_at(FILED_Q1))["assets"]).value == 1000


def test_53_week_year_and_uneven_quarters_line_up() -> None:
    year = Period(date(2024, 9, 1), date(2025, 9, 6))  # 53 weeks
    prior = Period(date(2024, 9, 1), date(2024, 11, 23))  # 12 weeks
    current = Period(date(2025, 9, 7), date(2025, 11, 29))
    found = results(
        observe("Assets", Period(current.end, current.end), 1, FILED_Q1),
        observe("Revenues", year, 530, FILED_YEAR),
        observe("Revenues", prior, 120, FILED_Q1),
        observe("Revenues", current, 125, FILED_Q1),
    )
    assert figure(found["revenue"]).value == 535


def test_year_to_date_is_preferred_to_the_single_quarter() -> None:
    half, prior_half = (
        Period(Q1.start, date(2026, 3, 31)),
        Period(YEAR.start, date(2025, 3, 31)),
    )
    filed = date(2026, 5, 4)
    found = results(
        observe("Assets", Period(half.end, half.end), 1, filed),
        *REVENUE,
        observe("Revenues", Period(date(2026, 1, 1), half.end), 140, filed),
        observe("Revenues", half, 270, filed),
        observe("Revenues", prior_half, 190, filed),
        known_by=public_at(filed),
    )
    assert figure(found["revenue"]).value == 400 + 270 - 190


@pytest.mark.parametrize("missing", [YEAR, PRIOR_Q1])
def test_missing_part_of_the_year_is_insufficient(missing: Period) -> None:
    kept = [item for item in REVENUE if item.period != missing]
    assert reason(results(ASSETS, *kept)["revenue"]) is Reason.INCOMPLETE_YEAR


def test_lone_quarter_without_year_to_date_is_insufficient() -> None:
    second = Period(date(2026, 1, 1), date(2026, 3, 31))
    filed = date(2026, 5, 4)
    found = results(
        observe("Assets", Period(second.end, second.end), 1, filed),
        *REVENUE,
        observe("Revenues", second, 140, filed),
        known_by=public_at(filed),
    )
    assert reason(found["revenue"]) is Reason.INCOMPLETE_YEAR


def test_restated_quarter_beside_an_unrestated_year_is_refused() -> None:
    restated = observe("Revenues", PRIOR_Q1, 80, FILED_Q1)
    kept = [item for item in REVENUE if (item.period, item.filed) != (PRIOR_Q1, FILED_Q1)]
    assert reason(results(ASSETS, *kept, restated)["revenue"]) is Reason.RESTATED


def test_year_restated_after_the_latest_quarter_is_refused() -> None:
    amended = observe("Revenues", YEAR, 380, date(2026, 2, 5))
    assert reason(results(ASSETS, *REVENUE, amended)["revenue"]) is Reason.RESTATED


def test_restated_balance_replaces_the_first_one_only_once_filed() -> None:
    amended = observe("Assets", Q1_END, 950, date(2026, 2, 5))
    assert figure(results(ASSETS, amended)["assets"]).value == 950
    earlier = results(ASSETS, amended, known_by=public_at(FILED_Q1))
    assert figure(earlier["assets"]).value == 1000


def test_repeating_a_value_does_not_make_it_newer() -> None:
    repeated = observe("Assets", Q1_END, 1000, date(2026, 2, 5))
    assert figure(results(ASSETS, repeated)["assets"]).filed == FILED_Q1


def test_same_day_disagreement_is_left_out_until_settled() -> None:
    cash = "CashAndCashEquivalentsAtCarryingValue"
    disagreement = [observe(cash, Q1_END, value, FILED_Q1) for value in (50, 51)]
    assert reason(results(ASSETS, *disagreement)["cash"]) is Reason.NOT_REPORTED
    settled = observe(cash, Q1_END, 51, date(2026, 2, 5))
    assert figure(results(ASSETS, *disagreement, settled)["cash"]).value == 51


def test_fallback_tag_is_used_whole_and_never_mixed() -> None:
    newer = "RevenueFromContractWithCustomerExcludingAssessedTax"
    old_tag = [item for item in REVENUE if item.period != Q1]
    found = results(ASSETS, *old_tag, *flow(newer, 390, 85, 125))
    assert figure(found["revenue"]).value == 430
    assert figure(found["revenue"]).tags == (newer,)
    split = results(ASSETS, *old_tag, observe(newer, Q1, 125, FILED_Q1))
    assert reason(split["revenue"]) is Reason.INCOMPLETE_YEAR


def test_debt_adds_its_parts_and_refuses_half_of_them() -> None:
    long_term = observe("LongTermDebtNoncurrent", Q1_END, 300, FILED_Q1)
    current = observe("LongTermDebtCurrent", Q1_END, 40, FILED_Q1)
    paper = observe("CommercialPaper", Q1_END, 10, FILED_Q1)
    assert reason(results(ASSETS, long_term)["debt"]) is Reason.NOT_REPORTED
    assert figure(results(ASSETS, long_term, current)["debt"]).value == 340
    assert figure(results(ASSETS, long_term, current, paper)["debt"]).value == 350


def test_diluted_shares_use_the_latest_quarter_without_adding() -> None:
    tag = "WeightedAverageNumberOfDilutedSharesOutstanding"
    shares = figure(results(ASSETS, *flow(tag, 100, 101, 98))["diluted_shares"])
    assert (shares.value, shares.unit, shares.period) == (98, "shares", Q1)


def test_old_reports_are_stale() -> None:
    last_day = datetime(2026, 7, 19, tzinfo=UTC)
    assert isinstance(results(ASSETS, known_by=last_day)["assets"], Figure)
    late = results(ASSETS, *REVENUE, known_by=last_day + timedelta(days=1))
    assert reason(late["assets"]) is Reason.STALE
    assert reason(late["net_margin"]) is Reason.STALE


def test_ratios_and_free_cash_flow() -> None:
    found = results(
        ASSETS,
        *REVENUE,
        *flow("NetIncomeLoss", 60, 10, 16),
        *flow("NetCashProvidedByUsedInOperatingActivities", 80, 20, 28),
        *flow("PaymentsToAcquirePropertyPlantAndEquipment", 30, 5, 7),
        observe("StockholdersEquity", Q1_END, 200, FILED_Q1),
    )
    assert figure(found["free_cash_flow"]).value == 56
    assert figure(found["free_cash_flow_margin"]).value == Decimal("0.127273")
    assert figure(found["net_margin"]).value == Decimal("0.150000")
    assert figure(found["return_on_equity"]).value == Decimal("0.330000")
    assert reason(found["gross_margin"]) is Reason.NOT_REPORTED
    assert reason(found["debt_to_equity"]) is Reason.NOT_REPORTED


@pytest.mark.parametrize("equity", [0, -5])
def test_ratio_needs_a_positive_denominator(equity: int) -> None:
    found = results(
        ASSETS,
        observe("LongTermDebt", Q1_END, 300, FILED_Q1),
        observe("StockholdersEquity", Q1_END, equity, FILED_Q1),
    )
    assert reason(found["debt_to_equity"]) is Reason.NOT_POSITIVE


def test_ratio_refuses_different_periods() -> None:
    def one(period: Period) -> Figure:
        return Figure("x", Decimal(1), "USD", Measure.BALANCE, period, FILED_Q1, ("X",))

    assert reason(divide("r", one(Q1_END), one(YEAR))) is Reason.PERIOD_MISMATCH


def test_no_data_leaves_every_metric_explicitly_missing() -> None:
    found = results()
    assert set(Metric) <= set(found)
    assert {reason(result) for result in found.values()} == {Reason.NOT_REPORTED}
    assert fundamental_facts(ACME, found, KNOWN_BY) == ()


def test_facts_cite_the_filing_day_and_change_id_when_restated() -> None:
    [fact] = fundamental_facts(ACME, results(ASSETS), KNOWN_BY)
    assert (fact.metric, fact.value, fact.unit) == ("fundamentals.assets", 1000, "USD")
    assert fact.published_at == public_at(FILED_Q1)
    amended = observe("Assets", Q1_END, 950, date(2026, 2, 5))
    [restated] = fundamental_facts(ACME, results(ASSETS, amended), KNOWN_BY)
    assert restated.id != fact.id
    [again] = fundamental_facts(ACME, results(ASSETS), KNOWN_BY + timedelta(days=1))
    assert again.id == fact.id


SHARES = observe("WeightedAverageNumberOfDilutedSharesOutstanding", Q1, 154, FILED_Q1)


def split_on(day: date, *, since: date = FILED_PRIOR_Q1) -> SplitHistory:
    """Eight new shares for each old one."""
    split = Split("s", ACME.symbol, day, split_from=Decimal(1), split_to=Decimal(8))
    return SplitHistory(since, KNOWN_BY.date(), (split,))


def test_a_share_count_is_restated_for_a_later_split() -> None:
    later = split_on(FILED_Q1 + timedelta(days=1))
    found = restate_shares(results(SHARES, ASSETS), later)
    shares = figure(found[Metric.DILUTED_SHARES])
    assert shares.value == 154 * 8
    assert "restated here for a stock split" in shares.basis
    assert figure(found[Metric.ASSETS]).value == 1000


def test_a_report_already_covers_a_split_up_to_its_filing_day() -> None:
    found = results(SHARES)
    assert restate_shares(found, split_on(FILED_Q1)) == found


def test_a_share_count_is_left_out_when_later_splits_are_unknown() -> None:
    unknown = split_on(FILED_Q1, since=FILED_Q1 + timedelta(days=1))
    found = restate_shares(results(SHARES, ASSETS), unknown)
    assert Metric.DILUTED_SHARES not in found
    assert Metric.ASSETS in found


def test_a_missing_share_count_stays_missing() -> None:
    found = results(ASSETS)
    assert restate_shares(found, split_on(FILED_Q1)) == found
