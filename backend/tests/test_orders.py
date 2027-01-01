import random
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from hedgefund.db.orders import (
    CashMovement,
    CashReason,
    ConflictingEntryError,
    InsufficientCashError,
    InsufficientSharesError,
    Mark,
    OrderRepository,
    UnknownTicketError,
)
from hedgefund.db.prices import PriceRepository, Split
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.domain.portfolio import AssetKind, OrderSide, OrderTicket

FEE = Decimal("1.99")


@pytest.fixture
def orders(database: sqlite3.Connection, now: datetime) -> OrderRepository:
    repository = OrderRepository(database, PRACTICE_ACCOUNT_ID)
    repository.add_cash(deposit(now, 1000))
    return repository


def deposit(now: datetime, amount: int) -> CashMovement:
    return CashMovement(reason=CashReason.DEPOSIT, amount=Decimal(amount), occurred_at=now)


def make_ticket(now: datetime, **changes: Any) -> OrderTicket:
    values: dict[str, Any] = {
        "account_id": PRACTICE_ACCOUNT_ID,
        "symbol": "ACME",
        "side": OrderSide.BUY,
        "quantity": 10,
        "limit_price": Decimal("10.50"),
        "created_at": now,
        "expires_at": now + timedelta(minutes=15),
    }
    return OrderTicket(**values | changes)


def trade(
    orders: OrderRepository, at: datetime, side: OrderSide, quantity: int, price: str
) -> None:
    ticket = make_ticket(at, side=side, quantity=quantity)
    orders.add_ticket(ticket)
    orders.record_fill(ticket.id, price=Decimal(price), fees=FEE, filled_at=at)


def test_ticket_round_trips_exactly(orders: OrderRepository, now: datetime) -> None:
    ticket = make_ticket(now, pitch_id=uuid4())
    orders.add_ticket(ticket)
    orders.add_ticket(ticket)
    stored = orders.get_ticket(ticket.id)
    assert stored == ticket
    assert stored is not None
    assert stored.digest() == ticket.digest()
    assert orders.get_ticket(uuid4()) is None


def test_stored_ticket_cannot_be_replaced(orders: OrderRepository, now: datetime) -> None:
    ticket = make_ticket(now)
    orders.add_ticket(ticket)
    with pytest.raises(ConflictingEntryError):
        orders.add_ticket(ticket.model_copy(update={"quantity": 11}))


def test_positions_are_rebuilt_from_fills(orders: OrderRepository, now: datetime) -> None:
    later = now + timedelta(days=1)
    trade(orders, now, OrderSide.BUY, 10, "10")
    trade(orders, later, OrderSide.BUY, 10, "20")
    position = orders.positions(now)["ACME"]
    assert (position.quantity, position.cost, position.opened_at) == (20, Decimal("303.98"), now)

    trade(orders, later, OrderSide.SELL, 5, "30")
    position = orders.positions(now)["ACME"]
    assert (position.quantity, position.average_cost) == (15, Decimal("15.199"))
    assert orders.cash() == Decimal(1000) - Decimal("303.98") + Decimal("148.01")

    trade(orders, later, OrderSide.SELL, 15, "30")
    assert orders.positions(now) == {}
    trade(orders, later, OrderSide.BUY, 1, "10")
    assert orders.positions(now)["ACME"].opened_at == later


def test_filling_twice_keeps_the_first_fill(orders: OrderRepository, now: datetime) -> None:
    ticket = make_ticket(now)
    orders.add_ticket(ticket)
    first = orders.record_fill(ticket.id, price=Decimal(10), fees=FEE, filled_at=now)
    again = orders.record_fill(
        ticket.id, price=Decimal(9), fees=FEE, filled_at=now + timedelta(minutes=1)
    )
    assert again == first == orders.get_fill(ticket.id)
    assert orders.fills() == (first,)


def test_refused_fills_store_nothing(orders: OrderRepository, now: datetime) -> None:
    with pytest.raises(UnknownTicketError):
        orders.record_fill(uuid4(), price=Decimal(1), fees=FEE, filled_at=now)
    with pytest.raises(InsufficientSharesError):
        trade(orders, now, OrderSide.SELL, 1, "10")
    with pytest.raises(InsufficientCashError):
        trade(orders, now, OrderSide.BUY, 100, "10")
    assert orders.fills() == ()
    assert orders.cash() == 1000


def test_cash_can_reach_exactly_zero(orders: OrderRepository, now: datetime) -> None:
    trade(orders, now, OrderSide.BUY, 1, "998.01")
    assert orders.cash() == 0


def test_cash_movements(orders: OrderRepository, now: datetime) -> None:
    movement = CashMovement(reason=CashReason.WITHDRAWAL, amount=Decimal(-600), occurred_at=now)
    orders.add_cash(movement)
    orders.add_cash(movement)
    assert orders.cash() == 400
    with pytest.raises(ConflictingEntryError):
        orders.add_cash(movement.model_copy(update={"amount": Decimal(-1)}))
    with pytest.raises(InsufficientCashError):
        orders.add_cash(movement.model_copy(update={"id": uuid4()}))


@pytest.mark.parametrize(
    ("reason", "amount"),
    [(CashReason.DEPOSIT, -1), (CashReason.WITHDRAWAL, 1), (CashReason.DIVIDEND, 0)],
)
def test_cash_sign_must_match_its_reason(now: datetime, reason: CashReason, amount: int) -> None:
    with pytest.raises(ValidationError):
        CashMovement(reason=reason, amount=Decimal(amount), occurred_at=now)


@pytest.mark.parametrize("table", ["order_tickets", "fills", "cash_movements"])
def test_ledger_is_append_only(
    orders: OrderRepository, database: sqlite3.Connection, now: datetime, table: str
) -> None:
    trade(orders, now, OrderSide.BUY, 1, "10")
    column = "ticket_id" if table == "fills" else "id"
    for statement in (f"UPDATE {table} SET {column} = 'x'", f"DELETE FROM {table}"):  # noqa: S608
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            database.execute(statement)


def test_trades_since_includes_the_boundary(orders: OrderRepository, now: datetime) -> None:
    trade(orders, now, OrderSide.BUY, 1, "10")
    assert len(orders.trades_since(now)) == 1
    assert orders.trades_since(now + timedelta(microseconds=1)) == ()


def test_snapshot_values_every_position(orders: OrderRepository, now: datetime) -> None:
    trade(orders, now, OrderSide.BUY, 10, "10")
    mark = Mark(price=Decimal(12), kind=AssetKind.STOCK, sector="Industrials")
    snapshot = orders.snapshot(as_of=now, marks={"ACME": mark})
    assert snapshot.total_value == Decimal("1018.01")
    holding = snapshot.holdings[0]
    assert (holding.sector, holding.opened_at) == ("Industrials", now)
    with pytest.raises(ValueError, match="ACME"):
        orders.snapshot(as_of=now, marks={})


def test_random_trading_conserves_cash_and_shares(orders: OrderRepository, now: datetime) -> None:
    generator = random.Random(3)  # noqa: S311
    shares, cash = 0, Decimal(1000)
    for _ in range(80):
        side = generator.choice(list(OrderSide))
        quantity = generator.randint(1, 40)
        price = Decimal(generator.randint(500, 3000)) / 100
        sign = 1 if side is OrderSide.BUY else -1
        possible = shares + sign * quantity >= 0 and cash - sign * quantity * price - FEE >= 0
        if possible:
            trade(orders, now, side, quantity, str(price))
            shares += sign * quantity
            cash -= sign * quantity * price + FEE
        else:
            with pytest.raises((InsufficientCashError, InsufficientSharesError)):
                trade(orders, now, side, quantity, str(price))
        assert orders.cash() == cash
        position = orders.positions(now).get("ACME")
        assert (position.quantity if position else 0) == shares


def test_a_split_changes_the_shares_but_not_their_cost(
    orders: OrderRepository, database: sqlite3.Connection, now: datetime
) -> None:
    """Bought on Monday, two for one on Tuesday, then more bought on Tuesday."""
    tuesday = now + timedelta(days=1)
    split = Split("s", "ACME", date(2026, 1, 6), Decimal(1), Decimal(2))
    PriceRepository(database).replace_splits(
        [split], since=now.date(), through=tuesday.date(), retrieved_at=now
    )
    trade(orders, now, OrderSide.BUY, 10, "10")
    assert orders.positions(now)["ACME"].quantity == 10
    held = orders.positions(tuesday)["ACME"]
    assert (held.quantity, held.cost, held.opened_at) == (20, Decimal("101.99"), now)

    trade(orders, tuesday, OrderSide.BUY, 5, "5")
    assert orders.positions(tuesday)["ACME"].quantity == 25
    trade(orders, tuesday, OrderSide.SELL, 25, "5")
    assert orders.positions(tuesday) == {}


def test_a_reverse_split_drops_part_shares(
    orders: OrderRepository, database: sqlite3.Connection, now: datetime
) -> None:
    trade(orders, now, OrderSide.BUY, 19, "10")
    prices, tuesday = PriceRepository(database), date(2026, 1, 6)
    for old_shares, left in ((10, {"ACME"}), (20, set())):
        split = Split("s", "ACME", tuesday, Decimal(old_shares), Decimal(1))
        prices.replace_splits([split], since=tuesday, through=tuesday, retrieved_at=now)
        assert orders.positions(now + timedelta(days=1)).keys() == left
