"""Real orders, against a fake moomoo. Nothing here can reach the real one."""

import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr

from hedgefund.approvals.execution import ExecutionService, RiskVerdict
from hedgefund.approvals.signing import Purpose
from hedgefund.broker.base import AccountDataError
from hedgefund.broker.moomoo_cloud import MoomooTransport
from hedgefund.broker.moomoo_orders import MoomooOrders
from hedgefund.broker.moomoo_session import NotConnectedError, Session, SessionKeeper, SessionStore
from hedgefund.db.accounts import AccountRepository
from hedgefund.db.approvals import (
    ApprovalRepository,
    Decision,
    Execution,
    ExecutionStatus,
    StoredChallenge,
    TicketDecision,
)
from hedgefund.db.connection import transaction
from hedgefund.db.devices import Device, DeviceRepository
from hedgefund.db.live_sends import LiveSendRepository
from hedgefund.db.live_trading import LiveTradingRepository
from hedgefund.db.orders import OrderRepository
from hedgefund.domain.accounts import Account, AccountMode, LiveLimits
from hedgefund.domain.portfolio import OrderSide, OrderTicket
from hedgefund.pipeline.live_orders import LiveExecutor
from moomoo_support import (
    ACCOUNT_NUMBER,
    READ_SCOPES,
    Answer,
    FakeMoomoo,
    FakeOrderBook,
    SetClock,
    no_waiting,
)

LIMITS = LiveLimits(largest_order=Decimal(500), largest_day=Decimal(800))


class AllowAll:
    def recheck(self, ticket: OrderTicket) -> RiskVerdict:  # noqa: ARG002
        return RiskVerdict(allowed=True)


class Desk:
    """One real account with a paired phone, real orders turned on, and a fake moomoo."""

    def __init__(self, database: sqlite3.Connection, now: datetime, folder: Path) -> None:
        self.database, self.clock = database, SetClock(now)
        self.moomoo = FakeMoomoo()
        self.book = FakeOrderBook(self.moomoo)
        self.store = SessionStore(folder / "moomoo.json")
        self.allow(f"{READ_SCOPES} trade:write")
        self.account = Account(name="TFSA", mode=AccountMode.LIVE, created_at=now)
        self.device = Device(id=uuid4(), name="iPhone", public_key="key", paired_at=now)
        with transaction(database):
            AccountRepository(database).add(self.account)
            DeviceRepository(database).add(self.device, "hash")
            self.set_limits(LIMITS)
        http = httpx.Client(transport=self.moomoo.transport)
        transport = MoomooTransport(http, SessionKeeper(http, self.clock, self.store), no_waiting())
        self.sender = MoomooOrders(transport, ACCOUNT_NUMBER, self.clock)
        self.executor = LiveExecutor(database, self.clock, self.sender)
        self.orders = OrderRepository(database, self.account.id)
        self.service = ExecutionService(
            database, self.clock, self.orders, AllowAll(), self.executor
        )

    def allow(self, scopes: str) -> None:
        self.store.save(
            Session(
                client_id="client",
                access_token=SecretStr("writes"),
                refresh_token=SecretStr("refresh"),
                scopes=frozenset(scopes.split()),
                access_ends_at=self.clock.now() + timedelta(days=9),
            )
        )

    def set_limits(self, limits: LiveLimits | None) -> None:
        nonce = None
        if limits is not None:
            nonce = self._used_signature(Purpose.LIVE_TRADING_ON, self.account.id)
        LiveTradingRepository(self.database).add(
            self.account.id,
            limits,
            changed_at=self.clock.now(),
            device_id=self.device.id,
            nonce=nonce,
        )

    def approve(self, **changes: Any) -> OrderTicket:
        ticket = self.draft(**changes)
        with transaction(self.database):
            ApprovalRepository(self.database).add_decision(
                TicketDecision(
                    ticket_id=ticket.id,
                    decision=Decision.APPROVE,
                    digest=ticket.digest(),
                    device_id=self.device.id,
                    nonce=self._used_signature(Purpose.ORDER_APPROVAL, ticket.id),
                    decided_at=self.clock.now(),
                )
            )
        return ticket

    def draft(self, **changes: Any) -> OrderTicket:
        now = self.clock.now()
        fields = {
            "account_id": self.account.id,
            "mode": "live",
            "symbol": "ACME",
            "side": "buy",
            "quantity": 10,
            "limit_price": "42.50",
            "created_at": now,
            "expires_at": now + timedelta(hours=1),
        }
        ticket = OrderTicket.model_validate(fields | changes)
        self.orders.add_ticket(ticket)
        return ticket

    def send(self, **changes: Any) -> Execution:
        ticket = self.approve(**changes)
        self.service.execute(ticket.id)
        return self.outcome(ticket.id)

    def outcome(self, ticket_id: UUID) -> Execution:
        found = ApprovalRepository(self.database).execution(ticket_id)
        assert found is not None
        return found

    def _used_signature(self, purpose: Purpose, subject: UUID) -> str:
        approvals, now = ApprovalRepository(self.database), self.clock.now()
        nonce = uuid4().hex
        approvals.add_challenge(
            StoredChallenge(
                nonce=nonce,
                device_id=self.device.id,
                purpose=purpose,
                subject=str(subject),
                digest="digest",
                decision="yes",
                expires_at=now,
            )
        )
        approvals.consume_challenge(nonce, "signature", now)
        return nonce


@pytest.fixture
def desk(database: sqlite3.Connection, now: datetime, tmp_path: Path) -> Desk:
    return Desk(database, now, tmp_path)


def answer(status: int = 200, **body: Any) -> Answer:
    return lambda _: httpx.Response(status, json=body)


def lost(_: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("no answer")


def test_sends_exactly_the_approved_order(desk: Desk) -> None:
    ticket = desk.approve(side="sell")
    desk.service.execute(ticket.id)
    assert desk.book.sent == [
        {
            "code": "US.ACME",
            "qty": "10",
            "price": "42.5",
            "side": "SELL",
            "order_type": "LIMIT",
            "time_in_force": "DAY",
            "session": "RTH",
            "remark": f"paper-fund {ticket.id}",
            "client_request_id": str(ticket.id),
        }
    ]
    outcome = desk.outcome(ticket.id)
    assert (outcome.status, outcome.reference) == (ExecutionStatus.SUBMITTED, "N1")


def test_a_lost_answer_is_looked_up_and_never_sent_again(desk: Desk) -> None:
    desk.book.reply = lost
    desk.send(quantity=1)  # another order of this app, which must not be mistaken for it
    ticket = desk.approve()
    desk.service.execute(ticket.id)
    assert desk.outcome(ticket.id).status is ExecutionStatus.PENDING
    desk.service.resume_pending()
    assert desk.outcome(ticket.id).reference == "N2"
    assert len(desk.book.sent) == 2


def test_an_order_that_cannot_be_found_stays_open_and_is_never_sent_again(desk: Desk) -> None:
    desk.book.reply, desk.book.keeps_orders = lost, False
    ticket = desk.approve()
    for _ in range(3):
        desk.service.execute(ticket.id)
        desk.clock.current += timedelta(days=1)  # long after it expired
    assert desk.outcome(ticket.id).status is ExecutionStatus.PENDING
    assert len(desk.book.sent) == 1


def test_a_crash_before_sending_also_counts_as_sent(desk: Desk) -> None:
    ticket = desk.approve()
    with transaction(desk.database):
        LiveSendRepository(desk.database).add(ticket.id, desk.clock.now())
    desk.service.execute(ticket.id)
    with pytest.raises(RuntimeError, match="sent before"):
        desk.executor.submit(ticket)
    assert desk.book.sent == []


@pytest.mark.parametrize(
    "reply",
    [
        answer(500, s="error", errmsg="later"),
        answer(200, s="error", errcode=-12301, errmsg="timed out"),
        answer(200, s="ok", d={}),
        answer(200, s="ok"),
        answer(302),
        answer(403),
        lambda _: httpx.Response(200, text="<html>"),
        lambda _: httpx.Response(200, json=["ok"]),
    ],
)
def test_an_unclear_answer_leaves_the_outcome_open(desk: Desk, reply: Answer) -> None:
    desk.book.reply, desk.book.keeps_orders = reply, False
    assert desk.send().status is ExecutionStatus.PENDING


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (answer(200, s="error", errcode=7, errmsg="No cash in 281756479876543"), "No cash in ["),
        (answer(439, code=-12009), "code -12009"),
        (
            answer(200, s="error", errmsg="Continue?", need_order_confirm=True, confirm_id="c"),
            "extra confirmation, which only you can give in its own app: Continue?",
        ),
        (answer(200, s="error", jump_url="https://example.com"), "extra confirmation"),
    ],
)
def test_a_clear_no_ends_the_order(desk: Desk, reply: Answer, reason: str) -> None:
    desk.book.reply, desk.book.keeps_orders = reply, False
    outcome = desk.send()
    assert outcome.status is ExecutionStatus.REJECTED
    assert reason in outcome.reasons[0]
    assert ACCOUNT_NUMBER not in outcome.reasons[0]
    assert {request.url.path.rsplit("/")[-1] for request in desk.moomoo.requests} == {
        "orders",
        "orders_history",
    }


def test_a_no_is_not_believed_when_the_order_exists(desk: Desk) -> None:
    desk.book.reply = answer(200, s="error", errmsg="busy")
    assert desk.send().reference == "N1"


def test_an_order_that_failed_at_the_broker_is_reported(desk: Desk) -> None:
    desk.book.reply = lost
    ticket = desk.approve()
    desk.service.execute(ticket.id)
    desk.book.rows[0] |= {"order_status": "FAILED", "last_err_msg": "Not allowed"}
    desk.service.resume_pending()
    assert desk.outcome(ticket.id).reasons == ("moomoo refused: Not allowed",)


def test_both_limits_hold(desk: Desk) -> None:
    assert "limit for one order is US$500.00" in desk.send(quantity=12).reasons[0]
    assert desk.send().status is ExecutionStatus.SUBMITTED
    assert "US$850.00, and your limit for a day" in desk.send().reasons[0]
    assert len(desk.book.sent) == 1
    desk.clock.current += timedelta(days=1)
    assert desk.send().status is ExecutionStatus.SUBMITTED


def test_an_order_without_a_known_outcome_counts_toward_the_day(desk: Desk) -> None:
    desk.book.reply, desk.book.keeps_orders = lost, False
    desk.send()
    desk.book.reply = None
    assert "limit for a day" in desk.send().reasons[0]


def test_a_refused_order_does_not_count_toward_the_day(desk: Desk) -> None:
    desk.book.reply, desk.book.keeps_orders = answer(200, s="error", errmsg="no"), False
    desk.send()
    desk.book.reply = None
    assert desk.send().status is ExecutionStatus.SUBMITTED


def test_nothing_is_sent_while_real_orders_are_off(desk: Desk) -> None:
    desk.set_limits(None)
    assert desk.send().reasons == ("Real orders are off for this account.",)
    assert desk.book.sent == []


def test_nothing_is_sent_without_permission_from_moomoo(desk: Desk) -> None:
    desk.allow(READ_SCOPES)
    outcome = desk.send()
    assert outcome.reasons == ("Nothing was sent, because moomoo was not allowed to send orders.",)
    with pytest.raises(NotConnectedError):
        desk.sender.place(desk.draft())
    assert desk.book.sent == []


def test_a_practice_order_cannot_reach_the_broker(desk: Desk, now: datetime) -> None:
    ticket = OrderTicket(
        account_id=desk.account.id,
        symbol="ACME",
        side=OrderSide.BUY,
        quantity=1,
        limit_price=Decimal(1),
        created_at=now,
        expires_at=now + timedelta(hours=1),
    )
    with pytest.raises(ValueError, match="practice order"):
        desk.sender.place(ticket)


@pytest.mark.parametrize("page_flag", ["", "again"])
def test_an_unfinished_list_is_not_proof_that_an_order_is_missing(
    desk: Desk, page_flag: str
) -> None:
    page = {"orders": [], "page_flag": page_flag, "completed": False}
    desk.moomoo.set("/orders_history", answer(s="ok", d=page))
    with pytest.raises(AccountDataError, match="all orders"):
        desk.sender.find(uuid4(), sent_at=desk.clock.now())


def test_the_database_sends_only_signed_orders_and_each_one_once(desk: Desk) -> None:
    """Even a mistake in the code above it cannot send more."""
    sends, now = LiveSendRepository(desk.database), desk.clock.now()
    with pytest.raises(sqlite3.IntegrityError, match="signed live order"):
        sends.add(desk.draft().id, now)
    ticket = desk.approve()
    sends.add(ticket.id, now)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        sends.add(ticket.id, now)
    desk.set_limits(None)
    with pytest.raises(sqlite3.IntegrityError, match="real orders are off"):
        sends.add(desk.approve().id, now)
