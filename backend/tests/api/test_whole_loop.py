"""From collected data to a filled paper order, through the real service.

Only the network, the models and the phone's hardware are fake.
"""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from api_support import PRACTICE, FakeClock, Phone
from fastapi.testclient import TestClient

from hedgefund.api.app import create_app
from hedgefund.config import Settings
from hedgefund.db.connection import connect
from hedgefund.db.dividends import Dividend
from hedgefund.db.migrate import migrate
from hedgefund.db.prices import PriceBar, PriceRepository
from hedgefund.pipeline.cli import main
from hedgefund.pipeline.service import api_dependencies
from pipeline_support import DailyHarness


@dataclass
class PairedPhone:
    phone: Phone
    api: TestClient
    headers: dict[str, str]
    device_id: str

    def get(self, path: str) -> Any:
        response = self.api.get(f"/v1{path}", headers=self.headers)
        assert response.status_code == HTTPStatus.OK
        return response.json()

    def post(self, path: str, body: object = None) -> Any:
        return self.api.post(f"/v1{path}", headers=self.headers, json=body)

    def approve(self, ticket_id: str) -> Any:
        challenge = self.post(f"/tickets/{ticket_id}/challenge").json()
        return self.post(f"/tickets/{ticket_id}/approve", self.phone.answer(challenge))


class Fund:
    """One database that already holds a finished daily run."""

    def __init__(self, path: Path, clock: FakeClock, capsys: pytest.CaptureFixture[str]) -> None:
        self.settings = Settings(_env_file=None, database_path=path)
        self.clock = clock
        self._capsys = capsys
        with closing(connect(path)) as connection:
            migrate(connection)
            harness = DailyHarness(connection, clock.now())
            harness.deposit()
            harness.run()
        app = create_app(api_dependencies(self.settings, clock))
        self.api = TestClient(app)
        self.api.params = PRACTICE  # type: ignore[assignment]

    def pair(self) -> PairedPhone:
        self._capsys.readouterr()
        main(["pair"], self.settings, self.clock)
        code = self._capsys.readouterr().out.split("Pairing code: ")[1].split()[0]
        phone = Phone()
        body = {"code": code, "device_name": "Phone", "public_key": phone.public_key}
        paired = self.api.post("/v1/pairing", json=body).json()
        headers = {"Authorization": f"Bearer {paired['token']}"}
        return PairedPhone(phone, self.api, headers, paired["device_id"])


@pytest.fixture
def fund(tmp_path: Path, now: datetime, capsys: pytest.CaptureFixture[str]) -> Fund:
    return Fund(tmp_path / "fund.db", FakeClock(now), capsys)


def test_an_idea_is_read_approved_and_held(fund: Fund) -> None:
    owner = fund.pair()
    [idea] = owner.get("/today")["ideas"]
    ticket_id = idea["ticket"]["order"]["id"]
    assert idea["ticket"]["state"] == "awaiting_decision"
    research = owner.get(f"/pitches/{idea['pitch']['id']}")
    assert len(research["scorecards"]) == 2
    assert research["skeptic_memo"] is not None
    cited = {fact for item in research["pitch"]["evidence"] for fact in item["fact_ids"]}
    assert cited <= {source["fact_id"] for source in research["sources"]}
    assert research["blocked_because"] == []
    assert owner.get("/portfolio")["holdings"] == []

    assert owner.approve(ticket_id).json()["state"] == "submitted"
    [holding] = owner.get("/portfolio")["holdings"]
    assert (holding["symbol"], holding["quantity"]) == ("ACME", "49")
    assert owner.get("/trade-counts") == {"last_7_days": 1, "last_365_days": 1}
    assert owner.get("/activity")["items"]

    again = owner.post(f"/tickets/{ticket_id}/challenge")
    assert again.status_code == HTTPStatus.CONFLICT
    assert owner.get("/trade-counts")["last_7_days"] == 1


def test_only_the_paired_key_can_approve(fund: Fund) -> None:
    """A stolen token shows data, but its thief does not have the key."""
    owner, other = fund.pair(), fund.pair()
    ticket_id = owner.get("/today")["ideas"][0]["ticket"]["order"]["id"]
    approve = f"/tickets/{ticket_id}/approve"

    challenge = owner.post(f"/tickets/{ticket_id}/challenge").json()
    thief = owner.post(approve, Phone().answer(challenge))
    borrowed = other.post(approve, other.phone.answer(challenge))
    unsigned = owner.post(approve, {"nonce": challenge["nonce"], "signature": "A" * 86})
    for response in (thief, borrowed, unsigned):
        assert response.is_client_error
    assert owner.get(f"/tickets/{ticket_id}")["state"] == "awaiting_decision"
    assert owner.get("/portfolio")["holdings"] == []


def test_a_revoked_phone_and_a_closed_market_stop_approval(fund: Fund) -> None:
    owner, lost = fund.pair(), fund.pair()
    ticket_id = owner.get("/today")["ideas"][0]["ticket"]["order"]["id"]
    main(["revoke", lost.device_id], fund.settings, fund.clock)
    assert lost.post(f"/tickets/{ticket_id}/challenge").status_code == HTTPStatus.UNAUTHORIZED

    challenge = owner.post(f"/tickets/{ticket_id}/challenge").json()
    fund.clock.advance(hours=7)
    late = owner.post(f"/tickets/{ticket_id}/approve", owner.phone.answer(challenge))
    assert late.is_client_error
    assert owner.get(f"/tickets/{ticket_id}")["state"] == "expired"


def test_the_kill_switch_stops_an_order_that_was_ready_to_sign(fund: Fund) -> None:
    owner = fund.pair()
    ticket_id = owner.get("/today")["ideas"][0]["ticket"]["order"]["id"]
    challenge = owner.post(f"/tickets/{ticket_id}/challenge").json()
    assert owner.post("/kill-switch/on").is_success
    stopped = owner.post(f"/tickets/{ticket_id}/approve", owner.phone.answer(challenge))
    assert stopped.status_code == HTTPStatus.CONFLICT
    assert owner.get("/portfolio")["holdings"] == []


def test_a_holding_is_sold_only_after_approval(fund: Fund) -> None:
    owner = fund.pair()
    owner.approve(owner.get("/today")["ideas"][0]["ticket"]["order"]["id"])
    cash = Decimal(owner.get("/portfolio")["cash"])

    sale = owner.post("/positions/ACME/sell", {"quantity": 9}).json()
    order = sale["ticket"]["order"]
    assert (order["side"], order["quantity"], order["limit_price"]) == ("sell", 9, "19.8")
    assert "The latest purchase was within the last 90 days." in sale["warnings"]
    assert order["id"] in {
        idea["ticket"]["order"]["id"] for idea in owner.get("/today")["ideas"] if idea["ticket"]
    }
    assert owner.get("/portfolio")["holdings"][0]["quantity"] == "49"

    assert owner.approve(order["id"]).json()["state"] == "submitted"
    account = owner.get("/portfolio")
    assert account["holdings"][0]["quantity"] == "40"
    assert cash + 170 < Decimal(account["cash"]) < cash + 180  # 9 x 20 dollars, less fees
    assert owner.post("/positions/ACME/sell", {"quantity": 41}).status_code == HTTPStatus.CONFLICT

    rest = owner.post("/positions/ACME/sell", {"quantity": 40}).json()
    owner.approve(rest["ticket"]["order"]["id"])
    assert owner.get("/portfolio")["holdings"] == []
    assert owner.get("/trade-counts")["last_7_days"] == 3


def test_a_company_that_was_bought_out_leaves_the_account(fund: Fund) -> None:
    owner = fund.pair()
    owner.approve(owner.get("/today")["ideas"][0]["ticket"]["order"]["id"])
    [holding] = owner.get("/portfolio")["holdings"]
    assert holding["stopped_trading"] is False
    path, paid = "/positions/ACME/close", {"price_per_share": "100"}
    assert owner.post(f"{path}/challenge", paid).json()["error"]["code"] == "position_still_trades"

    with closing(connect(fund.settings.database_path)) as connection:
        prices = PriceRepository(connection)
        newest = prices.latest_open_day()
        assert newest is not None
        fund.clock.advance(days=8)
        one = Decimal(1)
        other = PriceBar("OTHR", one, one, one, one, one)
        prices.record_open_day(newest + timedelta(days=7), [other], fund.clock.now())
    cash = Decimal(owner.get("/portfolio")["cash"])
    assert owner.get("/portfolio")["holdings"][0]["stopped_trading"] is True
    answer = owner.phone.answer(owner.post(f"{path}/challenge", paid).json())
    assert owner.post(path, {**paid, "answer": answer}).is_success

    account = owner.get("/portfolio")
    assert (account["holdings"], Decimal(account["cash"])) == ([], cash + 4900)
    assert owner.get("/trade-counts")["last_7_days"] == 0
    assert owner.get("/trade-counts")["last_365_days"] == 1  # the purchase alone


def test_three_months_later_the_dividend_and_the_results_are_there(fund: Fund) -> None:
    owner = fund.pair()
    owner.approve(owner.get("/today")["ideas"][0]["ticket"]["order"]["id"])
    cash = Decimal(owner.get("/portfolio")["cash"])
    assert all(record["finished_ideas"] == 0 for record in owner.get("/team")["track_records"])

    started = fund.clock.now()
    fund.clock.advance(days=100)
    ex_date = started.date() + timedelta(days=30)
    with closing(connect(fund.settings.database_path)) as connection:
        harness = DailyHarness(connection, fund.clock.now())
        harness.market.prices[fund.settings.index_symbol] = Decimal(500)
        harness.market.dividends = (
            Dividend(id="d", symbol="ACME", ex_date=ex_date, pay_date=ex_date, amount=Decimal(1)),
        )
        harness.run()

    assert Decimal(owner.get("/portfolio")["cash"]) == cash + Decimal("41.65")  # 49 x 85 cents
    assert "dividend_paid" in {item["kind"] for item in owner.get("/activity")["items"]}
    team = owner.get("/team")
    approved = next(r for r in team["track_records"] if r["name"] == "Ideas you approved")
    assert approved["finished_ideas"] == 1
    liked = {r["agent"]: r["liked"] for r in team["agent_records"]}
    # The price stood still, so the result is the dividend: 85 cents on 20 dollars.
    assert Decimal(liked["fundamentals"]["average_return"]) == Decimal("0.0425")
    assert Decimal(liked["fundamentals"]["index_return"]) == 0
    assert liked["trend_scout"]["finished_ideas"] == 0
