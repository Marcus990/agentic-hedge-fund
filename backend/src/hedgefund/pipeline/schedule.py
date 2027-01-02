"""Has macOS start the daily run on weekday mornings."""

import os
import plistlib
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

LABEL = "hedgefund.daily"
START_HOURS = (7, 8, 9)
"""On the Mac's own clock. A run that is done makes the later starts do nothing, so they only
help after a failure, such as a Mac that woke up without a network."""
_MONDAY_TO_FRIDAY = range(1, 6)

Launchctl = Callable[[Sequence[str]], int]
"""Runs `launchctl` with these arguments and returns its exit code."""


class ScheduleError(RuntimeError):
    """macOS did not accept the schedule."""


def run_launchctl(arguments: Sequence[str]) -> int:  # pragma: no cover
    done = subprocess.run(  # noqa: S603  # the arguments are ours
        ["/bin/launchctl", *arguments], check=False, capture_output=True
    )
    return done.returncode


class Schedule:
    def __init__(
        self, launchctl: Launchctl, *, home: Path | None = None, folder: Path | None = None
    ) -> None:
        """`folder` holds the `.env` file, and is where the run starts."""
        home = home or Path.home()
        self._launchctl = launchctl
        self._folder = folder or Path.cwd()
        self._user = f"gui/{os.getuid()}"
        self._file = home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        self.log = home / "Library" / "Logs" / "hedgefund.log"

    def turn_on(self) -> None:
        """Safe to repeat, which also applies a new folder or new times."""
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_bytes(plistlib.dumps(self._job()))
        self._launchctl(["bootout", f"{self._user}/{LABEL}"])  # fails if it was off, which is fine
        if self._launchctl(["bootstrap", self._user, str(self._file)]) != 0:
            self._file.unlink()
            raise ScheduleError("macOS did not accept the schedule")

    def turn_off(self) -> None:
        self._launchctl(["bootout", f"{self._user}/{LABEL}"])
        self._file.unlink(missing_ok=True)

    def _job(self) -> dict[str, object]:
        return {
            "Label": LABEL,
            "WorkingDirectory": str(self._folder),
            # caffeinate keeps the Mac from falling asleep halfway through a run.
            "ProgramArguments": [
                *("/usr/bin/caffeinate", "-i"),
                *(sys.executable, "-m", "hedgefund", "run"),
            ],
            "StartCalendarInterval": [
                {"Weekday": day, "Hour": hour, "Minute": 0}
                for day in _MONDAY_TO_FRIDAY
                for hour in START_HOURS
            ],
            "StandardOutPath": str(self.log),
            "StandardErrorPath": str(self.log),
        }
