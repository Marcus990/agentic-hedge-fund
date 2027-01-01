import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal

from agent_factories import make_scorecard
from hedgefund.api.readers import Results, TrackRecord
from hedgefund.db.dividends import Dividend, DividendRepository
from hedgefund.db.orders import CashMovement, CashReason, OrderRepository
from hedgefund.db.prices import PriceBar, PriceRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.domain.portfolio import OrderSide, OrderTicket
from hedgefund.domain.records import ResearchRun
from hedgefund.domain.research import AgentRole, Pitch
from hedgefund.pipeline.dividends import DividendBook
from hedgefund.pipeline.performance import FORECASTERS, StoredPerformance
from hedgefund.pipeline.scorer import StoredScorer
from trade_factories import make_pitch

TUESDAY, APRIL = date(2026, 1, 6), date(2026, 4, 6)


class History:
    """Pitches on Monday, scored from Tuesday's close until 6 April."""

    def __init__(self, database: sqlite3.Connection, now: datetime) -> None:
        self.now = now
        self.orders = OrderRepository(database, PRACTICE_ACCOUNT_ID)
        self.research = ResearchRepository(database)
        self.prices = PriceRepository(database)
        self.dividends = DividendRepository(database)
        self.prices.replace_splits(
            (), since=date(2025, 1, 1), through=date(2026, 12, 31), retrieved_at=now
        )
        self.orders.add_cash(
            CashMovement(reason=CashReason.DEPOSIT, amount=Decimal(10_000), occurred_at=now)
        )

    def close(self, day: date, **prices: int) -> None:
        bars = [
            PriceBar(symbol, *(Decimal(price),) * 4, Decimal(1)) for symbol, price in prices.items()
        ]
        self.prices.record_open_day(day, bars, self.now)

    def pitch(self, symbol: str) -> Pitch:
        run, pitch = ResearchRun(started_at=self.now, cutoff=self.now), make_pitch(symbol=symbol)
        self.research.add_run(run)
        self.research.add_pitch(run.id, pitch)
        return pitch

    def opinion(self, symbol: str, score: int, *, agent: AgentRole, days: int = 0) -> None:
        moment = self.now + timedelta(days=days)
        run = ResearchRun(started_at=moment, cutoff=moment)
        self.research.add_run(run)
        card = make_scorecard(moment, symbol=symbol, score=score, agent=agent)
        self.research.add_scorecard(run.id, card)

    def order(self, pitch: Pitch) -> OrderTicket:
        ticket = OrderTicket(
            account_id=PRACTICE_ACCOUNT_ID,
            pitch_id=pitch.id,
            symbol=pitch.symbol,
            side=OrderSide.BUY,
            quantity=5,
            limit_price=Decimal(100),
            created_at=self.now,
            expires_at=self.now + timedelta(hours=1),
        )
        self.orders.add_ticket(ticket)
        return ticket

    def reader(self) -> StoredPerformance:
        return StoredPerformance(
            [self.orders],
            self.research,
            StoredScorer(
                self.prices,
                DividendBook(self.dividends, self.orders, self.prices),
                index_symbol="INDX",
            ),
        )

    def records(self) -> dict[str, TrackRecord]:
        reader = self.reader()
        return {record.name: record for record in reader.track_records()}


def test_ideas_are_grouped_by_what_happened_to_them(
    database: sqlite3.Connection, now: datetime
) -> None:
    history = History(database, now)
    bought = history.order(history.pitch("BUYS"))
    history.orders.record_fill(bought.id, price=Decimal(100), fees=Decimal(2), filled_at=now)
    history.order(history.pitch("SKIP"))
    history.pitch("STOP")
    history.pitch("GONE")
    history.close(TUESDAY, INDX=100, BUYS=100, SKIP=100, STOP=100, GONE=100)
    history.close(APRIL, INDX=110, BUYS=120, SKIP=90, STOP=100)

    records = history.records()
    # Fees to buy and sell 5 shares are 4 x US$0.995, rounded per part, over US$500.
    approved = records["Ideas you approved"]
    assert (approved.average_return, approved.index_return) == (Decimal("0.192"), Decimal("0.1"))
    assert records["Ideas you passed on"].average_return == Decimal("-0.108")
    blocked = records["Ideas the rules blocked"]
    assert (blocked.finished_ideas, blocked.unscored_ideas) == (1, 1)
    assert records["Every idea"].finished_ideas == 3


def test_a_recent_idea_has_no_result_yet(database: sqlite3.Connection, now: datetime) -> None:
    history = History(database, now)
    history.pitch("ACME")
    assert history.records()["Every idea"] == TrackRecord(name="Every idea", finished_ideas=0)
    history.close(TUESDAY, INDX=100, ACME=5000)
    record = history.records()["Every idea"]
    assert (record.finished_ideas, record.unscored_ideas, record.average_return) == (0, 0, None)


def test_results_include_dividends_after_tax(database: sqlite3.Connection, now: datetime) -> None:
    history = History(database, now)
    history.pitch("ACME")
    history.close(TUESDAY, INDX=100, ACME=100)
    history.close(APRIL, INDX=100, ACME=100)
    before = history.records()["Every idea"]
    paid = [
        Dividend(id="early", symbol="ACME", ex_date=TUESDAY, amount=Decimal(50)),
        Dividend(id="counts", symbol="ACME", ex_date=date(2026, 3, 2), amount=Decimal(10)),
        Dividend(id="index", symbol="INDX", ex_date=APRIL, amount=Decimal(2)),
    ]
    history.dividends.replace(["ACME", "INDX"], TUESDAY, paid)
    after = history.records()["Every idea"]
    assert before.average_return is not None
    assert after.average_return == before.average_return + Decimal("0.085")
    assert (before.index_return, after.index_return) == (0, Decimal("0.017"))


def test_each_analyst_is_judged_by_what_it_liked_and_doubted(
    database: sqlite3.Connection, now: datetime
) -> None:
    history = History(database, now)
    accounts, scout = AgentRole.FUNDAMENTALS, AgentRole.CREATOR_CROWD
    history.opinion("GOOD", 5, agent=accounts)
    history.opinion("ALSO", 4, agent=accounts)
    history.opinion("GONE", 4, agent=accounts)
    history.opinion("CALM", 3, agent=accounts)
    history.opinion("POOR", 1, agent=accounts)
    history.opinion("GOOD", 1, agent=AgentRole.FILINGS)
    history.opinion("GOOD", 5, agent=scout)
    history.close(TUESDAY, INDX=100, GOOD=100, ALSO=100, GONE=100, CALM=100, POOR=100)
    history.close(APRIL, INDX=110, GOOD=130, ALSO=110, CALM=500, POOR=80)

    records = {record.agent: record for record in history.reader().agent_records()}
    assert tuple(records) == FORECASTERS
    assert scout not in records
    rise = Decimal("0.1")
    assert records[accounts].liked == Results(
        finished_ideas=2, unscored_ideas=1, average_return=Decimal("0.2"), index_return=rise
    )
    assert records[accounts].doubted == Results(
        finished_ideas=1, average_return=Decimal("-0.2"), index_return=rise
    )
    assert records[AgentRole.FILINGS].doubted.average_return == Decimal("0.3")
    assert records[AgentRole.CATALYST].liked == Results(finished_ideas=0)


def test_repeating_an_opinion_does_not_count_twice(
    database: sqlite3.Connection, now: datetime
) -> None:
    history = History(database, now)
    agent = AgentRole.FUNDAMENTALS
    for days, score in ((0, 4), (21, 5), (42, 2), (92, 4)):
        history.opinion("ACME", score, agent=agent, days=days)
    start, months = now.date(), timedelta(days=1)
    for day in (1, 22, 43, 93, 115, 136, 186):
        history.close(start + day * months, INDX=100, ACME=100 + day)
    [record] = [item for item in history.reader().agent_records() if item.agent is agent]
    assert (record.liked.finished_ideas, record.doubted.finished_ideas) == (2, 1)
