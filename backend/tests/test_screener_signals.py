import sqlite3
from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from hedgefund.agents.numbers import unsupported
from hedgefund.db.facts import FactRepository
from hedgefund.db.prices import Split
from hedgefund.screener.facts import price_facts
from hedgefund.screener.models import Component, Flag, Fundamentals, ScreenConfig, ShareCount
from hedgefund.screener.signals import measure
from screener_builders import HISTORY_START, KNOWN_BY, PRICE_DAY, make_fundamentals, make_summary

CONFIG = ScreenConfig()


def shares(count: int, as_of: date) -> ShareCount:
    return ShareCount(count=Decimal(count), as_of=as_of)


def test_known_figures_give_every_component() -> None:
    signals = measure(make_summary(), make_fundamentals(), CONFIG)
    assert signals.values == {
        Component.MOMENTUM: Decimal("0.1"),
        Component.PROFITABILITY: Decimal("0.2"),
        Component.VALUE: Decimal("0.05"),
    }
    assert signals.flags == ()


def test_no_company_figures_means_unknown_and_flagged() -> None:
    signals = measure(make_summary(), None, CONFIG)
    assert signals.values[Component.PROFITABILITY] is None
    assert signals.values[Component.VALUE] is None
    assert signals.flags == (Flag.DEBT_UNKNOWN, Flag.DILUTION_UNKNOWN)


@pytest.mark.parametrize(
    ("missing", "component"),
    [
        ("operating_income", Component.PROFITABILITY),
        ("total_assets", Component.PROFITABILITY),
        ("net_income", Component.VALUE),
        ("shares", Component.VALUE),
    ],
)
def test_each_missing_input_leaves_its_component_unknown(
    missing: str, component: Component
) -> None:
    signals = measure(make_summary(), make_fundamentals(**{missing: None}), CONFIG)
    assert signals.values[component] is None


@pytest.mark.parametrize(
    ("debt", "flags"), [(600, ()), (601, (Flag.HIGH_DEBT,)), (None, (Flag.DEBT_UNKNOWN,))]
)
def test_debt_flag_boundary(debt: int | None, flags: tuple[Flag, ...]) -> None:
    assert measure(make_summary(), make_fundamentals(total_debt=debt), CONFIG).flags == flags


@pytest.mark.parametrize(("count", "flags"), [(105, ()), (106, (Flag.DILUTION,)), (90, ())])
def test_dilution_flag_boundary(count: int, flags: tuple[Flag, ...]) -> None:
    company = make_fundamentals(shares=shares(count, date(2025, 9, 30)))
    assert measure(make_summary(), company, CONFIG).flags == flags


@pytest.mark.parametrize(
    "prior",
    [
        None,
        shares(100, date(2025, 6, 30)),
        shares(100, date(2023, 9, 30)),
        shares(100, date(2026, 9, 30)),
    ],
    ids=["absent", "a quarter ago", "two years ago", "later"],
)
def test_dilution_needs_counts_a_year_apart(prior: ShareCount | None) -> None:
    signals = measure(make_summary(), make_fundamentals(prior_shares=prior), CONFIG)
    assert signals.flags == (Flag.DILUTION_UNKNOWN,)


@pytest.mark.parametrize("split_day", [date(2025, 3, 3), date(2025, 11, 3)])
def test_a_split_is_neither_dilution_nor_cheapness(split_day: date) -> None:
    split = Split("s1", "ACME", split_day, Decimal(1), Decimal(2))
    before_filing = split_day < date(2025, 9, 30)
    company = make_fundamentals(shares=shares(200 if before_filing else 100, date(2025, 9, 30)))
    signals = measure(make_summary(close="10", splits=(split,)), company, CONFIG)
    assert signals.values[Component.VALUE] == Decimal("0.05")
    assert signals.flags == ()


def test_share_count_older_than_known_splits_is_unknown() -> None:
    old = shares(100, HISTORY_START - timedelta(days=1))
    signals = measure(make_summary(), make_fundamentals(shares=old), CONFIG)
    assert signals.values[Component.VALUE] is None


@pytest.mark.parametrize("net_income", [Decimal(100_000_000), Decimal(-100_000_000)])
def test_a_share_count_in_millions_does_not_look_cheap(net_income: Decimal) -> None:
    signals = measure(make_summary(), make_fundamentals(net_income=net_income), CONFIG)
    assert signals.values[Component.VALUE] is None


@pytest.mark.parametrize(
    "changes", [{"total_assets": 0}, {"total_debt": -1}, {"net_income": "NaN"}]
)
def test_impossible_fundamentals_are_rejected(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Fundamentals.model_validate(make_fundamentals().model_dump() | changes)


def test_price_facts_are_citable_and_repeatable(database: sqlite3.Connection) -> None:
    facts = price_facts([make_summary()], retrieved_at=KNOWN_BY)
    assert {fact.metric: fact.value for fact in facts} == {
        "close": 20,
        "average_dollar_volume": 50_000_000,
        "momentum_excluding_latest_month": Decimal("0.1"),
    }
    assert all(fact.published_at.date() > PRICE_DAY for fact in facts)
    assert all(unsupported(f"It stood there on {PRICE_DAY}", [fact]) == () for fact in facts)
    repository = FactRepository(database)
    assert repository.add_many(facts) == 3
    corrected = price_facts([make_summary(momentum="0.2")], retrieved_at=KNOWN_BY)
    assert repository.add_many(corrected) == 1


def test_unknown_momentum_gives_no_fact() -> None:
    facts = price_facts([make_summary(momentum=None)], retrieved_at=KNOWN_BY)
    assert {fact.metric for fact in facts} == {"close", "average_dollar_volume"}
