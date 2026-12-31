from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from hedgefund.collectors.sec.client import public_at
from hedgefund.collectors.sec.insiders import (
    ClusterRule,
    InsiderCluster,
    cluster_facts,
    find_clusters,
)
from hedgefund.db.filings import InsiderOwner, InsiderPurchase, InsiderReport
from sec_support import ACME, accession

RULE = ClusterRule(min_insiders=3, window_days=10)
LATER = datetime(2026, 6, 1, tzinfo=UTC)


def january(day: int) -> date:
    return date(2026, 1, day)


def buy(day: int, shares: int = 100, *, indirect: bool = False) -> InsiderPurchase:
    return InsiderPurchase(
        traded_on=january(day), shares=Decimal(shares), price=Decimal(10), indirect=indirect
    )


def report(
    number: int,
    owners: tuple[int, ...],
    *purchases: InsiderPurchase,
    filed: int,
    period: int | None = None,
    amends: int | None = None,
    amendment: bool = False,
    issuer: int = ACME.cik,
) -> InsiderReport:
    first = min((purchase.traded_on for purchase in purchases), default=january(filed))
    return InsiderReport(
        accession_number=accession(number),
        issuer_cik=issuer,
        filed_on=january(filed),
        public_on=january(filed),
        period_of_report=first if period is None else january(period),
        is_amendment=amendment or amends is not None,
        amends_filed_on=None if amends is None else january(amends),
        owners=tuple(
            InsiderOwner(cik=cik, name=f"Owner {cik}", roles=("director",)) for cik in owners
        ),
        purchases=purchases,
    )


ONE = report(1, (1,), buy(5, 100), filed=7)
TWO = report(2, (2,), buy(6, 200), filed=8)
THREE = report(3, (3,), buy(9, 300), filed=12)


def clusters(*reports: InsiderReport, known_by: datetime = LATER) -> tuple[InsiderCluster, ...]:
    return find_clusters(reports, RULE, known_by)


def only(*reports: InsiderReport) -> InsiderCluster:
    [cluster] = clusters(*reports)
    return cluster


def test_three_insiders_make_a_cluster_with_totals_and_dates() -> None:
    cluster = only(THREE, ONE, TWO)
    assert [insider.names for insider in cluster.insiders] == [
        ("Owner 1",),
        ("Owner 2",),
        ("Owner 3",),
    ]
    assert (cluster.total_shares, cluster.total_value) == (600, 6000)
    assert (cluster.first_trade_on, cluster.last_trade_on) == (january(5), january(9))
    assert cluster.knowable_at == cluster.updated_at == public_at(january(12))


def test_cluster_is_invisible_until_the_last_needed_filing_is_public() -> None:
    knowable = public_at(january(12))
    assert clusters(ONE, TWO, THREE, known_by=knowable - timedelta(seconds=1)) == ()
    assert len(clusters(ONE, TWO, THREE, known_by=knowable)) == 1


def test_a_fourth_buyer_updates_the_totals_but_not_when_it_was_knowable() -> None:
    cluster = only(ONE, TWO, THREE, report(4, (4,), buy(10, 400), filed=14))
    assert len(cluster.insiders) == 4
    assert cluster.knowable_at == public_at(january(12))
    assert cluster.updated_at == public_at(january(14))


def test_one_person_buying_repeatedly_is_one_insider() -> None:
    again = report(3, (2,), buy(9, 300), filed=12)
    assert clusters(ONE, TWO, again) == ()


@pytest.mark.parametrize(("day", "expected"), [(14, 1), (15, 0)])
def test_window_boundary(day: int, expected: int) -> None:
    assert len(clusters(ONE, TWO, report(3, (3,), buy(day), filed=20))) == expected


def test_window_can_start_after_an_isolated_purchase() -> None:
    late = [report(n, (n,), buy(14 + n, n), filed=25) for n in (6, 7, 8)]
    cluster = only(ONE, *late)
    assert cluster.first_trade_on == january(20)


def test_separate_clusters_do_not_share_purchases() -> None:
    second = [report(n, (n,), buy(20, n), filed=25) for n in (6, 7, 8)]
    first, last = clusters(ONE, TWO, THREE, *second)
    assert (first.last_trade_on, last.first_trade_on) == (january(9), january(20))


def test_owners_on_one_filing_count_once() -> None:
    joint = report(3, (3, 4, 5), buy(9, 300), filed=12)
    assert clusters(ONE, joint) == ()
    cluster = only(ONE, TWO, joint)
    assert cluster.total_value == 6000
    assert cluster.insiders[2].names == ("Owner 3", "Owner 4", "Owner 5")


def test_relationship_shown_in_another_filing_still_counts() -> None:
    joint = report(3, (2, 3), buy(20), filed=22)
    alone = report(4, (3,), buy(7, 70), filed=12)
    assert clusters(ONE, TWO, joint, alone) == ()


def test_fund_and_manager_reporting_one_purchase_separately_count_once() -> None:
    fund = report(3, (3,), buy(9, 300), filed=12)
    manager = report(4, (4,), buy(9, 300, indirect=True), filed=12)
    assert clusters(ONE, fund, manager) == ()
    assert only(ONE, TWO, fund, manager).total_value == 6000


def test_equal_direct_purchases_by_different_people_both_count() -> None:
    same_size = [report(n, (n,), buy(5, 100), filed=7) for n in (1, 2, 3)]
    assert only(*same_size).total_value == 3000


def test_equal_lines_in_one_filing_are_separate_trades() -> None:
    doubled = report(1, (1,), buy(5), buy(5), filed=7)
    assert only(doubled, TWO, THREE).total_value == 7000


def test_amendment_replaces_the_original() -> None:
    corrected = report(4, (3,), buy(9, 30), filed=14, amends=12)
    cluster = only(ONE, TWO, THREE, corrected)
    assert cluster.total_value == 3300
    assert cluster.knowable_at == public_at(january(14))


def test_amendment_can_cancel_a_cluster_but_only_once_public() -> None:
    cancelled = report(4, (3,), filed=14, amends=12)
    assert clusters(ONE, TWO, THREE, cancelled) == ()
    assert len(clusters(ONE, TWO, THREE, cancelled, known_by=public_at(january(13)))) == 1


def test_amendment_without_the_original_date_matches_by_period() -> None:
    corrected = report(4, (3,), buy(9, 30), filed=14, amendment=True)
    assert only(ONE, TWO, THREE, corrected).total_value == 3300


def test_latest_of_several_amendments_wins() -> None:
    first = report(4, (3,), buy(9, 30), filed=14, amends=12)
    second = report(5, (3,), buy(8, 40), filed=15, amends=12)
    assert only(ONE, TWO, THREE, first, second).total_value == 3400


def test_amendment_leaves_other_owners_and_periods_alone() -> None:
    other = report(4, (9,), filed=14, period=9, amends=12)
    unrelated = report(5, (3,), filed=14, period=2, amends=3)
    assert only(ONE, TWO, THREE, other, unrelated).total_value == 6000


def test_reports_about_different_companies_are_refused() -> None:
    with pytest.raises(ValueError, match="one company"):
        clusters(ONE, report(2, (2,), buy(5), filed=7, issuer=99))


@pytest.mark.parametrize(("insiders", "days"), [(1, 30), (3, 0)])
def test_rule_rejects_nonsense(insiders: int, days: int) -> None:
    with pytest.raises(ValueError, match="at least two"):
        ClusterRule(insiders, days)


def test_facts_give_count_value_and_sources() -> None:
    cluster = only(ONE, TWO, THREE)
    buyers, value = cluster_facts(ACME, cluster, LATER)
    assert (buyers.value, value.value, value.unit) == (3, 6000, "USD")
    assert value.published_at == cluster.updated_at
    assert value.text is not None
    assert "Owner 1 (director)" in value.text
    assert accession(3) in value.text
    grown = only(ONE, TWO, THREE, report(4, (4,), buy(10), filed=14))
    assert not {fact.id for fact in cluster_facts(ACME, grown, LATER)} & {buyers.id, value.id}
