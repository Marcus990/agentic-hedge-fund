import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pydantic import SecretStr

from agent_desk import FixedClock
from hedgefund.broker.moomoo_cloud import BrokerAccount
from hedgefund.broker.moomoo_session import READING, TRADING, SignInError
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.daily_runs import DailyRun, DailyRunRepository, Step, StepStatus
from hedgefund.pipeline.cli import Actions, main


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, database_path=tmp_path / "fund.db")


def test_a_deposit_shows_in_the_account(
    settings: Settings, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["deposit", "10000"], settings, FixedClock(now)) == 0
    assert main(["account"], settings, FixedClock(now)) == 0
    assert capsys.readouterr().out.count("US$10,000.00, of which US$10,000.00 is cash") == 2


@pytest.mark.parametrize("amount", ["0", "-5", "NaN", "lots"])
def test_a_deposit_must_be_a_positive_amount(
    settings: Settings, now: datetime, amount: str
) -> None:
    with pytest.raises(SystemExit):
        main(["deposit", "--", amount], settings, FixedClock(now))


def test_phone_commands_work_from_the_same_entry_point(
    settings: Settings, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    actions = Actions(find_address=lambda: "https://mac.example.ts.net")
    assert main(["pair"], settings, FixedClock(now), actions) == 0
    shown = capsys.readouterr().out
    assert "Pairing code:" in shown
    assert "Address: https://mac.example.ts.net" in shown
    assert "camera" in shown


def finished_run(started_at: datetime, *, failed: bool = False) -> DailyRun:
    step = Step(
        name="prices",
        status=StepStatus.FAILED if failed else StepStatus.DONE,
        detail="a detail",
        required=True,
        finished_at=started_at,
    )
    return DailyRun(started_at=started_at, finished_at=started_at, steps=(step,))


class RunCounter:
    """Stands in for a day's work and records it like the real one."""

    def __init__(self, *, failed: bool = False) -> None:
        self.count = 0
        self._failed = failed

    def __call__(
        self,
        connection: sqlite3.Connection,
        settings: Settings,  # noqa: ARG002
        clock: Clock,
    ) -> DailyRun:
        self.count += 1
        repository = DailyRunRepository(connection)
        started = repository.start(clock.now(), abandoned_after=timedelta(hours=1))
        run = finished_run(clock.now(), failed=self._failed).model_copy(update={"id": started.id})
        repository.update(run)
        return run


def test_a_day_runs_once_unless_asked_again(
    settings: Settings, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    day = RunCounter()
    actions, clock = Actions(run_day=day), FixedClock(now)
    assert main(["run"], settings, clock, actions) == 0
    assert main(["run"], settings, clock, actions) == 0
    assert "already done" in capsys.readouterr().out
    assert day.count == 1
    assert main(["run", "--again"], settings, clock, actions) == 0
    assert main(["run"], settings, FixedClock(now + timedelta(days=1)), actions) == 0
    assert day.count == 3


def test_a_failed_day_can_simply_be_run_again(settings: Settings, now: datetime) -> None:
    day = RunCounter(failed=True)
    for _ in range(2):
        assert main(["run"], settings, FixedClock(now), Actions(run_day=day)) == 1
    assert day.count == 2


def test_status_shows_every_step(
    settings: Settings, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["status"], settings, FixedClock(now)) == 0
    assert "no run yet" in capsys.readouterr().out
    main(["run"], settings, FixedClock(now), Actions(run_day=RunCounter()))
    main(["status"], settings, FixedClock(now))
    assert "ok     prices: a detail" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("given", "missing"),
    [
        ({}, "ANTHROPIC_API_KEY"),
        ({"anthropic_api_key": "k"}, "MASSIVE_API_KEY"),
        ({"anthropic_api_key": "k", "massive_api_key": "k"}, "SEC_CONTACT_EMAIL"),
    ],
)
def test_a_missing_setting_is_named_before_anything_is_requested(
    settings: Settings,
    now: datetime,
    capsys: pytest.CaptureFixture[str],
    given: dict[str, str],
    missing: str,
) -> None:
    keys = {name: SecretStr(value) for name, value in given.items()}
    assert main(["run"], settings.model_copy(update=keys), FixedClock(now)) == 1
    assert missing in capsys.readouterr().err
    assert main(["status"], settings, FixedClock(now)) == 0
    assert "no run yet" in capsys.readouterr().out


def test_a_creator_call_is_logged_once(
    settings: Settings, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    command = ["creator-call", "Someone", "acme", "bullish", "https://example.com/video"]
    for expected in ("Logged.", "already logged"):
        assert main(command, settings, FixedClock(now)) == 0
        assert expected in capsys.readouterr().out
    assert main([*command, "--said-on", "2026-02-01"], settings, FixedClock(now)) == 1
    assert "before it was made" in capsys.readouterr().err


def test_connecting_moomoo_shows_only_the_end_of_a_number(
    settings: Settings, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    found = (
        BrokerAccount(id="281756479876543", name="My account", is_cash=True),
        BrokerAccount(id="281756479870000", name="Other", is_cash=False),
    )
    assert (
        main(["connect-moomoo"], settings, FixedClock(now), Actions(sign_in=lambda *_: found)) == 0
    )
    shown = capsys.readouterr().out
    assert "My account, cash account, number ending in 6543" in shown
    assert "Other, account that can borrow" in shown
    assert "2817" not in shown
    assert main(["connect-moomoo"], settings, FixedClock(now), Actions(sign_in=lambda *_: ())) == 0
    assert "no Canadian account" in capsys.readouterr().out


def test_connecting_asks_for_orders_only_when_told_to(
    settings: Settings, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[object] = []

    def sign_in(*options: object) -> tuple[BrokerAccount, ...]:
        asked.append(options[2])
        return ()

    for command in (["connect-moomoo"], ["connect-moomoo", "--allow-orders"]):
        assert main(command, settings, FixedClock(now), Actions(sign_in=sign_in)) == 0
    assert asked == [READING, TRADING]
    shown = capsys.readouterr().out
    assert "reading only" in shown
    assert "need turning on in the app" in shown


def test_a_failed_moomoo_sign_in_is_explained(
    settings: Settings, now: datetime, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*_: object) -> tuple[BrokerAccount, ...]:
        raise SignInError("leave trade:write off")

    assert main(["connect-moomoo"], settings, FixedClock(now), Actions(sign_in=refuse)) == 1
    assert "Not connected: leave trade:write off" in capsys.readouterr().err
