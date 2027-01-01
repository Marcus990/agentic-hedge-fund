import sqlite3
from contextlib import closing
from typing import Any
from uuid import UUID

import pytest
from api_support import Backend, FakeClock, Phone
from fastapi.testclient import TestClient

from hedgefund.db.accounts import AccountRepository
from hedgefund.db.connection import connect, transaction
from hedgefund.db.live_trading import LiveTradingRepository
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID, Account, AccountMode, LiveLimits

LIMITS = {"largest_order": "500", "largest_day": "1000"}


@pytest.fixture
def path(backend: Backend, clock: FakeClock) -> str:
    account = Account(name="TFSA", mode=AccountMode.LIVE, created_at=clock.now())
    with backend() as needs, transaction(needs.connection):
        AccountRepository(needs.connection).add(account)
    return f"/v1/accounts/{account.id}/live-trading"


def ask(client: TestClient, path: str, limits: dict[str, str] = LIMITS) -> Any:
    return client.post(f"{path}/on/challenge", json={"limits": limits})


def turn_on(
    client: TestClient, path: str, answer: dict[str, str], limits: dict[str, str] = LIMITS
) -> str:
    """Return "on", or the error code if nothing changed."""
    before = client.get(path).json()
    response = client.post(f"{path}/on", json={"limits": limits, "answer": answer})
    if response.is_success:
        assert response.json()["limits"] == limits
        return "on"
    assert client.get(path).json() == before
    return str(response.json()["error"]["code"])


def test_starts_off_and_needs_a_signature(client: TestClient, phone: Phone, path: str) -> None:
    assert client.get(path).json() == {
        "limits": None,
        "changed_at": None,
        "allowed_by_broker": False,
    }
    asked = ask(client, path).json()
    assert asked["change"]["limits"] == LIMITS
    assert client.get(path).json()["limits"] is None
    assert client.post(f"{path}/on", json={"limits": LIMITS}).status_code == 422
    assert turn_on(client, path, Phone().answer(asked)) == "signature_invalid"
    assert turn_on(client, path, phone.answer(asked)) == "on"
    assert turn_on(client, path, phone.answer(asked)) == "challenge_used"


def test_a_signature_covers_only_the_limits_that_were_shown(
    client: TestClient, phone: Phone, path: str
) -> None:
    answer = phone.answer(ask(client, path).json())
    larger = LIMITS | {"largest_day": "9000"}
    assert turn_on(client, path, answer, larger) == "challenge_mismatch"


def test_off_needs_no_signature_and_ends_older_answers(
    client: TestClient, phone: Phone, path: str
) -> None:
    assert client.post(f"{path}/off").json()["changed_at"] is None  # it was off already
    turn_on(client, path, phone.answer(ask(client, path).json()))
    early = phone.answer(ask(client, path).json())
    assert client.post(f"{path}/off").json()["limits"] is None
    assert turn_on(client, path, early) == "challenge_mismatch"
    items = client.get("/v1/activity").json()["items"]
    assert [item["kind"] for item in items] == ["live_trading_off", "live_trading_on"]
    assert items[1]["details"] == ["TFSA", "Up to US$500.00 an order", "Up to US$1,000.00 a day"]


@pytest.mark.parametrize(
    "change",
    [
        {"largest_order": "0"},
        {"largest_order": "1000.01"},
        {"largest_order": "1.001"},
        {"largest_day": "1000000.01"},
        {"largest_day": "Infinity"},
    ],
)
def test_impossible_limits_are_refused(
    client: TestClient, path: str, change: dict[str, str]
) -> None:
    assert ask(client, path, LIMITS | change).json()["error"]["code"] == "invalid_request"


def test_a_practice_account_has_none_of_this(client: TestClient) -> None:
    path = f"/v1/accounts/{PRACTICE_ACCOUNT_ID}/live-trading"
    for answer in (client.get(path), ask(client, path), client.post(f"{path}/off")):
        assert answer.json()["error"]["code"] == "account_is_paper"


def test_the_database_refuses_limits_without_their_own_signature(
    client: TestClient, backend: Backend, clock: FakeClock, path: str
) -> None:
    """Even a mistake in the code above it cannot allow real orders."""
    device = UUID(client.get("/v1/devices").json()[0]["id"])
    account = UUID(path.split("/")[3])
    nonce = ask(client, path).json()["nonce"]  # asked for, but never signed
    with closing(connect(backend.path)) as connection:
        changes = LiveTradingRepository(connection)
        limits = LiveLimits.model_validate(LIMITS)
        for attempt in (None, nonce, "made up"):
            with pytest.raises(sqlite3.IntegrityError):
                changes.add(
                    account, limits, changed_at=clock.now(), device_id=device, nonce=attempt
                )
        with pytest.raises(sqlite3.IntegrityError):
            changes.add(
                PRACTICE_ACCOUNT_ID, None, changed_at=clock.now(), device_id=device, nonce=None
            )
