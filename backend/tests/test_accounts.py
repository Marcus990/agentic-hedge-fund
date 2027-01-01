import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from agent_desk import FixedClock
from hedgefund.config import Settings
from hedgefund.db.accounts import AccountRepository, DuplicateAccountNameError
from hedgefund.db.connection import connect, transaction
from hedgefund.db.migrate import load_migrations, migrate
from hedgefund.db.orders import (
    CashMovement,
    CashReason,
    InsufficientCashError,
    OrderRepository,
    WrongAccountError,
)
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID, Account, AccountMode
from hedgefund.domain.portfolio import OrderSide, OrderTicket
from hedgefund.pipeline.desks import Desks, UnknownAccountError


def add_account(
    database: sqlite3.Connection, now: datetime, name: str, mode: AccountMode = AccountMode.PAPER
) -> Account:
    account = Account(name=name, mode=mode, created_at=now)
    with transaction(database):
        AccountRepository(database).add(account)
    return account


def make_ticket(now: datetime, account_id: UUID) -> OrderTicket:
    return OrderTicket(
        account_id=account_id,
        symbol="ACME",
        side=OrderSide.BUY,
        quantity=10,
        limit_price=Decimal(10),
        created_at=now,
        expires_at=now + timedelta(hours=1),
    )


def deposit(now: datetime, amount: int = 1000) -> CashMovement:
    return CashMovement(reason=CashReason.DEPOSIT, amount=Decimal(amount), occurred_at=now)


def test_every_installation_starts_with_a_practice_account(database: sqlite3.Connection) -> None:
    (practice,) = AccountRepository(database).all()
    assert (practice.id, practice.mode) == (PRACTICE_ACCOUNT_ID, AccountMode.PAPER)


def test_accounts_round_trip_in_order(database: sqlite3.Connection, now: datetime) -> None:
    repository = AccountRepository(database)
    second = add_account(database, now, "Bold ideas")
    assert repository.get(second.id) == second
    assert [account.name for account in repository.all()] == ["Practice", "Bold ideas"]
    assert repository.get(uuid4()) is None


def test_names_are_unique_and_readable(database: sqlite3.Connection, now: datetime) -> None:
    with pytest.raises(DuplicateAccountNameError):
        add_account(database, now, "practice")
    for name in ("", "   ", "a" * 41, "two\nlines"):
        with pytest.raises(ValidationError):
            Account(name=name, mode=AccountMode.PAPER, created_at=now)


def test_an_account_keeps_its_mode_and_stays(database: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="only the name"):
        database.execute("UPDATE accounts SET mode = 'live'")
    with pytest.raises(sqlite3.IntegrityError, match="never deleted"):
        database.execute("DELETE FROM accounts")


def test_accounts_do_not_share_money_or_shares(database: sqlite3.Connection, now: datetime) -> None:
    other = add_account(database, now, "Other")
    first = OrderRepository(database, PRACTICE_ACCOUNT_ID)
    second = OrderRepository(database, other.id)
    first.add_cash(deposit(now))
    ticket = make_ticket(now, PRACTICE_ACCOUNT_ID)
    first.add_ticket(ticket)
    first.record_fill(ticket.id, price=Decimal(10), fees=Decimal(1), filled_at=now)

    assert (first.cash(), second.cash()) == (Decimal(899), Decimal(0))
    assert first.positions(now).keys() == {"ACME"}
    assert second.positions(now) == {}
    assert second.fills() == second.tickets_since(now) == second.trades_since(now) == ()
    poor = make_ticket(now, other.id)
    second.add_ticket(poor)
    with pytest.raises(InsufficientCashError):
        second.record_fill(poor.id, price=Decimal(10), fees=Decimal(1), filled_at=now)


def test_the_same_dividend_can_reach_two_accounts(
    database: sqlite3.Connection, now: datetime
) -> None:
    movement = deposit(now)
    first = OrderRepository(database, PRACTICE_ACCOUNT_ID)
    second = OrderRepository(database, add_account(database, now, "Other").id)
    first.add_cash(movement)
    assert not second.has_cash(movement.id)
    second.add_cash(movement)
    second.add_cash(movement)
    assert first.cash() == second.cash() == Decimal(1000)


def test_an_account_refuses_the_ticket_of_another(
    database: sqlite3.Connection, now: datetime
) -> None:
    other = add_account(database, now, "Other")
    first = OrderRepository(database, PRACTICE_ACCOUNT_ID)
    second = OrderRepository(database, other.id)
    ticket = make_ticket(now, PRACTICE_ACCOUNT_ID)
    with pytest.raises(WrongAccountError):
        second.add_ticket(ticket)
    first.add_ticket(ticket)
    second.add_cash(deposit(now))
    with pytest.raises(WrongAccountError):
        second.record_fill(ticket.id, price=Decimal(10), fees=Decimal(1), filled_at=now)
    assert second.get_ticket(ticket.id) == ticket


def test_a_paper_order_never_fits_a_live_account(
    database: sqlite3.Connection, now: datetime
) -> None:
    live = add_account(database, now, "Real", AccountMode.LIVE)
    with pytest.raises(sqlite3.IntegrityError, match="different modes"):
        OrderRepository(database, live.id).add_ticket(make_ticket(now, live.id))


def test_the_account_is_part_of_what_is_signed(now: datetime) -> None:
    ticket = make_ticket(now, PRACTICE_ACCOUNT_ID)
    assert ticket.digest() != ticket.model_copy(update={"account_id": uuid4()}).digest()


def test_earlier_records_move_to_the_practice_account(now: datetime) -> None:
    connection = connect(":memory:")
    everything = load_migrations()
    migrate(connection, tuple(m for m in everything if m.name < "0080"))
    moment, ticket_id = now.isoformat(), str(uuid4())
    connection.execute(
        "INSERT INTO cash_movements VALUES (?, 'deposit', '1000', ?)", (str(uuid4()), moment)
    )
    connection.execute(
        "INSERT INTO order_tickets VALUES (?, NULL, 'paper', 'ACME', 'buy', 10, '10', ?, ?)",
        (ticket_id, moment, (now + timedelta(hours=1)).isoformat()),
    )
    connection.execute("INSERT INTO fills VALUES (1, ?, '10', '1', ?)", (ticket_id, moment))
    connection.execute(
        "INSERT INTO devices (id, name, public_key, token_hash, paired_at) "
        "VALUES ('d', 'Phone', 'k', 'h', ?)",
        (moment,),
    )
    connection.execute(
        "INSERT INTO signing_challenges VALUES ('n', 'd', 'p', 's', 'x', 'close', ?, NULL, NULL)",
        (moment,),
    )
    connection.execute(
        "INSERT INTO position_closures VALUES (?, 'ACME', 4, '5', ?, 'n')",
        (str(uuid4()), (now + timedelta(minutes=1)).isoformat()),
    )
    migrate(connection, everything)
    practice = OrderRepository(connection, PRACTICE_ACCOUNT_ID)
    assert practice.cash() == Decimal(1000) - 101 + 20
    assert practice.positions(now + timedelta(hours=1))["ACME"].quantity == 6
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()


def test_a_real_account_is_linked_once_and_for_good(
    database: sqlite3.Connection, now: datetime
) -> None:
    repository = AccountRepository(database)
    real = add_account(database, now, "TFSA", AccountMode.LIVE)
    other = add_account(database, now, "Other", AccountMode.LIVE)
    assert repository.linked_to(real.id) is None
    repository.link(real.id, "123", now)
    assert repository.linked_to(real.id) == "123"
    assert repository.find_link("123") == real
    assert repository.find_link("456") is None
    for account_id, number in ((real.id, "456"), (other.id, "123"), (PRACTICE_ACCOUNT_ID, "789")):
        with pytest.raises(sqlite3.IntegrityError):
            repository.link(account_id, number, now)
    with pytest.raises(sqlite3.IntegrityError):
        database.execute("UPDATE broker_links SET broker_account_id = '456'")


def test_a_real_account_has_no_desk_for_orders(database: sqlite3.Connection, now: datetime) -> None:
    real = add_account(database, now, "TFSA", AccountMode.LIVE)
    desks = Desks(database, FixedClock(now), Settings(_env_file=None))
    assert [desk.account.id for desk in desks.all()] == [PRACTICE_ACCOUNT_ID]
    with pytest.raises(UnknownAccountError):
        desks.of(real.id)
