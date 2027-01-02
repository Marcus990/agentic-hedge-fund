"""Technical signals and the flow of large orders, as moomoo works them out."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from hedgefund.clock import market_date
from hedgefund.collectors.records.base import Record
from hedgefund.collectors.records.quotes import QuoteReader
from hedgefund.domain.checkups import Subject

_DAYS, _LATEST = 20, 5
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


class _Flow(BaseModel):
    at: int = Field(alias="capital_flow_item_time")
    net: Decimal = Field(alias="main_in_flow")


class _Flows(BaseModel):
    days: list[_Flow] = Field(default_factory=list, alias="flow_list")


class PriceSignals:
    name = "signals"

    def __init__(self, quotes: QuoteReader) -> None:
        self._quotes = quotes

    def records(
        self,
        company: Subject,
        now: datetime,  # noqa: ARG002 - the answers carry their own days
    ) -> tuple[Record, ...]:
        return (*self._indicators(company.symbol), *self._money_flow(company.symbol))

    def _indicators(self, symbol: str) -> Iterator[Record]:
        found = self._quotes.read(symbol, "indicator-polarity", _Indicators)
        known = [
            item
            for item in (found.items if found else ())
            if item.name in _NAMES and item.polarity in _WORDS
        ]
        if found is None or not known:
            return
        day = _day(found.updated)
        rows = "; ".join(item.words for item in sorted(known, key=lambda item: item.name))
        yield Record(kind="indicators", text=f"Daily indicators on {day}. {rows}", published_on=day)

    def _money_flow(self, symbol: str) -> Iterator[Record]:
        found = self._quotes.read(symbol, "capital-flow/history", _Flows, count=str(_DAYS))
        if found is None or len(found.days) < _DAYS:
            return
        days = sorted(found.days, key=lambda day: day.at)
        last = _day(days[-1].at)
        buying = sum(day.net > 0 for day in days)
        yield Record(
            kind="money_flow",
            text=(
                f"Large orders over {_DAYS} trading days to {last}: "
                f"{_net(sum((day.net for day in days), Decimal(0)))}, with more buying than "
                f"selling on {buying} of them. Over the latest {_LATEST} days: "
                f"{_net(sum((day.net for day in days[-_LATEST:]), Decimal(0)))}"
            ),
            published_on=last,
        )


def _net(amount: Decimal) -> str:
    side: Literal["buying", "selling"] = "buying" if amount >= 0 else "selling"
    return f"net {side} of {abs(amount) / 1_000_000:.1f} million"


def _day(milliseconds: int) -> date:
    return market_date(datetime.fromtimestamp(milliseconds / 1000, UTC))
