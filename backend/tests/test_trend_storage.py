import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from pydantic import ValidationError

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.trends.source import CollectionFailure, collect_trends
from hedgefund.db.trends import TrendReading, TrendRepository, TrendSnapshot

DAY = date(2026, 1, 5)


def make_snapshot(now: datetime, *, day: date = DAY, **values: int) -> TrendSnapshot:
    return TrendSnapshot(
        source="fake",
        series="chart",
        day=day,
        observed_at=now,
        readings=tuple(
            TrendReading(item=item, label=item.title(), value=Decimal(value))
            for item, value in (values or {"acme": 1}).items()
        ),
    )


class FakeSource:
    name = "fake"

    def __init__(self, results: dict[str, tuple[TrendSnapshot, ...] | None]) -> None:
        self._results = results

    def series(self) -> tuple[str, ...]:
        return tuple(self._results)

    def fetch(self, series: str) -> tuple[TrendSnapshot, ...]:
        found = self._results[series]
        if found is None:
            raise SourceError(httpx.URL("https://data.example.com/chart?key=secret"), "HTTP 503")
        return found


def test_first_snapshot_of_a_day_is_kept(database: sqlite3.Connection, now: datetime) -> None:
    repository = TrendRepository(database)
    assert repository.add(make_snapshot(now, acme=3))
    assert not repository.add(make_snapshot(now + timedelta(hours=1), acme=9, other=1))
    (stored,) = repository.history("fake", "chart", "acme", start=DAY, end=DAY)
    assert (stored.value, stored.observed_at, stored.snapshot_size) == (Decimal(3), now, 1)
    assert repository.history("fake", "chart", "other", start=DAY, end=DAY)[0].value is None


def test_absent_items_differ_from_days_never_collected(
    database: sqlite3.Connection, now: datetime
) -> None:
    repository = TrendRepository(database)
    repository.add(make_snapshot(now, day=DAY - timedelta(days=3), acme=0))
    repository.add(make_snapshot(now, day=DAY - timedelta(days=1), other=1, third=2))
    history = repository.history("fake", "chart", "acme", start=DAY - timedelta(days=3), end=DAY)
    assert [(entry.day, entry.value, entry.snapshot_size) for entry in history] == [
        (DAY - timedelta(days=3), Decimal(0), 1),
        (DAY - timedelta(days=1), None, 2),
    ]


def test_history_respects_range_and_series(database: sqlite3.Connection, now: datetime) -> None:
    repository = TrendRepository(database)
    repository.add(make_snapshot(now))
    yesterday = DAY - timedelta(days=1)
    assert repository.history("fake", "chart", "acme", start=yesterday, end=yesterday) == ()
    assert repository.history("fake", "another", "acme", start=DAY, end=DAY) == ()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE trend_snapshots SET day = '2020-01-01'",
        "DELETE FROM trend_snapshots",
        "UPDATE trend_readings SET value = '0'",
        "DELETE FROM trend_readings",
    ],
)
def test_history_cannot_be_rewritten(
    database: sqlite3.Connection, now: datetime, statement: str
) -> None:
    TrendRepository(database).add(make_snapshot(now))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        database.execute(statement)


def test_invalid_snapshots_are_rejected(now: datetime) -> None:
    valid = make_snapshot(now)
    with pytest.raises(ValidationError, match="future day"):
        make_snapshot(now, day=DAY + timedelta(days=1))
    with pytest.raises(ValidationError, match="only once"):
        TrendSnapshot.model_validate(valid.model_dump() | {"readings": valid.readings * 2})
    with pytest.raises(ValidationError, match="at least 1"):
        TrendSnapshot.model_validate(valid.model_dump() | {"readings": ()})
    with pytest.raises(ValidationError, match="finite"):
        TrendReading(item="acme", label="Acme", value=Decimal("NaN"))


def test_a_failed_series_is_reported_and_stores_nothing(
    database: sqlite3.Connection, now: datetime, caplog: pytest.LogCaptureFixture
) -> None:
    repository = TrendRepository(database)
    source = FakeSource({"broken": None, "chart": (make_snapshot(now),)})
    report = collect_trends([source], repository)
    assert (report.stored, report.already_stored) == (1, 0)
    assert report.failures == (
        CollectionFailure("fake", "broken", "data.example.com/chart: HTTP 503"),
    )
    assert "secret" not in caplog.text
    assert repository.history("fake", "broken", "acme", start=DAY, end=DAY) == ()

    again = collect_trends([source], repository)
    assert (again.stored, again.already_stored) == (0, 1)
