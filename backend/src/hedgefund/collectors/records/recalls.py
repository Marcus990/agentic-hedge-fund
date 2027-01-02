"""Products that were called back: food, drugs and devices from the FDA, cars from NHTSA."""

from collections.abc import Callable
from datetime import date, datetime, timedelta
from http import HTTPStatus
from typing import Annotated

from pydantic import AliasPath, BaseModel, BeforeValidator, Field, TypeAdapter

from hedgefund.collectors.http import SourceClient, SourceError
from hedgefund.collectors.records.base import MOST_RECORDS, Record, read, shorten
from hedgefund.collectors.records.names import brand, is_same_company
from hedgefund.domain.checkups import Subject

FDA_URL = "https://api.fda.gov/{product}/enforcement.json"
CARS_URL = "https://data.transportation.gov/resource/6axg-epim.json"
LOOKBACK = timedelta(days=180)
_FDA_PRODUCTS = ("food", "drug", "device")
_DANGER = {
    "Class I": "may cause serious harm or death",
    "Class II": "may cause harm that passes",
    "Class III": "unlikely to cause harm",
}
_PAGE_SIZE = 50


def _compact(text: object) -> object:
    """The FDA writes 20261216."""
    return f"{text[:4]}-{text[4:6]}-{text[6:]}" if isinstance(text, str) else text


class _Product(BaseModel):
    firm: str = Field(alias="recalling_firm")
    danger: str = Field(alias="classification")
    product: str = Field(alias="product_description")
    reason: str = Field(alias="reason_for_recall")
    reported_on: Annotated[date, BeforeValidator(_compact)] = Field(alias="report_date")


class _ProductPage(BaseModel):
    results: list[_Product]


class _Car(BaseModel):
    maker: str = Field(alias="manufacturer")
    subject: str
    summary: str | None = Field(None, alias="defect_summary")
    affected: int | None = Field(None, alias="potentially_affected")
    reported_at: datetime = Field(alias="report_received_date")
    url: str | None = Field(None, validation_alias=AliasPath("recall_link", "url"))


_PRODUCTS = TypeAdapter(_ProductPage)
_CARS = TypeAdapter(list[_Car])


class Recalls:
    name = "recalls"

    def __init__(self, client: SourceClient) -> None:
        self._client = client

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        """Recent recalls. The most dangerous products come first, then the newest."""
        since = now.date() - LOOKBACK
        products = [
            found
            for product in _FDA_PRODUCTS
            for found in self._products(product, company, since, now.date())
        ]
        products.sort(key=lambda item: item.reported_on, reverse=True)
        products.sort(key=lambda item: item.danger)
        cars = self._cars(company, since)
        # One recall of many package sizes is listed many times.
        by_reason: dict[str, _Product] = {}
        for item in products:
            by_reason.setdefault(item.reason, item)
        found = [*map(_product_record, by_reason.values()), *map(_car_record, cars)]
        return tuple(found[:MOST_RECORDS])

    def _products(self, product: str, company: Subject, since: date, today: date) -> list[_Product]:
        name = " ".join(brand(company.name))
        params: dict[str, str | int] = {
            "search": f'recalling_firm:"{name}" AND report_date:[{since:%Y%m%d} TO {today:%Y%m%d}]',
            "sort": "report_date:desc",
            "limit": _PAGE_SIZE,
        }
        try:
            response = self._client.get(FDA_URL.format(product=product), params=params)
        except SourceError as error:
            if error.status == HTTPStatus.NOT_FOUND:  # The FDA's way to say none.
                return []
            raise
        return _about(company, read(_PRODUCTS, response).results, lambda item: item.firm)

    def _cars(self, company: Subject, since: date) -> list[_Car]:
        start = " ".join(brand(company.name)).upper()
        params: dict[str, str | int] = {
            "$where": f"upper(manufacturer) like '{start}%' "
            f"AND report_received_date >= '{since.isoformat()}'",
            "$order": "report_received_date DESC",
            "$limit": _PAGE_SIZE,
        }
        found = read(_CARS, self._client.get(CARS_URL, params=params))
        return _about(company, found, lambda item: item.maker)


def _about[Row](company: Subject, rows: list[Row], name_of: Callable[[Row], str]) -> list[Row]:
    return [row for row in rows if is_same_company(company.name, name_of(row))]


def _product_record(item: _Product) -> Record:
    danger = _DANGER.get(item.danger, "danger not decided yet")
    return Record(
        kind="product",
        text=(
            f"{item.firm} called back {shorten(item.product, 200)} ({danger}), reported on "
            f"{item.reported_on}. Reason: {shorten(item.reason)}"
        ),
        published_on=item.reported_on,
        url="https://www.accessdata.fda.gov/scripts/ires/index.cfm",
    )


def _car_record(car: _Car) -> Record:
    day = car.reported_at.date()
    count = "an unknown number of" if car.affected is None else f"up to {car.affected:,}"
    return Record(
        kind="vehicle",
        text=(
            f"{car.maker} called back {count} vehicles or parts, reported on {day}: "
            f"{shorten(car.subject)}. {shorten(car.summary or '')}"
        ).strip(),
        published_on=day,
        url=car.url,
    )
