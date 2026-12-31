import json
import sqlite3
from contextlib import closing
from decimal import Decimal
from http import HTTPStatus
from typing import Any

import pytest
from api_support import Backend, Phone
from fastapi.testclient import TestClient
from httpx2 import Response
from pydantic import ValidationError

from hedgefund.approvals.loosening import DIRECTIONS, LooserWhen, loosened_fields
from hedgefund.approvals.preferences import PreferencesContent
from hedgefund.db.connection import connect
from hedgefund.db.preferences import PreferencesRepository
from hedgefund.domain.portfolio import Preferences, RiskLimits

URL = "/v1/preferences"


def edited(client: TestClient, changes: dict[str, Any]) -> dict[str, Any]:
    """Current preferences with some values replaced. Dots reach into limits."""
    preferences = dict(client.get(URL).json())
    for name, value in changes.items():
        target, _, field = name.rpartition(".")
        (preferences[target] if target else preferences)[field] = value
    return preferences


def put(client: TestClient, preferences: Any, answer: dict[str, str] | None = None) -> Response:
    return client.put(URL, json={"preferences": preferences, "answer": answer})


LOOSER = [
    {"horizon_years": 11},
    {"excluded_symbols": []},
    {"excluded_symbols": ["OTHER"]},
    {"excluded_sectors": ["energy"]},
    {"limits.max_pick_sleeve": "0.11"},
    {"limits.max_position": "0.0500000001"},
    {"limits.max_sector": "1"},
    {"limits.min_order_value": "399.99"},
    {"limits.warn_trades_per_week": 4},
    {"limits.max_trades_per_week": 6},
    {"limits.max_trades_per_year": 25},
    {"limits.warn_sell_within_days": 89},
    {"limits.max_position": "0.01", "limits.max_sector": "0.2"},  # one tighter, one looser
]
TIGHTER = [
    {"horizon_years": 9},
    {"excluded_symbols": ["ACME", "OTHER"]},
    {"excluded_sectors": ["energy", "tobacco", "Énergie"]},
    {"limits.max_pick_sleeve": "0.09"},
    {"limits.min_order_value": "500"},
    {"limits.max_trades_per_year": 0},
    {"limits.warn_sell_within_days": 91},
    {"limits.max_position": "0.050"},  # the same number
]


@pytest.fixture
def excluding(client: TestClient) -> TestClient:
    changes = {"excluded_symbols": ["ACME"], "excluded_sectors": ["tobacco", "energy"]}
    assert put(client, edited(client, changes)).status_code == HTTPStatus.OK
    return client


@pytest.mark.parametrize("changes", TIGHTER)
def test_allowing_less_risk_needs_no_signature(
    excluding: TestClient, changes: dict[str, Any]
) -> None:
    response = put(excluding, edited(excluding, changes))
    assert response.status_code == HTTPStatus.OK, response.text
    assert excluding.get(URL).json() == response.json()


@pytest.mark.parametrize("changes", LOOSER)
def test_allowing_more_risk_needs_a_signature(
    excluding: TestClient, phone: Phone, changes: dict[str, Any]
) -> None:
    before = excluding.get(URL).json()
    proposed = edited(excluding, changes)
    refused = put(excluding, proposed)
    assert refused.status_code == HTTPStatus.FORBIDDEN
    assert refused.json()["error"]["code"] == "signature_required"
    assert excluding.get(URL).json() == before

    asked = excluding.post(f"{URL}/challenge", json={"preferences": proposed}).json()
    assert asked["loosens"]
    accepted = put(excluding, asked["preferences"], phone.answer(asked))
    assert accepted.json() == asked["preferences"] != before


def test_signature_covers_the_exact_values(client: TestClient, phone: Phone) -> None:
    proposed = edited(client, {"limits.max_position": "0.06"})
    asked = client.post(f"{URL}/challenge", json={"preferences": proposed}).json()
    answer = phone.answer(asked)
    swapped = put(client, edited(client, {"limits.max_position": "0.9"}), answer)
    assert swapped.json()["error"]["code"] == "challenge_mismatch"
    forged = put(client, proposed, Phone().answer(asked))
    assert forged.json()["error"]["code"] == "signature_invalid"
    assert put(client, proposed, answer).status_code == HTTPStatus.OK
    put(client, edited(client, {"limits.max_position": "0.01"}))
    replayed = put(client, proposed, answer)
    assert replayed.json()["error"]["code"] == "challenge_used"
    assert client.get(URL).json()["limits"]["max_position"] == "0.01"


@pytest.mark.parametrize(
    "changes",
    [
        {"horizon_years": 81},
        {"limits.max_position": "1.1"},
        {"limits.max_position": "NaN"},
        {"limits.max_trades_per_week": 1},  # below the weekly warning
        {"limits.mode": "live"},
        {"mode": "live"},
        {"excluded_symbols": ["not a symbol"]},
    ],
)
def test_invalid_preferences_are_rejected(client: TestClient, changes: dict[str, Any]) -> None:
    response = put(client, edited(client, changes))
    assert response.json()["error"]["code"] == "invalid_request"


@pytest.mark.parametrize("path", ["horizon_years", "excluded_symbols", "limits.max_position"])
def test_nothing_may_be_left_out(client: TestClient, path: str) -> None:
    preferences = client.get(URL).json()
    target, _, field = path.rpartition(".")
    del (preferences[target] if target else preferences)[field]
    response = put(client, preferences)
    assert response.json()["error"]["code"] == "invalid_request"
    assert field in response.text


def test_changes_are_kept_and_logged(client: TestClient, backend: Backend) -> None:
    put(client, edited(client, {"horizon_years": 5, "limits.max_sector": "0.05"}))
    put(client, client.get(URL).json())  # nothing changed, so nothing is recorded
    with closing(connect(backend.path)) as connection:
        entry = connection.execute("SELECT * FROM activity ORDER BY id DESC").fetchone()
        assert entry["kind"] == "preferences_changed"
        assert json.loads(entry["details"]) == ["horizon_years", "limits.max_sector"]
        assert connection.execute("SELECT count(*) FROM preferences").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            connection.execute("UPDATE preferences SET body = '{}'")


def test_unreadable_preferences_never_become_the_defaults(
    client: TestClient, backend: Backend
) -> None:
    put(client, edited(client, {"horizon_years": 5}))
    with closing(connect(backend.path)) as connection:
        connection.execute(
            "INSERT INTO preferences (body, changed_at, device_id)"
            " SELECT '{\"unknown\": 1}', changed_at, device_id FROM preferences"
        )
        with pytest.raises(ValidationError):
            PreferencesRepository(connection).current()
    assert client.get(URL).status_code == HTTPStatus.INTERNAL_SERVER_ERROR


def test_a_setting_without_a_direction_counts_as_looser() -> None:
    class FutureLimits(RiskLimits):
        max_leverage: Decimal = Decimal(1)

    before, lower = FutureLimits(), FutureLimits(max_leverage=Decimal(0))
    assert loosened_fields(before, lower) == ("max_leverage",)
    assert loosened_fields(before, before) == ()
    known = {"max_leverage": LooserWhen.HIGHER}
    assert loosened_fields(before, lower, known) == ()


def test_directions_and_signed_content_name_real_settings() -> None:
    names = set(Preferences.model_fields) - {"limits"}
    assert set(DIRECTIONS) <= names | {f"limits.{name}" for name in RiskLimits.model_fields}
    assert set(PreferencesContent.model_fields) == set(Preferences.model_fields)
