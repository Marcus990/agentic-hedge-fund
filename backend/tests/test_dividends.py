import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from hedgefund.db.approvals import ActivityKind, ApprovalRepository
from hedgefund.db.dividends import Dividend, DividendRepository
from hedgefund.db.prices import PriceRepository, Split
from hedgefund.pipeline.desk import PaperDesk
from hedgefund.pipeline.dividends import DividendBook
from pipeline_support import DailyHarness

MONDAY, TUESDAY = date(2026, 1, 5), date(2026, 1, 6)


def dividend(**changes: object) -> Dividend:
    values = {"id": "d1", "symbol": "ACME", "ex_date": TUESDAY, "pay_date": date(2026, 1, 8)}
    return Dividend.model_validate(values | {"amount": Decimal("0.33")} | changes)


@pytest.fixture
def owner(database: sqlite3.Connection, now: datetime) -> DailyHarness:
    """Holds 49 shares, bought on Monday."""
    harness = DailyHarness(database, now)
    harness.deposit()
    harness.run()
    [ticket] = harness.desk.tickets_since(now)
    harness.desk.submit(ticket)
    return harness


def store(owner: DailyHarness, *dividends: Dividend) -> None:
    DividendRepository(owner.database).replace(["ACME"], date(2025, 1, 1), dividends)


def pay(owner: DailyHarness, days: int) -> list[Decimal]:
    desk: PaperDesk = owner.desk_at(timedelta(days=days))
    return [payment.amount for payment in desk.pay_dividends()]


def test_a_dividend_is_paid_once_on_its_day_after_tax(owner: DailyHarness) -> None:
    store(owner, dividend())
    cash = owner.desk.orders.cash()
    assert pay(owner, 2) == []
    assert pay(owner, 3) == [Decimal("13.74")]  # 49 x 0.33 x 85%, rounded down
    assert pay(owner, 4) == []
    store(owner, dividend(amount=Decimal(1)))
    assert pay(owner, 5) == []  # A correction never pays again.
    assert owner.desk.orders.cash() == cash + Decimal("13.74")
    [entry] = ApprovalRepository(owner.database).page(before=None, limit=1)
    assert entry.kind is ActivityKind.DIVIDEND_PAID
    assert entry.details == ("US$13.74 from ACME, after US tax",)


@pytest.mark.parametrize(
    "changes",
    [{"ex_date": MONDAY}, {"pay_date": None}, {"symbol": "OTHR"}, {"amount": Decimal("0.0001")}],
    ids=["bought too late", "no date yet", "not held", "less than a cent"],
)
def test_nothing_is_paid(owner: DailyHarness, changes: dict[str, object]) -> None:
    store(owner, dividend(**changes))
    assert pay(owner, 10) == []


def test_shares_are_counted_after_a_split(owner: DailyHarness) -> None:
    split = Split("s", "ACME", TUESDAY, Decimal(1), Decimal(2))
    prices = PriceRepository(owner.database)
    prices.replace_splits(
        [split], since=date(2025, 1, 1), through=date(2026, 2, 1), retrieved_at=owner.now
    )
    store(owner, dividend(ex_date=date(2026, 1, 7), amount=Decimal(1)))
    assert pay(owner, 3) == [Decimal("83.30")]
    book = DividendBook(DividendRepository(owner.database), owner.desk.orders, prices)
    first, last = date(2025, 12, 31), date(2026, 1, 2)
    store(owner, dividend(ex_date=date(2026, 1, 1), amount=Decimal(1)))
    # The dividend and the close are both halved on the basis after the split.
    assert book.per_share("ACME", {first: Decimal(10), last: Decimal(10)}) == {
        last: Decimal("0.425")
    }


def test_a_daily_run_collects_and_pays(owner: DailyHarness) -> None:
    owner.market.dividends = (dividend(),)
    run = owner.run(after=timedelta(days=3))
    steps = {step.name: step.detail for step in run.steps}
    assert steps["dividend payments"] == "Practice: US$13.74 from ACME"
    assert owner.market.dividends_wanted[-1] >= {"ACME"}
