import sqlite3
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from hedgefund.agents.model import BudgetExceededError, UnknownPriceError
from hedgefund.agents.spending import ANTHROPIC_PRICES, SpendingGuard
from hedgefund.config import Settings
from hedgefund.db.model_calls import ModelCallRepository
from hedgefund.domain.spending import ModelCall, TokenUsage

SONNET = "claude-sonnet-5-6"
MILLION = 1_000_000


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self.time = now

    def now(self) -> datetime:
        return self.time


@pytest.fixture
def clock(now: datetime) -> FakeClock:
    return FakeClock(now)


@pytest.fixture
def calls(database: sqlite3.Connection) -> ModelCallRepository:
    return ModelCallRepository(database)


def make_guard(
    calls: ModelCallRepository, clock: FakeClock, daily: str = "10", monthly: str = "25"
) -> SpendingGuard:
    return SpendingGuard(
        calls, clock, daily_limit_usd=Decimal(daily), monthly_limit_usd=Decimal(monthly)
    )


def reserve(guard: SpendingGuard, output: int = MILLION, model: str = SONNET) -> ModelCall:
    """One million Sonnet output tokens cost exactly $10."""
    return guard.reserve(model=model, purpose="test", max_input_tokens=0, max_output_tokens=output)


def test_cost_adds_every_token_category() -> None:
    usage = TokenUsage(input=MILLION, cache_write=MILLION, cache_read=MILLION, output=MILLION)
    assert ANTHROPIC_PRICES.price(SONNET).cost(usage) == Decimal("14.60")
    assert ANTHROPIC_PRICES.price("claude-opus-5-6").cost(usage) == Decimal("29.20")


def test_default_models_have_a_price() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    for model in (settings.research_model, settings.decision_model):
        assert ANTHROPIC_PRICES.price(model).output > 0


def test_unknown_price_blocks_the_call(calls: ModelCallRepository, clock: FakeClock) -> None:
    with pytest.raises(UnknownPriceError, match="claude-unlisted"):
        reserve(make_guard(calls, clock), model="claude-unlisted")
    assert calls.since(clock.time) == ()


def test_a_call_may_use_the_budget_exactly_but_not_pass_it(
    calls: ModelCallRepository, clock: FakeClock
) -> None:
    guard = make_guard(calls, clock)
    reserve(guard)
    with pytest.raises(BudgetExceededError, match="daily"):
        reserve(guard, output=1)
    assert len(calls.since(clock.time)) == 1


def test_settling_frees_what_was_not_used(calls: ModelCallRepository, clock: FakeClock) -> None:
    guard = make_guard(calls, clock)
    call = reserve(guard)
    guard.settle(call, TokenUsage(input=1000, output=500))
    stored = calls.get(call.id)
    assert stored is not None
    assert stored.cost_usd == Decimal("0.007")
    assert stored.settled_at == clock.time
    reserve(guard, output=MILLION // 2)


def test_unsettled_calls_keep_their_full_cost(calls: ModelCallRepository, clock: FakeClock) -> None:
    reserve(make_guard(calls, clock))
    assert calls.spent_since(clock.time) == Decimal(10)


def test_daily_budget_resets_at_midnight_utc(calls: ModelCallRepository, clock: FakeClock) -> None:
    guard = make_guard(calls, clock)
    clock.time = datetime(2026, 1, 5, 23, 59, 59, 999999, tzinfo=UTC)
    reserve(guard)
    clock.time += timedelta(microseconds=1)
    reserve(guard)


def test_monthly_budget_spans_days_and_resets(calls: ModelCallRepository, clock: FakeClock) -> None:
    guard = make_guard(calls, clock)
    for _ in range(2):
        reserve(guard)
        clock.time += timedelta(days=1)
    with pytest.raises(BudgetExceededError, match="monthly"):
        reserve(guard)
    clock.time = datetime(2026, 2, 1, tzinfo=UTC)
    reserve(guard)


def test_settled_calls_cannot_change(
    calls: ModelCallRepository, clock: FakeClock, database: sqlite3.Connection
) -> None:
    guard = make_guard(calls, clock)
    call = reserve(guard)
    guard.settle(call, TokenUsage())
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        guard.settle(call, TokenUsage())
    with pytest.raises(sqlite3.IntegrityError, match="permanent"):
        database.execute("DELETE FROM model_calls")


def test_settling_needs_a_reservation_and_a_time(
    calls: ModelCallRepository, clock: FakeClock
) -> None:
    call = ModelCall(
        model=SONNET, purpose="test", created_at=clock.time, usage=TokenUsage(), cost_usd=Decimal(0)
    )
    with pytest.raises(ValueError, match="settlement time"):
        calls.settle(call)
    with pytest.raises(LookupError, match="never reserved"):
        calls.settle(call.model_copy(update={"settled_at": clock.time}))
    assert calls.get(call.id) is None
