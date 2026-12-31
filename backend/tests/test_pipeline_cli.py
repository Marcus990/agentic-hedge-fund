from datetime import datetime
from pathlib import Path

import pytest

from agent_desk import FixedClock
from hedgefund.config import Settings
from hedgefund.pipeline.cli import main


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
    assert main(["pair"], settings, FixedClock(now)) == 0
    assert "Pairing code:" in capsys.readouterr().out
