import sqlite3
from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from creator_builders import make_call
from hedgefund.db.creators import CreatorCallRepository


def test_calls_round_trip_with_their_sponsorship(
    database: sqlite3.Connection, now: datetime
) -> None:
    repository = CreatorCallRepository(database)
    plain = make_call(now)
    sponsored = make_call(now, symbol="OTHR", sponsorship="Paid by Example Broker")
    assert repository.add(plain)
    assert repository.add(sponsored)
    assert set(repository.by_creator("Acme Investing")) == {plain, sponsored}


def test_entering_a_call_twice_keeps_the_first(database: sqlite3.Connection, now: datetime) -> None:
    repository = CreatorCallRepository(database)
    first = make_call(now)
    repeat = make_call(
        now + timedelta(days=1), creator="  acme   INVESTING ", said_on=first.said_on
    )
    assert repository.add(first)
    assert not repository.add(repeat)
    assert repository.by_creator("ACME investing") == (first,)


def test_a_reversed_opinion_is_a_new_call(database: sqlite3.Connection, now: datetime) -> None:
    repository = CreatorCallRepository(database)
    assert repository.add(make_call(now))
    assert repository.add(make_call(now, stance="bearish"))


def test_reusing_an_id_is_an_error_not_a_repeat(
    database: sqlite3.Connection, now: datetime
) -> None:
    repository = CreatorCallRepository(database)
    first = make_call(now)
    repository.add(first)
    with pytest.raises(sqlite3.IntegrityError):
        repository.add(make_call(now, id=first.id, symbol="OTHR"))


def test_range_includes_both_ends(database: sqlite3.Connection, now: datetime) -> None:
    repository = CreatorCallRepository(database)
    today = now.date()
    calls = [make_call(now, said_on=today - timedelta(days=age)) for age in range(4)]
    for call in calls:
        repository.add(call)
    found = repository.said_between(today - timedelta(days=2), today - timedelta(days=1))
    assert found == (calls[2], calls[1])


@pytest.mark.parametrize(
    "statement", ["UPDATE creator_calls SET stance = 'bearish'", "DELETE FROM creator_calls"]
)
def test_the_log_is_permanent(database: sqlite3.Connection, now: datetime, statement: str) -> None:
    CreatorCallRepository(database).add(make_call(now))
    with pytest.raises(sqlite3.IntegrityError, match="permanent"):
        database.execute(statement)


@pytest.mark.parametrize(
    "changes",
    [
        {"creator": " "},
        {"symbol": "acme"},
        {"stance": "very bullish"},
        {"link": "javascript:alert(1)"},
        {"link": ""},
        {"entered_by": ""},
        {"sponsorship": " "},
    ],
)
def test_incomplete_calls_are_rejected(now: datetime, changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_call(now, **changes)


def test_calls_cannot_come_from_the_future(now: datetime) -> None:
    assert make_call(now, said_on=now.date())
    with pytest.raises(ValidationError, match="before it was made"):
        make_call(now, said_on=now.date() + timedelta(days=1))


def test_logging_time_needs_a_timezone(now: datetime) -> None:
    with pytest.raises(ValidationError, match="timezone"):
        make_call(now.replace(tzinfo=None))
