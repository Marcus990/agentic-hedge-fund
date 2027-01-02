"""Has macOS run parts of the fund by itself: the daily run, and the server for the phone."""

import os
import plistlib
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

START_HOURS = (7, 8, 9)
"""On the Mac's own clock. A run that is done makes the later starts do nothing, so they only
help after a failure, such as a Mac that woke up without a network."""
_MONDAY_TO_FRIDAY = range(1, 6)
_STOPPING_SECONDS = 15
"""How long a running job may take to stop before it is started again."""

Launchctl = Callable[[Sequence[str]], int]
"""Runs `launchctl` with these arguments and returns its exit code."""


class BackgroundError(RuntimeError):
    """macOS did not accept a job."""


@dataclass(frozen=True, eq=False)
class Job:
    label: str
    command: tuple[str, ...]
    when: Mapping[str, object]
    """The launchd keys that decide when it runs."""
    log_name: str


DAILY_RUN = Job(
    label="hedgefund.daily",
    # caffeinate keeps the Mac from falling asleep halfway through a run.
    command=("/usr/bin/caffeinate", "-i", sys.executable, "-m", "hedgefund", "run"),
    when={
        "StartCalendarInterval": [
            {"Weekday": day, "Hour": hour, "Minute": 0}
            for day in _MONDAY_TO_FRIDAY
            for hour in START_HOURS
        ]
    },
    log_name="hedgefund.log",
)
SERVER = Job(
    label="hedgefund.server",
    command=(sys.executable, "-m", "hedgefund", "serve"),
    when={"RunAtLoad": True, "KeepAlive": True},
    log_name="hedgefund-server.log",
)


def run_launchctl(arguments: Sequence[str]) -> int:  # pragma: no cover
    done = subprocess.run(  # noqa: S603  # the arguments are ours
        ["/bin/launchctl", *arguments], check=False, capture_output=True
    )
    return done.returncode


class Background:
    def __init__(
        self,
        launchctl: Launchctl,
        *,
        home: Path | None = None,
        folder: Path | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """`folder` holds the `.env` file, and is where every job starts."""
        self._home = home or Path.home()
        self._folder = folder or Path.cwd()
        self._launchctl = launchctl
        self._sleep = sleep
        self._user = f"gui/{os.getuid()}"

    def log(self, job: Job) -> Path:
        return self._home / "Library" / "Logs" / job.log_name

    def turn_on(self, job: Job) -> None:
        """Safe to repeat, which restarts the job with the newest code, folder and times."""
        file = self._file(job)
        for path in (file, self.log(job)):
            path.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(plistlib.dumps(self._describe(job)))
        self._stop(job)
        for _ in range(_STOPPING_SECONDS):
            if self._launchctl(["bootstrap", self._user, str(file)]) == 0:
                return
            self._sleep(1)  # macOS refuses a job while the old one is still stopping.
        file.unlink()
        raise BackgroundError(f"macOS did not accept {job.label}")

    def turn_off(self, job: Job) -> None:
        self._stop(job)
        self._file(job).unlink(missing_ok=True)

    def _stop(self, job: Job) -> None:
        """Fails if the job was off, which is fine."""
        self._launchctl(["bootout", f"{self._user}/{job.label}"])

    def _file(self, job: Job) -> Path:
        return self._home / "Library" / "LaunchAgents" / f"{job.label}.plist"

    def _describe(self, job: Job) -> dict[str, object]:
        log = str(self.log(job))
        return {
            "Label": job.label,
            "WorkingDirectory": str(self._folder),
            "ProgramArguments": list(job.command),
            "StandardOutPath": log,
            "StandardErrorPath": log,
            **job.when,
        }
