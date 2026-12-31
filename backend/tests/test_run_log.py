import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta

import pytest

from agent_desk import FixedClock
from hedgefund.collectors.sec.client import SecFormatError
from hedgefund.db.daily_runs import DailyRunRepository, RunInProgressError, RunStatus
from hedgefund.pipeline.run_log import ABANDONED_AFTER, Finished, RunLog, RunStoppedError


@pytest.fixture
def runs(database: sqlite3.Connection) -> DailyRunRepository:
    return DailyRunRepository(database)


def fail(error: Exception) -> Finished[int]:
    raise error


def test_steps_are_saved_as_they_finish(runs: DailyRunRepository, now: datetime) -> None:
    log = RunLog(runs, FixedClock(now))
    assert log.require("prices", lambda: Finished(5, "5 days")) == 5
    saved = runs.latest()
    assert saved is not None
    assert saved.status is RunStatus.RUNNING
    assert [(step.name, step.detail) for step in saved.steps] == [("prices", "5 days")]
    assert log.finish().status is RunStatus.COMPLETE
    assert runs.latest() == log.run


def test_an_optional_failure_leaves_the_run_incomplete(
    runs: DailyRunRepository, now: datetime
) -> None:
    log = RunLog(runs, FixedClock(now))
    assert log.attempt("trends", lambda: fail(SecFormatError("bad page")), 7) == 7
    run = log.finish()
    assert run.status is RunStatus.INCOMPLETE
    assert run.steps[0].detail == "bad page"


def test_a_required_failure_stops_the_run_and_hides_unknown_errors(
    runs: DailyRunRepository, now: datetime
) -> None:
    log = RunLog(runs, FixedClock(now))
    with pytest.raises(RunStoppedError, match="prices"):
        log.require("prices", lambda: fail(ValueError("private value")))
    assert log.run.status is RunStatus.FAILED
    assert log.run.steps[0].detail == "unexpected ValueError"


def test_two_runs_cannot_overlap_but_a_crashed_one_is_forgotten(
    runs: DailyRunRepository, now: datetime
) -> None:
    RunLog(runs, FixedClock(now))
    with pytest.raises(RunInProgressError):
        RunLog(runs, FixedClock(now + ABANDONED_AFTER - timedelta(seconds=1)))
    RunLog(runs, FixedClock(now + ABANDONED_AFTER)).finish()
    RunLog(runs, FixedClock(now + ABANDONED_AFTER))


def test_there_may_be_no_run_yet(runs: DailyRunRepository) -> None:
    assert runs.latest() is None


def test_a_stopped_run_can_start_again_at_once(runs: DailyRunRepository, now: datetime) -> None:
    log = RunLog(runs, FixedClock(now))

    def interrupt() -> Finished[int]:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        log.require("prices", interrupt)
    stopped = runs.latest()
    assert stopped is not None
    assert (stopped.status, stopped.steps[0].detail) == (
        RunStatus.FAILED,
        "stopped before it finished",
    )
    RunLog(runs, FixedClock(now))


def test_a_run_whose_process_is_gone_does_not_block_the_next(
    runs: DailyRunRepository, now: datetime
) -> None:
    finished = subprocess.Popen([sys.executable, "-c", ""])
    finished.wait()
    runs.start(now, abandoned_after=ABANDONED_AFTER, process_id=finished.pid)
    RunLog(runs, FixedClock(now))
