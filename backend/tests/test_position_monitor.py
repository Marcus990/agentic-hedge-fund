import sqlite3
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from agent_desk import FixedClock
from hedgefund.broker.market import SecurityProfile
from hedgefund.db.dividends import Dividend, DividendRepository
from hedgefund.db.orders import CashMovement, CashReason, Mark, OrderRepository
from hedgefund.db.prices import PriceBar, PriceRepository, Split
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.domain.portfolio import AssetKind, OrderSide, OrderTicket, PortfolioSnapshot
from hedgefund.domain.records import ResearchRun
from hedgefund.pipeline.dividends import DividendBook
from hedgefund.pipeline.monitor import PositionMonitor
from hedgefund.risk.context import RiskPolicy
from trade_factories import make_pitch

FRIDAY, MONDAY, TUESDAY = date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6)
KINDS = {"INDX": AssetKind.ETF, "ACME": AssetKind.STOCK}


class Directory:
    def profiles(self, symbols: object) -> Mapping[str, SecurityProfile]:  # noqa: ARG002
        return {
            symbol: SecurityProfile(symbol=symbol, kind=kind, us_listed=True)
            for symbol, kind in KINDS.items()
        }


class Fund:
    """US$10,000 of cash. The index closes at 100 on Friday, before the first trades."""

    def __init__(self, database: sqlite3.Connection, now: datetime) -> None:
        self.now = now
        self.orders = OrderRepository(database, PRACTICE_ACCOUNT_ID)
        self.research = ResearchRepository(database)
        self.prices = PriceRepository(database)
        self.dividends = DividendRepository(database)
        self.orders.add_cash(
            CashMovement(reason=CashReason.DEPOSIT, amount=Decimal(10_000), occurred_at=now)
        )
        self.set_splits()
        self.index_closes(FRIDAY, 100)

    def set_splits(self, *splits: Split) -> None:
        self.prices.replace_splits(
            splits, since=date(2025, 1, 1), through=date(2026, 12, 31), retrieved_at=self.now
        )

    def index_closes(self, day: date, price: int) -> None:
        value = Decimal(price)
        bar = PriceBar("INDX", value, value, value, value, Decimal(1))
        self.prices.record_open_day(day, [bar], self.now)

    def trade(
        self, symbol: str, quantity: int, price: int, side: OrderSide = OrderSide.BUY
    ) -> None:
        run, pitch = ResearchRun(started_at=self.now, cutoff=self.now), make_pitch(symbol=symbol)
        self.research.add_run(run)
        self.research.add_pitch(run.id, pitch)
        ticket = OrderTicket(
            account_id=PRACTICE_ACCOUNT_ID,
            pitch_id=pitch.id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            limit_price=Decimal(price),
            created_at=self.now,
            expires_at=self.now + timedelta(hours=1),
        )
        self.orders.add_ticket(ticket)
        self.orders.record_fill(
            ticket.id, price=Decimal(price), fees=Decimal(0), filled_at=self.now
        )

    def account(self, **prices: int) -> PortfolioSnapshot:
        marks = {
            symbol: Mark(price=Decimal(price), kind=KINDS[symbol])
            for symbol, price in prices.items()
        }
        return self.orders.snapshot(as_of=self.now, marks=marks)

    def monitor(self, *, after: timedelta = timedelta(0)) -> PositionMonitor:
        return PositionMonitor(
            self.orders,
            self.research,
            self.prices,
            Directory(),
            FixedClock(self.now + after),
            dividends=DividendBook(self.dividends, self.orders, self.prices),
            policy=RiskPolicy(core_symbols=frozenset({"INDX"})),
            index_symbol="INDX",
        )


@pytest.fixture
def fund(database: sqlite3.Connection, now: datetime) -> Fund:
    return Fund(database, now)


def test_the_gap_compares_the_same_money_on_the_same_day(fund: Fund) -> None:
    fund.trade("ACME", 100, 10)
    assert fund.monitor().pick_gap(fund.account(ACME=10)) == 0
    fund.index_closes(MONDAY, 110)
    assert fund.monitor().pick_gap(fund.account(ACME=10)) == Decimal("-0.1")
    assert fund.monitor().pick_gap(fund.account(ACME=12)) == Decimal("0.1")


def test_sold_picks_still_count_but_the_core_does_not(fund: Fund) -> None:
    fund.trade("INDX", 10, 100)
    assert fund.monitor().pick_gap(fund.account(INDX=50)) == 0
    fund.trade("ACME", 100, 10)
    fund.trade("ACME", 100, 8, OrderSide.SELL)
    assert fund.monitor().pick_gap(fund.account(INDX=50)) == Decimal("-0.2")


def test_an_index_split_is_not_a_loss(fund: Fund) -> None:
    fund.trade("ACME", 100, 10)
    fund.set_splits(Split("s", "INDX", MONDAY, Decimal(1), Decimal(4)))
    fund.index_closes(MONDAY, 25)
    assert fund.monitor().pick_gap(fund.account(ACME=10)) == 0


def test_a_missing_index_price_is_unknown_and_not_zero(
    database: sqlite3.Connection, now: datetime
) -> None:
    fund = Fund(database, now - timedelta(days=30))
    fund.trade("ACME", 100, 10)
    account = fund.account(ACME=10)
    assert fund.monitor().pick_gap(account) is None
    assert fund.monitor().reviews(account) == {"ACME": ("It could not be compared with INDX.",)}


@pytest.mark.parametrize(
    ("price", "index", "reasons"),
    [
        (10, 100, ()),
        (9, 104, ()),
        (9, 105, ("15% behind the same money in INDX.",)),
        (8, 90, ("Down 20% from what you paid.",)),
    ],
)
def test_reviews_start_at_the_limits(
    fund: Fund, price: int, index: int, reasons: tuple[str, ...]
) -> None:
    fund.trade("ACME", 100, 10)
    fund.index_closes(MONDAY, index)
    found = fund.monitor().reviews(fund.account(ACME=price))
    assert found == ({"ACME": reasons} if reasons else {})


def test_the_planned_review_repeats_the_reasons_to_sell(fund: Fund) -> None:
    fund.trade("ACME", 100, 10)
    account = fund.account(ACME=10)
    assert fund.monitor(after=timedelta(days=85)).reviews(account) == {}
    [reason] = fund.monitor(after=timedelta(days=86)).reviews(account)["ACME"]
    assert "2026-04-01" in reason
    assert "Demand falls." in reason


def test_an_account_without_picks_needs_no_review(fund: Fund) -> None:
    assert fund.monitor().reviews(fund.account()) == {}


def test_dividends_count_for_the_picks_and_for_the_index(fund: Fund) -> None:
    fund.trade("ACME", 100, 10)
    fund.index_closes(TUESDAY, 100)
    account = fund.account(ACME=10)

    def pay(symbol: str) -> None:
        amount = Decimal(1 if symbol == "ACME" else 10)
        paid = Dividend(id=symbol, symbol=symbol, ex_date=TUESDAY, pay_date=TUESDAY, amount=amount)
        fund.dividends.replace([symbol], FRIDAY, [paid])

    pay("ACME")
    assert fund.monitor().pick_gap(account) == 0  # Not paid yet.
    later = fund.monitor(after=timedelta(days=1))
    assert later.pick_gap(account) == Decimal("0.085")
    pay("INDX")
    assert later.pick_gap(account) == 0
