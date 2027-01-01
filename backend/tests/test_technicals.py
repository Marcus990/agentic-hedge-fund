from datetime import date, timedelta
from decimal import Decimal

import pytest

from hedgefund.agents.numbers import known_fact_dates
from hedgefund.db.prices import TradingDay
from hedgefund.screener.facts import Measure, measure_facts
from hedgefund.screener.technicals import MIN_DAYS, technicals
from screener_builders import KNOWN_BY, PRICE_DAY

DAYS = 250


def history(closes: list[Decimal], volumes: list[int] | None = None) -> list[TradingDay]:
    """One price a day, ending on the day of the screen."""
    first = PRICE_DAY - timedelta(days=len(closes) - 1)
    amounts = volumes or [1000] * len(closes)
    return [
        TradingDay(first + timedelta(days=n), close, Decimal(amount))
        for n, (close, amount) in enumerate(zip(closes, amounts, strict=True))
    ]


def steady(daily: str = "0.01", days: int = DAYS) -> list[Decimal]:
    return [100 * (1 + Decimal(daily)) ** n for n in range(days)]


def measure(
    closes: list[Decimal],
    *,
    index: dict[date, Decimal] | None = None,
    volumes: list[int] | None = None,
) -> dict[str, Measure]:
    found = technicals(history(closes, volumes), index or {}, "VOO")
    return {item.metric.removeprefix("technicals."): item for item in found}


def test_a_share_that_never_moves_has_no_trend_and_no_risk() -> None:
    found = measure([Decimal(20)] * DAYS)
    assert found.pop("rsi").value == 50
    assert found.pop("recent_volume").value == 1
    assert {item.value for item in found.values()} == {0}


def test_a_steady_rise() -> None:
    found = measure(steady())
    assert found["month_change"].value == Decimal("0.2324")
    assert found["rsi"].value == 100
    assert found["largest_fall"].value == 0
    assert found["volatility"].value == 0
    assert found["compared_with_year_high"].value == 0
    assert (
        found["compared_with_200_day_average"].value > found["compared_with_50_day_average"].value
    )
    assert found["macd_histogram"].value >= 0


def test_a_steady_fall_is_all_loss() -> None:
    found = measure(steady("-0.01"))
    assert found["rsi"].value == 0
    assert found["compared_with_year_low"].value == 0
    assert found["compared_with_200_day_average"].value < 0
    assert found["largest_fall"].value == -found["year_change"].value


def test_the_largest_fall_counts_only_a_low_after_a_high() -> None:
    closes = [Decimal(50)] * 100 + [Decimal(100)] * 50 + [Decimal(70)] * 50 + [Decimal(90)] * 50
    found = measure(closes)
    assert found["largest_fall"].value == Decimal("0.3")
    assert found["compared_with_year_high"].value == Decimal("-0.1")
    assert found["compared_with_year_low"].value == Decimal("0.8")


def test_daily_swings_are_stated_for_a_year() -> None:
    closes = [Decimal(100 if n % 2 else 101) for n in range(DAYS)]
    assert measure(closes)["volatility"].value == pytest.approx(
        Decimal("0.158"), abs=Decimal("0.001")
    )


def test_rsi_follows_wilder() -> None:
    """Twice as much upward as downward movement tends to two thirds."""
    closes = [Decimal(100)]
    for n in range(DAYS - 1):
        closes.append(closes[-1] + (2 if n % 2 else -1))
    assert 60 < measure(closes)["rsi"].value < 72


def test_a_turn_upward_lifts_macd_above_its_signal() -> None:
    closes = steady("-0.005", DAYS - 5)
    closes += [closes[-1] * (1 + Decimal(n) / 50) for n in range(1, 6)]
    assert measure(closes)["macd_histogram"].value > 0


def test_recent_volume_is_compared_with_the_year() -> None:
    found = measure([Decimal(20)] * DAYS, volumes=[1000] * (DAYS - 20) + [3000] * 20)
    assert found["recent_volume"].value == Decimal("2.5862")


def test_the_market_is_measured_over_the_same_days() -> None:
    days = [item.day for item in history(steady())]
    index = {day: Decimal(100 + n) for n, day in enumerate(days)}
    found = measure(steady(), index=index)
    assert found["month_change_of_market"].value == Decimal("0.0640")
    assert "VOO" in found["year_change_of_market"].text
    del index[days[0]]
    assert "year_change_of_market" not in measure(steady(), index=index)


def test_a_new_share_has_no_measures() -> None:
    assert technicals(history(steady(days=MIN_DAYS - 1)), {}, "VOO") == ()
    assert technicals(history(steady(days=MIN_DAYS)), {}, "VOO")


def test_facts_name_their_day() -> None:
    measures = technicals(history(steady()), {}, "VOO")
    facts = measure_facts("ACME", PRICE_DAY, measures, retrieved_at=KNOWN_BY)
    assert len({fact.id for fact in facts}) == len(measures)
    assert all(PRICE_DAY in known_fact_dates([fact]) for fact in facts)
