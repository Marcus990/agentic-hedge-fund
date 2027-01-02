import plistlib
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import pytest

from agent_desk import FixedClock
from hedgefund.config import Settings
from hedgefund.pipeline.cli import Actions, main
from hedgefund.pipeline.schedule import Schedule


class FakeLaunchctl:
    def __init__(self, *failing: str) -> None:
        self.calls: list[str] = []
        self._failing = failing

    def __call__(self, arguments: Sequence[str]) -> int:
        self.calls.append(arguments[0])
        return 1 if arguments[0] in self._failing else 0


@pytest.fixture
def job_file(tmp_path: Path) -> Path:
    return tmp_path / "Library" / "LaunchAgents" / "hedgefund.daily.plist"


def schedule(launchctl: FakeLaunchctl, home: Path) -> Schedule:
    return Schedule(launchctl, home=home, folder=Path("/fund/backend"))


def test_runs_every_weekday_morning(tmp_path: Path, job_file: Path) -> None:
    launchctl = FakeLaunchctl("bootout")  # as it does when nothing was scheduled before
    schedule(launchctl, tmp_path).turn_on()
    assert launchctl.calls == ["bootout", "bootstrap"]
    job = plistlib.loads(job_file.read_bytes())
    assert job["WorkingDirectory"] == "/fund/backend"
    assert job["ProgramArguments"][-4:] == [sys.executable, "-m", "hedgefund", "run"]
    times = job["StartCalendarInterval"]
    assert {time["Weekday"] for time in times} == {1, 2, 3, 4, 5}
    assert [time["Hour"] for time in times if time["Weekday"] == 1] == [7, 8, 9]
    assert Path(job["StandardOutPath"]).parent.is_dir()


def test_can_be_repeated_and_turned_off(tmp_path: Path, job_file: Path) -> None:
    launchctl = FakeLaunchctl()
    daily = schedule(launchctl, tmp_path)
    daily.turn_on()
    daily.turn_on()
    daily.turn_off()
    daily.turn_off()
    assert not job_file.exists()
    assert launchctl.calls[-1] == "bootout"


def test_command_reports_what_happened(
    tmp_path: Path, job_file: Path, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(_env_file=None, database_path=tmp_path / "fund.db")

    def command(launchctl: FakeLaunchctl, *options: str) -> int:
        actions = Actions(schedule=lambda: schedule(launchctl, tmp_path))
        return main(["schedule", *options], settings, FixedClock(now), actions)

    assert command(FakeLaunchctl()) == 0
    assert "Monday to Friday at 7:00" in capsys.readouterr().out
    assert job_file.exists()
    assert command(FakeLaunchctl(), "--off") == 0
    assert not job_file.exists()
    assert command(FakeLaunchctl("bootstrap")) == 1
    assert "did not accept" in capsys.readouterr().err
    assert not job_file.exists()
