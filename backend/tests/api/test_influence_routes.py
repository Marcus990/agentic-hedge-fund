from http import HTTPStatus
from typing import Any

from api_support import Backend
from fastapi.testclient import TestClient


def choose(client: TestClient, **levels: dict[str, str]) -> Any:
    body = {
        group: [{"name": name, "level": level} for name, level in levels.get(group, {}).items()]
        for group in ("agents", "sources")
    }
    return client.put("/v1/influence", json=body)


def dial(body: Any, group: str, name: str) -> Any:
    return next(item for item in body[group] if item["name"] == name)


def test_starts_with_the_defaults_and_their_reasons(client: TestClient) -> None:
    body = client.get("/v1/influence").json()
    assert dial(body, "agents", "fundamentals")["level"] == "high"
    creator = dial(body, "sources", "creator")
    assert (creator["level"], creator["default"]) == ("low", "low")
    assert creator["why"]
    assert creator["study"].startswith("https://")
    assert not dial(body, "sources", "sec")["can_turn_off"]


def test_a_change_stays_until_the_defaults_come_back(client: TestClient) -> None:
    changed = choose(client, agents={"creator_crowd": "off"}, sources={"news": "high"})
    assert changed.status_code == HTTPStatus.OK
    body = client.get("/v1/influence").json()
    assert body == changed.json()
    assert dial(body, "agents", "creator_crowd")["level"] == "off"
    news = dial(body, "sources", "news")
    assert (news["level"], news["default"]) == ("high", "low")
    assert dial(choose(client).json(), "sources", "news")["level"] == "low"


def test_company_filings_stay_on(client: TestClient) -> None:
    answer = choose(client, sources={"sec": "off"})
    assert answer.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert answer.json()["error"]["code"] == "influence_not_possible"
    assert dial(client.get("/v1/influence").json(), "sources", "sec")["level"] == "high"


def test_changes_no_preference_or_limit(client: TestClient) -> None:
    before = client.get("/v1/preferences").json()
    choose(client, agents={"trend_scout": "high"})
    assert client.get("/v1/preferences").json() == before


def test_needs_a_paired_phone(anonymous: TestClient, backend: Backend) -> None:
    assert choose(anonymous).status_code == HTTPStatus.UNAUTHORIZED
    with backend() as needs:
        assert needs.influence.current().agents == {}
