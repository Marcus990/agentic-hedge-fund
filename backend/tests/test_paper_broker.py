import sqlite3
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from hedgefund.broker.base import AccountDataError, Broker, OrderRejected, RejectionCode
from hedgefund.broker.fees import FeeSchedule
from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.broker.paper import PaperBroker
from hedgefund.db.connection import connect
from hedgefund.db.migrate import migrate
from hedgefund.db.orders import CashMovement, CashReason, OrderRepository
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.domain.portfolio import AssetKind, OrderSide, OrderTicket

MAX_AGE = timedelta(minutes=15)


class FakeMarket:
    """Clock, quotes and security data that a test can change."""

    def __init__(self, now: datetime) -> None:
        self.time = now
        self.price: Decimal | None = Decimal(10)
        self.quoted_at = now
        self.kind: AssetKind | None = AssetKind.STOCK

    def now(self) -> datetime:
        return self.time

    def quotes(self, symbols: Collection[str]) -> dict[str, Quote]:
        if self.price is None:
            return {}
        return {s: Quote(symbol=s, price=self.price, as_of=self.quoted_at) for s in symbols}

    def profiles(self, symbols: Collection[str]) -> dict[str, SecurityProfile]:
        return {s: SecurityProfile(symbol=s, kind=self.kind, sector="Energy") for s in symbols}


@pytest.fixture
def market(now: datetime) -> FakeMarket:
    return FakeMarket(now)


@pytest.fixture
def orders(database: sqlite3.Connection, now: datetime) -> OrderRepository:
    repository = OrderRepository(database, PRACTICE_ACCOUNT_ID)
    repository.add_cash(
        CashMovement(reason=CashReason.DEPOSIT, amount=Decimal(1000), occurred_at=now)
    )
    return repository


def make_broker(orders: OrderRepository, market: FakeMarket) -> Broker:
    return PaperBroker(orders, market, market, market, fees=FeeSchedule(), max_price_age=MAX_AGE)


@pytest.fixture
def broker(orders: OrderRepository, market: FakeMarket) -> Broker:
    return make_broker(orders, market)


def store_ticket(orders: OrderRepository, now: datetime, **changes: Any) -> OrderTicket:
    values: dict[str, Any] = {
        "account_id": PRACTICE_ACCOUNT_ID,
        "symbol": "ACME",
        "side": OrderSide.BUY,
        "quantity": 10,
        "limit_price": Decimal(10),
        "created_at": now,
        "expires_at": now + timedelta(hours=1),
    }
    ticket = OrderTicket(**values | changes)
    orders.add_ticket(ticket)
    return ticket


def rejection(broker: Broker, ticket: OrderTicket) -> RejectionCode:
    with pytest.raises(OrderRejected) as caught:
        broker.submit(ticket)
    return caught.value.code


@pytest.mark.parametrize(
    ("side", "price", "fills"),
    [
        (OrderSide.BUY, "9.99", True),
        (OrderSide.BUY, "10", True),
        (OrderSide.BUY, "10.01", False),
        (OrderSide.SELL, "10.01", True),
        (OrderSide.SELL, "10", True),
        (OrderSide.SELL, "9.99", False),
    ],
)
def test_market_price_must_satisfy_the_limit(
    orders: OrderRepository, market: FakeMarket, side: OrderSide, price: str, fills: bool
) -> None:
    broker = make_broker(orders, market)
    broker.submit(store_ticket(orders, market.time, quantity=20))
    ticket = store_ticket(orders, market.time, side=side)
    market.price = Decimal(price)
    if fills:
        fill = broker.submit(ticket)
        assert (fill.price, fill.fees, fill.quantity) == (Decimal(price), Decimal("1.99"), 10)
    else:
        assert rejection(broker, ticket) is RejectionCode.LIMIT_NOT_MET
        assert orders.get_fill(ticket.id) is None


def test_resubmitting_returns_the_original_fill(
    broker: Broker, orders: OrderRepository, market: FakeMarket
) -> None:
    ticket = store_ticket(orders, market.time)
    first = broker.submit(ticket)
    market.time += timedelta(days=1)
    market.price = Decimal(1)
    assert broker.submit(ticket) == first
    assert len(orders.fills()) == 1


def test_simultaneous_submissions_fill_once(tmp_path: Path, market: FakeMarket) -> None:
    path = tmp_path / "fund.db"
    connections = [connect(path) for _ in range(4)]
    migrate(connections[0])
    repositories = [OrderRepository(connection, PRACTICE_ACCOUNT_ID) for connection in connections]
    repositories[0].add_cash(
        CashMovement(reason=CashReason.DEPOSIT, amount=Decimal(1000), occurred_at=market.time)
    )
    ticket = store_ticket(repositories[0], market.time)
    with ThreadPoolExecutor(4) as pool:
        fills = list(pool.map(lambda r: make_broker(r, market).submit(ticket), repositories))
    assert len(set(fills)) == 1
    assert len(repositories[0].fills()) == 1
    for connection in connections:
        connection.close()


def test_ticket_expires_at_its_deadline(
    broker: Broker, orders: OrderRepository, market: FakeMarket
) -> None:
    ticket = store_ticket(orders, market.time)
    market.time = market.quoted_at = ticket.expires_at
    assert rejection(broker, ticket) is RejectionCode.EXPIRED
    market.time = market.quoted_at = ticket.expires_at - timedelta(microseconds=1)
    assert broker.submit(ticket)


def test_unknown_and_changed_tickets_are_rejected(
    broker: Broker, orders: OrderRepository, market: FakeMarket
) -> None:
    ticket = store_ticket(orders, market.time)
    changed = ticket.model_copy(update={"quantity": 11})
    assert rejection(broker, changed) is RejectionCode.TICKET_CHANGED
    unknown = OrderTicket(**ticket.model_dump(exclude={"id"}))
    assert rejection(broker, unknown) is RejectionCode.UNKNOWN_TICKET


def test_missing_or_stale_prices_are_rejected(
    broker: Broker, orders: OrderRepository, market: FakeMarket
) -> None:
    ticket = store_ticket(orders, market.time)
    market.quoted_at = market.time - MAX_AGE - timedelta(seconds=1)
    assert rejection(broker, ticket) is RejectionCode.STALE_PRICE
    market.price = None
    assert rejection(broker, ticket) is RejectionCode.NO_PRICE


def test_impossible_orders_are_rejected(
    broker: Broker, orders: OrderRepository, market: FakeMarket
) -> None:
    too_big = store_ticket(orders, market.time, quantity=100)
    assert rejection(broker, too_big) is RejectionCode.INSUFFICIENT_CASH
    short = store_ticket(orders, market.time, side=OrderSide.SELL)
    assert rejection(broker, short) is RejectionCode.INSUFFICIENT_SHARES
    assert orders.fills() == ()


def test_snapshot_is_dated_by_its_oldest_price(
    broker: Broker, orders: OrderRepository, market: FakeMarket
) -> None:
    assert broker.snapshot().as_of == market.time
    broker.submit(store_ticket(orders, market.time))
    market.time += timedelta(hours=2)
    snapshot = broker.snapshot()
    assert snapshot.as_of == market.quoted_at
    assert (snapshot.cash, snapshot.total_value) == (Decimal("898.01"), Decimal("998.01"))
    assert snapshot.holdings[0].sector == "Energy"


def test_an_unknown_type_counts_as_a_stock_but_a_price_is_needed(
    broker: Broker, orders: OrderRepository, market: FakeMarket
) -> None:
    broker.submit(store_ticket(orders, market.time))
    market.kind = None
    assert broker.snapshot().holdings[0].kind is AssetKind.STOCK
    market.price = None
    with pytest.raises(AccountDataError, match="ACME"):
        broker.snapshot()
