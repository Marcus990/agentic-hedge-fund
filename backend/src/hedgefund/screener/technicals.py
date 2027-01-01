"""Measures of how a price has moved: trend, risk, momentum and trading.

Code calculates them from stored closes, so the same history always gives the same
answer. They are context about timing and risk. They never count as evidence for a
purchase, because they say nothing about the business.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from itertools import accumulate, pairwise
from statistics import mean, stdev

from hedgefund.db.prices import TradingDay
from hedgefund.screener.facts import Measure

LOOKBACK = timedelta(days=365)
MIN_DAYS = 226
"""Nine in ten trading days of a year. A newer share has no year to measure."""

_DAYS_IN_YEAR = 252
_PLACES = Decimal("0.0001")
_PERIODS = (("month", 21), ("quarter", 63), ("half_year", 126))
_AVERAGES = (50, 200)
_RSI_DAYS = 14
_MACD_FAST, _MACD_SLOW, _MACD_SIGNAL = 12, 26, 9
_RECENT_DAYS = 20


def technicals(
    history: Sequence[TradingDay], index: Mapping[date, Decimal], index_symbol: str
) -> tuple[Measure, ...]:
    """Every measure of one share, oldest day first. Empty without about a year of trading.

    `index` has closes of a market fund, for comparison over the same days.
    """
    if len(history) < MIN_DAYS:
        return ()
    closes = [day.close for day in history]
    first, last = history[0].day, history[-1].day
    year = f"between {first} and {last}"
    return tuple(
        Measure(f"technicals.{name}", unit, value.quantize(_PLACES), text)
        for name, unit, value, text in (
            *_changes(history, index, index_symbol),
            *_distances(closes, year, last),
            ("volatility", "fraction", _volatility(closes), f"yearly size of daily swings, {year}"),
            (
                "largest_fall",
                "fraction",
                _largest_fall(closes),
                f"deepest fall from a closing high to a later low, {year}",
            ),
            (
                "rsi",
                "points",
                _relative_strength(closes),
                f"relative strength index over two weeks of trading, from zero to a hundred, "
                f"on {last}",
            ),
            (
                "macd_histogram",
                "fraction",
                _macd_histogram(closes) / closes[-1],
                f"MACD minus its signal line, as a share of the price, on {last}",
            ),
            (
                "recent_volume",
                "ratio",
                _recent_volume(history),
                f"dollar volume of the latest month compared with the daily average {year}",
            ),
        )
    )


type _Row = tuple[str, str, Decimal, str]


def _changes(
    history: Sequence[TradingDay], index: Mapping[date, Decimal], index_symbol: str
) -> Iterable[_Row]:
    """Price changes, each beside the market over the same days. Dividends are left out."""
    last = history[-1]
    for name, days in (*_PERIODS, ("year", len(history) - 1)):
        start = history[-1 - days]
        period = f"without dividends, from {start.day} to {last.day}"
        yield (
            f"{name}_change",
            "fraction",
            last.close / start.close - 1,
            f"price change {period}",
        )
        if start.day in index and last.day in index:
            change = index[last.day] / index[start.day] - 1
            text = f"price change of the market fund {index_symbol} {period}"
            yield f"{name}_change_of_market", "fraction", change, text


def _distances(closes: Sequence[Decimal], year: str, last: date) -> Iterable[_Row]:
    """How far the price is from its averages and extremes."""
    price = closes[-1]
    for days in _AVERAGES:
        average = mean(closes[-days:])
        text = f"price compared with its average over {days} trading days, on {last}"
        yield f"compared_with_{days}_day_average", "fraction", price / average - 1, text
    extremes: tuple[tuple[str, Callable[[Sequence[Decimal]], Decimal]], ...] = (
        ("high", max),
        ("low", min),
    )
    for name, pick in extremes:
        text = f"price compared with the {name}est close {year}"
        yield f"compared_with_year_{name}", "fraction", price / pick(closes) - 1, text


def _volatility(closes: Sequence[Decimal]) -> Decimal:
    changes = [new / old - 1 for old, new in pairwise(closes)]
    return stdev(changes) * Decimal(_DAYS_IN_YEAR).sqrt()


def _largest_fall(closes: Sequence[Decimal]) -> Decimal:
    """A positive size, so that prose can say "fell 30%"."""
    highs = accumulate(closes, max)
    return max(1 - close / high for close, high in zip(closes, highs, strict=True))


def _relative_strength(closes: Sequence[Decimal]) -> Decimal:
    """Wilder's index: the share of recent movement that was upward."""
    moves = [new - old for old, new in pairwise(closes)]
    gain = mean(max(move, Decimal(0)) for move in moves[:_RSI_DAYS])
    loss = mean(max(-move, Decimal(0)) for move in moves[:_RSI_DAYS])
    for move in moves[_RSI_DAYS:]:
        gain += (max(move, Decimal(0)) - gain) / _RSI_DAYS
        loss += (max(-move, Decimal(0)) - loss) / _RSI_DAYS
    total = gain + loss
    return 100 * gain / total if total else Decimal(50)


def _macd_histogram(closes: Sequence[Decimal]) -> Decimal:
    fast, slow = _smoothed(closes, _MACD_FAST), _smoothed(closes, _MACD_SLOW)
    macd = [quick - steady for quick, steady in zip(fast, slow, strict=True)]
    return macd[-1] - _smoothed(macd, _MACD_SIGNAL)[-1]


def _smoothed(values: Sequence[Decimal], days: int) -> list[Decimal]:
    """An exponential average. A year of history makes its starting point irrelevant."""
    weight = Decimal(2) / (days + 1)
    return list(accumulate(values, lambda average, value: average + weight * (value - average)))


def _recent_volume(history: Sequence[TradingDay]) -> Decimal:
    volumes = [day.dollar_volume for day in history]
    usual = mean(volumes)
    return mean(volumes[-_RECENT_DAYS:]) / usual if usual else Decimal(0)
