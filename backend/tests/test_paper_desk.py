import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from hedgefund.approvals.execution import OrderRejectedError
from hedgefund.broker.base import AccountDataError, OrderRejected
from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.config import Settings
from hedgefund.db.orders import CashMovement, CashReason
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.domain.portfolio import AssetKind, OrderSide, OrderTicket
from hedgefund.domain.records import ResearchRun
from hedgefund.domain.research import EvidenceKind, Pitch
from hedgefund.pipeline.desks import Desks
from hedgefund.pipeline.order_desk import MarketView
from hedgefund.risk.results import Outcome, RiskCode
from trade_factories import make_evidence, make_pitch


@dataclass
class MovableClock:
    current: datetime

    def now(self) -> datetime:
        return self.current


@dataclass
class FakeMarket:
    clock: MovableClock
    prices: dict[str, Decimal] = field(default_factory=lambda: {"ACME": Decimal("10.00")})
    kinds: dict[str, AssetKind] = field(default_factory=dict)

    def quotes(self, symbols: object) -> dict[str, Quote]:  # noqa: ARG002
        now = self.clock.now()
        return {
            symbol: Quote(symbol=symbol, price=price, as_of=now)
            for symbol, price in self.prices.items()
        }

    def profiles(self, symbols: object) -> dict[str, SecurityProfile]:  # noqa: ARG002
        return {
            symbol: SecurityProfile(
                symbol=symbol,
                kind=self.kinds.get(symbol, AssetKind.STOCK),
                us_listed=True,
                sector="Industrials",
            )
            for symbol in self.prices
        }


class Account:
    """A desk over US$10,000 of practice cash and one stored pitch."""

    def __init__(self, database: sqlite3.Connection, now: datetime) -> None:
        self.clock = MovableClock(now)
        self.market = FakeMarket(self.clock)
        view = MarketView(self.market, self.market, timedelta(minutes=15))
        desks = Desks(database, self.clock, Settings(_env_file=None), view)
        self.desk = desks.of(PRACTICE_ACCOUNT_ID)
        self.desk.orders.add_cash(
            CashMovement(reason=CashReason.DEPOSIT, amount=Decimal(10_000), occurred_at=now)
        )

    def pitch(self, **changes: object) -> Pitch:
        now = self.clock.now()
        run, pitch = ResearchRun(started_at=now, cutoff=now), make_pitch(**changes)
        self.desk.research.add_run(run)
        self.desk.research.add_pitch(run.id, pitch)
        return pitch

    def ticket(self) -> OrderTicket:
        ticket = self.desk.propose(self.pitch()).ticket
        assert ticket is not None
        return ticket


@pytest.fixture
def account(database: sqlite3.Connection, now: datetime) -> Account:
    return Account(database, now)


def test_an_allowed_pitch_becomes_a_stored_ticket_until_the_close(account: Account) -> None:
    ticket = account.ticket()
    assert account.desk.orders.get_ticket(ticket.id) == ticket
    assert (ticket.limit_price, ticket.quantity) == (Decimal("10.10"), 49)
    assert ticket.expires_at == datetime(2026, 1, 5, 21, tzinfo=UTC)


def test_a_blocked_pitch_leaves_no_ticket(account: Account, now: datetime) -> None:
    hype = make_evidence(EvidenceKind.CREATOR_ATTENTION, "fact-1")
    pitch = account.pitch(evidence=(hype,))
    sized = account.desk.propose(pitch)
    assert sized.ticket is None
    blocks = tuple(block.reason for block in sized.report.with_outcome(Outcome.BLOCK))
    assert blocks
    assert account.desk.research.block_reasons(PRACTICE_ACCOUNT_ID, pitch.id) == blocks
    assert RiskCode.EVIDENCE in {result.code for result in sized.report.results}
    assert account.desk.tickets_since(now) == ()


def test_a_pitch_without_a_price_is_an_error(account: Account) -> None:
    account.market.prices.clear()
    with pytest.raises(AccountDataError, match="ACME"):
        account.desk.propose(account.pitch())


def test_an_allowed_ticket_fills_once_and_shows_in_the_account(account: Account) -> None:
    desk, ticket = account.desk, account.ticket()
    assert desk.recheck(ticket).allowed
    assert desk.find(ticket.id) is None
    receipt = desk.submit(ticket)
    assert desk.submit(ticket) == desk.find(ticket.id) == receipt
    snapshot = desk.portfolio_snapshot()
    assert snapshot is not None
    assert [(item.symbol, item.quantity) for item in snapshot.holdings] == [("ACME", 49)]
    assert len(desk.trades_since(ticket.created_at)) == 1


def test_recheck_uses_the_account_as_it_is_now(account: Account) -> None:
    first, second = account.ticket(), account.ticket()
    account.desk.submit(first)
    verdict = account.desk.recheck(second)
    assert not verdict.allowed
    assert verdict.reasons


def test_recheck_blocks_an_order_without_its_pitch(account: Account) -> None:
    now = account.clock.now()
    ticket = OrderTicket(
        account_id=PRACTICE_ACCOUNT_ID,
        symbol="ACME",
        side=OrderSide.BUY,
        quantity=45,
        limit_price=Decimal(10),
        created_at=now,
        expires_at=now + timedelta(hours=1),
    )
    assert not account.desk.recheck(ticket).allowed


def test_a_price_above_the_limit_waits_but_an_expired_order_is_final(account: Account) -> None:
    ticket = account.ticket()
    account.market.prices["ACME"] = Decimal(11)
    with pytest.raises(OrderRejected):
        account.desk.submit(ticket)
    account.clock.current = ticket.expires_at
    with pytest.raises(OrderRejectedError, match="expired"):
        account.desk.submit(ticket)


def test_an_account_that_cannot_be_valued_is_unavailable(account: Account) -> None:
    account.desk.submit(account.ticket())
    account.market.prices.clear()
    assert account.desk.portfolio_snapshot() is None


def test_newest_tickets_come_first(account: Account, now: datetime) -> None:
    first = account.ticket()
    account.clock.current += timedelta(minutes=1)
    second = account.ticket()
    assert account.desk.tickets_since(now) == (second, first)
    assert account.desk.tickets_since(second.created_at) == (second,)


def test_a_sale_is_planned_just_below_the_price_and_not_stored(account: Account) -> None:
    account.desk.submit(account.ticket())
    assert account.desk.shares_held("ACME") == 49
    plan = account.desk.plan_sale("ACME", 20)
    assert plan is not None
    assert plan.is_allowed
    ticket = plan.ticket
    assert (ticket.side, ticket.quantity, ticket.pitch_id) == (OrderSide.SELL, 20, None)
    assert (ticket.limit_price, ticket.expires_at.hour) == (Decimal("9.90"), 21)
    assert "The latest purchase was within the last 90 days." in plan.warnings
    assert account.desk.orders.get_ticket(ticket.id) is None


def test_a_sale_needs_a_price_and_never_asks_for_more_than_it(account: Account) -> None:
    account.desk.submit(account.ticket())
    account.market.prices["ACME"] = Decimal("0.004")
    cheap = account.desk.plan_sale("ACME", 1)
    assert cheap is not None
    assert cheap.ticket.limit_price == Decimal("0.004")
    account.market.prices.clear()
    assert account.desk.plan_sale("ACME", 1) is None
