import json
import sqlite3
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from agent_desk import FixedClock
from hedgefund.agents.codex_model import NAME, CodexModel
from hedgefund.agents.drafts import DecisionDraft
from hedgefund.agents.model import (
    ModelSetupError,
    ModelTimeoutError,
    ModelUnavailableError,
    PlanLimitError,
)
from hedgefund.agents.plan_model import Reply
from hedgefund.agents.spending import NO_CHARGE, PriceTable, SpendingGuard
from hedgefund.config import Settings
from hedgefund.db.model_calls import ModelCallRepository
from hedgefund.domain.spending import TokenUsage
from hedgefund.pipeline.models import ModelShelf


@pytest.fixture
def guard(database: sqlite3.Connection, now: datetime) -> SpendingGuard:
    return SpendingGuard(
        ModelCallRepository(database),
        FixedClock(now),
        daily_limit_usd=Decimal(0),
        monthly_limit_usd=Decimal(0),
        prices=PriceTable("test", now.date(), {NAME: NO_CHARGE}),
    )


def test_codex(guard: SpendingGuard, database: sqlite3.Connection, now: datetime) -> None:
    ModelShelf(database, Settings(_env_file=None), FixedClock(now)).open(NAME)

    def run(command: Sequence[str], text: str, timeout: float) -> Reply:
        assert "gpt-6.3-astra" in command
        assert "read-only" in command
        assert 'forced_login_method="chatgpt"' in command
        assert "--ignore-user-config" in command
        assert "shell_tool" in command
        assert "--ephemeral" in command
        assert "synthetic" in text
        assert "synthetic" not in str(command)
        assert timeout == 30
        schema = Path(command[command.index("--output-schema") + 1])
        assert "ideas" in json.loads(schema.read_text())["required"]
        return Reply(
            0,
            "\n".join(
                map(
                    json.dumps,
                    [
                        {
                            "type": "item.completed",
                            "item": {
                                "type": "agent_message",
                                "phase": "final_answer",
                                "text": '{"ideas":[]}',
                            },
                        },
                        {
                            "type": "turn.completed",
                            "usage": {
                                "input_tokens": 50,
                                "cached_input_tokens": 30,
                                "output_tokens": 5,
                            },
                        },
                    ],
                )
            ),
        )

    result = CodexModel(guard, command="codex", timeout=30, run=run).generate(
        purpose="test", system="task", data={"synthetic": True}, output_type=DecisionDraft
    )
    assert result.output.ideas == ()
    assert result.usage == TokenUsage(input=20, cache_read=30, output=5)


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        (Reply(1, "usage limit"), PlanLimitError),
        (Reply(1, "private details"), ModelSetupError),
        (Reply(0, "{}"), ModelUnavailableError),
        (Reply(0, ""), ModelUnavailableError),
        (TimeoutError(), ModelTimeoutError),
        (FileNotFoundError(), ModelSetupError),
    ],
)
def test_failure(guard: SpendingGuard, reply: Reply | Exception, error: type[Exception]) -> None:
    def run(_command: Sequence[str], _text: str, _timeout: float) -> Reply:
        if isinstance(reply, Exception):
            raise reply
        return reply

    with pytest.raises(error) as caught:
        CodexModel(guard, command="codex", timeout=30, run=run).generate(
            purpose="test", system="task", data={}, output_type=DecisionDraft
        )
    assert "private details" not in str(caught.value)
