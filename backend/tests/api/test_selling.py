from http import HTTPStatus
from typing import Any

import pytest
from api_support import Backend, Phone
from fastapi.testclient import TestClient

from hedgefund.domain.portfolio import OrderSide


def sell(client: TestClient, quantity: object = 4, symbol: str = "HELD") -> Any:
    return client.post(f"/v1/positions/{symbol}/sell", json={"quantity": quantity})


def refusal(client: TestClient, quantity: int = 4, symbol: str = "HELD") -> str:
    response = sell(client, quantity, symbol)
    assert response.is_client_error
    return str(response.json()["error"]["code"])


def state(client: TestClient, ticket_id: str) -> str:
    return str(client.get(f"/v1/tickets/{ticket_id}").json()["state"])


def test_a_sale_waits_for_a_signed_approval(
    client: TestClient, backend: Backend, phone: Phone
) -> None:
    response = sell(client)
    assert response.status_code == HTTPStatus.CREATED
    ticket, warnings = response.json()["ticket"], response.json()["warnings"]
    order = ticket["order"]
    assert (order["side"], order["symbol"], order["quantity"]) == ("sell", "HELD", 4)
    assert (ticket["state"], ticket["notional"]) == ("awaiting_decision", "40")
    assert warnings == ["Bought lately."]
    assert backend.broker.orders == {}

    path = f"/v1/tickets/{order['id']}"
    challenge = client.post(f"{path}/challenge").json()
    assert client.post(f"{path}/approve", json=Phone().answer(challenge)).is_client_error
    assert backend.broker.orders == {}
    client.post(f"{path}/approve", json=phone.answer(challenge))
    [sent] = backend.broker.orders.values()
    assert (sent.side, sent.quantity) == (OrderSide.SELL, 4)


def test_a_new_sale_replaces_one_that_still_waits(client: TestClient, backend: Backend) -> None:
    other = backend.tickets.add(backend.clock.now(), symbol="HELD")
    first = sell(client).json()["ticket"]["order"]["id"]
    second = sell(client, 6).json()["ticket"]["order"]["id"]
    assert (state(client, first), state(client, second)) == ("skipped", "awaiting_decision")
    assert state(client, str(other.id)) == "awaiting_decision"  # A purchase is not touched.


def test_an_approved_sale_must_finish_first(
    client: TestClient, backend: Backend, phone: Phone
) -> None:
    ticket_id = sell(client).json()["ticket"]["order"]["id"]
    backend.broker.failure = ConnectionError()
    challenge = client.post(f"/v1/tickets/{ticket_id}/challenge").json()
    client.post(f"/v1/tickets/{ticket_id}/approve", json=phone.answer(challenge))
    assert state(client, ticket_id) == "approved"
    assert refusal(client) == "sale_in_progress"


def test_what_cannot_be_sold_is_refused_and_keeps_the_earlier_order(
    client: TestClient, backend: Backend
) -> None:
    earlier = sell(client).json()["ticket"]["order"]["id"]
    assert refusal(client, symbol="OTHR") == "position_not_found"
    assert refusal(client, 11) == "not_enough_shares"
    backend.sales.is_allowed = False
    assert refusal(client) == "sale_not_allowed"
    backend.sales.has_price = False
    assert refusal(client) == "price_unavailable"
    client.post("/v1/kill-switch/on")
    assert refusal(client) == "kill_switch_on"
    assert state(client, earlier) == "awaiting_decision"
    assert len(backend.tickets.tickets) == 1


@pytest.mark.parametrize("quantity", [0, -1, 1.5, "all"])
def test_only_whole_shares_can_be_sold(client: TestClient, quantity: object) -> None:
    assert sell(client, quantity).status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_a_stranger_cannot_prepare_a_sale(client: TestClient, backend: Backend) -> None:
    del client.headers["Authorization"]
    assert sell(client).status_code == HTTPStatus.UNAUTHORIZED
    assert backend.tickets.tickets == {}
