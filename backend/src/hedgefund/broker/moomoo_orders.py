"""Sends one plain order to moomoo, and finds it again. See ADR 0002.

This is the only code that can send an order. It asks once and never repeats, it never
confirms a question from moomoo, and it cannot change or cancel anything.
"""

import json
from collections.abc import Iterator
from datetime import datetime, timedelta
from decimal import Decimal
from http import HTTPStatus
from typing import Any
from uuid import UUID

import httpx
from pydantic import BaseModel

from hedgefund.broker.base import AccountDataError
from hedgefund.broker.moomoo_cloud import MoomooTransport, redact
from hedgefund.broker.moomoo_session import Scope
from hedgefund.domain.accounts import AccountMode
from hedgefund.domain.portfolio import OrderTicket

_NEVER_REACHED_THE_MARKET = frozenset({"FAILED", "DISABLED"})
_TIMED_OUT = -12301
_PAGE_SIZE = "100"
_MOST_PAGES = 20
_CLOCKS_DIFFER_BY = timedelta(hours=1)
_MICROSECONDS = 1_000_000


class OrderRefusedError(Exception):
    """moomoo answered that it did not take the order."""


class _OrderRow(BaseModel):
    order_id: str
    order_status: str
    remark: str = ""
    dealt_qty: Decimal = Decimal(0)
    last_err_msg: str = ""


class _Page(BaseModel):
    orders: list[_OrderRow]
    page_flag: str = ""
    completed: bool


class MoomooOrders:
    def __init__(self, transport: MoomooTransport, account_id: str) -> None:
        self._transport = transport
        self._path = f"/api/v1.0/accounts/{account_id}"

    def place(self, ticket: OrderTicket) -> str:
        """Send the order and return moomoo's number for it.

        `OrderRefusedError` means that moomoo said no. After any other error the order may
        exist, so look for it with `find` and do not send it again.
        """
        if ticket.mode is not AccountMode.LIVE:
            raise ValueError("a practice order must never reach a real broker")
        body = {
            "code": f"US.{ticket.symbol}",
            "qty": str(ticket.quantity),
            "price": f"{ticket.limit_price.normalize():f}",
            "side": ticket.side.value.upper(),
            "order_type": "LIMIT",
            "time_in_force": "DAY",
            "session": "RTH",
            "remark": _tag(ticket.id),
            "client_request_id": str(ticket.id),
        }
        return _order_number(self._transport.post_once(f"{self._path}/orders", body, Scope.ORDERS))

    def find(self, ticket_id: UUID, *, sent_at: datetime) -> str | None:
        """moomoo's number for an order of this app, or None if it shows no such order."""
        since = int((sent_at - _CLOCKS_DIFFER_BY).timestamp()) * _MICROSECONDS
        places: tuple[tuple[str, dict[str, str]], ...] = (
            ("orders", {}),
            ("orders_history", {"start": str(since)}),
        )
        for place, filters in places:
            for row in self._rows(place, filters):
                if row.remark == _tag(ticket_id):
                    return _accepted(row)
        return None

    def _rows(self, place: str, filters: dict[str, str]) -> Iterator[_OrderRow]:
        page_flag = ""
        for _ in range(_MOST_PAGES):
            params = {"trd_market": "US", "page_size": _PAGE_SIZE, **filters}
            if page_flag:
                params["page_flag"] = page_flag
            page = self._transport.get(f"{self._path}/{place}", _Page, params)
            yield from page.orders
            if page.completed:
                return
            if page.page_flag in ("", page_flag):
                break
            page_flag = page.page_flag
        raise AccountDataError("moomoo did not show all orders")


def _tag(ticket_id: UUID) -> str:
    """Written on the order itself, so it can be found without moomoo's own number."""
    return f"paper-fund {ticket_id}"


def _accepted(row: _OrderRow) -> str:
    if row.order_status in _NEVER_REACHED_THE_MARKET and row.dealt_qty == 0:
        raise OrderRefusedError(f"moomoo refused: {redact(row.last_err_msg)}")
    return row.order_id


def _order_number(response: httpx.Response) -> str:
    """Only a clear answer counts. Everything else leaves the outcome open."""
    body = _object(response)
    match body:
        case {"s": "ok", "d": {"order_id": str(number)}} if response.is_success and number:
            return number
        case {"need_order_confirm": True} | {"jump_url": str()}:
            raise OrderRefusedError(
                f"moomoo asks for an extra confirmation, which only you can give in its own "
                f"app: {redact(body.get('errmsg'))}"
            )
    code = body.get("errcode", body.get("code", body.get("ret_code")))
    is_no = body.get("s") == "error" or (response.is_client_error and code is not None)
    is_unclear = response.is_server_error or code == _TIMED_OUT
    if is_no and not is_unclear and response.status_code != HTTPStatus.REQUEST_TIMEOUT:
        said = body.get("errmsg") or body.get("message")
        reason = redact(said) if said or not isinstance(code, int) else f"code {code}"
        raise OrderRefusedError(f"moomoo refused: {reason}")
    raise AccountDataError(f"moomoo gave no clear answer, HTTP {response.status_code}")


def _object(response: httpx.Response) -> dict[str, Any]:
    try:
        body = json.loads(response.content)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}
