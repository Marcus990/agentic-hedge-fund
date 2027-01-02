"""What a share costs next to profit, sales and assets, ready-made by the broker.

Each ratio comes with its yardsticks, because a number alone does not say whether it is high.
"""

import re
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal
from functools import partial
from typing import Annotated

from pydantic import AliasPath, BaseModel, BeforeValidator, Field

from hedgefund.collectors.records.base import Record
from hedgefund.collectors.records.quotes import QuoteReader, gather
from hedgefund.domain.checkups import Subject

_RATIOS = {
    "1": ("price_to_earnings", "Price to earnings"),
    "2": ("price_to_book", "Price to book value"),
    "3": ("price_to_sales", "Price to sales"),
}
_FIVE_YEARS = "6"
_KEY_FIGURES, _QUARTERS = "4", "10"
_YEARS = 5
_FIGURES = {
    "Gross Margin": "gross margin",
    "Operating Margin": "operating margin",
    "Net Margin": "net margin",
    "ROE": "return on equity",
    "ROIC": "return on invested capital",
    "FCF to Net Income": "free cash flow as a share of profit",
    "Debt to Asset Ratio": "debt as a share of assets",
    "Current Ratio": "current ratio",
    "Interest Coverage": "profit before interest and tax, as a multiple of interest",
}
"""Those that say most about quality and safety. The broker names them like this."""


_INDUSTRY = re.compile(r"[\w &,./()'\u2013\u2014-]{1,60}")


def _plain(name: object) -> str:
    """An odd name is left out, because an agent would read it."""
    return name if isinstance(name, str) and _INDUSTRY.fullmatch(name) else ""


class _Point(BaseModel):
    day: date = Field(alias="time_str")


class _Ratio(BaseModel):
    """Zero means that the broker does not know."""

    now: Decimal = Field(Decimal(0), validation_alias=AliasPath("trend", "current_value"))
    past: Decimal = Field(Decimal(0), validation_alias=AliasPath("trend", "average_value"))
    rank: Decimal = Field(Decimal(0), validation_alias=AliasPath("trend", "valuation_percentile"))
    ahead: Decimal = Field(Decimal(0), validation_alias=AliasPath("trend", "forward_value"))
    days: list[_Point] = Field(
        default_factory=list, validation_alias=AliasPath("trend", "historical_items")
    )
    industry: Annotated[str, BeforeValidator(_plain)] = Field(
        "", validation_alias=AliasPath("plate_distribution", "plate_name")
    )
    industry_average: Decimal = Field(
        Decimal(0), validation_alias=AliasPath("plate_distribution", "plate_average_value")
    )
    market: Decimal = Field(
        Decimal(0), validation_alias=AliasPath("market_distribution", "median_value")
    )


class _Figure(BaseModel):
    name: str = Field(alias="display_name")
    value: Decimal | None = Field(None, alias="data")
    change: Decimal | None = Field(None, alias="yoy")
    form: str = Field("", alias="value_type")

    @property
    def words(self) -> str:
        unit = "%" if self.form == "percent" else ""
        change = (
            f" ({self.change:+.1f}% relative to a year earlier)" if self.change is not None else ""
        )
        return f"{_FIGURES[self.name]} {self.value:.1f}{unit}{change}"


class _Report(BaseModel):
    period: str = Field(alias="period_text", pattern=r"^\d{4}/(Q[1-4]|H[12]|FY)$")
    figures: list[_Figure] = Field(default_factory=list, alias="item_list")


class _Reports(BaseModel):
    reports: list[_Report] = Field(default_factory=list, alias="report_list")


class _Paid(BaseModel):
    year: str = Field(pattern=r"^\d{4}$")
    amount: Decimal = Field(alias="annual_dividend_per_share")


class _Dividends(BaseModel):
    share_yield: Decimal | None = Field(None, alias="dividend_yield_ttm")
    payout: Decimal | None = Field(None, alias="payout_ratio_lfy")
    years: list[_Paid] | None = Field(None, alias="annual_dividends")


class PublishedRatios:
    name = "valuation"

    def __init__(self, quotes: QuoteReader) -> None:
        self._quotes = quotes

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        symbol, today = company.symbol, now.date()
        return gather(
            self.name,
            (
                *(partial(self._ratio, symbol, today, kind) for kind in _RATIOS),
                partial(self._key_figures, symbol, today),
                partial(self._dividends, symbol, today),
            ),
        )

    def _ratio(self, symbol: str, today: date, kind: str) -> Iterator[Record]:
        found = self._quotes.read(
            symbol, "valuation/detail", _Ratio, valuation_type=kind, interval_type=_FIVE_YEARS
        )
        if found is None or found.now <= 0 or not found.days:
            return
        metric, name = _RATIOS[kind]
        day = min(max(point.day for point in found.days), today)
        yardsticks = [f"{name} on {day}: {found.now:.2f}"]
        if found.past > 0:
            yardsticks.append(
                f"Its own average since {min(point.day for point in found.days)}: "
                f"{found.past:.2f}, and it was lower than now on {found.rank:.0f}% of the days"
            )
        if found.industry and found.industry_average > 0:
            yardsticks.append(f"Average of {found.industry}: {found.industry_average:.2f}")
        if found.market > 0:
            yardsticks.append(f"Median of all US companies: {found.market:.2f}")
        if found.ahead > 0:
            yardsticks.append(f"On the figures that analysts expect: {found.ahead:.2f}")
        yield Record(
            kind=metric,
            text=". ".join(yardsticks),
            published_on=day,
            value=found.now,
            unit="ratio",
        )

    def _key_figures(self, symbol: str, today: date) -> Iterator[Record]:
        found = self._quotes.read(
            symbol,
            "financials/statements",
            _Reports,
            statement_type=_KEY_FIGURES,
            financial_type=_QUARTERS,
            limit="1",
        )
        for report in found.reports[:1] if found else ():
            known = {item.name: item for item in report.figures if item.value is not None}
            rows = [known[name].words for name in _FIGURES if name in known]
            if rows:
                yield Record(
                    kind="key_figures",
                    text=f"Key figures of {report.period}: {'; '.join(rows)}",
                    published_on=today,
                )

    def _dividends(self, symbol: str, today: date) -> Iterator[Record]:
        found = self._quotes.read(symbol, "corporate-actions/dividend-statistics", _Dividends)
        if found is None or not found.share_yield:
            return
        payout = (
            f", and it pays out {found.payout:.0f}% of its profit"
            if found.payout is not None and found.payout > 0
            else ""
        )
        years = "; ".join(f"{paid.year}: {paid.amount}" for paid in (found.years or [])[:_YEARS])
        yield Record(
            kind="dividends",
            text=(
                f"Dividends of the past year are {found.share_yield:.2f}% of the share price"
                f"{payout}. Paid for each share: {years or 'unknown'}"
            ),
            published_on=today,
            value=found.share_yield,
            unit="percent",
        )
