"""Append-only storage for daily trend snapshots.

Several sources publish only today's value, so a day that is lost or
overwritten can never be collected again. The first snapshot of a day is kept.
"""

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import Field, model_validator

from hedgefund.db.connection import transaction
from hedgefund.domain.base import DomainModel, NonEmptyStr, UtcDatetime


class TrendReading(DomainModel):
    """One item's value, such as an app's chart rank or an article's views."""

    item: NonEmptyStr
    label: NonEmptyStr
    value: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class TrendSnapshot(DomainModel):
    """Everything one series reported for one day.

    `day` is the UTC day the values describe. An item that is absent from a
    stored snapshot was not reported, for example an app outside the chart.
    """

    source: NonEmptyStr
    series: NonEmptyStr
    day: date
    observed_at: UtcDatetime
    readings: Annotated[tuple[TrendReading, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _is_consistent(self) -> Self:
        if len({reading.item for reading in self.readings}) != len(self.readings):
            raise ValueError("each item may appear only once")
        if self.day > self.observed_at.date():
            raise ValueError("a snapshot cannot describe a future day")
        return self


@dataclass(frozen=True, slots=True)
class ItemDay:
    """One item on one collected day. `value` is None if the item was absent.

    `snapshot_size` is how many items were reported, so a chart's depth is known.
    """

    day: date
    observed_at: datetime
    value: Decimal | None
    snapshot_size: int


class TrendRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def add(self, snapshot: TrendSnapshot) -> bool:
        """Store a snapshot, or return False if that day is already stored."""
        key = (snapshot.source, snapshot.series)
        day = snapshot.day.isoformat()
        with transaction(self._connection):
            inserted = self._connection.execute(
                "INSERT INTO trend_snapshots VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                (*key, day, snapshot.observed_at.isoformat()),
            )
            if inserted.rowcount == 0:
                return False
            self._connection.executemany(
                "INSERT INTO trend_readings VALUES (?, ?, ?, ?, ?, ?)",
                [(*key, r.item, day, r.label, str(r.value)) for r in snapshot.readings],
            )
        return True

    def history(
        self, source: str, series: str, item: str, *, start: date, end: date
    ) -> tuple[ItemDay, ...]:
        """The item on each collected day in the range, oldest first.

        Days that were never collected are left out rather than filled in.
        """
        rows = self._connection.execute(
            """
            SELECT s.day, s.observed_at, r.value,
                   (SELECT count(*) FROM trend_readings AS every
                    WHERE every.source = s.source AND every.series = s.series
                      AND every.day = s.day) AS size
            FROM trend_snapshots AS s
            LEFT JOIN trend_readings AS r
                ON r.source = s.source AND r.series = s.series AND r.day = s.day AND r.item = ?
            WHERE s.source = ? AND s.series = ? AND s.day BETWEEN ? AND ?
            ORDER BY s.day
            """,
            (item, source, series, start.isoformat(), end.isoformat()),
        )
        return tuple(
            ItemDay(
                day=date.fromisoformat(row["day"]),
                observed_at=datetime.fromisoformat(row["observed_at"]),
                value=None if row["value"] is None else Decimal(row["value"]),
                snapshot_size=row["size"],
            )
            for row in rows
        )
