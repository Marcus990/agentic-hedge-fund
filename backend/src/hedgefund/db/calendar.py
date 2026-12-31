"""Daily snapshots of expected earnings dates."""

import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from hedgefund.db.connection import transaction
from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol, UtcDatetime

_COLUMNS = "symbol, period_end, report_on, timing, estimate, currency"


class StaleCalendarError(RuntimeError):
    """There is no recent calendar, so upcoming earnings are unknown."""


class ReportTiming(StrEnum):
    PRE_MARKET = "pre-market"
    POST_MARKET = "post-market"


class EarningsDate(DomainModel):
    """When a company is expected to report. Dates are estimates until confirmed."""

    symbol: Symbol
    period_end: date
    report_on: date
    timing: ReportTiming | None = None
    estimate: Annotated[Decimal, Field(allow_inf_nan=False)] | None = None
    """Analysts' expected earnings per share."""
    currency: NonEmptyStr


class CalendarSnapshot(DomainModel):
    """`day` is the UTC day the calendar was collected."""

    day: date
    retrieved_at: UtcDatetime
    dates: Annotated[tuple[EarningsDate, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _day_matches(self) -> Self:
        if self.day != self.retrieved_at.date():
            raise ValueError("day must be the day of retrieval")
        return self


class NextReport(DomainModel):
    expected: EarningsDate
    retrieved_at: UtcDatetime


class DateChange(DomainModel):
    """`new` is None if the date vanished from the calendar before it arrived."""

    symbol: Symbol
    period_end: date
    old: date
    new: date | None
    retrieved_at: UtcDatetime


class EarningsCalendarRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def add(self, snapshot: CalendarSnapshot) -> bool:
        """Store a snapshot, or return False if that day is already stored."""
        day = snapshot.day.isoformat()
        with transaction(self._connection):
            inserted = self._connection.execute(
                "INSERT INTO earnings_snapshots VALUES (?, ?) ON CONFLICT DO NOTHING",
                (day, snapshot.retrieved_at.isoformat()),
            )
            if inserted.rowcount == 0:
                return False
            self._connection.executemany(
                f"INSERT INTO earnings_dates (day, {_COLUMNS}) "  # noqa: S608
                "VALUES (:day, :symbol, :period_end, :report_on, :timing, :estimate, :currency)",
                [{"day": day, **entry.model_dump(mode="json")} for entry in snapshot.dates],
            )
        return True

    def has_day(self, day: date) -> bool:
        row = self._connection.execute(
            "SELECT 1 FROM earnings_snapshots WHERE day = ?", (day.isoformat(),)
        ).fetchone()
        return row is not None

    def next_report(
        self, symbol: str, now: datetime, *, max_age: timedelta = timedelta(days=3)
    ) -> NextReport | None:
        """The next expected report, from the newest calendar known at `now`.

        None means the calendar lists no date, which is not proof that no
        report is coming. Raises `StaleCalendarError` if the calendar is old.
        """
        latest = self._snapshots(now, limit=1)
        if not latest or now - latest[0][1] > max_age:
            raise StaleCalendarError(f"no earnings calendar within {max_age} of {now}")
        day, retrieved_at = latest[0]
        row = self._connection.execute(
            f"SELECT {_COLUMNS} FROM earnings_dates "  # noqa: S608
            "WHERE symbol = ? AND day = ? AND report_on >= ? ORDER BY report_on LIMIT 1",
            (symbol, day, now.date().isoformat()),
        ).fetchone()
        if row is None:
            return None
        return NextReport(
            expected=EarningsDate.model_validate(dict(row)), retrieved_at=retrieved_at
        )

    def latest_changes(self, now: datetime) -> tuple[DateChange, ...]:
        """Dates that moved or vanished between the two newest calendars known at `now`."""
        snapshots = self._snapshots(now, limit=2)
        if len(snapshots) < 2:  # noqa: PLR2004 - a change needs a before and an after
            return ()
        (new_day, retrieved_at), (old_day, _) = snapshots
        new, old = self._report_dates(new_day), self._report_dates(old_day)
        return tuple(
            DateChange(
                symbol=symbol,
                period_end=period_end,
                old=was,
                new=new.get((symbol, period_end)),
                retrieved_at=retrieved_at,
            )
            for (symbol, period_end), was in old.items()
            if was != new.get((symbol, period_end))
            # A date that has passed leaves the calendar as a matter of course.
            and ((symbol, period_end) in new or was.isoformat() >= new_day)
        )

    def _snapshots(self, now: datetime, *, limit: int) -> list[tuple[str, datetime]]:
        """The newest snapshots first. There is one per day, so day order is time order."""
        rows = self._connection.execute(
            "SELECT day, retrieved_at FROM earnings_snapshots WHERE day <= ? ORDER BY day DESC",
            (now.date().isoformat(),),
        )
        found = ((row["day"], datetime.fromisoformat(row["retrieved_at"])) for row in rows)
        return [entry for entry in found if entry[1] <= now][:limit]

    def _report_dates(self, day: str) -> dict[tuple[str, date], date]:
        rows = self._connection.execute(
            "SELECT symbol, period_end, min(report_on) AS report_on FROM earnings_dates "
            "WHERE day = ? GROUP BY symbol, period_end ORDER BY symbol, period_end",
            (day,),
        )
        return {
            (row["symbol"], date.fromisoformat(row["period_end"])): date.fromisoformat(
                row["report_on"]
            )
            for row in rows
        }
