"""The rules on a real account, whose trades and holdings come from a fake moomoo."""

import sqlite3
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from hedgefund.broker.market import SecurityProfile
from hedgefund.broker.moomoo_orders import BrokerOrder, Progress
from hedgefund.broker.moomoo_session import NotConnectedError
from hedgefund.config import Settings
from hedgefund.db.live_sends import LiveSendRepository
from hedgefund.db.orders import OrderRepository
from hedgefund.domain.accounts import Account, AccountMode
from hedgefund.domain.portfolio import AssetKind, Holding, OrderSide, OrderTicket, PortfolioSnapshot
from hedgefund.pipeline.broker_ledger import BrokerLedger
from hedgefund.pipeline.desks import Desks, UnknownAccountError
from hedgefund.pipeline.live_desk import live_price_age, with_open_orders
from hedgefund.pipeline.moomoo import MoomooConnection
from hedgefund.risk.context import RiskPolicy
from moomoo_support import (
    FUNDS,
    READ_SCOPES,
    FakeMoomoo,
    FakeOrderBook,
    SetClock,
    no_waiting,
    ok,
    real_account,
    save_session,
)


class Directory:
    def profiles(self, symbols: object) -> dict[str, SecurityProfile]:  # noqa: ARG002
        return {"ACME": SecurityProfile(symbol="ACME", kind=AssetKind.STOCK, sector="Health Care")}


@pytest.fixture
def account(database: sqlite3.Connection, now: datetime) -> Account:
    return real_account(database, now)


def order(now: datetime, **changes: object) -> BrokerOrder:
    fields: dict[str, object] = {
        "number": uuid4().hex,
        "symbol": "ACME",
        "side": "buy",
        "progress": "filled",
        "quantity": 4,
        "limit_price": 50,
        "filled_quantity": 4,
        "average_price": 49,
        "updated_at": now,
        "ticket_id": None,
    }
    return BrokerOrder.model_validate(fields | changes)


def snapshot(now: datetime, quantity: int = 10) -> PortfolioSnapshot:
    held = Holding(
        symbol="ACME",
        kind=AssetKind.STOCK,
        quantity=Decimal(quantity),
        average_cost=Decimal(40),
        market_price=Decimal(50),
    )
    return PortfolioSnapshot(as_of=now, cash=Decimal(1000), holdings=(held,))


class TestOpenOrders:
    """Orders that are not filled yet must use up the same room as filled ones."""

    def test_add_to_what_is_held_and_take_cash(self, now: datetime) -> None:
        partly = order(now, progress=Progress.PARTLY_FILLED, filled_quantity=1)
        seen = with_open_orders(snapshot(now), [partly], Directory())
        assert (seen.cash, seen.holdings[0].quantity) == (850, 13)

    def test_add_a_new_holding_with_its_sector(self, now: datetime) -> None:
        empty = PortfolioSnapshot(as_of=now, cash=Decimal(100))
        working = order(now, progress=Progress.WORKING, filled_quantity=0)
        unknown = order(now, progress=Progress.WORKING, filled_quantity=0, symbol="NEW")
        seen = with_open_orders(empty, [working, unknown], Directory())
        assert seen.cash == 0
        assert [(h.symbol, h.sector) for h in seen.holdings] == [
            ("ACME", "Health Care"),
            ("NEW", None),
        ]

    def test_finished_orders_and_sales_change_nothing(self, now: datetime) -> None:
        account = snapshot(now)
        orders = [order(now), order(now, side="sell", progress=Progress.WORKING)]
        assert with_open_orders(account, orders, Directory()) == account


class TestLedger:
    """What this app bought, told apart from what the owner did alone."""

    @pytest.fixture
    def tickets(self, database: sqlite3.Connection, account: Account) -> OrderRepository:
        return OrderRepository(database, account.id)

    def buy(self, tickets: OrderRepository, now: datetime) -> BrokerOrder:
        ticket = OrderTicket(
            account_id=tickets.account_id,
            mode=AccountMode.LIVE,
            symbol="ACME",
            side=OrderSide.BUY,
            quantity=4,
            limit_price=Decimal(50),
            created_at=now,
            expires_at=now + timedelta(hours=1),
        )
        tickets.add_ticket(ticket)
        return order(now, ticket_id=ticket.id)

    def ledger(self, tickets: OrderRepository, *orders: BrokerOrder) -> BrokerLedger:
        return BrokerLedger(orders, tickets, (), RiskPolicy().fees)

    def test_counts_only_what_this_app_bought(
        self, tickets: OrderRepository, now: datetime
    ) -> None:
        ours = self.buy(tickets, now)
        ledger = self.ledger(tickets, order(now), ours, order(now, filled_quantity=0))
        (fill,) = ledger.fills()
        assert fill.ticket_id == ours.ticket_id
        bought = ledger.bought_here(snapshot(now))
        assert bought is not None
        assert bought.holdings[0].quantity == 4

    def test_the_owners_sales_end_it_but_never_more(
        self, tickets: OrderRepository, now: datetime
    ) -> None:
        early = order(now - timedelta(days=1), side="sell")
        later = order(now + timedelta(days=1), side="sell", filled_quantity="5.5")
        ledger = self.ledger(tickets, later, self.buy(tickets, now), early)
        assert [fill.quantity for fill in ledger.fills()] == [4, 4]
        bought = ledger.bought_here(snapshot(now + timedelta(days=2)))
        assert bought is not None
        assert bought.holdings == ()

    def test_does_not_guess_when_shares_are_missing(
        self, tickets: OrderRepository, now: datetime
    ) -> None:
        ledger = self.ledger(tickets, self.buy(tickets, now))
        assert ledger.bought_here(snapshot(now, quantity=3)) is None


class TestPriceAge:
    def test_an_open_market_needs_a_recent_price(self) -> None:
        assert live_price_age(datetime(2026, 1, 5, 15, tzinfo=UTC)) == timedelta(minutes=15)

    def test_a_closed_market_accepts_its_last_price(self) -> None:
        saturday = datetime(2026, 1, 3, 21, tzinfo=UTC)
        assert live_price_age(saturday) == timedelta(hours=25)


class TestDesks:
    @pytest.fixture
    def moomoo(self) -> FakeMoomoo:
        moomoo = FakeMoomoo()
        self.book = FakeOrderBook(moomoo)
        return moomoo

    @pytest.fixture
    def desks(
        self, database: sqlite3.Connection, now: datetime, tmp_path: Path, moomoo: FakeMoomoo
    ) -> Desks:
        settings = Settings(_env_file=None, moomoo_session_path=tmp_path / "moomoo.json")
        clock = SetClock(now)
        save_session(settings.moomoo_session_path, now, READ_SCOPES)
        broker = MoomooConnection(settings, clock, transport=moomoo.transport, limiter=no_waiting())
        return Desks(database, clock, settings, broker=broker)

    def sale(self, account: Account, now: datetime, quantity: int = 4) -> OrderTicket:
        return OrderTicket(
            account_id=account.id,
            mode=AccountMode.LIVE,
            symbol="ACME",
            side=OrderSide.SELL,
            quantity=quantity,
            limit_price=Decimal(50),
            created_at=now,
            expires_at=now + timedelta(hours=1),
        )

    def test_shares_in_another_sale_cannot_be_sold_twice(
        self, desks: Desks, account: Account, now: datetime, moomoo: FakeMoomoo
    ) -> None:
        assert desks.recheck(self.sale(account, now)).allowed
        row = {
            "position_side": "LONG",
            "code": "US.ACME",
            "stock_name": "Acme",
            "security_type": "STOCK",
            "qty": "10",
            "can_sell_qty": "3",
            "currency": "USD",
            "nominal_price": "50",
            "cost_price": "40",
            "cost_price_valid": True,
            "market_val": "500",
        }
        moomoo.set("/positions", ok([row]))
        verdict = desks.recheck(self.sale(account, now))
        assert verdict.reasons == ("Cannot sell 4 shares when 3 are held.",)
        assert desks.live(account).shares_held("ACME") == 3

    def test_buying_counts_the_owners_own_trades_and_free_cash(
        self, desks: Desks, account: Account, now: datetime, moomoo: FakeMoomoo
    ) -> None:
        moomoo.set("/funds", ok(FUNDS | {"us_net_cash_power": "60"}))
        for _ in range(20):
            self.book.add()
        buy = self.sale(account, now).model_copy(update={"side": OrderSide.BUY})
        reasons = " ".join(desks.recheck(buy).reasons)
        assert "20 trades were already made in the last 7 days" in reasons
        assert "US$60.00 is available" in reasons

    def test_reviews_only_what_this_app_bought(
        self,
        desks: Desks,
        account: Account,
        now: datetime,
        moomoo: FakeMoomoo,
        database: sqlite3.Connection,
    ) -> None:
        desk = desks.live(account)
        assert desk.reviews(desk.snapshot()) == {}
        ticket = self.sale(account, now).model_copy(update={"side": OrderSide.BUY})
        desk.add_ticket(ticket)
        # As if it had been approved and sent, which other tests cover.
        database.execute("DROP TRIGGER live_sends_are_signed_live_orders")
        database.execute("DROP TRIGGER live_sends_need_live_trading")
        LiveSendRepository(database).add(ticket.id, now)
        self.book.add(remark=f"paper-fund {ticket.id}", dealt_qty="4", dealt_avg_price="80")
        (reasons,) = desk.reviews(desk.snapshot()).values()
        assert reasons[0] == "Down 38% from what you paid."
        moomoo.set("/orders", lambda _: httpx.Response(502))
        assert desk.reviews(desk.snapshot()) == {}

    def test_an_account_is_never_taken_for_the_other_kind(
        self, desks: Desks, account: Account, now: datetime
    ) -> None:
        with pytest.raises(UnknownAccountError):
            desks.recheck(self.sale(account, now).model_copy(update={"mode": AccountMode.PAPER}))

    def test_without_a_connection_nothing_is_judged(
        self, database: sqlite3.Connection, account: Account, now: datetime
    ) -> None:
        desks = Desks(database, SetClock(now), Settings(_env_file=None))
        assert not desks.takes_orders(account)
        with pytest.raises(NotConnectedError):
            desks.live(account)
