"""Reads EDGAR's daily list of every filing."""

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import date, datetime
from http import HTTPStatus

from pydantic import BaseModel, ValidationError

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.client import WWW, SecClient, SecFormatError
from hedgefund.collectors.sec.companies import Company
from hedgefund.db.filings import Filing, FilingKind

_DAILY_INDEX = f"{WWW}/Archives/edgar/daily-index"
_FILE_NAME = re.compile(r"master\.(\d{8})\.idx")
_ACCESSION = re.compile(r"/(\d{10}-\d{2}-\d{6})\.txt$")
_HEADER = re.compile(r"CIK\|Company Name\|Form Type\|Date Filed\|File ?Name", re.IGNORECASE)
_KINDS = {
    "4": FilingKind.INSIDER_TRADE,
    "8-K": FilingKind.EVENT,
    "10-K": FilingKind.ANNUAL_REPORT,
    "10-Q": FilingKind.QUARTERLY_REPORT,
    "SC 13D": FilingKind.ACTIVIST_STAKE,
    "SCHEDULE 13D": FilingKind.ACTIVIST_STAKE,
}


class _Item(BaseModel):
    name: str


class _Directory(BaseModel):
    item: list[_Item]


class _Listing(BaseModel):
    directory: _Directory


def _quarter_url(year: int, quarter: int) -> str:
    return f"{_DAILY_INDEX}/{year}/QTR{quarter}"


def quarter_of(day: date) -> tuple[int, int]:
    return day.year, (day.month + 2) // 3


def index_url(day: date) -> str:
    return f"{_quarter_url(*quarter_of(day))}/master.{day:%Y%m%d}.idx"


def published_days(client: SecClient, year: int, quarter: int) -> frozenset[date]:
    """Days that have an index. Weekends and federal holidays have none.

    Reading the folder listing avoids guessing which days are holidays, and avoids
    mistaking a blocked request for one.
    """
    url = f"{_quarter_url(year, quarter)}/index.json"
    try:
        listing = _Listing.model_validate(client.get_json(url))
    except SourceError as error:
        if error.status == HTTPStatus.NOT_FOUND:  # The quarter's first index is not out yet.
            return frozenset()
        raise
    except ValidationError as error:
        raise SecFormatError(f"{url} has an unexpected structure") from error
    names = (_FILE_NAME.fullmatch(item.name) for item in listing.directory.item)
    return frozenset(_parse_day(match[1]) for match in names if match)


def parse_index(text: str, day: date, companies: Iterable[Company]) -> tuple[Filing, ...]:
    """Filings by or about `companies` in the index of `day`.

    A filing appears once for every company or person it names, so an insider trade is
    listed under both the company and the insider.
    """
    followed: defaultdict[int, list[Company]] = defaultdict(list)
    for company in companies:
        followed[company.cik].append(company)
    filings = []
    for cik, form, filed, path in _rows(text):
        kind = _KINDS.get(form.removesuffix("/A"))
        if kind is None or cik not in followed:
            continue
        accession = _ACCESSION.search(path)
        if accession is None:
            raise SecFormatError(f"the index of {day} has an unexpected path")
        filed_on = _parse_day(filed)
        for company in followed[cik]:
            try:
                filing = Filing(
                    accession_number=accession[1],
                    symbol=company.symbol,
                    cik=cik,
                    kind=kind,
                    form=form,
                    filed_on=filed_on,
                    public_on=max(day, filed_on),
                    path=path,
                )
            except ValidationError as error:
                raise SecFormatError(f"the index of {day} has an unexpected row") from error
            filings.append(filing)
    return tuple(filings)


def _rows(text: str) -> Iterator[tuple[int, str, str, str]]:
    lines = iter(text.splitlines())
    if not any(_HEADER.fullmatch(line.strip()) for line in lines):
        raise SecFormatError("a daily index has no column header")
    for line in lines:
        if not line.strip("- "):
            continue
        # Splitting from both ends keeps a company name that contains the separator whole.
        cik, _, rest = line.partition("|")
        fields = [field.strip() for field in rest.rsplit("|", 3)]
        if not cik.strip().isdecimal() or len(fields) != 4:  # noqa: PLR2004
            raise SecFormatError("a daily index has a malformed row")
        yield int(cik), fields[1], fields[2], fields[3]


def _parse_day(text: str) -> date:
    """Daily files write 20260105, while the quarterly ones write 2026-01-05."""
    try:
        return datetime.strptime(text.replace("-", ""), "%Y%m%d").date()  # noqa: DTZ007
    except ValueError as error:
        raise SecFormatError("a daily index has a malformed date") from error
