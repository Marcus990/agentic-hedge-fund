"""Sends one plain order to moomoo, and finds it again. See ADR 0002.

This is the only code that can send an order. It asks once and never repeats, it never
confirms a question from moomoo, and it cannot change or cancel anything.
"""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from http import HTTPStatus
from typing import Any
from uuid import UUID

import httpx
from pydantic import BaseModel

from hedgefund.broker.base import AccountDataError
from hedgefund.broker.moomoo_cloud import MoomooTransport, redact, us_code
from hedgefund.broker.moomoo_session import Scope
from hedgefund.clock import Clock
from hedgefund.domain.accounts import AccountMode
from hedgefund.domain.base import DomainModel, UtcDatetime
from hedgefund.domain.portfolio import OrderSide, OrderTicket

_TIMED_OUT = -12301
_PAGE_SIZE = "100"
_MOST_PAGES = 20
_LONGEST_SEARCH = timedelta(days=89)
"""moomoo answers for at most 90 days at once."""
_CLOCKS_DIFFER_BY = timedelta(hours=1)
_TAG = "paper-fund "
"""Written on each order with the ticket's id, so it can be found without moomoo's number."""


class OrderRefusedError(Exception):
    """moomoo answered that it did not take the order."""


class Progress(StrEnum):
    WORKING = "working"
    PARTLY_FILLED = "partly_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    """It ended, by the owner, by moomoo or at the close. Part of it may have been filled."""
    FAILED = "failed"


_PROGRESS = {
    "FILLED_PART": Progress.PARTLY_FILLED,
    "FILLED_ALL": Progress.FILLED,
    "CANCELLED_PART": Progress.CANCELLED,
    "CANCELLED_ALL": Progress.CANCELLED,
    "FAILED": Progress.FAILED,
    "DISABLED": Progress.FAILED,
    "DELETED": Progress.CANCELLED,
}
"""Anything else, also a status that is new to this app, may still be filled."""


class BrokerOrder(DomainModel):
    """An order as moomoo shows it now, placed by this app or by the owner elsewhere."""

    number: str
    symbol: str
    side: OrderSide
    progress: Progress
    quantity: Decimal
    limit_price: Decimal
    """Zero for an order without a limit, which only the owner can place."""
    filled_quantity: Decimal
    average_price: Decimal | None
    updated_at: UtcDatetime
    ticket_id: UUID | None
    """None if it did not come from this app."""
    problem: str = ""

    @property
    def is_open(self) -> bool:
        """Whether more of it may still be filled."""
        return self.progress in {Progress.WORKING, Progress.PARTLY_FILLED}

    @property
    def is_trade(self) -> bool:
        """An open order counts already, or many could be sent before the first is filled."""
        return self.is_open or self.filled_quantity > 0

    @property
    def filled_at(self) -> datetime:
        return self.updated_at


class _OrderRow(BaseModel):
    order_id: str
    order_status: str
    code: str
    side: str
    updated_time: int
    """In microseconds."""
    remark: str = ""
    qty: Decimal = Decimal(0)
    price: Decimal = Decimal(0)
    dealt_qty: Decimal = Decimal(0)
    dealt_avg_price: Decimal = Decimal(0)
    last_err_msg: str = ""


class _Page(BaseModel):
    orders: list[_OrderRow]
    page_flag: str = ""
    completed: bool


class MoomooOrderBook:
    """Reads the orders of one account. It cannot send any."""

    def __init__(self, transport: MoomooTransport, account_id: str, clock: Clock) -> None:
        self._transport = transport
        self._path = f"/api/v1.0/accounts/{account_id}"
        self._clock = clock

    def orders(self, since: datetime) -> tuple[BrokerOrder, ...]:
        """Every order for US securities placed since then, in the order they last changed."""
        found: dict[str, BrokerOrder] = {}
        for row in self._rows(since):
            order = _read(row)
            found.setdefault(order.number, order)  # the first place asked is the newest
        return tuple(sorted(found.values(), key=lambda order: order.updated_at))

    def find(self, ticket_id: UUID, *, sent_at: datetime) -> BrokerOrder | None:
        """An order of this app, or None if moomoo shows no such order."""
        tag = f"{_TAG}{ticket_id}"
        rows = (row for row in self._rows(sent_at - _CLOCKS_DIFFER_BY) if row.remark == tag)
        return next((_read(row) for row in rows), None)

    def _rows(self, since: datetime) -> Iterator[_OrderRow]:
        yield from self._pages("orders", {})
        start, now = since, self._clock.now()
        while start < now:
            end = min(start + _LONGEST_SEARCH, now)
            yield from self._pages(
                "orders_history", {"start": _microseconds(start), "end": _microseconds(end)}
            )
            start = end

    def _pages(self, place: str, filters: dict[str, str]) -> Iterator[_OrderRow]:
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


def _microseconds(moment: datetime) -> str:
    return str(int(moment.timestamp()) * 1_000_000)


def _read(row: _OrderRow) -> BrokerOrder:
    return BrokerOrder(
        number=row.order_id,
        symbol=row.code.removeprefix("US."),
        side=OrderSide.BUY if row.side.startswith("BUY") else OrderSide.SELL,
        progress=_PROGRESS.get(row.order_status, Progress.WORKING),
        quantity=row.qty,
        limit_price=row.price,
        filled_quantity=row.dealt_qty,
        average_price=row.dealt_avg_price if row.dealt_qty else None,
        updated_at=datetime.fromtimestamp(row.updated_time / 1_000_000, UTC),
        ticket_id=_ticket_id(row.remark),
        problem=redact(row.last_err_msg) if row.last_err_msg else "",
    )


def _ticket_id(remark: str) -> UUID | None:
    if not remark.startswith(_TAG):
        return None
    try:
        return UUID(remark.removeprefix(_TAG))
    except ValueError:
        return None


class MoomooOrders:
    """Sends the orders of one account."""

    def __init__(self, transport: MoomooTransport, account_id: str, clock: Clock) -> None:
        self._transport = transport
        self._path = f"/api/v1.0/accounts/{account_id}"
        self._book = MoomooOrderBook(transport, account_id, clock)

    def require_permission(self) -> None:
        """Raise `NotConnectedError` if the owner has not allowed orders at moomoo."""
        self._transport.require(Scope.ORDERS)

    def place(self, ticket: OrderTicket) -> str:
        """Send the order and return moomoo's number for it.

        `OrderRefusedError` means that moomoo said no. After any other error the order may
        exist, so look for it with `find` and do not send it again.
        """
        if ticket.mode is not AccountMode.LIVE:
            raise ValueError("a practice order must never reach a real broker")
        body = {
            "code": us_code(ticket.symbol),
            "qty": str(ticket.quantity),
            "price": f"{ticket.limit_price.normalize():f}",
            "side": ticket.side.value.upper(),
            "order_type": "LIMIT",
            "time_in_force": "DAY",
            "session": "RTH",
            "remark": f"{_TAG}{ticket.id}",
            "client_request_id": str(ticket.id),
        }
        return _order_number(self._transport.post_once(f"{self._path}/orders", body, Scope.ORDERS))

    def find(self, ticket_id: UUID, *, sent_at: datetime) -> str | None:
        """moomoo's number for an order of this app, or None if it shows no such order."""
        order = self._book.find(ticket_id, sent_at=sent_at)
        if order is None:
            return None
        if order.progress is Progress.FAILED and order.filled_quantity == 0:
            raise OrderRefusedError(f"moomoo refused: {order.problem or 'no reason given'}")
        return order.number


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
