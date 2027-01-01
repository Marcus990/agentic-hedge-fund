import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from api_support import Backend, FakeClock, Phone
from fastapi.testclient import TestClient
from httpx2 import Response

from hedgefund.api.app import create_app
from hedgefund.api.cli import main
from hedgefund.config import Settings
from hedgefund.db.connection import connect


def make_code(backend: Backend) -> str:
    with backend() as needs:
        return needs.pairing.create_code().code


def make_body(code: str) -> dict[str, Any]:
    return {"code": code, "device_name": "Phone", "public_key": Phone().public_key}


def pair(client: TestClient, code: str, **changes: Any) -> Response:
    return client.post("/v1/pairing", json=make_body(code) | changes)


def error_code(response: Response) -> str:
    return str(response.json()["error"]["code"])


def test_paired_phone_gets_a_working_token(anonymous: TestClient, backend: Backend) -> None:
    response = pair(anonymous, make_code(backend).lower().replace("-", " "))
    assert response.status_code == HTTPStatus.CREATED
    headers = {"Authorization": f"Bearer {response.json()['token']}"}
    devices = anonymous.get("/v1/devices", headers=headers).json()
    assert [(d["id"], d["is_current"]) for d in devices] == [(response.json()["device_id"], True)]


def test_code_works_once(anonymous: TestClient, backend: Backend) -> None:
    code = make_code(backend)
    assert pair(anonymous, code).status_code == HTTPStatus.CREATED
    assert error_code(pair(anonymous, code)) == "pairing_code_invalid"


def test_code_pairs_one_phone_when_used_at_the_same_moment(backend: Backend) -> None:
    code = make_code(backend)
    client = TestClient(create_app(backend))
    with ThreadPoolExecutor(8) as pool:
        statuses = [r.status_code for r in pool.map(lambda _: pair(client, code), range(8))]
    assert sorted(statuses) == [HTTPStatus.CREATED] + [HTTPStatus.FORBIDDEN] * 7


def test_code_expires_exactly_on_time(
    anonymous: TestClient, backend: Backend, clock: FakeClock
) -> None:
    code = make_code(backend)
    clock.advance(minutes=5)
    assert error_code(pair(anonymous, code)) == "pairing_code_invalid"
    clock.advance(microseconds=-1)
    assert pair(anonymous, code).status_code == HTTPStatus.CREATED


def test_new_code_replaces_the_old_one(anonymous: TestClient, backend: Backend) -> None:
    old = make_code(backend)
    make_code(backend)
    assert error_code(pair(anonymous, old)) == "pairing_code_invalid"


def test_guessing_locks_even_the_right_code(anonymous: TestClient, backend: Backend) -> None:
    assert error_code(pair(anonymous, "WRONG")) == "pairing_code_invalid"  # no code exists
    code = make_code(backend)
    for _ in range(5):
        assert error_code(pair(anonymous, "WRONG")) == "pairing_code_invalid"
    response = pair(anonymous, code)
    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert error_code(response) == "pairing_locked"
    assert pair(anonymous, make_code(backend)).status_code == HTTPStatus.CREATED


@pytest.mark.parametrize(
    "changes",
    [
        {"public_key": "not a key"},
        {"device_name": "  "},
        {"device_name": "x" * 65},
        {"mode": "live"},
        {"code": None},
    ],
)
def test_malformed_request_is_explained_without_echoing_it(
    anonymous: TestClient, backend: Backend, changes: dict[str, Any]
) -> None:
    code = make_code(backend)
    response = anonymous.post("/v1/pairing", json=make_body(code) | changes)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert response.json()["error"]["fields"][0]["field"] == f"body.{next(iter(changes))}"
    assert code not in response.text
    assert "not a key" not in response.text
    assert pair(anonymous, code).status_code == HTTPStatus.CREATED  # not counted as a guess


def test_secrets_are_neither_stored_nor_logged(
    anonymous: TestClient, backend: Backend, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    code = make_code(backend)
    token = pair(anonymous, code).json()["token"]
    anonymous.get("/v1/devices", headers={"Authorization": f"Bearer {token}"})
    with closing(connect(backend.path)) as connection:
        stored = "\n".join(connection.iterdump())
    for secret in (token, code, code.replace("-", "")):
        assert secret not in stored
        assert secret not in caplog.text


def test_revoked_device_is_locked_out(client: TestClient) -> None:
    device_id = client.get("/v1/devices").json()[0]["id"]
    assert client.delete(f"/v1/devices/{device_id}").status_code == HTTPStatus.NO_CONTENT
    assert client.get("/v1/devices").status_code == HTTPStatus.UNAUTHORIZED


def test_revoking_an_unknown_device_is_not_found(client: TestClient) -> None:
    response = client.delete("/v1/devices/00000000-0000-0000-0000-000000000000")
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert error_code(response) == "device_not_found"


def test_mac_commands_pair_list_and_revoke(
    tmp_path: Path, clock: FakeClock, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(_env_file=None, database_path=tmp_path / "new.db")  # type: ignore[call-arg]
    assert main(["pair"], settings, clock, lambda: None) == 0
    shown = capsys.readouterr().out
    assert "by hand" in shown
    code = shown.splitlines()[0].removeprefix("Pairing code: ")
    device_id = pair(TestClient(create_app(Backend(settings.database_path, clock))), code).json()[
        "device_id"
    ]
    assert main(["revoke", device_id], settings, clock) == 0
    assert main(["revoke", device_id], settings, clock) == 0  # harmless to repeat
    assert main(["devices"], settings, clock) == 0
    assert f"{device_id}  revoked  Phone" in capsys.readouterr().out
    assert main(["revoke", "00000000-0000-0000-0000-000000000000"], settings, clock) == 1
    assert "device_not_found" in capsys.readouterr().err
