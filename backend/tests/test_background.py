import plistlib
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from agent_desk import FixedClock
from hedgefund.config import Settings
from hedgefund.pipeline.background import (
    DAILY_RUN,
    SERVER,
    Background,
    BackgroundError,
    Job,
)
from hedgefund.pipeline.cli import Actions, main


class FakeLaunchctl:
    """Refuses the first `refusals` starts, as macOS does while an old job is stopping."""

    def __init__(self, refusals: int = 0) -> None:
        self.calls: list[str] = []
        self._refusals = refusals

    def __call__(self, arguments: Sequence[str]) -> int:
        self.calls.append(arguments[0])
        if arguments[0] == "bootout":
            return 1  # as it does when the job was off
        self._refusals -= 1
        return 5 if self._refusals >= 0 else 0


def background(launchctl: FakeLaunchctl, home: Path) -> Background:
    return Background(launchctl, home=home, folder=Path("/fund/backend"), sleep=lambda _: None)


def file_of(job: Job, home: Path) -> Path:
    return home / "Library" / "LaunchAgents" / f"{job.label}.plist"


def written(job: Job, home: Path) -> dict[str, Any]:
    background(FakeLaunchctl(), home).turn_on(job)
    found: dict[str, Any] = plistlib.loads(file_of(job, home).read_bytes())
    assert found["Label"] == job.label
    assert found["WorkingDirectory"] == "/fund/backend"
    assert Path(found["StandardOutPath"]).parent.is_dir()
    return found


def test_the_team_runs_every_weekday_morning(tmp_path: Path) -> None:
    job = written(DAILY_RUN, tmp_path)
    assert job["ProgramArguments"][-4:] == [sys.executable, "-m", "hedgefund", "run"]
    times = job["StartCalendarInterval"]
    assert {time["Weekday"] for time in times} == {1, 2, 3, 4, 5}
    assert [time["Hour"] for time in times if time["Weekday"] == 1] == [7, 8, 9]
    assert "KeepAlive" not in job


def test_the_server_starts_at_login_and_after_a_crash(tmp_path: Path) -> None:
    job = written(SERVER, tmp_path)
    assert job["ProgramArguments"] == [sys.executable, "-m", "hedgefund", "serve"]
    assert job["RunAtLoad"] is True
    assert job["KeepAlive"] is True


def test_waits_for_the_old_job_to_stop(tmp_path: Path) -> None:
    launchctl = FakeLaunchctl(refusals=2)
    background(launchctl, tmp_path).turn_on(SERVER)
    assert launchctl.calls == ["bootout", "bootstrap", "bootstrap", "bootstrap"]
    assert file_of(SERVER, tmp_path).exists()


def test_a_refused_job_leaves_nothing_behind(tmp_path: Path) -> None:
    with pytest.raises(BackgroundError, match="did not accept"):
        background(FakeLaunchctl(refusals=100), tmp_path).turn_on(SERVER)
    assert not file_of(SERVER, tmp_path).exists()


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("schedule", (DAILY_RUN, "Monday to Friday at 7:00")),
        ("keep-serving", (SERVER, "starts when you log in")),
    ],
)
def test_commands_report_what_happened(
    tmp_path: Path,
    now: datetime,
    capsys: pytest.CaptureFixture[str],
    command: str,
    expected: tuple[Job, str],
) -> None:
    job, says = expected
    settings = Settings(_env_file=None, database_path=tmp_path / "fund.db")

    def run(launchctl: FakeLaunchctl, *options: str) -> int:
        actions = Actions(background=lambda: background(launchctl, tmp_path))
        return main([command, *options], settings, FixedClock(now), actions)

    assert run(FakeLaunchctl()) == 0
    assert says in capsys.readouterr().out
    assert file_of(job, tmp_path).exists()
    for _ in range(2):  # turning it off twice does no harm
        assert run(FakeLaunchctl(), "--off") == 0
        assert not file_of(job, tmp_path).exists()
    assert run(FakeLaunchctl(refusals=100)) == 1
    assert "did not accept" in capsys.readouterr().err
