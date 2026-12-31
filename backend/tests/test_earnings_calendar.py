import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from hedgefund.collectors.alpha_vantage import date_change_fact, next_report_fact
from hedgefund.db.calendar import (
    CalendarSnapshot,
    EarningsCalendarRepository,
    EarningsDate,
    ReportTiming,
    StaleCalendarError,
)

PERIOD = date(2025, 12, 31)


def make_date(report_on: date, **changes: object) -> EarningsDate:
    values: dict[str, object] = {
        "symbol": "ACME",
        "period_end": PERIOD,
        "report_on": report_on,
        "currency": "USD",
    }
    return EarningsDate.model_validate(values | changes)


def make_snapshot(retrieved_at: datetime, *dates: EarningsDate) -> CalendarSnapshot:
    return CalendarSnapshot(day=retrieved_at.date(), retrieved_at=retrieved_at, dates=dates)


@pytest.fixture
def repository(database: sqlite3.Connection) -> EarningsCalendarRepository:
    return EarningsCalendarRepository(database)


def test_next_report_round_trips(repository: EarningsCalendarRepository, now: datetime) -> None:
    today = now.date()
    due = make_date(today, timing=ReportTiming.PRE_MARKET, estimate=Decimal("-0.10"))
    past = make_date(today - timedelta(days=1), period_end=date(2025, 9, 30))
    later = make_date(today + timedelta(days=80), period_end=date(2026, 3, 31))
    assert repository.add(make_snapshot(now, later, past, due))
    report = repository.next_report("ACME", now)
    assert report is not None
    assert (report.expected, report.retrieved_at) == (due, now)
    assert repository.next_report("OTHR", now) is None


def test_the_first_snapshot_of_a_day_is_kept(
    repository: EarningsCalendarRepository, now: datetime
) -> None:
    first, second = (make_date(now.date() + timedelta(days=n)) for n in (5, 6))
    assert not repository.has_day(now.date())
    assert repository.add(make_snapshot(now, first))
    assert not repository.add(make_snapshot(now + timedelta(hours=1), second))
    assert repository.has_day(now.date())
    report = repository.next_report("ACME", now + timedelta(hours=2))
    assert report is not None
    assert report.expected == first


def test_an_old_or_missing_calendar_is_an_error(
    repository: EarningsCalendarRepository, now: datetime
) -> None:
    with pytest.raises(StaleCalendarError):
        repository.next_report("ACME", now)
    repository.add(make_snapshot(now, make_date(now.date() + timedelta(days=30))))
    assert repository.next_report("ACME", now + timedelta(days=3))
    with pytest.raises(StaleCalendarError):
        repository.next_report("ACME", now + timedelta(days=3, seconds=1))


def test_later_snapshots_are_hidden_from_earlier_times(
    repository: EarningsCalendarRepository, now: datetime
) -> None:
    repository.add(make_snapshot(now, make_date(now.date() + timedelta(days=30))))
    with pytest.raises(StaleCalendarError):
        repository.next_report("ACME", now - timedelta(seconds=1))


def test_moved_and_removed_dates_are_visible(
    repository: EarningsCalendarRepository, now: datetime
) -> None:
    today, tomorrow = now.date(), now + timedelta(days=1)
    week = today + timedelta(days=7)
    repository.add(
        make_snapshot(
            now,
            make_date(week),
            make_date(week, symbol="SAME"),
            make_date(week, symbol="GONE"),
            make_date(today, symbol="PAST"),
        )
    )
    assert repository.latest_changes(now) == ()
    repository.add(
        make_snapshot(
            tomorrow,
            make_date(week + timedelta(days=3)),
            make_date(week, symbol="SAME"),
            make_date(week, symbol="NEWCO"),
        )
    )
    moved, removed = repository.latest_changes(tomorrow)
    assert (moved.symbol, moved.old, moved.new) == ("ACME", week, week + timedelta(days=3))
    assert (removed.symbol, removed.old, removed.new) == ("GONE", week, None)
    assert repository.latest_changes(now) == ()

    facts = [date_change_fact(change) for change in (moved, removed)]
    assert {(f.source, f.metric) for f in facts} == {("alpha_vantage", "earnings.date_changed")}
    assert "expected on 2026-01-12, moved to 2026-01-15" in (facts[0].text or "")
    assert "removed from the calendar" in (facts[1].text or "")


def test_next_report_fact_says_the_date_is_an_estimate(
    repository: EarningsCalendarRepository, now: datetime
) -> None:
    due = make_date(now.date(), timing=ReportTiming.POST_MARKET)
    repository.add(make_snapshot(now, due))
    report = repository.next_report("ACME", now)
    assert report is not None
    fact = next_report_fact(report)
    assert (fact.source, fact.metric, fact.symbol) == (
        "alpha_vantage",
        "earnings.next_date",
        "ACME",
    )
    assert "2026-01-05 (post-market)" in (fact.text or "")
    assert "estimate" in (fact.text or "")
    assert (fact.published_at, fact.retrieved_at) == (now, now)


@pytest.mark.parametrize("table", ["earnings_snapshots", "earnings_dates"])
def test_snapshots_cannot_be_edited(
    database: sqlite3.Connection,
    repository: EarningsCalendarRepository,
    now: datetime,
    table: str,
) -> None:
    repository.add(make_snapshot(now, make_date(now.date())))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        database.execute(f"UPDATE {table} SET day = '2020-01-01'")  # noqa: S608


def test_snapshot_must_have_dates_and_the_right_day(now: datetime) -> None:
    with pytest.raises(ValidationError, match="at least 1"):
        make_snapshot(now)
    with pytest.raises(ValidationError, match="day of retrieval"):
        CalendarSnapshot(
            day=now.date() - timedelta(days=1), retrieved_at=now, dates=(make_date(PERIOD),)
        )
