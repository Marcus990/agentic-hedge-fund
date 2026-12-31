"""Attacks on approving an order, and the cases that must still work."""

import hashlib
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from http import HTTPStatus
from typing import Any

import pytest
from api_support import Backend, FakeClock, Phone
from fastapi.testclient import TestClient
from httpx2 import Response

from hedgefund.approvals.encoding import encode_base64url
from hedgefund.approvals.refusals import RefusedError
from hedgefund.domain.portfolio import OrderSide, OrderTicket


@pytest.fixture
def ticket(backend: Backend, clock: FakeClock) -> OrderTicket:
    return backend.tickets.add(clock.now())


@pytest.fixture
def url(ticket: OrderTicket) -> str:
    return f"/v1/tickets/{ticket.id}"


def challenge(client: TestClient, url: str) -> dict[str, Any]:
    response = client.post(f"{url}/challenge")
    assert response.status_code == HTTPStatus.CREATED, response.text
    return dict(response.json())


def assert_refused(response: Response, code: str, backend: Backend) -> None:
    assert response.is_client_error
    assert response.json()["error"]["code"] == code
    assert backend.broker.orders == {}


def test_signed_approval_places_the_exact_order(
    client: TestClient, phone: Phone, backend: Backend, ticket: OrderTicket, url: str
) -> None:
    asked = challenge(client, url)
    assert asked["order"]["limit_price"] == "42.5"
    assert asked["notional"] == "425"
    assert asked["order"]["mode"] == "paper"
    response = client.post(f"{url}/approve", json=phone.answer(asked))
    assert response.json()["state"] == "submitted"
    assert backend.broker.orders == {ticket.id: ticket}
    assert client.get(url).json() == response.json()


def test_another_key_cannot_approve(client: TestClient, backend: Backend, url: str) -> None:
    response = client.post(f"{url}/approve", json=Phone().answer(challenge(client, url)))
    assert_refused(response, "signature_invalid", backend)


@pytest.mark.parametrize(
    "changes",
    [
        {"purpose": "kill-switch-off"},
        {"nonce": encode_base64url(bytes(32))},
        {"subject": "00000000-0000-0000-0000-000000000000"},
        {"digest": "0" * 64},
        {"decision": "skip"},
    ],
)
def test_signature_must_cover_every_part(
    client: TestClient, phone: Phone, backend: Backend, url: str, changes: dict[str, str]
) -> None:
    asked = challenge(client, url)
    body = {"nonce": asked["nonce"], "signature": phone.sign(asked, **changes)}
    assert_refused(client.post(f"{url}/approve", json=body), "signature_invalid", backend)


def test_altered_signatures_are_refused_and_do_not_spend_the_nonce(
    client: TestClient, phone: Phone, backend: Backend, url: str
) -> None:
    asked = challenge(client, url)
    good = phone.answer(asked)
    flipped = ("B" if good["signature"][0] == "A" else "A") + good["signature"][1:]
    for signature in (phone.sign(asked, high_s=True), flipped, encode_base64url(bytes(64))):
        response = client.post(f"{url}/approve", json=good | {"signature": signature})
        assert_refused(response, "signature_invalid", backend)
    assert client.post(f"{url}/approve", json=good).status_code == HTTPStatus.OK


@pytest.mark.parametrize(
    "changes",
    [
        {"signature": ""},
        {"signature": encode_base64url(bytes(63))},
        {"signature": encode_base64url(bytes(70))},  # the length of a DER signature
        {"signature": encode_base64url(bytes(64)) + "=="},
        {"signature": "+" * 86},
        {"nonce": "short"},
        {"nonce": None},
        {"mode": "live"},
        {"quantity": 1000},
    ],
)
def test_malformed_answers_are_rejected(
    client: TestClient, phone: Phone, backend: Backend, url: str, changes: dict[str, Any]
) -> None:
    body = phone.answer(challenge(client, url)) | changes
    assert_refused(client.post(f"{url}/approve", json=body), "invalid_request", backend)


def test_order_changed_after_the_challenge_is_refused(
    client: TestClient, phone: Phone, backend: Backend, ticket: OrderTicket, url: str
) -> None:
    answer = phone.answer(challenge(client, url))
    backend.tickets.tickets[ticket.id] = ticket.model_copy(update={"quantity": 1000})
    assert_refused(client.post(f"{url}/approve", json=answer), "challenge_mismatch", backend)


def test_approval_cannot_move_to_another_ticket(
    client: TestClient, phone: Phone, backend: Backend, clock: FakeClock, url: str
) -> None:
    other = backend.tickets.add(clock.now(), side=OrderSide.SELL)
    answer = phone.answer(challenge(client, url))
    response = client.post(f"/v1/tickets/{other.id}/approve", json=answer)
    assert_refused(response, "challenge_mismatch", backend)


def test_repeated_approval_places_one_order(
    client: TestClient, phone: Phone, backend: Backend, url: str
) -> None:
    answer = phone.answer(challenge(client, url))
    assert client.post(f"{url}/approve", json=answer).status_code == HTTPStatus.OK
    repeated = client.post(f"{url}/approve", json=answer)
    assert repeated.json()["error"]["code"] == "ticket_already_decided"
    assert backend.broker.submissions == 1


@pytest.mark.parametrize(("seconds", "allowed"), [(119.999999, True), (120, False)])
def test_challenge_expires_exactly_on_time(
    *,
    client: TestClient,
    phone: Phone,
    backend: Backend,
    clock: FakeClock,
    url: str,
    seconds: float,
    allowed: bool,
) -> None:
    answer = phone.answer(challenge(client, url))
    clock.advance(seconds=seconds)
    response = client.post(f"{url}/approve", json=answer)
    if allowed:
        assert response.status_code == HTTPStatus.OK
    else:
        assert_refused(response, "challenge_expired", backend)


def test_challenge_never_outlives_its_ticket(
    client: TestClient, phone: Phone, backend: Backend, clock: FakeClock, url: str
) -> None:
    clock.advance(minutes=14)
    asked = challenge(client, url)
    assert asked["expires_at"] == asked["order"]["expires_at"]
    clock.advance(minutes=1)
    response = client.post(f"{url}/approve", json=phone.answer(asked))
    assert_refused(response, "ticket_expired", backend)
    assert_refused(client.post(f"{url}/challenge"), "ticket_expired", backend)
    assert client.get(url).json()["state"] == "expired"


def test_newer_challenge_replaces_the_older_one(
    client: TestClient, phone: Phone, backend: Backend, url: str
) -> None:
    older = phone.answer(challenge(client, url))
    newer = phone.answer(challenge(client, url))
    assert_refused(client.post(f"{url}/approve", json=older), "challenge_not_found", backend)
    assert client.post(f"{url}/approve", json=newer).status_code == HTTPStatus.OK


def test_one_device_cannot_answer_for_another(
    client: TestClient,
    phone: Phone,
    backend: Backend,
    pair_client: Callable[[Phone], TestClient],
    url: str,
) -> None:
    answer = phone.answer(challenge(client, url))
    thief = pair_client(Phone())
    assert_refused(thief.post(f"{url}/approve", json=answer), "challenge_not_found", backend)


def test_revoked_device_cannot_use_an_earlier_challenge(
    client: TestClient, phone: Phone, backend: Backend, url: str
) -> None:
    answer = phone.answer(challenge(client, url))
    device_id = client.get("/v1/devices").json()[0]["id"]
    client.delete(f"/v1/devices/{device_id}")
    assert_refused(client.post(f"{url}/approve", json=answer), "unauthorized", backend)


def test_revoking_wins_against_a_request_that_already_passed_the_token_check(
    client: TestClient, phone: Phone, backend: Backend, ticket: OrderTicket, url: str
) -> None:
    answer = phone.answer(challenge(client, url))
    with backend() as needs:
        device = needs.pairing.devices()[0]
        needs.pairing.revoke(device.id)
        with pytest.raises(RefusedError, match="device_revoked"):
            needs.approvals.approve(device.id, ticket.id, **answer)
    assert backend.broker.orders == {}


def test_simultaneous_approvals_place_one_order(
    *,
    client: TestClient,
    phone: Phone,
    backend: Backend,
    pair_client: Callable[[Phone], TestClient],
    ticket: OrderTicket,
    url: str,
) -> None:
    other_phone = Phone()
    other = pair_client(other_phone)
    attempts = [
        (client, phone.answer(challenge(client, url))),
        (other, other_phone.answer(challenge(other, url))),
    ] * 6
    with ThreadPoolExecutor(len(attempts)) as pool:
        responses = list(pool.map(lambda a: a[0].post(f"{url}/approve", json=a[1]), attempts))
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [HTTPStatus.OK] + [HTTPStatus.CONFLICT] * (len(attempts) - 1)
    assert backend.broker.submissions == 1
    assert backend.broker.orders == {ticket.id: ticket}


def test_skipping_needs_no_signature_and_is_final(
    client: TestClient, backend: Backend, url: str
) -> None:
    assert client.post(f"{url}/skip").json()["state"] == "skipped"
    for path in ("skip", "challenge"):
        assert_refused(client.post(f"{url}/{path}"), "ticket_already_decided", backend)


def test_unknown_ticket_is_not_found(client: TestClient) -> None:
    url = "/v1/tickets/00000000-0000-0000-0000-000000000000"
    for response in (client.get(url), client.post(f"{url}/challenge"), client.post(f"{url}/skip")):
        assert response.status_code == HTTPStatus.NOT_FOUND
        assert response.json()["error"]["code"] == "ticket_not_found"


def test_kill_switch_blocks_approvals_until_a_signed_release(
    client: TestClient, phone: Phone, backend: Backend, url: str
) -> None:
    answer = phone.answer(challenge(client, url))
    assert client.post("/v1/kill-switch/on").json()["is_on"] is True
    assert_refused(client.post(f"{url}/approve", json=answer), "kill_switch_on", backend)
    assert_refused(client.post(f"{url}/challenge"), "kill_switch_on", backend)

    asked = client.post("/v1/kill-switch/off/challenge").json()
    wrong = client.post("/v1/kill-switch/off", json=Phone().answer(asked))
    assert_refused(wrong, "signature_invalid", backend)
    assert client.get("/v1/kill-switch").json()["is_on"] is True

    released = client.post("/v1/kill-switch/off", json=phone.answer(asked))
    assert released.json()["is_on"] is False
    assert client.post(f"{url}/approve", json=answer).json()["state"] == "submitted"


@pytest.mark.parametrize("price", ["100", "42.50", "0.0000001", "1234567.89"])
def test_phone_can_recompute_the_digest_from_what_it_shows(
    client: TestClient, backend: Backend, clock: FakeClock, price: str
) -> None:
    ticket = backend.tickets.add(clock.now(), limit_price=Decimal(price))
    asked = challenge(client, f"/v1/tickets/{ticket.id}")
    shown = json.dumps(asked["order"], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert hashlib.sha256(shown.encode()).hexdigest() == asked["digest"] == ticket.digest()
