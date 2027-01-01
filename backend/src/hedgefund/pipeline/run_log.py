"""Runs the steps of a daily run and records how each one went."""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from hedgefund.clock import Clock
from hedgefund.db.daily_runs import DailyRun, DailyRunRepository, Step, StepStatus

_log = logging.getLogger(__name__)

ABANDONED_AFTER = timedelta(hours=6)
"""Longer than the first run, which collects a year of prices at 5 requests a minute."""


@dataclass(frozen=True)
class Finished[T]:
    value: T
    detail: str


class RunStoppedError(RuntimeError):
    """A step that later ones depend on failed."""


class RunLog:
    """Saved after every step, so progress survives a crash and can be watched."""

    def __init__(self, repository: DailyRunRepository, clock: Clock) -> None:
        self._repository = repository
        self._clock = clock
        self._run = repository.start(
            clock.now(), abandoned_after=ABANDONED_AFTER, process_id=os.getpid()
        )

    @property
    def run(self) -> DailyRun:
        return self._run

    def require[T](self, name: str, action: Callable[[], Finished[T]]) -> T:
        """Do a step that later ones depend on, or stop the run."""
        result = self._do(name, action, required=True)
        if result is None:
            raise RunStoppedError(name)
        return result.value

    def attempt[T](self, name: str, action: Callable[[], Finished[T]], otherwise: T) -> T:
        """Do a step that the run can manage without."""
        result = self._do(name, action, required=False)
        return otherwise if result is None else result.value

    def finish(self) -> DailyRun:
        self._save(finished_at=self._clock.now())
        return self._run

    def _do[T](
        self, name: str, action: Callable[[], Finished[T]], *, required: bool
    ) -> Finished[T] | None:
        result: Finished[T] | None = None
        self._save(current_step=name)
        try:
            result = action()
            status, detail = StepStatus.DONE, result.detail
        except Exception as error:  # a step may fail in any way, and each is recorded
            _log.exception("step %s failed", name)
            status, detail = StepStatus.FAILED, describe(error)
        except BaseException:  # Ctrl-C. Close the run, so that it can start again at once.
            self._add_step(name, StepStatus.FAILED, "stopped before it finished", required=required)
            self.finish()
            raise
        self._add_step(name, status, detail, required=required)
        return result

    def _add_step(self, name: str, status: StepStatus, detail: str, *, required: bool) -> None:
        step = Step(
            name=name,
            status=status,
            detail=detail,
            required=required,
            finished_at=self._clock.now(),
        )
        self._save(steps=(*self._run.steps, step), current_step=None)

    def _save(self, **changes: object) -> None:
        self._run = self._run.model_copy(update=changes)
        self._repository.update(self._run)


def describe(error: Exception) -> str:
    """Our own errors are written to be shown. Others may hold private values."""
    kind = type(error)
    ours = kind.__module__.startswith("hedgefund.")
    return str(error) if ours and str(error) else f"unexpected {kind.__name__}"
