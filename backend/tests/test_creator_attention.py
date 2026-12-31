from datetime import datetime, timedelta

import pytest

from creator_builders import make_call
from hedgefund.creators.attention import (
    CrowdingRules,
    call_fact,
    creator_lead,
    crowding_fact,
    crowding_warnings,
)
from hedgefund.db.creators import CreatorCall
from hedgefund.domain.research import COUNTABLE_EVIDENCE, EvidenceKind


def make_crowd(now: datetime, count: int, **changes: object) -> list[CreatorCall]:
    return [make_call(now, creator=f"Creator {n}", **changes) for n in range(count)]


def test_a_bullish_call_is_only_a_lead(now: datetime) -> None:
    lead = creator_lead(make_call(now))
    assert lead is not None
    assert lead.symbol == "ACME"
    assert "Acme Investing was bullish on 2026-01-04" in lead.reason
    assert "No sponsorship was noted" in lead.reason
    assert "not evidence" in lead.reason


def test_sponsorship_is_shown(now: datetime) -> None:
    call = make_call(now, sponsorship="Paid by Example Broker")
    lead = creator_lead(call)
    assert lead is not None
    assert "Paid by Example Broker" in lead.reason
    assert "Paid by Example Broker" in (call_fact(call).text or "")


@pytest.mark.parametrize("stance", ["bearish", "neutral"])
def test_other_stances_suggest_nothing(now: datetime, stance: str) -> None:
    assert creator_lead(make_call(now, stance=stance)) is None


@pytest.mark.parametrize(("creators", "warned"), [(2, False), (3, True)])
def test_crowding_needs_enough_creators(now: datetime, creators: int, warned: bool) -> None:
    assert bool(crowding_warnings(make_crowd(now, creators), now)) is warned


def test_one_loud_creator_is_not_a_crowd(now: datetime) -> None:
    calls = [
        make_call(now, creator=name, link=f"https://example.com/{n}")
        for n, name in enumerate(("Acme Investing", "ACME investing", "acme  investing"))
    ]
    assert crowding_warnings(calls, now) == ()


@pytest.mark.parametrize(("age", "warned"), [(13, True), (14, False)])
def test_old_calls_leave_the_window(now: datetime, age: int, warned: bool) -> None:
    calls = make_crowd(now, 3, said_on=now.date() - timedelta(days=age))
    assert bool(crowding_warnings(calls, now)) is warned


def test_calls_not_yet_logged_are_unknown(now: datetime) -> None:
    calls = make_crowd(now + timedelta(seconds=1), 3)
    assert crowding_warnings(calls, now) == ()


def test_only_bullish_calls_on_the_same_stock_crowd(now: datetime) -> None:
    calls = [*make_crowd(now, 2), make_call(now, stance="bearish"), make_call(now, symbol="OTHR")]
    assert crowding_warnings(calls, now) == ()


def test_warning_counts_creators_and_sponsors(now: datetime) -> None:
    calls = [*make_crowd(now, 3), make_call(now, creator="Creator 0", sponsorship="Paid")]
    (warning,) = crowding_warnings(calls, now, CrowdingRules(min_creators=2, window_days=7))
    assert warning.creators == ("Creator 0", "Creator 1", "Creator 2")
    assert warning.sponsored_calls == 1
    fact = crowding_fact(warning)
    assert (fact.source, fact.metric, fact.value) == ("creator", "creator.crowding", 3)
    assert "within 7 days, with 1 calls" in (fact.text or "")


def test_creator_facts_cannot_support_a_pitch(now: datetime) -> None:
    fact = call_fact(make_call(now))
    assert (fact.source, fact.metric, fact.symbol) == ("creator", "creator.call", "ACME")
    assert fact.value is None
    assert EvidenceKind.CREATOR_ATTENTION not in COUNTABLE_EVIDENCE
