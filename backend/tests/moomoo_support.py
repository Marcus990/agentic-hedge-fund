"""A stand-in for moomoo's cloud. It knows only the routes that read."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from hedgefund.collectors.http import RateLimiter

ACCOUNT_NUMBER = "281756479876543"
READ_SCOPES = "quote:read trade:read accid:1"
ACCOUNT_ROW = {
    "account_id_str": ACCOUNT_NUMBER,
    "security_firm": "FUTUCA",
    "enable_market": [2],
    "acc_type": "cash",
    "display_name": "My account",
}
FUNDS = {"currency": "USD", "us_cash": "1200.50", "total_assets": "2500.25"}
POSITION = {
    "position_side": "LONG",
    "code": "US.ACME",
    "stock_name": "Acme",
    "security_type": "STOCK",
    "qty": "10",
    "currency": "USD",
    "nominal_price": "50",
    "cost_price": "40",
    "cost_price_valid": True,
    "market_val": "500",
    "open_time": 1767366000,
}

type Answer = Callable[[httpx.Request], httpx.Response]


def no_waiting() -> RateLimiter:
    return RateLimiter(1, 1, sleep=lambda _: None)


def ok(data: object) -> Answer:
    return lambda _: httpx.Response(200, json={"s": "ok", "d": data})


@dataclass
class SetClock:
    """A clock that a test can move."""

    current: datetime

    def now(self) -> datetime:
        return self.current


class FakeMoomoo:
    def __init__(self) -> None:
        self.scope = READ_SCOPES
        self.requests: list[httpx.Request] = []
        self.forms: list[dict[str, str]] = []
        self.tokens = 0
        base = f"/api/v1.0/accounts/{ACCOUNT_NUMBER}"
        self.answers: dict[str, Answer] = {
            "/oauth2/register": lambda _: httpx.Response(200, json={"client_id": "client"}),
            "/oauth2/token": self._token,
            "/api/v1.0/accounts/authorized_trd_accs": ok({"accounts": [ACCOUNT_ROW]}),
            f"{base}/funds": ok(FUNDS),
            f"{base}/positions": ok([POSITION]),
        }

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def set(self, ending: str, answer: Answer) -> None:
        (path,) = [path for path in self.answers if path.endswith(ending)]
        self.answers[path] = answer

    def count(self, ending: str) -> int:
        return sum(request.url.path.endswith(ending) for request in self.requests)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "webapi.moomoo.com"
        self.requests.append(request)
        return self.answers[request.url.path](request)

    def _token(self, request: httpx.Request) -> httpx.Response:
        self.forms.append({key: value for key, (value,) in _form(request).items()})
        self.tokens += 1
        answer: dict[str, Any] = {
            "access_token": f"access-{self.tokens}",
            "expires_in": 7200,
            "scope": self.scope,
        }
        if self.forms[-1]["grant_type"] == "authorization_code":
            answer |= {"refresh_token": "refresh"}
        return httpx.Response(200, json=answer)


def _form(request: httpx.Request) -> dict[str, list[str]]:
    return parse_qs(request.content.decode())


class Owner:
    """Signs in on the page that the app shows, and allows it."""

    def __init__(self, **changes: str) -> None:
        self.page: dict[str, str] = {}
        self._changes = changes

    def show(self, address: str) -> None:
        self.page = {key: value for key, (value,) in parse_qs(urlsplit(address).query).items()}

    def answer(self) -> str:
        reply = {"code": "one-time", "state": self.page["state"]} | self._changes
        return f"/callback?{urlencode(reply)}"


class FakeOrderBook:
    """Takes and lists orders as moomoo documents it. Tests choose how an answer goes wrong."""

    def __init__(self, moomoo: FakeMoomoo) -> None:
        self.rows: list[dict[str, Any]] = []
        self.sent: list[dict[str, str]] = []
        self.reply: Answer | None = None
        """Sent instead of the normal answer, after `keeps_orders` decided what happened."""
        self.keeps_orders = True
        self.is_visible = True
        base = f"/api/v1.0/accounts/{ACCOUNT_NUMBER}"
        moomoo.answers[f"{base}/orders"] = self._orders
        moomoo.answers[f"{base}/orders_history"] = self._page

    def _orders(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return ok({"orders": [], "page_flag": "", "completed": True})(request)
        assert request.headers["authorization"] == "Bearer writes"
        order = json.loads(request.content)
        self.sent.append(order)
        number = f"N{len(self.sent)}"
        if self.keeps_orders:
            self.rows.append(
                {
                    "order_id": number,
                    "order_status": "SUBMITTED",
                    "code": order["code"],
                    "side": order["side"],
                    "remark": order["remark"],
                    "updated_time": 1767621600000000,
                }
            )
        return (self.reply or ok({"order_id": number}))(request)

    def _page(self, request: httpx.Request) -> httpx.Response:
        """One order a page, newest last."""
        rows = self.rows if self.is_visible else []
        at = int(request.url.params.get("page_flag", "0"))
        page = {
            "orders": rows[at : at + 1],
            "page_flag": str(at + 1),
            "completed": at + 1 >= len(rows),
        }
        return ok(page)(request)
