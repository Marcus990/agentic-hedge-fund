"""New US government contracts, from usaspending.gov."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field, TypeAdapter

from hedgefund.collectors.http import SourceClient
from hedgefund.collectors.records.base import MOST_RECORDS, Record, read, shorten
from hedgefund.collectors.records.names import brand, is_same_company
from hedgefund.domain.checkups import Subject

URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
LOOKBACK = timedelta(days=180)
"""The military publishes its contracts 90 days late."""
SMALLEST = Decimal(1_000_000)
_CONTRACT_TYPES = ("A", "B", "C", "D")
_PAGE_SIZE = 50


class _Award(BaseModel):
    recipient: str = Field(alias="Recipient Name")
    amount: Decimal = Field(alias="Award Amount")
    agency: str = Field(alias="Awarding Agency")
    description: str | None = Field(alias="Description")
    signed_on: date | None = Field(alias="Base Obligation Date")
    page: str = Field(alias="generated_internal_id")


class _Page(BaseModel):
    results: list[_Award]


_PAGE = TypeAdapter(_Page)


class GovernmentContracts:
    name = "contracts"

    def __init__(self, client: SourceClient) -> None:
        self._client = client

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        """Contracts signed lately, the largest first."""
        since = now.date() - LOOKBACK
        fields = [str(field.alias) for field in _Award.model_fields.values()]
        query = {
            "filters": {
                "recipient_search_text": [" ".join(brand(company.name))],
                "award_type_codes": _CONTRACT_TYPES,
                "time_period": [
                    {
                        "start_date": since.isoformat(),
                        "end_date": now.date().isoformat(),
                        "date_type": "new_awards_only",
                    }
                ],
            },
            "fields": fields[:-1],
            "sort": "Award Amount",
            "order": "desc",
            "limit": _PAGE_SIZE,
        }
        found = read(_PAGE, self._client.post(URL, query)).results
        return tuple(
            _record(award, award.signed_on)
            for award in found
            if award.amount >= SMALLEST
            and award.signed_on is not None
            and award.signed_on >= since
            and is_same_company(company.name, award.recipient)
        )[:MOST_RECORDS]


def _record(award: _Award, signed_on: date) -> Record:
    """Dated by its signature. Small corrections later must not look like a new contract."""
    amount = award.amount.quantize(Decimal(1))
    return Record(
        kind="award",
        text=(
            f"{award.agency} signed a contract worth ${amount:,} with {award.recipient} on "
            f"{signed_on}: {shorten(award.description or 'no description')}"
        ),
        published_on=signed_on,
        url=f"https://www.usaspending.gov/award/{award.page}",
        value=amount,
        unit="USD",
    )
