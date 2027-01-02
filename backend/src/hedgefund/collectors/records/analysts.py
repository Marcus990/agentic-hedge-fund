"""What Wall Street analysts think of a company, and how often they were right.

moomoo passes on ratings and track records collected by TipRanks, and Morningstar's own.
"""

from collections.abc import Iterator, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

from hedgefund.collectors.records.base import MOST_RECORDS, Record
from hedgefund.collectors.records.quotes import QuoteReader
from hedgefund.domain.checkups import Subject

LOOKBACK = timedelta(days=90)
_RATINGS = {1: "sell", 2: "hold", 3: "buy"}
_BY_ANALYST, _LARGEST_PAGE = "2", "20"
_LINKS = "https://www.tipranks.com/"
_QUARTERS = 4


def _first_ten(text: object) -> object:
    """moomoo gives a time, and only the day matters."""
    return text[:10] if isinstance(text, str) else text


type _Day = Annotated[date, BeforeValidator(_first_ten)]
type _Name = Annotated[str, Field(max_length=60, pattern=r"^[^\W\d_][\w .,&'\u2019()-]*$")]


class _Consensus(BaseModel):
    total: int = 0
    strong_buy: Decimal = Decimal(0)
    buy: Decimal = Decimal(0)
    hold: Decimal = Decimal(0)
    underperform: Decimal = Decimal(0)
    sell: Decimal = Decimal(0)
    average: Decimal | None = None
    highest: Decimal | None = None
    lowest: Decimal | None = None
    day: _Day | None = Field(None, alias="update_time_str")


class _Rating(BaseModel):
    rating: int
    target: Decimal | None = Field(None, alias="target_price")
    day: _Day = Field(alias="recommendation_date_str")
    url: str | None = Field(None, alias="rating_url")

    @property
    def words(self) -> str:
        target = f" with a price target of {self.target:f}" if self.target else ""
        return f"{_RATINGS[self.rating]}{target}"


class _Person(BaseModel):
    name: _Name = Field(alias="analyst_name")
    stars: Decimal | None = Field(None, alias="num_of_stars")
    success_rate: Decimal | None = None
    excess_return: Decimal | None = None


class _Analyst(BaseModel):
    person: _Person = Field(alias="analyst_info")
    ratings: list[_Rating] | None = Field(None, alias="rating_item_list")


class _Analysts(BaseModel):
    rows: list[dict[str, object]] | None = Field(None, alias="analyst_rating_summary_list")


class _Quarter(BaseModel):
    name: str | None = Field(None, alias="period_str", pattern=r"^\d{4}/(Q[1-4]|H[12]|FY)$")
    actual: Decimal | None = Field(None, alias="actual_value")
    expected: Decimal | None = Field(None, alias="consensus_mean")


class _Forecasts(BaseModel):
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")
    past: list[_Quarter] = Field(default_factory=list, alias="historical_estimates")
    future: list[_Quarter] = Field(default_factory=list, alias="future_estimates")


class _Morningstar(BaseModel):
    stars: int | None = Field(None, alias="star_rating")
    fair_value: Decimal | None = None
    moat: Literal["Wide", "Narrow", "None"] | None = Field(None, alias="economic_moat_label")
    uncertainty: Literal["Low", "Medium", "High", "Very High", "Extreme"] | None = Field(
        None, alias="uncertainty_label"
    )
    by_model: int | None = Field(None, alias="rating_type")
    day: _Day | None = Field(None, alias="star_update_time_str")


class AnalystViews:
    name = "analysts"

    def __init__(self, quotes: QuoteReader) -> None:
        self._quotes = quotes

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        symbol, today = company.symbol, now.date()
        return (
            *self._consensus(symbol, today),
            *self._forecasts(symbol, today),
            *self._morningstar(symbol, today),
            *self._opinions(symbol, today),
        )

    def _consensus(self, symbol: str, today: date) -> Iterator[Record]:
        found = self._quotes.read(symbol, "research/analyst-consensus", _Consensus)
        if found is None or not found.total:
            return
        shares = {
            "strong buy": found.strong_buy,
            "buy": found.buy,
            "hold": found.hold,
            "underperform": found.underperform,
            "sell": found.sell,
        }
        spread = ", ".join(f"{share:.0f}% {word}" for word, share in shares.items())
        targets = (
            f" Price targets run from {found.lowest:f} to {found.highest:f}, "
            f"with an average of {found.average:f}."
            if found.average and found.lowest and found.highest
            else ""
        )
        yield Record(
            kind="consensus",
            text=f"Ratings of {found.total} analysts: {spread}.{targets}",
            published_on=min(found.day or today, today),
            value=found.average,
        )

    def _forecasts(self, symbol: str, today: date) -> Iterator[Record]:
        """Profit per share, as it was expected and as it came."""
        found = self._quotes.read(
            symbol, "financials/estimate", _Forecasts, hist_count="4", fut_count="4"
        )
        if found is None:
            return
        unit = f" in {found.currency}" if found.currency else ""
        past = [q for q in found.past if q.name and None not in (q.actual, q.expected)]
        if past:
            rows = "; ".join(f"{q.name}: {q.actual} against {q.expected}" for q in past[:_QUARTERS])
            yield Record(
                kind="surprises",
                text=f"Profit per share{unit}, reported against the average forecast. {rows}",
                published_on=today,
            )
        future = [q for q in found.future if q.name and q.expected is not None]
        if future:
            rows = "; ".join(f"{q.name}: {q.expected}" for q in future[:_QUARTERS])
            yield Record(
                kind="forecasts",
                text=f"Average forecast of profit per share{unit}. {rows}",
                published_on=today,
            )

    def _morningstar(self, symbol: str, today: date) -> Iterator[Record]:
        found = self._quotes.read(symbol, "research/morningstar", _Morningstar)
        if found is None or found.stars is None or found.fair_value is None:
            return
        by = "a model of Morningstar" if found.by_model == 1 else "an analyst of Morningstar"
        moat = f", economic moat: {found.moat.lower()}" if found.moat else ""
        doubt = f", uncertainty: {found.uncertainty.lower()}" if found.uncertainty else ""
        yield Record(
            kind="morningstar",
            text=(
                f"Rated by {by}: {found.stars} of 5 stars, "
                f"fair value {found.fair_value:.2f} a share{moat}{doubt}"
            ),
            published_on=min(found.day or today, today),
            value=found.fair_value,
        )

    def _opinions(self, symbol: str, today: date) -> Iterator[Record]:
        found = self._quotes.read(
            symbol,
            "research/rating-summary",
            _Analysts,
            rating_dimension_type=_BY_ANALYST,
            limit=_LARGEST_PAGE,
        )
        known = [_read_analyst(row) for row in (found and found.rows) or ()]
        recent = [
            (person, ratings)
            for person, ratings in filter(None, known)
            if today - LOOKBACK <= ratings[0].day <= today
        ]
        recent.sort(key=lambda item: item[1][0].day, reverse=True)
        for person, ratings in recent[:MOST_RECORDS]:
            yield _opinion(person, ratings)


def _read_analyst(row: dict[str, object]) -> tuple[_Person, Sequence[_Rating]] | None:
    """The newest rating first. One odd entry must not hide the others."""
    try:
        analyst = _Analyst.model_validate(row)
    except ValueError:
        return None
    ratings = [rating for rating in analyst.ratings or () if rating.rating in _RATINGS]
    ratings.sort(key=lambda rating: rating.day, reverse=True)
    return (analyst.person, ratings) if ratings else None


def _opinion(person: _Person, ratings: Sequence[_Rating]) -> Record:
    newest = ratings[0]
    before = next((old for old in ratings if old.words != newest.words and old.target), None)
    change = f" Before, on {before.day}: {before.words}." if before else ""
    record = []
    if person.stars is not None:
        record.append(f"{person.stars} of 5 stars")
    if person.success_rate is not None:
        record.append(f"{person.success_rate:.0f}% of ratings made money")
    if person.excess_return is not None:
        record.append(f"{person.excess_return:+.1f}% average return against the market")
    return Record(
        kind="rating",
        text=(
            f"{person.name} on {newest.day}: {newest.words}.{change} "
            f"Track record: {', '.join(record) or 'unknown'}"
        ),
        published_on=newest.day,
        url=newest.url if newest.url and newest.url.startswith(_LINKS) else None,
        value=newest.target,
    )
