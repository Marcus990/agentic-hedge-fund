"""Interest rates, inflation and jobs, from the offices that publish them.

They are the same for every company, so these facts have no symbol.
"""

import csv
import io
import logging
from calendar import monthrange
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from http import HTTPStatus

from pydantic import BaseModel, TypeAdapter

from hedgefund.collectors.http import SourceClient, SourceError
from hedgefund.collectors.records.base import RecordFormatError, read
from hedgefund.domain.research import Fact

SOURCE = "economy"
TREASURY_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all"
)
LABOR_URL = "https://api.bls.gov/publicAPI/v1/timeseries/data/{series}"
CANADA_URL = "https://www.bankofcanada.ca/valet/observations/{series}/json"
_US_PRICES, _US_UNEMPLOYMENT = "CUUR0000SA0", "LNS14000000"
_CANADA_RATE, _CANADA_PRICES = "V39079", "V41690973"
_YEAR = timedelta(days=365)
_PLACES = Decimal("0.1")

_log = logging.getLogger(__name__)

type Series = Mapping[date, Decimal]


class _LaborValue(BaseModel):
    year: int
    period: str
    value: str


class _LaborSeries(BaseModel):
    data: list[_LaborValue]


class _LaborResults(BaseModel):
    series: list[_LaborSeries]


class _LaborPage(BaseModel):
    Results: _LaborResults


class _CanadaPage(BaseModel):
    observations: list[dict[str, str | dict[str, str]]]


_LABOR = TypeAdapter(_LaborPage)
_CANADA = TypeAdapter(_CanadaPage)


@dataclass(frozen=True)
class _Reading:
    metric: str
    text: str
    value: Decimal
    day: date
    """The last day that it describes. It became public later, so the time at which it was
    read decides who may know it."""
    url: str


class EconomySource:
    def __init__(self, client: SourceClient) -> None:
        self._client = client

    def facts(self, now: datetime) -> tuple[Fact, ...]:
        """Every reading that could be had. Raises only if there is none at all."""
        today = now.date()
        readers: tuple[Callable[[date], _Reading], ...] = (
            self._us_bonds,
            self._us_inflation,
            self._us_unemployment,
            self._canada_rate,
            self._canada_inflation,
        )
        readings: list[_Reading] = []
        problem: Exception | None = None
        for reader in readers:
            try:
                readings.append(reader(today))
            except (RecordFormatError, SourceError) as error:
                _log.warning("left out a reading of the economy: %s", error)
                problem = error
        if problem is not None and not readings:
            raise problem
        return tuple(_fact(reading, now) for reading in readings)

    def _us_bonds(self, today: date) -> _Reading:
        rows = [row for year in range(today.year - 2, today.year + 1) for row in self._rates(year)]
        long, short = (
            _series({row["Date"]: row.get(name, "") for row in rows}, _us_day)
            for name in ("10 Yr", "2 Yr")
        )
        day = max(long)
        return _Reading(
            metric="us.bonds",
            text=(
                f"US government bonds of 10 years paid {long[day]}% on {day}, and "
                f"{_year_before(long, day)}% a year earlier. Bonds of 2 years paid "
                f"{_year_before(short, day, timedelta(0))}%."
            ),
            value=long[day],
            day=day,
            url="https://home.treasury.gov/resource-center/data-chart-center/interest-rates",
        )

    def _us_inflation(self, today: date) -> _Reading:  # noqa: ARG002
        return _inflation("us", "US", self._labor(_US_PRICES), "https://www.bls.gov/cpi/")

    def _us_unemployment(self, today: date) -> _Reading:  # noqa: ARG002
        rates = self._labor(_US_UNEMPLOYMENT)
        day = max(rates)
        return _Reading(
            metric="us.unemployment",
            text=(
                f"US unemployment was {rates[day]}% in {day:%B %Y}, and "
                f"{_year_before(rates, day)}% a year earlier."
            ),
            value=rates[day],
            day=day,
            url="https://www.bls.gov/cps/",
        )

    def _canada_rate(self, today: date) -> _Reading:
        rates = self._canada(_CANADA_RATE, today)
        day = max(rates)
        return _Reading(
            metric="canada.policy_rate",
            text=(
                f"The Bank of Canada's interest rate was {rates[day]}% on {day}, and "
                f"{_year_before(rates, day)}% a year earlier."
            ),
            value=rates[day],
            day=day,
            url="https://www.bankofcanada.ca/core-functions/monetary-policy/key-interest-rate/",
        )

    def _canada_inflation(self, today: date) -> _Reading:
        prices = self._canada(_CANADA_PRICES, today)
        months = {_month_end(day.year, day.month): value for day, value in prices.items()}
        url = "https://www.bankofcanada.ca/rates/price-indexes/cpi/"
        return _inflation("canada", "Canadian", months, url)

    def _rates(self, year: int) -> list[dict[str, str]]:
        params: dict[str, str | int] = {
            "type": "daily_treasury_yield_curve",
            "field_tdr_date_value": year,
            "_format": "csv",
        }
        try:
            page = self._client.get(TREASURY_URL.format(year=year), params=params).text
        except SourceError as error:
            if error.status == HTTPStatus.NOT_FOUND:  # The year has only just begun.
                return []
            raise
        rows = list(csv.DictReader(io.StringIO(page)))
        if rows and "Date" not in rows[0]:
            raise RecordFormatError("the US Treasury's rates have an unknown format")
        return rows

    def _labor(self, series: str) -> Series:
        """Monthly values, each on the last day of its month. M13 is a yearly average."""
        found = read(_LABOR, self._client.get(LABOR_URL.format(series=series))).Results.series
        return _series(
            {
                f"{item.year}-{item.period[1:]}": item.value
                for part in found
                for item in part.data
                if item.period != "M13"
            },
            lambda text: _month_end(*map(int, text.split("-"))),
        )

    def _canada(self, series: str, today: date) -> Series:
        # Prices come out with a delay, so a year earlier needs more than a year of them.
        params: dict[str, str | int] = {"start_date": (today - 2 * _YEAR).isoformat()}
        page = read(_CANADA, self._client.get(CANADA_URL.format(series=series), params=params))
        found: dict[str, str] = {}
        for row in page.observations:
            day, entry = row.get("d"), row.get(series)
            if isinstance(day, str) and isinstance(entry, dict):
                found[day] = entry.get("v", "")
        return _series(found, date.fromisoformat)


def _inflation(place: str, name: str, prices: Series, url: str) -> _Reading:
    """How much more the same things cost than in the same month a year earlier."""
    day = max(prices)
    before = prices.get(_month_end(day.year - 1, day.month))
    if not before:
        raise RecordFormatError(f"{name} prices of a year earlier are missing")
    rise = (100 * (prices[day] / before - 1)).quantize(_PLACES)
    return _Reading(
        metric=f"{place}.inflation",
        text=f"{name} consumer prices changed by {rise}% in the year to {day:%B %Y}.",
        value=rise,
        day=day,
        url=url,
    )


def _series(values: Mapping[str, str], read_day: Callable[[str], date]) -> Series:
    """Values by day. Days without a number, such as holidays, are left out."""
    found: dict[date, Decimal] = {}
    for text, value in values.items():
        try:
            number = Decimal(value)
        except InvalidOperation:
            continue
        try:
            day = read_day(text)
        except ValueError as error:
            raise RecordFormatError(f"{text!r} is not a date") from error
        if number.is_finite():
            found[day] = number
    if not found:
        raise RecordFormatError("a series about the economy is empty")
    return found


def _year_before(series: Series, day: date, ago: timedelta = _YEAR) -> Decimal:
    """The last value known by then, because nothing is published on weekends."""
    earlier = [known for known in series if known <= day - ago]
    if not earlier:
        raise RecordFormatError("a series about the economy is too short")
    return series[max(earlier)]


def _us_day(text: str) -> date:
    month, day, year = map(int, text.split("/"))
    return date(year, month, day)


def _month_end(year: int, month: int) -> date:
    return date(year, month, monthrange(year, month)[1])


def _fact(reading: _Reading, now: datetime) -> Fact:
    return Fact(
        id=f"{SOURCE}:{reading.metric}:{reading.day}:{reading.value}",
        source=SOURCE,
        source_url=reading.url,
        metric=f"{SOURCE}.{reading.metric}",
        value=reading.value,
        unit="percent",
        text=reading.text,
        published_at=datetime.combine(reading.day, time.min, tzinfo=now.tzinfo),
        retrieved_at=now,
    )
