import logging
from collections.abc import Iterator
from contextlib import contextmanager
from http import HTTPStatus
from typing import Any

import pytest
from api_support import Backend
from fastapi.testclient import TestClient

from hedgefund.api.app import create_app
from hedgefund.api.dependencies import Dependencies
from hedgefund.api.errors import REFUSALS
from hedgefund.api.server import server_config
from hedgefund.approvals.refusals import Refusal

PUBLIC = {("get", "/v1/health"), ("post", "/v1/pairing")}
UNKNOWN_ID = "00000000-0000-0000-0000-000000000000"


def test_every_other_route_needs_a_token(anonymous: TestClient, backend: Backend) -> None:
    paths = create_app(backend).openapi()["paths"]
    routes = {(method, path) for path, methods in paths.items() for method in methods}
    assert routes > PUBLIC
    for method, path in routes - PUBLIC:
        url = path
        while "{" in url:
            url = url[: url.index("{")] + UNKNOWN_ID + url[url.index("}") + 1 :]
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic YTpi"}):
            response = anonymous.request(method, url, headers=headers)
            assert response.status_code == HTTPStatus.UNAUTHORIZED, (method, path)
            assert response.json()["error"]["code"] == "unauthorized"
            assert response.headers["WWW-Authenticate"] == "Bearer"


def test_health_reveals_nothing_else(anonymous: TestClient) -> None:
    assert anonymous.get("/v1/health").json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("GET", "/v1/health", 200),
        ("GET", "/v1/devices", 401),
        ("GET", "/docs", 404),
        ("GET", "/openapi.json", 404),
        ("PUT", "/v1/health", 405),
        ("POST", "/v1/pairing", 422),
    ],
)
def test_no_response_may_be_cached_or_read_by_other_sites(
    anonymous: TestClient, method: str, path: str, status: int
) -> None:
    response = anonymous.request(method, path, headers={"Origin": "https://evil.example"})
    assert response.status_code == status
    assert response.headers["Cache-Control"] == "no-store"
    assert "Access-Control-Allow-Origin" not in response.headers
    assert (status == 200) != ("error" in response.json())


def test_unexpected_failure_hides_its_details(caplog: pytest.LogCaptureFixture) -> None:
    @contextmanager
    def broken() -> Iterator[Dependencies]:
        raise RuntimeError("private detail")
        yield

    client = TestClient(create_app(broken), raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR, logger="hedgefund"):
        response = client.get("/v1/devices")
    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert response.json()["error"]["code"] == "internal_error"
    assert response.headers["Cache-Control"] == "no-store"
    assert "private detail" not in response.text + caplog.text


def test_every_refusal_has_a_response() -> None:
    assert set(REFUSALS) == set(Refusal)


def test_server_listens_on_this_mac_only_by_default(backend: Backend) -> None:
    assert server_config(create_app(backend)).host == "127.0.0.1"


def test_no_request_can_mention_a_trading_mode(backend: Backend) -> None:
    schema = create_app(backend).openapi()
    schemas = schema["components"]["schemas"]
    modes = {
        name: s["properties"]["mode"]
        for name, s in schemas.items()
        if "mode" in s.get("properties", {})
    }
    assert set(modes) == {"Account", "OrderView"}
    assert modes["OrderView"]["const"] == "paper"

    def names(node: Any) -> set[str]:
        """Every schema that a request body reaches."""
        if isinstance(node, list):
            return set().union(*map(names, node))
        if not isinstance(node, dict):
            return set()
        found = set().union(*map(names, node.values()))
        if "$ref" in node:
            name = node["$ref"].rsplit("/", 1)[-1]
            found |= {name} | names(schemas[name])
        return found

    bodies = [
        operation["requestBody"]
        for methods in schema["paths"].values()
        for operation in methods.values()
        if "requestBody" in operation
    ]
    reachable = names(bodies)
    assert "SignedAnswer" in reachable
    assert "OrderView" not in reachable
