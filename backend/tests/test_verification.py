from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from agent_factories import make_evidence, make_fact, make_memo, make_pitch, make_scorecard
from hedgefund.agents.numbers import read_prose, unsupported
from hedgefund.agents.verification import verify_memo, verify_pitch, verify_scorecard
from hedgefund.domain.research import Catalyst, CitedNumber, Fact, Valuation


def index(*facts: Fact) -> dict[str, Fact]:
    return {fact.id: fact for fact in facts}


def cite(value: str) -> tuple[CitedNumber, ...]:
    return (CitedNumber(fact_id="revenue", value=Decimal(value)),)


def test_supported_records_have_no_problems(now: datetime) -> None:
    facts = index(make_fact(now))
    assert verify_scorecard(make_scorecard(now), facts, now) == ()
    assert verify_memo(make_memo(now), facts, now) == ()
    assert verify_pitch(make_pitch(now), facts, now) == ()


def test_unknown_fact_is_reported(now: datetime) -> None:
    problems = verify_scorecard(make_scorecard(now), {}, now)
    assert "fact 'revenue' does not exist" in problems


def test_fact_about_another_company_is_reported(now: datetime) -> None:
    facts = index(make_fact(now, symbol="OTHER"))
    [problem] = verify_scorecard(make_scorecard(now), facts, now)
    assert problem == "fact 'revenue' is about OTHER, not ACME"


def test_market_wide_facts_may_be_cited(now: datetime) -> None:
    assert verify_scorecard(make_scorecard(now), index(make_fact(now, symbol=None)), now) == ()


@pytest.mark.parametrize("field", ["published_at", "retrieved_at"])
def test_cutoff_is_inclusive(now: datetime, field: str) -> None:
    card = make_scorecard(now)
    on_time = index(make_fact(now, **{field: now}))
    late = index(make_fact(now, **{field: now + timedelta(microseconds=1)}))
    assert verify_scorecard(card, on_time, now) == ()
    [problem] = verify_scorecard(card, late, now)
    assert "cutoff" in problem


@pytest.mark.parametrize(
    ("stored", "cited", "is_valid"),
    [
        ("200", "201", True),
        ("200", "201.01", False),
        ("-200", "-199", True),
        ("-200", "200", False),
        ("0", "0", True),
        ("0", "0.0001", False),
    ],
)
def test_cited_number_tolerance(now: datetime, stored: str, cited: str, is_valid: bool) -> None:
    evidence = make_evidence(statement="Revenue changed", numbers=cite(cited))
    card = make_scorecard(now, evidence=(evidence,))
    problems = verify_scorecard(card, index(make_fact(now, value=Decimal(stored))), now)
    assert (problems == ()) is is_valid


def test_number_from_a_text_fact_must_appear_in_it(now: datetime) -> None:
    facts = index(make_fact(now, value=None, unit=None, text="We bought 5,000 shares"))
    good = make_evidence(statement="They bought 5,000 shares", numbers=cite("5000"))
    bad = make_evidence(statement="They bought shares", numbers=cite("6000"))
    assert verify_scorecard(make_scorecard(now, evidence=(good,)), facts, now) == ()
    [problem] = verify_scorecard(make_scorecard(now, evidence=(bad,)), facts, now)
    assert "6000 does not match" in problem


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("$1.2 billion", "1234567890", "USD"),
        ("1,235M in sales", "1234567890", "USD"),
        ("a 12.5% margin", "0.125", "ratio"),
        ("a 12.5 percent margin", "12.5", "percent"),
        ("50 basis points", "0.5", "percent"),
        ("fell 12%", "-0.12", None),
        ("a -12% change", "-12", "%"),
        ("USD400", "400", "USD"),
        ("\uff11\uff12 units", "12", None),
    ],
)
def test_rounded_prose_matches_its_fact(now: datetime, text: str, value: str, unit: str) -> None:
    assert unsupported(text, [make_fact(now, value=Decimal(value), unit=unit)]) == ()


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("$1 billion", "1400000000", "USD"),
        ("$1.3 billion", "1234567890", "USD"),
        ("up 12%", "12", "USD"),
        ("a -12% change", "0.12", "ratio"),
        ("rose.400 units", "1", None),
        ("a 12-month view", "1", None),
        ("$2025 a share", "1", None),
    ],
)
def test_unsupported_prose_is_found(now: datetime, text: str, value: str, unit: str) -> None:
    assert len(unsupported(text, [make_fact(now, value=Decimal(value), unit=unit)])) == 1


@pytest.mark.parametrize(
    "text", ["The 10-K, 8-K and Form 4", "Beat the S&P 500 in Q3", "B2B sales of the A380", ""]
)
def test_names_with_digits_are_not_claims(text: str) -> None:
    assert unsupported(text, []) == ()


def test_dates_must_come_from_a_fact(now: datetime) -> None:
    fact = make_fact(now, value=None, unit=None, text="Earnings call on February 3, 2026")
    for text in ("On 2026-02-03", "Feb 3rd", "3 February 2026", "Filed on 2026-01-04", "In 2025"):
        assert unsupported(text, [fact]) == ()
    for text in ("On 2026-02-04", "Feb 4", "February 3, 2027", "By 2031"):
        assert len(unsupported(text, [fact])) == 1


def test_impossible_dates_are_still_flagged() -> None:
    assert read_prose("2026-13-45").dates == ()
    assert unsupported("2026-13-45", []) != ()


def test_text_facts_support_matching_numbers_only(now: datetime) -> None:
    fact = make_fact(now, value=None, unit=None, text="Margin fell to -4% on 12 million units")
    assert unsupported("Margin of -4% and 12 million units", [fact]) == ()
    assert unsupported("12% growth", [fact]) == ("12%",)


@pytest.mark.parametrize(
    ("cited", "is_valid"),
    [
        ("500.0", True),
        ("500000000", True),
        ("1.5", True),
        ("-2.1", True),
        ("2.1", False),
        ("2029", True),
        ("2030", False),
        ("1.6", False),
    ],
)
def test_a_number_is_cited_from_text_as_it_is_written(
    now: datetime, cited: str, is_valid: bool
) -> None:
    text = "Credit rose by $500.0 million to $1.5 billion until 2029, after a loss of $2.1 million"
    facts = index(make_fact(now, value=None, unit=None, text=text))
    evidence = make_evidence(statement="The company can borrow more", numbers=cite(cited))
    problems = verify_scorecard(make_scorecard(now, evidence=(evidence,)), facts, now)
    assert (problems == ()) is is_valid


def test_a_statement_still_needs_the_right_size(now: datetime) -> None:
    facts = index(make_fact(now, value=None, unit=None, text="Credit rose by $500.0 million"))
    evidence = make_evidence(statement="Credit rose by $500.0 billion", numbers=cite("500.0"))
    problems = verify_scorecard(make_scorecard(now, evidence=(evidence,)), facts, now)
    assert any("$500.0 billion" in problem for problem in problems)


def test_statement_cannot_borrow_support_from_other_evidence(now: datetime) -> None:
    margin = make_fact(now, id="margin", metric="margin", value=Decimal("0.4"), unit="ratio")
    borrowed = make_evidence(statement="Margin was 40%")
    other = make_evidence(statement="Margins are high", fact_ids=("margin",), numbers=())
    card = make_scorecard(now, evidence=(borrowed, other), summary="A 40% margin")
    [problem] = verify_scorecard(card, index(make_fact(now), margin), now)
    assert "'40%' in 'Margin was 40%'" in problem


@pytest.mark.parametrize("field", ["summary", "warnings", "unknowns"])
def test_every_scorecard_text_is_checked(now: datetime, field: str) -> None:
    text = "Sales may reach 999"
    card = make_scorecard(now, **{field: text if field == "summary" else (text,)})
    [problem] = verify_scorecard(card, index(make_fact(now)), now)
    assert "999" in problem


@pytest.mark.parametrize("field", ["strongest_case", "missing_evidence", "kill_criteria"])
def test_every_memo_text_is_checked(now: datetime, field: str) -> None:
    text = "Sales may reach 999"
    memo = make_memo(now, **{field: text if field == "strongest_case" else (text,)})
    assert len(verify_memo(memo, index(make_fact(now)), now)) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"business": "Sells 999 anvils"},
        {"variant_view": "Sells 999 anvils"},
        {"bear_case": "Sells 999 anvils"},
        {"response_to_skeptic": "Sells 999 anvils"},
        {"kill_criteria": ("Sells 999 anvils",)},
        {"unknowns": ("Sells 999 anvils",)},
        {"catalysts": (Catalyst(description="Sells 999 anvils"),)},
        {"catalysts": (Catalyst(description="Earnings", expected_on=date(2026, 2, 3)),)},
    ],
)
def test_every_pitch_field_is_checked(now: datetime, changes: dict[str, Any]) -> None:
    assert len(verify_pitch(make_pitch(now, **changes), index(make_fact(now)), now)) == 1


def test_valuation_must_come_from_facts(now: datetime) -> None:
    values = {"bear": Decimal(10), "base": Decimal(20), "bull": Decimal(30)}
    pitch = make_pitch(
        now,
        valuation=Valuation(**values, method="Scenario model"),
        evidence=(make_evidence(fact_ids=("revenue", "bear", "base")),),
    )
    facts = index(
        make_fact(now),
        make_fact(now, id="bear", value=Decimal(10)),
        make_fact(now, id="base", value=Decimal(20)),
    )
    assert verify_pitch(pitch, facts, now) == ("no cited fact supports the valuation 30",)


INSIDERS = (
    "3 insiders bought between 2025-12-01 and 2025-12-05. "
    "Filings: 0001234567-25-000010, 0001234567-25-000031. Known since 05:00 UTC."
)


@pytest.mark.parametrize(
    "text", ["It trades at 25 times earnings.", "It trades at 5 times earnings.", "It pays 10%."]
)
def test_filing_numbers_and_times_support_nothing(now: datetime, text: str) -> None:
    assert unsupported(text, [make_fact(now, value=None, text=INSIDERS)])
    assert not unsupported("3 insiders bought.", [make_fact(now, value=None, text=INSIDERS)])


@pytest.mark.parametrize(
    ("text", "value", "is_supported"),
    [
        ("It earned a net income of $5 million.", "-5000000", False),
        ("It made a net loss of $5 million.", "-5000000", True),
        ("Net income fell to -$5 million.", "-5000000", True),
        ("Revenue fell by 5 million.", "-5000000", True),
        ("Costs fell. It earned $5 million.", "-5000000", False),
        ("It made a net loss of $5 million.", "5000000", False),
        ("Costs fell to $5 million.", "5000000", True),
    ],
)
def test_a_loss_cannot_be_written_as_a_profit(
    now: datetime, text: str, value: str, is_supported: bool
) -> None:
    fact = make_fact(now, value=Decimal(value), unit="USD")
    assert (unsupported(text, [fact]) == ()) is is_supported


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Revenue grew forty percent.", ("forty percent",)),
        ("It has one hundred and twenty-five stores.", ("one hundred and twenty-five",)),
        ("Sales reached five billion dollars.", ("five billion",)),
        ("It trades at five times earnings.", ("five times",)),
        ("Profit doubled and half of it was paid out.", ("doubled", "half of")),
        ("Two products sold well for twelve months.", ()),
        ("Sales rose in the first half of the year.", ()),
        ("A fifty-two week high.", ()),
    ],
)
def test_numbers_in_words_are_claims(now: datetime, text: str, found: tuple[str, ...]) -> None:
    assert unsupported(text, [make_fact(now, value=Decimal(7))]) == found


def test_numbers_in_words_match_facts(now: datetime) -> None:
    fact = make_fact(now, value=Decimal("0.4"), unit="ratio")
    assert unsupported("Margins are forty percent.", [fact]) == ()
    fact = make_fact(now, value=Decimal(125_000_000), unit="USD")
    assert unsupported("Sales were one hundred twenty-five million.", [fact]) == ()
    source = make_fact(now, value=None, text="Management said that orders doubled.")
    assert unsupported("Orders doubled.", [source]) == ()


@pytest.mark.parametrize(
    ("value", "unit", "is_supported"),
    [
        ("2.0", "ratio", True),
        ("1.94", "ratio", True),
        ("2.3", "ratio", False),
        ("-2.0", "ratio", False),
        ("2.0", "USD", False),
    ],
)
def test_twice_may_restate_a_cited_ratio(
    now: datetime, value: str, unit: str, is_supported: bool
) -> None:
    debt = make_fact(now, value=Decimal(value), unit=unit, text=None)
    missing = unsupported("Debt is about twice equity.", [debt])
    assert missing == (() if is_supported else ("twice",))
