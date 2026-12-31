"""Storage for what each daily run did."""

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

    def start(self, now: datetime, *, abandoned_after: timedelta) -> DailyRun:
        """Record a new run. An unfinished run older than `abandoned_after` has crashed."""
        run = DailyRun(started_at=now)
        with transaction(self._connection):
            row = self._connection.execute(
                "SELECT max(started_at) AS at FROM daily_runs WHERE finished_at IS NULL"
            ).fetchone()
            if row["at"] is not None and now - datetime.fromisoformat(row["at"]) < abandoned_after:
                raise RunInProgressError(f"a run started at {row['at']} has not finished")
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
