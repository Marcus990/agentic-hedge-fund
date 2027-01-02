"""Notices of insiders who are about to sell, from Form 144.

A notice comes on the day of the sale or before it, while Form 4 follows afterwards.
"""

import logging
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import cached_property
from xml.etree.ElementTree import Element, ParseError

from defusedxml.ElementTree import fromstring
from pydantic import BaseModel, ValidationError

from hedgefund.collectors.http import SourceError
from hedgefund.collectors.records.base import MOST_RECORDS, Record
from hedgefund.collectors.sec.client import WWW, SecClient, SecFormatError
from hedgefund.collectors.sec.companies import (
    Company,
    CompanyDirectory,
    fetch_company_directory,
)
from hedgefund.collectors.sec.events import submissions_url
from hedgefund.collectors.sec.failures import PageFailures
from hedgefund.domain.checkups import Subject

LOOKBACK = timedelta(days=60)
_FORM = "144"
_MOST_READ = 12
"""Some companies have a notice every week. The newest are enough to see a pattern."""

_log = logging.getLogger(__name__)


class _Recent(BaseModel):
    accessionNumber: list[str]  # noqa: N815
    form: list[str]
    filingDate: list[date]  # noqa: N815


class _Filings(BaseModel):
    recent: _Recent


class _Submissions(BaseModel):
    filings: _Filings


class PlannedSales:
    name = "planned_sales"

    def __init__(self, client: SecClient) -> None:
        self._client = client

    @cached_property
    def _directory(self) -> CompanyDirectory:
        return fetch_company_directory(self._client)

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        """The largest of the recent notices. One that cannot be read is left out."""
        known = self._directory.find(company.symbol)
        if known is None:
            return ()
        found: list[Record] = []
        failures = PageFailures()
        for number, filed_on in self._notices(known, now.date() - LOOKBACK):
            try:
                page = self._client.get_text(_notice_url(known, number, "primary_doc.xml"))
                found += read_notice(page, known, number, filed_on)
            except (SecFormatError, SourceError) as error:
                failures.skip_or_raise(error)
                _log.warning("left out planned sale %s: %s", number, error)
            else:
                failures.page_was_read()
        found.sort(key=lambda record: record.value or Decimal(0), reverse=True)
        return tuple(found[:MOST_RECORDS])

    def _notices(self, company: Company, since: date) -> list[tuple[str, date]]:
        url = submissions_url(company.cik)
        try:
            recent = _Submissions.model_validate(self._client.get_json(url)).filings.recent
            rows = list(zip(recent.accessionNumber, recent.form, recent.filingDate, strict=True))
        except ValueError as error:
            raise SecFormatError(f"{url} has an unexpected structure") from error
        found = [(number, day) for number, form, day in rows if form == _FORM and day >= since]
        return found[:_MOST_READ]


def read_notice(document: str, company: Company, number: str, filed_on: date) -> tuple[Record, ...]:
    """Nothing if the company is the seller of somebody else's shares."""
    try:
        root = fromstring(document, forbid_dtd=True)
        if int(_text(root, "issuerCik")) != company.cik:
            return ()
        shares = Decimal(_text(root, "noOfUnitsSold"))
        value = Decimal(_text(root, "aggregateMarketValue")).quantize(Decimal(1))
        seller = _text(root, "nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold")
    except (ParseError, InvalidOperation, ValueError, ValidationError) as error:
        raise SecFormatError(f"{number} is not a valid Form 144") from error
    role = ", ".join(_all(root, "relationshipToIssuer")).lower() or "relationship not given"
    plan = max((_day(text) for text in _all(root, "planAdoptionDate")), default=None)
    how = (
        "No trading plan is named"
        if plan is None
        else f"The sale follows a trading plan from {plan}"
    )
    return (
        Record(
            kind="notice",
            text=(
                f"{seller} ({role}) gave notice on {filed_on} of selling {shares:,} shares "
                f"worth ${value:,}. {how}."
            ),
            published_on=filed_on,
            url=_notice_url(company, number, f"{number}-index.htm"),
            value=value,
            unit="USD",
        ),
    )


def _notice_url(company: Company, number: str, file: str) -> str:
    return f"{WWW}/Archives/edgar/data/{company.cik}/{number.replace('-', '')}/{file}"


def _all(root: Element, name: str) -> Iterator[str]:
    """Filers use different prefixes for the same names, so only the last part counts."""
    for element in root.iter():
        if element.tag.rpartition("}")[2] == name and (text := (element.text or "").strip()):
            yield " ".join(text.split())


def _text(root: Element, name: str) -> str:
    found = next(_all(root, name), None)
    if found is None:
        raise ValueError(f"{name} is missing")
    return found


def _day(text: str) -> date:
    try:
        month, day, year = map(int, text.split("/"))
        return date(year, month, day)
    except ValueError as error:
        raise SecFormatError(f"{text!r} is not a date") from error
