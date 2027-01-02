"""A real account, from the sign-in to the screen, against a stand-in for moomoo."""

from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import pytest
from api_support import PRACTICE, FakeClock, Phone
from fastapi.testclient import TestClient

from agent_factories import make_pitch
from hedgefund.api.app import create_app
from hedgefund.config import Settings
from hedgefund.db.connection import connect as open_database
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.records import ResearchRun
from hedgefund.pipeline.cli import main
from hedgefund.pipeline.moomoo import MoomooConnection
from hedgefund.pipeline.service import api_dependencies
from moomoo_support import (
    ACCOUNT_NUMBER,
    ACCOUNT_ROW,
    POSITION,
    FakeMoomoo,
    FakeOrderBook,
    Owner,
    funds_in,
    no_waiting,
    ok,
)

LIVE = {"name": "TFSA", "ending": "6543"}


@pytest.fixture
def moomoo() -> FakeMoomoo:
    moomoo = FakeMoomoo()
    FakeOrderBook(moomoo)
    return moomoo


@pytest.fixture
def connection(tmp_path: Path, clock: FakeClock, moomoo: FakeMoomoo) -> MoomooConnection:
    settings = Settings(_env_file=None, moomoo_session_path=tmp_path / "moomoo.json")
    return MoomooConnection(settings, clock, transport=moomoo.transport, limiter=no_waiting())


@pytest.fixture
def phone_client(tmp_path: Path, clock: FakeClock, connection: MoomooConnection) -> TestClient:
    settings = Settings(_env_file=None, database_path=tmp_path / "fund.db")
    main(["deposit", "10000"], settings, clock)
    provider = api_dependencies(settings, clock, connection)
    with provider() as needs:
        code = needs.pairing.create_code().code
        token = needs.pairing.pair(code=code, name="Phone", public_key=Phone().public_key).token
    return TestClient(create_app(provider), headers={"Authorization": f"Bearer {token}"})


@pytest.fixture
def signed_in(phone_client: TestClient, connection: MoomooConnection) -> TestClient:
    owner = Owner()
    connection.sign_in(owner.show, owner.answer)
    return phone_client


def connect(client: TestClient, **changes: str) -> Any:
    return client.post("/v1/accounts/moomoo", json=LIVE | changes)


def test_a_real_account_shows_what_moomoo_holds(signed_in: TestClient, moomoo: FakeMoomoo) -> None:
    canadian = POSITION | {"code": "CA.SHOP", "currency": "CAD", "stock_name": "Shopify"}
    moomoo.set("/positions", ok([POSITION, canadian]))
    moomoo.set("/funds", funds_in({"USD": "2500.25", "CAD": "3125.3125"}))
    created = connect(signed_in)
    assert created.status_code == 201
    account = created.json()
    assert (account["name"], account["mode"]) == ("TFSA", "live")
    shown = signed_in.get("/v1/portfolio", params={"account_id": account["id"]}).json()
    assert (shown["cash"], shown["total_value"]) == ("1200.5", "2500.25")
    assert shown["unrealized_gain"] == "180"  # US$100, and CA$100 at 0.8
    assert [item["symbol"] for item in shown["holdings"]] == ["ACME"]
    assert shown["other_holdings"] == [
        {
            "name": "Shopify",
            "code": "CA.SHOP",
            "symbol": "SHOP",
            "kind": "stock",
            "quantity": "10",
            "currency": "CAD",
            "average_cost": "40",
            "market_price": "50",
            "market_value": "500",
            "unrealized_gain": "100",
            "us_dollar_value": "400",
            "weight": "0.16",
            "tracks": None,
            "checkup": None,
        }
    ]
    assert shown["can_sell"] is False
    practice = signed_in.get("/v1/portfolio", params=PRACTICE).json()
    assert (practice["total_value"], practice["can_sell"]) == ("10000", True)
    for screen in ("today", "team", "trade-counts"):
        answer = signed_in.get(f"/v1/{screen}", params={"account_id": account["id"]})
        assert answer.status_code == 200


def test_nothing_can_be_sold_or_closed_in_it(signed_in: TestClient) -> None:
    params = {"account_id": connect(signed_in).json()["id"]}
    sale = signed_in.post("/v1/positions/ACME/sell", params=params, json={"quantity": 1})
    closing = signed_in.post(
        "/v1/positions/ACME/close/challenge", params=params, json={"price_per_share": "1"}
    )
    for answer in (sale, closing):
        assert answer.status_code == 409
        assert answer.json()["error"]["code"] == "account_is_read_only"


def test_lists_accounts_without_their_numbers(signed_in: TestClient) -> None:
    path = "/v1/accounts/moomoo"
    (before,) = signed_in.get(path).json()
    connect(signed_in)
    response = signed_in.get(path)
    (after,) = response.json()
    assert before == {
        "name": "My account",
        "ending": "6543",
        "is_cash": True,
        "connected_as": None,
    }
    assert after["connected_as"] == "TFSA"
    everything = response.text + signed_in.get("/v1/accounts").text
    assert ACCOUNT_NUMBER not in everything


def test_an_account_is_connected_only_once(signed_in: TestClient) -> None:
    connect(signed_in)
    codes = [
        connect(signed_in, **changes).json()["error"]["code"]
        for changes in ({"name": "Again"}, {"ending": "0000"}, {"ending": "12345"})
    ]
    assert codes == ["broker_account_taken", "broker_account_not_found", "invalid_request"]
    assert len(signed_in.get("/v1/accounts").json()) == 2


def test_two_accounts_that_look_the_same_are_never_guessed(
    signed_in: TestClient, moomoo: FakeMoomoo
) -> None:
    twin = ACCOUNT_ROW | {"account_id_str": "9996543"}
    moomoo.set("/authorized_trd_accs", ok({"accounts": [ACCOUNT_ROW, twin]}))
    assert connect(signed_in).json()["error"]["code"] == "broker_account_not_found"


def test_says_what_is_wrong_with_the_connection(
    phone_client: TestClient, connection: MoomooConnection, moomoo: FakeMoomoo
) -> None:
    missing = phone_client.get("/v1/accounts/moomoo")
    assert missing.status_code == 503
    assert missing.json()["error"]["code"] == "broker_not_connected"
    owner = Owner()
    connection.sign_in(owner.show, owner.answer)
    account = connect(phone_client).json()["id"]
    moomoo.set("/funds", lambda _: httpx.Response(502))
    broken = phone_client.get("/v1/portfolio", params={"account_id": account})
    assert broken.json()["error"]["code"] == "broker_unavailable"
    assert phone_client.get("/v1/portfolio", params=PRACTICE).status_code == 200


def test_ideas_say_that_real_orders_are_off(
    signed_in: TestClient, clock: FakeClock, tmp_path: Path
) -> None:
    params = {"account_id": connect(signed_in).json()["id"]}
    clock.advance(minutes=1)
    with closing(open_database(tmp_path / "fund.db")) as database:
        research = ResearchRepository(database)
        run = ResearchRun(started_at=clock.now(), cutoff=clock.now())
        research.add_run(run)
        research.add_pitch(run.id, make_pitch(clock.now()))
    (idea,) = signed_in.get("/v1/today", params=params).json()["ideas"]
    assert idea["ticket"] is None
    assert idea["blocked_because"] == ["Real orders are off for this account."]
