"""What happens to an approved order when something goes wrong afterwards."""

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime
from http import HTTPStatus
from typing import Any
from uuid import UUID

import pytest
from api_support import Backend, FakeClock, Phone
from fastapi.testclient import TestClient

from hedgefund.api.app import create_app
from hedgefund.approvals.execution import ExecutionReceipt, OrderRejectedError, RiskVerdict
from hedgefund.db.approvals import ApprovalRepository, Execution, ExecutionStatus
from hedgefund.db.connection import connect
from hedgefund.domain.portfolio import OrderTicket


class Crash(BaseException):
    """Stops the process, so no `except Exception` may handle it."""


@pytest.fixture
def ticket(backend: Backend, clock: FakeClock) -> OrderTicket:
    return backend.tickets.add(clock.now())


@pytest.fixture
def connection(backend: Backend) -> Iterator[sqlite3.Connection]:
    with closing(connect(backend.path)) as opened:
        yield opened


def approve(client: TestClient, phone: Phone, ticket: OrderTicket) -> dict[str, Any]:
    url = f"/v1/tickets/{ticket.id}"
    answer = phone.answer(client.post(f"{url}/challenge").json())
    response = client.post(f"{url}/approve", json=answer)
    assert response.status_code == HTTPStatus.OK, response.text
    return dict(response.json())


def crash_while_approving(backend: Backend, phone: Phone, ticket_id: UUID) -> None:
    """Approve without HTTP, because a crash also ends the server."""
    with backend() as needs:
        device = needs.pairing.devices()[0]
        _, asked = needs.approvals.challenge(device.id, ticket_id)
        parts = {
            "purpose": asked.action.purpose.value,
            "nonce": asked.nonce,
            "subject": asked.action.subject,
            "digest": asked.action.digest,
            "decision": asked.action.decision,
        }
        with pytest.raises(Crash):
            needs.approvals.approve(device.id, ticket_id, **phone.answer(parts))


def resume(backend: Backend) -> None:
    with backend() as needs:
        needs.executions.resume_pending()


def state(client: TestClient, ticket: OrderTicket) -> dict[str, Any]:
    return dict(client.get(f"/v1/tickets/{ticket.id}").json())


def test_risk_is_checked_again_when_executing(
    client: TestClient, phone: Phone, backend: Backend, ticket: OrderTicket
) -> None:
    backend.risk.verdict = RiskVerdict(allowed=False, reasons=("Too many trades this week",))
    result = approve(client, phone, ticket)
    assert result["state"] == "rejected"
    assert result["reasons"] == ["Too many trades this week"]
    backend.risk.verdict = RiskVerdict(allowed=True)
    resume(backend)
    assert backend.broker.submissions == 0


def test_blocked_without_a_reason_is_still_blocked(
    client: TestClient, phone: Phone, backend: Backend, ticket: OrderTicket
) -> None:
    backend.risk.verdict = RiskVerdict(allowed=False)
    assert approve(client, phone, ticket)["reasons"] == ["Blocked by a risk rule."]


def test_broker_rejection_is_final(
    client: TestClient, phone: Phone, backend: Backend, ticket: OrderTicket
) -> None:
    backend.broker.failure = OrderRejectedError("Not enough cash")
    assert approve(client, phone, ticket)["reasons"] == ["Not enough cash"]
    resume(backend)
    assert backend.broker.submissions == 1


@pytest.mark.parametrize("placed", [False, True])
def test_outage_leaves_the_order_pending_then_recovers_once(
    client: TestClient, phone: Phone, backend: Backend, ticket: OrderTicket, placed: bool
) -> None:
    backend.broker.failure = TimeoutError()
    backend.broker.fail_after_placing = placed
    assert approve(client, phone, ticket)["state"] == "approved"
    resume(backend)
    assert state(client, ticket)["state"] == "submitted"
    assert backend.broker.submissions == (1 if placed else 2)
    assert list(backend.broker.orders) == [ticket.id]


@pytest.mark.parametrize("placed", [False, True])
def test_crash_is_recovered_after_the_claim_runs_out(
    *,
    client: TestClient,
    phone: Phone,
    backend: Backend,
    clock: FakeClock,
    ticket: OrderTicket,
    placed: bool,
) -> None:
    backend.broker.failure = Crash()
    backend.broker.fail_after_placing = placed
    crash_while_approving(backend, phone, ticket.id)
    resume(backend)  # another worker may still hold the claim
    assert state(client, ticket)["state"] == "approved"
    clock.advance(minutes=1)
    resume(backend)
    assert state(client, ticket)["state"] == "submitted"
    assert backend.broker.submissions == (1 if placed else 2)


@pytest.mark.parametrize("problem", ["expired", "kill switch", "revoked", "changed", "missing"])
def test_recovery_does_not_send_an_order_that_is_no_longer_allowed(
    *,
    client: TestClient,
    phone: Phone,
    backend: Backend,
    clock: FakeClock,
    ticket: OrderTicket,
    problem: str,
) -> None:
    backend.broker.failure = Crash()
    crash_while_approving(backend, phone, ticket.id)
    clock.advance(minutes=1)
    if problem == "expired":
        clock.advance(minutes=14)
    elif problem == "kill switch":
        client.post("/v1/kill-switch/on")
    elif problem == "revoked":
        client.delete(f"/v1/devices/{client.get('/v1/devices').json()[0]['id']}")
    elif problem == "changed":
        backend.tickets.tickets[ticket.id] = ticket.model_copy(update={"quantity": 1000})
    else:
        del backend.tickets.tickets[ticket.id]
    resume(backend)
    assert backend.broker.orders == {}
    with backend() as needs:
        execution = ApprovalRepository(needs.connection).execution(ticket.id)
    assert execution is not None
    assert execution.status is ExecutionStatus.REJECTED


def test_order_already_placed_is_recorded_even_after_it_expires(
    client: TestClient, phone: Phone, backend: Backend, clock: FakeClock, ticket: OrderTicket
) -> None:
    backend.broker.failure = Crash()
    backend.broker.fail_after_placing = True
    crash_while_approving(backend, phone, ticket.id)
    clock.advance(hours=1)
    resume(backend)
    assert state(client, ticket)["state"] == "submitted"


def test_a_placed_order_outranks_a_rejection(
    *,
    client: TestClient,
    phone: Phone,
    backend: Backend,
    ticket: OrderTicket,
    connection: sqlite3.Connection,
    clock: FakeClock,
) -> None:
    """A slow worker can finish after another one has given up on the order."""
    backend.risk.verdict = RiskVerdict(allowed=False)
    approve(client, phone, ticket)
    repository = ApprovalRepository(connection)
    placed = Execution(ticket_id=ticket.id, status=ExecutionStatus.SUBMITTED, reference="p1")
    rejected = Execution(ticket_id=ticket.id, status=ExecutionStatus.REJECTED, reasons=("late",))
    repository.finish_execution(placed, clock.now())
    repository.finish_execution(rejected, clock.now())
    assert repository.execution(ticket.id) == placed


def test_running_server_recovers_by_itself(
    client: TestClient,
    phone: Phone,
    backend: Backend,
    ticket: OrderTicket,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend.broker.failure = TimeoutError()
    assert approve(client, phone, ticket)["state"] == "approved"
    placed, passes = threading.Event(), iter([RuntimeError(), None])
    submit, now = backend.broker.submit, backend.clock.now

    def signalling(order: OrderTicket) -> ExecutionReceipt:
        receipt = submit(order)
        placed.set()
        return receipt

    def failing_clock() -> datetime:
        failure = next(passes, None)
        if failure is not None:
            raise failure
        return now()

    monkeypatch.setattr("hedgefund.api.recovery.INTERVAL_SECONDS", 0)
    monkeypatch.setattr(backend.broker, "submit", signalling)
    monkeypatch.setattr(backend.clock, "now", failing_clock)
    with TestClient(create_app(backend)):
        assert placed.wait(timeout=5)
    assert list(backend.broker.orders) == [ticket.id]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE ticket_decisions SET digest = 'x'",
        "UPDATE activity SET kind = 'x'",
        "UPDATE signing_challenges SET consumed_at = NULL, signature = NULL",
    ],
)
def test_the_record_cannot_be_rewritten(
    client: TestClient,
    phone: Phone,
    ticket: OrderTicket,
    connection: sqlite3.Connection,
    statement: str,
) -> None:
    approve(client, phone, ticket)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(statement)


def test_only_one_order_is_sent_at_a_time(
    client: TestClient,
    backend: Backend,
    phone: Phone,
    ticket: OrderTicket,
    clock: FakeClock,
) -> None:
    """Two orders must not both pass the risk rules before either is counted."""
    second = backend.tickets.add(clock.now())
    backend.broker.failure = Crash()
    crash_while_approving(backend, phone, ticket.id)  # still holds its claim
    assert approve(client, phone, second)["state"] == "approved"
    assert second.id not in backend.broker.orders
    clock.advance(minutes=1)
    resume(backend)
    resume(backend)
    assert state(client, second)["state"] == "submitted"
