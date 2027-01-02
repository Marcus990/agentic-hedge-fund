"""Who buys and sells a share: large orders, short sellers, option traders and owners."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import partial

from pydantic import BaseModel, Field

from hedgefund.collectors.records.base import Record
from hedgefund.collectors.records.quotes import QuoteReader, gather
from hedgefund.collectors.records.signals import day_of
from hedgefund.domain.checkups import Subject

_DAYS, _LATEST = 20, 5
_OPTION_DAYS = timedelta(days=30)


class _Flow(BaseModel):
    at: int = Field(alias="capital_flow_item_time")
    net: Decimal = Field(alias="main_in_flow")


class _Flows(BaseModel):
    days: list[_Flow] = Field(default_factory=list, alias="flow_list")


class _ShortDay(BaseModel):
    day: date = Field(alias="timestamp_str")
    share: Decimal = Field(alias="short_percent")


class _ShortDays(BaseModel):
    days: list[_ShortDay] = Field(default_factory=list, alias="items")


class _OptionDay(BaseModel):
    day: date = Field(alias="time")
    calls: Decimal = Field(alias="call_volume")
    puts: Decimal = Field(alias="put_volume")


class _OptionDays(BaseModel):
    days: list[_OptionDay] = Field(default_factory=list, alias="statistics")


class _Swings(BaseModel):
    expected: Decimal | None = Field(None, alias="underlying_iv")
    past: Decimal | None = Field(None, alias="underlying_hv")


class _Cost(BaseModel):
    at: int = Field(alias="timestamp")
    average: Decimal | None = Field(None, alias="avg_cost")
    winning: Decimal | None = Field(None, alias="profit_ratio")


class _Costs(BaseModel):
    days: list[_Cost] = Field(default_factory=list, alias="items")


class TradingFlows:
    name = "flows"

    def __init__(self, quotes: QuoteReader) -> None:
        self._quotes = quotes

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        symbol, today = company.symbol, now.date()
        return gather(
            self.name,
            (
                partial(self._money_flow, symbol),
                partial(self._short_sales, symbol),
                partial(self._options, symbol, today),
                partial(self._swings, symbol, today),
                partial(self._cost, symbol),
            ),
        )

    def _money_flow(self, symbol: str) -> Iterator[Record]:
        found = self._quotes.read(symbol, "capital-flow/history", _Flows, count=str(_DAYS))
        if found is None or len(found.days) < _DAYS:
            return
        days = sorted(found.days, key=lambda day: day.at)
        last = day_of(days[-1].at)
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

    def _short_sales(self, symbol: str) -> Iterator[Record]:
        found = self._quotes.read(symbol, "short/daily-volume", _ShortDays, count=str(_DAYS))
        if found is None or len(found.days) < _DAYS:
            return
        days = sorted(found.days, key=lambda item: item.day)
        last, average = days[-1], sum((item.share for item in days), Decimal(0)) / len(days)
        yield Record(
            kind="short_sales",
            text=(
                f"Short sales were {last.share:.1f}% of trading on {last.day}, against "
                f"{average:.1f}% on average over {len(days)} trading days"
            ),
            published_on=last.day,
            value=last.share,
            unit="percent",
        )

    def _options(self, symbol: str, today: date) -> Iterator[Record]:
        found = self._quotes.read(
            symbol,
            "option-underlying-his-statistic",
            _OptionDays,
            begin_time=str(today - _OPTION_DAYS),
            end_time=str(today),
        )
        days = sorted(
            (item for item in (found.days if found else ()) if item.calls + item.puts > 0),
            key=lambda item: item.day,
        )
        if len(days) <= _LATEST:
            return
        yield Record(
            kind="options",
            text=(
                f"Options traded for a fall, for each one for a rise: {_puts_per_call(days)} since "
                f"{days[0].day}, and {_puts_per_call(days[-_LATEST:])} over the latest {_LATEST} "
                f"trading days to {days[-1].day}"
            ),
            published_on=days[-1].day,
        )

    def _swings(self, symbol: str, today: date) -> Iterator[Record]:
        found = self._quotes.read(symbol, "option-chain-statistic", _Swings)
        if found is None or not found.expected or not found.past:
            return
        yield Record(
            kind="expected_swings",
            text=(
                f"Yearly swings that option prices expected on {today}: {found.expected:.0f}%, "
                f"against {found.past:.0f}% lately"
            ),
            published_on=today,
            value=found.expected,
            unit="percent",
        )

    def _cost(self, symbol: str) -> Iterator[Record]:
        found = self._quotes.read(symbol, "chip-distribution", _Costs)
        for item in found.days[:1] if found else ():
            if item.average is None or item.winning is None:
                return
            day = day_of(item.at * 1000)
            yield Record(
                kind="owners_cost",
                text=(
                    f"Owners paid an estimated {item.average:f} a share on average, and "
                    f"{item.winning:.0f}% of shares were in profit on {day}"
                ),
                published_on=day,
                value=item.average,
            )


def _puts_per_call(days: list[_OptionDay]) -> str:
    calls = sum((item.calls for item in days), Decimal(0))
    return f"{sum((item.puts for item in days), Decimal(0)) / calls:.2f}" if calls else "unknown"


def _net(amount: Decimal) -> str:
    side = "buying" if amount >= 0 else "selling"
    return f"net {side} of {abs(amount) / 1_000_000:.1f} million"
