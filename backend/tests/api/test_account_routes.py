from decimal import Decimal
from http import HTTPStatus
from typing import Any
from uuid import uuid4

import pytest
from api_support import Backend
from fastapi.testclient import TestClient

from hedgefund.approvals.accounts import MOST_ACCOUNTS
from hedgefund.db.orders import OrderRepository
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID


def create(client: TestClient, name: str = "Bold ideas", cash: str = "5000") -> Any:
    return client.post("/v1/accounts", json={"name": name, "starting_cash": cash})


def test_a_new_practice_account_has_its_starting_money(
    client: TestClient, backend: Backend
) -> None:
    created = create(client)
    assert created.status_code == HTTPStatus.CREATED
    account = created.json()
    assert (account["name"], account["mode"]) == ("Bold ideas", "paper")
    names = [item["name"] for item in client.get("/v1/accounts").json()]
    assert names == ["Practice", "Bold ideas"]
    with backend() as needs:
        assert OrderRepository(needs.connection, account["id"]).cash() == Decimal(5000)
        assert OrderRepository(needs.connection, PRACTICE_ACCOUNT_ID).cash() == 0


def test_a_taken_name_opens_nothing(client: TestClient) -> None:
    refused = create(client, "PRACTICE")
    assert refused.status_code == HTTPStatus.CONFLICT
    assert refused.json()["error"]["code"] == "account_name_taken"
    assert len(client.get("/v1/accounts").json()) == 1


def test_there_is_a_most_number_of_accounts(client: TestClient) -> None:
    for number in range(MOST_ACCOUNTS - 1):
        assert create(client, f"Account {number}").is_success
    assert create(client, "One more").json()["error"]["code"] == "too_many_accounts"


@pytest.mark.parametrize(
    "body",
    [
        {"name": " ", "starting_cash": "5000"},
        {"name": "Poor", "starting_cash": "0"},
        {"name": "Cents", "starting_cash": "500.001"},
        {"name": "Endless", "starting_cash": "Infinity"},
        {"name": "Real", "starting_cash": "5000", "mode": "live"},
    ],
)
def test_bad_accounts_are_refused(client: TestClient, body: dict[str, str]) -> None:
    response = client.post("/v1/accounts", json=body)
    assert response.json()["error"]["code"] == "invalid_request"


def test_every_screen_must_name_an_account_that_exists(
    client: TestClient, anonymous: TestClient
) -> None:
    assert anonymous.get("/v1/accounts").status_code == HTTPStatus.UNAUTHORIZED
    unknown = client.get("/v1/portfolio", params={"account_id": str(uuid4())})
    assert unknown.json()["error"]["code"] == "account_not_found"
    client.params = {}  # type: ignore[assignment]
    for screen in ("today", "portfolio", "team", "trade-counts"):
        assert client.get(f"/v1/{screen}").status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def rename(client: TestClient, account_id: object, name: str) -> Any:
    return client.patch(f"/v1/accounts/{account_id}", json={"name": name})


def test_an_account_can_be_renamed(client: TestClient) -> None:
    account = create(client).json()
    renamed = rename(client, account["id"], " Long term ")
    assert renamed.is_success
    assert renamed.json() == {**account, "name": "Long term"}
    assert renamed.json() in client.get("/v1/accounts").json()


def test_only_the_capital_letters_of_a_name_can_change(client: TestClient) -> None:
    assert rename(client, PRACTICE_ACCOUNT_ID, "PRACTICE").json()["name"] == "PRACTICE"


def test_two_accounts_can_trade_names_one_at_a_time(client: TestClient) -> None:
    other = create(client, "TFSA").json()["id"]
    assert rename(client, other, "practice").json()["error"]["code"] == "account_name_taken"
    assert rename(client, PRACTICE_ACCOUNT_ID, "FHSA").is_success
    assert rename(client, other, "Practice").is_success
    assert [item["name"] for item in client.get("/v1/accounts").json()] == ["FHSA", "Practice"]


def test_an_account_that_does_not_exist_cannot_be_renamed(client: TestClient) -> None:
    refused = rename(client, uuid4(), "Anything")
    assert refused.status_code == HTTPStatus.NOT_FOUND
    assert refused.json()["error"]["code"] == "account_not_found"


@pytest.mark.parametrize("name", ["", "  ", "two\nlines", "x" * 41])
def test_a_bad_name_is_refused(client: TestClient, name: str) -> None:
    assert rename(client, PRACTICE_ACCOUNT_ID, name).status_code == 422
