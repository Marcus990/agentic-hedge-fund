"""Real orders from the sign-in to what the phone shows, against a fake moomoo.

Nothing here can reach the real one: every request goes to `FakeMoomoo`.
"""

from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from api_support import PRACTICE, FakeClock, Phone
from fastapi.testclient import TestClient

from hedgefund.api.app import create_app
from hedgefund.broker.moomoo_session import READING, TRADING
from hedgefund.config import Settings
from hedgefund.pipeline.cli import main
from hedgefund.pipeline.moomoo import MoomooConnection
from hedgefund.pipeline.service import api_dependencies
from moomoo_support import (
    READ_SCOPES,
    FakeMoomoo,
    FakeOrderBook,
    Owner,
    no_waiting,
)

LIMITS = {"largest_order": "300", "largest_day": "400"}


class RealAccount:
    """A paired phone and a connected account. Real orders are still off."""

    def __init__(self, folder: Path, clock: FakeClock) -> None:
        self.clock = clock
        self.moomoo = FakeMoomoo()
        self.book = FakeOrderBook(self.moomoo)
        self.phone = Phone()
        settings = Settings(
            _env_file=None,
            database_path=folder / "fund.db",
            moomoo_session_path=folder / "moomoo.json",
        )
        self.connection = MoomooConnection(
            settings, clock, transport=self.moomoo.transport, limiter=no_waiting()
        )
        main(["deposit", "10000"], settings, clock)
        self.provider = api_dependencies(settings, clock, self.connection)
        with self.provider() as needs:
            code = needs.pairing.create_code().code
            key = self.phone.public_key
            token = needs.pairing.pair(code=code, name="Phone", public_key=key).token
        self.client = TestClient(
            create_app(self.provider), headers={"Authorization": f"Bearer {token}"}
        )
        self.sign_in(allow_orders=True)
        body = {"name": "TFSA", "ending": "6543"}
        self.id = self.client.post("/v1/accounts/moomoo", json=body).json()["id"]
        self.params = {"account_id": self.id}

    def sign_in(self, *, allow_orders: bool) -> None:
        self.moomoo.scope = f"{READ_SCOPES} trade:write" if allow_orders else READ_SCOPES
        owner = Owner()
        wanted = TRADING if allow_orders else READING
        self.connection.sign_in(owner.show, owner.answer, wanted)

    def turn_on(self, limits: dict[str, str] = LIMITS) -> None:
        path = f"/v1/accounts/{self.id}/live-trading/on"
        challenge = self.client.post(f"{path}/challenge", json={"limits": limits}).json()
        body = {"limits": limits, "answer": self.phone.answer(challenge)}
        assert self.client.post(path, json=body).status_code == 200

    def sell(self, quantity: int = 4) -> httpx.Response:
        return self.client.post(
            "/v1/positions/ACME/sell", params=self.params, json={"quantity": quantity}
        )

    def drafted(self, quantity: int = 4) -> str:
        return str(self.sell(quantity).json()["ticket"]["order"]["id"])

    def approve(self, ticket: str) -> Any:
        challenge = self.client.post(f"/v1/tickets/{ticket}/challenge").json()
        answer = self.phone.answer(challenge)
        return self.client.post(f"/v1/tickets/{ticket}/approve", json=answer).json()

    def ticket(self, ticket: str) -> Any:
        return self.client.get(f"/v1/tickets/{ticket}").json()

    def today(self) -> Any:
        return self.client.get("/v1/today", params=self.params).json()["ideas"]

    def recover(self) -> None:
        with self.provider() as needs:
            needs.executions.resume_pending()

    def lose_the_answer(self) -> None:
        """moomoo keeps the next order, but the Mac never hears back."""

        def lost(_: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("no answer")

        self.book.reply, self.book.is_visible = lost, False


@pytest.fixture
def real(tmp_path: Path, clock: FakeClock) -> RealAccount:
    return RealAccount(tmp_path, clock)


def test_a_signed_sale_reaches_moomoo_and_its_result_is_shown(real: RealAccount) -> None:
    real.turn_on()
    portfolio = real.client.get("/v1/portfolio", params=real.params).json()
    assert portfolio["can_sell"] is True
    assert portfolio["holdings"][0]["sellable_shares"] == 10

    sale = real.sell().json()["ticket"]
    order = sale["order"]
    assert (sale["state"], order["mode"], order["account_id"]) == (
        "awaiting_decision",
        "live",
        real.id,
    )
    assert order["limit_price"] == "49.5"  # 1% below moomoo's price
    assert real.book.sent == []

    assert real.approve(order["id"])["state"] == "submitted"
    (sent,) = real.book.sent
    assert (sent["code"], sent["side"], sent["qty"], sent["price"]) == (
        "US.ACME",
        "SELL",
        "4",
        "49.5",
    )
    assert (sent["order_type"], sent["time_in_force"], sent["session"]) == ("LIMIT", "DAY", "RTH")

    assert real.ticket(order["id"])["progress"]["state"] == "working"
    real.book.fill("3", "49.9", "FILLED_PART")
    assert real.today()[0]["ticket"]["progress"]["state"] == "partly_filled"
    real.book.fill("4", "49.8")
    assert real.ticket(order["id"])["progress"] == {
        "state": "filled",
        "filled_quantity": "4",
        "average_price": "49.8",
        "problem": "",
    }
    counts = real.client.get("/v1/trade-counts", params=real.params).json()
    assert counts == {"last_7_days": 1, "last_365_days": 1}
    practice = real.client.get("/v1/portfolio", params=PRACTICE).json()
    assert practice["total_value"] == "10000"
    assert len(real.book.sent) == 1


def test_connecting_alone_allows_no_order(real: RealAccount) -> None:
    assert real.sell().json()["error"]["code"] == "account_is_read_only"
    assert real.client.get("/v1/portfolio", params=real.params).json()["can_sell"] is False


def test_limits_alone_do_nothing_without_permission_at_moomoo(real: RealAccount) -> None:
    real.turn_on()
    ticket = real.drafted()
    real.sign_in(allow_orders=False)
    path = f"/v1/accounts/{real.id}/live-trading"
    assert real.client.get(path).json()["allowed_by_broker"] is False
    assert real.sell().json()["error"]["code"] == "account_is_read_only"
    shown = real.approve(ticket)
    assert shown["state"] == "rejected"
    assert "not allowed to send orders" in shown["reasons"][0]
    assert real.book.sent == []


@pytest.mark.parametrize("stop", ["off", "kill-switch"])
def test_stopping_works_at_once_even_for_a_prepared_order(real: RealAccount, stop: str) -> None:
    real.turn_on()
    ticket = real.drafted()
    challenge = real.client.post(f"/v1/tickets/{ticket}/challenge").json()
    if stop == "off":
        real.client.post(f"/v1/accounts/{real.id}/live-trading/off")
    else:
        assert real.client.post("/v1/kill-switch/on").is_success
    real.client.post(f"/v1/tickets/{ticket}/approve", json=real.phone.answer(challenge))
    real.recover()
    assert real.book.sent == []


def test_a_signature_from_another_phone_sends_nothing(real: RealAccount) -> None:
    real.turn_on()
    real.phone, paired = Phone(), real.phone
    ticket = real.drafted()
    assert real.approve(ticket)["error"]["code"] == "signature_invalid"
    real.phone = paired
    assert real.book.sent == []


def test_an_order_above_the_limit_is_not_even_prepared(real: RealAccount) -> None:
    real.turn_on()
    assert real.sell(7).json()["error"]["code"] == "order_above_limit"
    assert real.today() == []


def test_the_limit_for_a_day_holds_across_orders(real: RealAccount) -> None:
    real.turn_on()
    assert real.approve(real.drafted(5))["state"] == "submitted"
    second = real.approve(real.drafted(5))
    assert second["state"] == "rejected"
    assert "your limit for a day" in second["reasons"][0]
    assert len(real.book.sent) == 1


def test_a_lost_answer_tells_the_owner_to_check_and_never_sends_again(real: RealAccount) -> None:
    real.turn_on()
    ticket = real.drafted()
    real.lose_the_answer()
    assert real.approve(ticket)["state"] == "check_broker"
    for _ in range(3):
        real.clock.advance(minutes=2)
        real.recover()
    assert real.ticket(ticket)["state"] == "check_broker"
    assert real.sell().json()["error"]["code"] == "sale_in_progress"
    assert len(real.book.sent) == 1

    real.book.is_visible = True
    real.recover()
    assert real.ticket(ticket)["state"] == "submitted"
    assert len(real.book.sent) == 1


def test_the_search_for_a_lost_order_ends(real: RealAccount) -> None:
    real.turn_on()
    ticket = real.drafted()
    real.lose_the_answer()
    real.approve(ticket)
    real.clock.advance(days=8)
    asked = len(real.moomoo.requests)
    real.recover()
    assert len(real.moomoo.requests) == asked
    assert real.ticket(ticket)["state"] == "check_broker"


def test_an_order_that_cannot_go_out_soon_never_does(real: RealAccount) -> None:
    real.turn_on()
    ticket = real.drafted()
    (funds,) = [path for path in real.moomoo.answers if path.endswith("/funds")]
    working = real.moomoo.answers[funds]
    real.moomoo.answers[funds] = lambda _: httpx.Response(502)
    assert real.approve(ticket)["state"] == "approved"
    real.clock.advance(minutes=6)
    real.moomoo.answers[funds] = working
    real.recover()
    shown = real.ticket(ticket)
    assert shown["state"] == "rejected"
    assert "Nothing was sent" in shown["reasons"][0]
    assert real.book.sent == []


def test_a_question_from_moomoo_is_shown_and_never_answered(real: RealAccount) -> None:
    real.turn_on()
    ticket = real.drafted()
    real.book.keeps_orders = False
    real.book.reply = lambda _: httpx.Response(
        200, json={"s": "error", "errcode": -1, "errmsg": "Please confirm this order"}
    )
    shown = real.approve(ticket)
    assert shown["state"] == "rejected"
    assert "Please confirm this order" in shown["reasons"][0]
    assert len(real.book.sent) == 1


def test_screens_still_work_while_moomoo_hides_its_orders(real: RealAccount) -> None:
    real.turn_on()
    ticket = real.drafted()
    real.approve(ticket)
    (orders,) = [path for path in real.moomoo.answers if path.endswith("/orders")]
    real.moomoo.answers[orders] = lambda _: httpx.Response(502)
    shown = real.ticket(ticket)
    assert (shown["state"], shown["progress"]) == ("submitted", None)
    assert real.client.get("/v1/portfolio", params=real.params).status_code == 200


def test_an_old_price_stops_a_sale(real: RealAccount) -> None:
    real.turn_on()
    real.moomoo.priced_at -= timedelta(days=5)
    assert real.sell().json()["error"]["code"] == "price_unavailable"
