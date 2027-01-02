from http import HTTPStatus

import pytest
from api_support import Backend
from fastapi.testclient import TestClient

from hedgefund.agents.codex_model import NAME
from hedgefund.agents.fake import FakeLanguageModel
from hedgefund.agents.selection import ROLES
from hedgefund.config import Settings
from hedgefund.domain.research import AgentRole
from hedgefund.pipeline.daily import open_team
from hedgefund.pipeline.models import ModelShelf

URL = "/v1/models"
CLAUDE = "plan:claude-opus-5-6"


def test_choices(client: TestClient) -> None:
    first = client.get(URL).json()
    assert {row["agent"] for row in first["agents"]} == set(ROLES)
    assert len(first["agents"]) == 11
    assert {NAME, CLAUDE, "plan:claude-sonnet-5-6"} == set(first["options"])
    assert first["default"] is None
    for role in ROLES:
        response = client.put(URL, json={"agent": role, "model": CLAUDE})
        assert response.is_success
    client.put(URL, json={"agent": None, "model": NAME})
    assert all(row["model"] == CLAUDE for row in client.get(URL).json()["agents"])
    client.put(URL, json={"agent": "skeptic", "model": None})
    rows = {row["agent"]: row for row in client.get(URL).json()["agents"]}
    assert rows["skeptic"]["model"] == NAME
    assert not rows["skeptic"]["custom"]
    assert rows["portfolio_manager"]["model"] == CLAUDE
    assert client.put(URL, json={"agent": None, "model": None}).json()["default"] is None


@pytest.mark.parametrize(
    ("agent", "model"),
    [
        ("performance_reviewer", NAME),
        ("street", "unknown"),
        ("street", "claude-opus-5-6"),
        ("not_an_agent", NAME),
    ],
)
def test_invalid(client: TestClient, agent: str, model: str) -> None:
    before = client.get(URL).json()
    assert (
        client.put(URL, json={"agent": agent, "model": model}).status_code
        == HTTPStatus.UNPROCESSABLE_ENTITY
    )
    assert client.get(URL).json() == before


def test_needs_pairing(anonymous: TestClient) -> None:
    assert anonymous.get(URL).status_code == HTTPStatus.UNAUTHORIZED
    assert (
        anonymous.put(URL, json={"agent": None, "model": NAME}).status_code
        == HTTPStatus.UNAUTHORIZED
    )


def test_run_takes_one_snapshot(
    client: TestClient, backend: Backend, monkeypatch: pytest.MonkeyPatch
) -> None:
    models = {name: FakeLanguageModel() for name in (NAME, CLAUDE)}
    monkeypatch.setattr(ModelShelf, "open", lambda _self, name: models[name])
    settings = Settings(_env_file=None, research_model=NAME, decision_model=CLAUDE)
    with backend() as needs:
        first = open_team(needs.connection, settings, needs.clock)
        client.put(URL, json={"agent": "position_monitor", "model": CLAUDE})
        client.put(URL, json={"agent": "skeptic", "model": NAME})
        second = open_team(needs.connection, settings, needs.clock)
    assert first.models[AgentRole.POSITION_MONITOR] is models[NAME]
    assert second.models[AgentRole.POSITION_MONITOR] is models[CLAUDE]
    assert second.models[AgentRole.SKEPTIC] is models[NAME]
    assert second.models[AgentRole.PORTFOLIO_MANAGER] is models[CLAUDE]
