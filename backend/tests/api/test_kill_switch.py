from http import HTTPStatus

from api_support import FakeClock, Phone
from fastapi.testclient import TestClient


def turn_off(client: TestClient, answer: dict[str, str]) -> str:
    """Return "off", or the error code if the switch did not change."""
    before = client.get("/v1/kill-switch").json()
    response = client.post("/v1/kill-switch/off", json=answer)
    if response.status_code == HTTPStatus.OK:
        assert response.json()["is_on"] is False
        return "off"
    assert client.get("/v1/kill-switch").json() == before
    return str(response.json()["error"]["code"])


def test_release_covers_one_use_only(client: TestClient, phone: Phone) -> None:
    assert client.get("/v1/kill-switch").json() == {"is_on": False, "changed_at": None}
    first = client.post("/v1/kill-switch/on").json()
    assert first["is_on"] is True
    assert client.post("/v1/kill-switch/on").json() == first  # repeating changes nothing
    answer = phone.answer(client.post("/v1/kill-switch/off/challenge").json())
    assert turn_off(client, answer) == "off"
    assert turn_off(client, answer) == "kill_switch_already_off"
    client.post("/v1/kill-switch/on")
    assert turn_off(client, answer) == "challenge_used"


def test_release_needs_the_right_key_message_and_time(
    client: TestClient, phone: Phone, clock: FakeClock
) -> None:
    client.post("/v1/kill-switch/on")
    asked = client.post("/v1/kill-switch/off/challenge").json()
    assert asked["change"] == {"change_id": int(asked["subject"]), "is_on": False}
    assert turn_off(client, Phone().answer(asked)) == "signature_invalid"
    assert turn_off(client, phone.answer(asked, decision="approve")) == "signature_invalid"
    high_s = {"nonce": asked["nonce"], "signature": phone.sign(asked, high_s=True)}
    assert turn_off(client, high_s) == "signature_invalid"
    clock.advance(minutes=2)
    assert turn_off(client, phone.answer(asked)) == "challenge_expired"


def test_newer_challenge_replaces_the_older_one(client: TestClient, phone: Phone) -> None:
    client.post("/v1/kill-switch/on")
    older = phone.answer(client.post("/v1/kill-switch/off/challenge").json())
    newer = phone.answer(client.post("/v1/kill-switch/off/challenge").json())
    assert turn_off(client, older) == "challenge_not_found"
    assert turn_off(client, newer) == "off"
