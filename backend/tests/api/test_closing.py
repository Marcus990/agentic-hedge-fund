from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Any

import pytest
from api_support import Backend, FakeClock, Phone
from fastapi.testclient import TestClient

from hedgefund.approvals.closing import SilentPosition
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID

PATH = "/v1/positions/DEAD/close"


@pytest.fixture(autouse=True)
def dead(backend: Backend) -> None:
    hold(backend, 10)


def hold(backend: Backend, quantity: int) -> None:
    backend.positions.silent["DEAD"] = SilentPosition(
        account_id=PRACTICE_ACCOUNT_ID,
        symbol="DEAD",
        quantity=quantity,
        last_traded_on=date(2025, 12, 1),
    )


def ask(client: TestClient, price: str = "4.50", path: str = PATH) -> Any:
    return client.post(f"{path}/challenge", json={"price_per_share": price})


def close(client: TestClient, answer: dict[str, str], price: str = "4.50") -> Any:
    return client.post(PATH, json={"price_per_share": price, "answer": answer})


def error(response: Any) -> str:
    return str(response.json()["error"]["code"])


def test_a_signed_close_is_recorded_once(
    client: TestClient, backend: Backend, phone: Phone
) -> None:
    asked = ask(client).json()
    change = {
        "account_id": str(PRACTICE_ACCOUNT_ID),
        "symbol": "DEAD",
        "quantity": 10,
        "last_traded_on": "2025-12-01",
        "price_per_share": "4.5",
    }
    assert (asked["change"], asked["proceeds"]) == (change, "45")
    answer = phone.answer(asked)
    assert close(client, answer).json() == change
    [closure] = backend.positions.closures
    assert (closure.symbol, closure.quantity, closure.price) == ("DEAD", 10, Decimal("4.5"))
    assert error(close(client, answer)) == "challenge_used"
    assert len(backend.positions.closures) == 1
    [entry] = client.get("/v1/activity").json()["items"]
    assert entry["kind"] == "position_closed"
    assert entry["details"] == ["10 shares of DEAD", "US$4.5 for each share"]


def test_a_signature_fits_only_what_was_shown(
    client: TestClient, backend: Backend, phone: Phone, clock: FakeClock
) -> None:
    assert error(close(client, Phone().answer(ask(client).json()))) == "signature_invalid"
    assert error(close(client, phone.answer(ask(client).json()), "45")) == "challenge_mismatch"
    answer = phone.answer(ask(client).json())
    hold(backend, 5)
    assert error(close(client, answer)) == "challenge_mismatch"
    answer = phone.answer(ask(client).json())
    clock.advance(minutes=2)
    assert error(close(client, answer)) == "challenge_expired"
    assert backend.positions.closures == []


def test_only_a_held_stock_that_stopped_trading_can_be_closed(client: TestClient) -> None:
    trading = ask(client, path="/v1/positions/HELD/close")
    assert (trading.status_code, error(trading)) == (HTTPStatus.CONFLICT, "position_still_trades")
    assert error(ask(client, path="/v1/positions/NONE/close")) == "position_not_found"


def test_the_kill_switch_stops_it(client: TestClient, backend: Backend, phone: Phone) -> None:
    answer = phone.answer(ask(client).json())
    client.post("/v1/kill-switch/on")
    assert error(close(client, answer)) == "kill_switch_on"
    assert backend.positions.closures == []


@pytest.mark.parametrize("price", ["-1", "1000001", "0.12345", "NaN", "Infinity", ""])
def test_impossible_prices_are_refused(client: TestClient, price: str) -> None:
    assert error(ask(client, price)) == "invalid_request"


def test_worthless_shares_can_be_closed(client: TestClient, phone: Phone) -> None:
    asked = ask(client, "0").json()
    assert asked["proceeds"] == "0"
    assert close(client, phone.answer(asked), "0.00").json()["price_per_share"] == "0"
