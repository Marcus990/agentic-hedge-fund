"""Storage for what each daily run did."""

import os
import sqlite3
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import Field

from hedgefund.db.connection import transaction
from hedgefund.domain.base import DomainModel, NonEmptyStr, UtcDatetime


class StepStatus(StrEnum):
    DONE = "done"
    FAILED = "failed"


class Step(DomainModel):
    name: NonEmptyStr
    status: StepStatus
    detail: str = ""
    required: bool
    finished_at: UtcDatetime


class RunStatus(StrEnum):
    RUNNING = "running"
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    """Finished, but an optional source was missing."""
    FAILED = "failed"


class DailyRun(DomainModel):
    id: UUID = Field(default_factory=uuid4)
    started_at: UtcDatetime
    finished_at: UtcDatetime | None = None
    steps: tuple[Step, ...] = ()
    current_step: str | None = None
    """What it is doing now, or was doing when it crashed."""
    process_id: int | None = None
    """Shows whether an unfinished run is still going."""

    @property
    def status(self) -> RunStatus:
        failed = [step for step in self.steps if step.status is StepStatus.FAILED]
        if any(step.required for step in failed):
            return RunStatus.FAILED
        if self.finished_at is None:
            return RunStatus.RUNNING
        return RunStatus.INCOMPLETE if failed else RunStatus.COMPLETE


class RunInProgressError(RuntimeError):
    """Another run has not finished. Two at once would spend the model budget twice."""


class DailyRunRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def start(
        self, now: datetime, *, abandoned_after: timedelta, process_id: int | None = None
    ) -> DailyRun:
        """Record a new run, unless another one is still going."""
        run = DailyRun(started_at=now, process_id=process_id)
        with transaction(self._connection):
            row = self._connection.execute(
                "SELECT body FROM daily_runs WHERE finished_at IS NULL "
                "ORDER BY started_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
            other = None if row is None else DailyRun.model_validate_json(row["body"])
            if other is not None and is_going(other, now, abandoned_after=abandoned_after):
                started = f"{other.started_at:%Y-%m-%d %H:%M} UTC"
                raise RunInProgressError(f"a run started at {started} has not finished")
            self._connection.execute(
                "INSERT INTO daily_runs (id, started_at, finished_at, body) VALUES (?, ?, ?, ?)",
                (str(run.id), run.started_at.isoformat(), None, run.model_dump_json()),
            )
        return run

    def update(self, run: DailyRun) -> None:
        finished = None if run.finished_at is None else run.finished_at.isoformat()
        self._connection.execute(
            "UPDATE daily_runs SET finished_at = ?, body = ? WHERE id = ?",
            (finished, run.model_dump_json(), str(run.id)),
        )

    def latest(self) -> DailyRun | None:
        row = self._connection.execute(
            "SELECT body FROM daily_runs ORDER BY started_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
        return None if row is None else DailyRun.model_validate_json(row["body"])


def is_going(run: DailyRun, now: datetime, *, abandoned_after: timedelta) -> bool:
    """Whether a run is still working.

    An unfinished run has crashed if its process is gone. The age limit covers a
    process number that some other program has taken over since.
    """
    return (
        run.finished_at is None
        and now - run.started_at < abandoned_after
        and _is_running(run.process_id)
    )


def _is_running(process_id: int | None) -> bool:
    if process_id is None:
        return True  # unknown, so be careful
    try:
        os.kill(process_id, 0)  # signal 0 only asks whether the process exists
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
