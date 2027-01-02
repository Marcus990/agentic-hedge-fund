"""What every source of public records shares."""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Protocol

import httpx
from pydantic import TypeAdapter, ValidationError

from hedgefund.domain.checkups import Subject
from hedgefund.domain.research import Fact

MOST_RECORDS = 5
"""For each company and source. The most important ones stay."""
_LONGEST_TEXT = 500


class RecordFormatError(ValueError):
    """A source answered in a way that it does not document."""


class RecordSource(Protocol):
    @property
    def name(self) -> str:
        """The `source` of its facts."""
        ...

    def records(self, company: Subject, now: datetime) -> tuple["Record", ...]:
        """What was published about one company lately, the most important first."""
        ...


@dataclass(frozen=True)
class Record:
    """One published record. Its text must state every number and date in it."""

    kind: str
    text: str
    published_on: date
    url: str | None = None
    value: Decimal | None = None
    unit: str | None = None


def record_facts(
    source: str, company: Subject, records: Iterable[Record], now: datetime
) -> tuple[Fact, ...]:
    return tuple(
        Fact(
            id=f"{source}:{_digest(record)}:{company.symbol}",
            symbol=company.symbol,
            source=source,
            source_url=record.url,
            metric=f"{source}.{record.kind}",
            value=record.value,
            unit=record.unit,
            text=record.text,
            published_at=_end_of(record.published_on, now),
            retrieved_at=now,
        )
        for record in dict.fromkeys(records)
        if record.published_on <= now.date()
    )


def read[Answer](adapter: TypeAdapter[Answer], response: httpx.Response) -> Answer:
    try:
        return adapter.validate_json(response.content)
    except ValidationError as error:
        raise RecordFormatError(
            f"{response.request.url.host} answered in an unknown format"
        ) from error


def shorten(text: str, longest: int = _LONGEST_TEXT) -> str:
    """One line that ends at a whole word, so that no number is cut in half."""
    line = " ".join(text.split())
    return line if len(line) <= longest else f"{line[:longest].rsplit(maxsplit=1)[0]} …"


def _end_of(day: date, now: datetime) -> datetime:
    """The day is known but not the hour, so a record counts from the end of its day.

    One from today was read today, so it must already be public.
    """
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=now.tzinfo)
    return min(end, now.replace(hour=0, minute=0, second=0, microsecond=0)) if end > now else end


def _digest(record: Record) -> str:
    content = "|".join(map(str, (record.kind, record.text, record.published_on, record.url)))
    return hashlib.sha256(content.encode()).hexdigest()[:16]
