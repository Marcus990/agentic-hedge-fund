"""Technical signals, as moomoo works them out."""

import re
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import partial
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from hedgefund.clock import market_date
from hedgefund.collectors.records.base import Record
from hedgefund.collectors.records.quotes import QuoteReader, gather
from hedgefund.domain.checkups import Subject

_ENGLISH = "2"
_EVENT_DAYS, _MOST_EVENTS = 14, 8
_FEWEST_SIMILAR = 20
_EVENT = re.compile(r"\[timestamp: (\d{10})\]\n([A-Z][\w ,.%()/+-]{5,200}\.)(?=\n|$)")
"""Only plain sentences are passed on, because an agent reads them."""
_TWO_PLACES = Decimal("0.01")
_NAMES = {
    "AR_26": "AR, 26 days",
    "BIAS_24": "distance from the 24-day average",
    "BOLL_20_2": "Bollinger bands, 20 days (upper, middle, lower)",
    "BR_26": "BR, 26 days",
    "CCI_14": "CCI, 14 days",
    "KDJ_9_3_3": "KDJ (K, D, J)",
    "MACD_12_26_9": "MACD (line, signal, histogram)",
    "MA_5_10_20_30_60": "average price over 5, 10, 20, 30 and 60 days",
    "OSC_20": "OSC, 20 days",
    "PSY_12": "share of rising days among 12",
    "RSI_6": "RSI, 6 days",
    "RSI_12": "RSI, 12 days",
    "RSI_24": "RSI, 24 days",
    "VR_26": "volume ratio, 26 days",
    "WMSR_13": "Williams %R, 13 days",
}
"""Only these are passed on, so that an agent never meets a name that nobody checked."""
_FRACTIONS = frozenset(
    {"AR_26", "BIAS_24", "BR_26", "KDJ_9_3_3", "PSY_12", "RSI_6", "RSI_12", "RSI_24"}
    | {"VR_26", "WMSR_13"}
)
"""moomoo writes 0.43 where charts show 43."""
_WORDS = {
    "SEVERELY_OVER_BOUGHT": "far overbought",
    "OVER_BOUGHT": "overbought",
    "NEUTRAL": "neutral",
    "OVER_SOLD": "oversold",
    "SEVERELY_OVER_SOLD": "far oversold",
}


class _Indicator(BaseModel):
    name: str = Field(alias="indicator_name")
    polarity: str
    values: Annotated[list[Decimal], Field(min_length=1, max_length=5)]

    @property
    def words(self) -> str:
        scale = 100 if self.name in _FRACTIONS else 1
        values = ", ".join(f"{(value * scale).quantize(_TWO_PLACES):f}" for value in self.values)
        return f"{_NAMES[self.name]}: {values} ({_WORDS[self.polarity]})"


class _Indicators(BaseModel):
    items: list[_Indicator] = Field(default_factory=list)
    updated: int = Field(0, alias="update_time")


class _Events(BaseModel):
    content: str | None = None


class _Similar(BaseModel):
    count: int = Field(0, alias="similar_count")
    rose: int = Field(0, alias="up_count")
    fell: int = Field(0, alias="down_count")


class _PastPatterns(BaseModel):
    count: int = Field(alias="total_count")
    won: Decimal = Field(alias="profit_prob")


class _Shape(BaseModel):
    name: str = Field("NONE", alias="shape_name", pattern=r"^[A-Z0-9_]{1,40}$")
    direction: Literal["BULLISH", "BEARISH", "NONE"] = "NONE"
    past: _PastPatterns | None = Field(None, alias="backtest_statistic")


class PriceSignals:
    name = "signals"

    def __init__(self, quotes: QuoteReader) -> None:
        self._quotes = quotes

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        symbol, today = company.symbol, now.date()
        return gather(
            self.name,
            (
                partial(self._indicators, symbol),
                partial(self._events, symbol),
                partial(self._pattern, symbol, today),
                partial(self._similar, symbol, today),
            ),
        )

    def _indicators(self, symbol: str) -> Iterator[Record]:
        found = self._quotes.read(symbol, "indicator-polarity", _Indicators)
        known = [
            item
            for item in (found.items if found else ())
            if item.name in _NAMES and item.polarity in _WORDS
        ]
        if found is None or not known:
            return
        day = day_of(found.updated)
        rows = "; ".join(item.words for item in sorted(known, key=lambda item: item.name))
        yield Record(kind="indicators", text=f"Daily indicators on {day}. {rows}", published_on=day)

    def _events(self, symbol: str) -> Iterator[Record]:
        """What changed on the chart lately, such as one average crossing another."""
        found = self._quotes.read(
            symbol, "unusual/technical", _Events, language_id=_ENGLISH, time_range=str(_EVENT_DAYS)
        )
        events = [
            (day_of(int(seconds) * 1000), sentence)
            for seconds, sentence in _EVENT.findall((found and found.content) or "")
        ]
        if not events:
            return
        events = sorted(dict.fromkeys(events), reverse=True)[:_MOST_EVENTS]
        rows = " ".join(f"{day}: {sentence}" for day, sentence in events)
        yield Record(kind="events", text=f"Changes on the chart. {rows}", published_on=events[0][0])

    def _pattern(self, symbol: str, today: date) -> Iterator[Record]:
        found = self._quotes.read(symbol, "kline-shape", _Shape)
        if found is None or found.direction == "NONE":
            return
        past = (
            f". It paid off in {found.past.won:.0f}% of {found.past.count} earlier cases"
            if found.past
            else ""
        )
        name, side = found.name.replace("_", " ").lower(), found.direction.lower()
        yield Record(
            kind="pattern",
            text=f"Chart pattern on {today}: {name}, which counts as {side}{past}",
            published_on=today,
        )

    def _similar(self, symbol: str, today: date) -> Iterator[Record]:
        found = self._quotes.read(symbol, "similar-kline", _Similar)
        if found is None or found.count < _FEWEST_SIMILAR:
            return
        yield Record(
            kind="similar_charts",
            text=(
                f"{found.count} past charts of other shares looked most like this one on {today}. "
                f"Afterwards {found.rose} rose and {found.fell} fell"
            ),
            published_on=today,
        )


def day_of(milliseconds: int) -> date:
    return market_date(datetime.fromtimestamp(milliseconds / 1000, UTC))
