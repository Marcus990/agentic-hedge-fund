from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from hedgefund.collectors.sec.client import SecFormatError, public_at
from hedgefund.collectors.sec.metrics import METRIC_RULES
from hedgefund.collectors.sec.xbrl import (
    Amount,
    Observation,
    Period,
    company_facts_url,
    fetch_observations,
    history_as_of,
)
from sec_support import ACME, FakeEdgar, edgar_client

DAY = Period(date(2025, 12, 31), date(2025, 12, 31))


def entry(**changes: object) -> dict[str, object]:
    values: dict[str, object] = {
        "end": "2025-12-31",
        "val": 1000,
        "accn": "0000001234-26-000001",
        "fy": 2026,
        "fp": "Q1",
        "form": "10-Q",
        "filed": "2026-02-02",
        "frame": "CY2025Q4I",
    }
    return values | changes


def company_facts(units: object, cik: int = ACME.cik) -> dict[str, object]:
    concept = {"label": "Assets", "description": None, "units": units}
    return {
        "cik": cik,
        "entityName": "Acme Corp",
        "facts": {"dei": {}, "us-gaap": {"Assets": concept, "Unused": {"units": "ignored"}}},
    }


def fetch(page: object) -> tuple[Observation, ...]:
    with edgar_client(FakeEdgar({company_facts_url(ACME): page})) as client:
        return fetch_observations(client, ACME)


def test_fetch_keeps_only_periodic_reports_in_the_expected_unit() -> None:
    page = company_facts(
        {
            "USD": [
                entry(),
                entry(form="10-Q/A", val=990, filed="2026-02-05"),
                entry(form="8-K"),
                entry(end="2052-12-31"),
            ],
            "CAD": [entry(val=1400)],
        }
    )
    assert fetch(page) == (
        Observation("Assets", DAY, Decimal(1000), date(2026, 2, 2)),
        Observation("Assets", DAY, Decimal(990), date(2026, 2, 5)),
    )


def test_fetch_tells_annual_reports_from_quarterly_ones() -> None:
    forms = ("10-K", "10-K/A", "20-F", "10-Q")
    found = fetch(company_facts({"USD": [entry(form=form) for form in forms]}))
    assert [observation.in_annual_report for observation in found] == [True, True, True, False]


def test_company_without_us_gaap_facts_has_no_observations() -> None:
    assert fetch({"cik": ACME.cik, "facts": {"ifrs-full": {}}}) == ()


@pytest.mark.parametrize(
    "page",
    [
        [],
        company_facts({"USD": [entry()]}, cik=99),
        company_facts({"USD": [entry(val="n/a")]}),
        company_facts({"USD": [entry(end=None)]}),
        company_facts([]),
    ],
)
def test_unexpected_company_facts_are_rejected(page: object) -> None:
    with pytest.raises(SecFormatError):
        fetch(page)


def test_no_tag_is_asked_for_in_two_units() -> None:
    units: dict[str, set[str]] = {}
    for rule in METRIC_RULES.values():
        for tag in (tag for tags in rule.alternatives for tag in tags):
            units.setdefault(tag, set()).add(rule.unit)
    assert all(len(found) == 1 for found in units.values())


def versions(*filed: tuple[int, int]) -> list[Observation]:
    """Values for one balance, each with the February day it was filed."""
    return [Observation("Assets", DAY, Decimal(v), date(2026, 2, d)) for v, d in filed]


@pytest.mark.parametrize(
    ("filed", "expected"),
    [
        ([(7, 1), (7, 3)], Amount(Decimal(7), date(2026, 2, 1))),
        ([(9, 3), (7, 1)], Amount(Decimal(9), date(2026, 2, 3), restated=True)),
        ([(7, 1), (9, 2), (7, 3)], Amount(Decimal(7), date(2026, 2, 3), restated=True)),
        ([(7, 1), (8, 2), (9, 2)], None),
        ([(8, 1), (9, 1), (9, 2)], Amount(Decimal(9), date(2026, 2, 2), restated=True)),
        ([(7, 1), (9, 20)], Amount(Decimal(7), date(2026, 2, 1))),
    ],
)
def test_newest_public_value_is_in_force(
    filed: list[tuple[int, int]], expected: Amount | None
) -> None:
    history = history_as_of(versions(*filed), public_at(date(2026, 2, 10)))
    assert history.get("Assets", {}).get(DAY) == expected


def test_nothing_is_known_before_the_first_filing() -> None:
    assert history_as_of(versions((7, 1)), datetime(2026, 2, 1, 23, tzinfo=UTC)) == {}
