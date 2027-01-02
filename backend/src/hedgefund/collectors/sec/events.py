"""Turns company events, periodic reports and activist stakes into facts."""

import re
from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel

from hedgefund.collectors.sec.announcements import read_announcement
from hedgefund.collectors.sec.client import (
    DATA,
    SOURCE,
    WWW,
    SecClient,
    SecFormatError,
    public_at,
)
from hedgefund.db.filings import Filing, FilingKind
from hedgefund.domain.research import Fact

ITEM_TITLES: Mapping[str, str] = {
    "1.01": "Entry into a Material Definitive Agreement",
    "1.02": "Termination of a Material Definitive Agreement",
    "1.03": "Bankruptcy or Receivership",
    "1.04": "Mine Safety",
    "1.05": "Material Cybersecurity Incidents",
    "2.01": "Completion of Acquisition or Disposition of Assets",
    "2.02": "Results of Operations and Financial Condition",
    "2.03": "Creation of a Direct Financial Obligation",
    "2.04": "Triggering Events That Accelerate or Increase a Financial Obligation",
    "2.05": "Costs Associated with Exit or Disposal Activities",
    "2.06": "Material Impairments",
    "3.01": "Notice of Delisting or Failure to Satisfy a Listing Rule",
    "3.02": "Unregistered Sales of Equity Securities",
    "3.03": "Material Modification to Rights of Security Holders",
    "4.01": "Changes in Registrant's Certifying Accountant",
    "4.02": "Non-Reliance on Previously Issued Financial Statements",
    "5.01": "Changes in Control of Registrant",
    "5.02": "Departure, Election or Appointment of Directors or Officers",
    "5.03": "Amendments to Articles or Bylaws, or Change in Fiscal Year",
    "5.04": "Temporary Suspension of Trading Under Employee Benefit Plans",
    "5.05": "Amendment to or Waiver of the Code of Ethics",
    "5.06": "Change in Shell Company Status",
    "5.07": "Submission of Matters to a Vote of Security Holders",
    "5.08": "Shareholder Director Nominations",
    "7.01": "Regulation FD Disclosure",
    "8.01": "Other Events",
    "9.01": "Financial Statements and Exhibits",
}
_ITEM_CODE = re.compile(r"\d\.\d{2}")
_SECTION = re.compile(r"([A-Z][A-Z -]*):\s*")
_FIELD = re.compile(r"\s+(CENTRAL INDEX KEY|COMPANY CONFORMED NAME):\s*(\S.*)")


class FilingHandler(Protocol):
    def __call__(
        self, client: SecClient, filing: Filing, retrieved_at: datetime
    ) -> tuple[Fact, ...]:
        """Read one filing. Must be safe to repeat, and raise `SecFormatError` if unreadable."""
        ...


class _Recent(BaseModel):
    accessionNumber: list[str]  # noqa: N815
    items: list[str]


class _Filings(BaseModel):
    recent: _Recent


class _Submissions(BaseModel):
    filings: _Filings


def document_url(filing: Filing) -> str:
    return f"{WWW}/Archives/{filing.path}"


def submissions_url(cik: int) -> str:
    return f"{DATA}/submissions/CIK{cik:010d}.json"


def read_event(client: SecClient, filing: Filing, retrieved_at: datetime) -> tuple[Fact, ...]:
    """One fact per 8-K item code, and one per passage of the announcement.

    The codes come from the submissions file, because the filing itself gives only titles.
    """
    url = submissions_url(filing.cik)
    try:
        recent = _Submissions.model_validate(client.get_json(url)).filings.recent
        items = dict(zip(recent.accessionNumber, recent.items, strict=True))
    except ValueError as error:
        raise SecFormatError(f"{url} has an unexpected structure") from error
    if filing.accession_number not in items:
        raise SecFormatError(f"{url} does not list {filing.accession_number}")
    codes = [code.strip() for code in items[filing.accession_number].split(",")]
    if not all(_ITEM_CODE.fullmatch(code) for code in codes):
        raise SecFormatError(f"{filing.accession_number} has missing or malformed item codes")
    items_reported = {
        f"sec.8k.item_{code}": f"{filing.form} item {code}: "
        f"{ITEM_TITLES.get(code, 'title not known')}"
        for code in codes
    }
    passages = {
        f"sec.8k.text.{passage.section}.{passage.number}": passage.text
        for passage in read_announcement(client.get_text(document_url(filing)))
    }
    return tuple(
        _fact(filing, retrieved_at, metric=metric, text=text)
        for metric, text in (items_reported | passages).items()
    )


def read_report(client: SecClient, filing: Filing, retrieved_at: datetime) -> tuple[Fact, ...]:  # noqa: ARG001
    """Note that a 10-K or 10-Q is out. Its numbers arrive through company facts."""
    return (_fact(filing, retrieved_at, metric="sec.report", text=f"{filing.form} filed"),)


def read_activist_stake(
    client: SecClient, filing: Filing, retrieved_at: datetime
) -> tuple[Fact, ...]:
    """Record a stake in the followed company, not one it holds in another company."""
    parties = _parties(client.get_text(document_url(filing)))
    subjects = parties["SUBJECT COMPANY"]
    if not subjects:
        raise SecFormatError(f"{filing.accession_number} names no subject company")
    if filing.cik not in subjects:
        return ()
    filers = ", ".join(parties["FILED BY"].values()) or "an unnamed filer"
    text = f"{filing.form} filed by {filers}"
    return (_fact(filing, retrieved_at, metric="sec.13d", text=text),)


EVENT_HANDLERS: Mapping[FilingKind, FilingHandler] = {
    FilingKind.EVENT: read_event,
    FilingKind.ANNUAL_REPORT: read_report,
    FilingKind.QUARTERLY_REPORT: read_report,
    FilingKind.ACTIVIST_STAKE: read_activist_stake,
}


def _parties(document: str) -> defaultdict[str, dict[int, str]]:
    """Names by CIK for each role in the header that opens every EDGAR text filing."""
    header, end, _ = document.partition("</SEC-HEADER>")
    if not end:
        raise SecFormatError("a filing has no SEC header")
    parties: defaultdict[str, dict[int, str]] = defaultdict(dict)
    role = name = ""
    for line in header.splitlines():
        if section := _SECTION.fullmatch(line):
            role, name = section[1], ""
        elif field := _FIELD.fullmatch(line):
            if field[1] == "COMPANY CONFORMED NAME":
                name = field[2].strip()
            elif field[2].strip().isdecimal():
                parties[role][int(field[2])] = name or "an unnamed filer"
    return parties


def _fact(filing: Filing, retrieved_at: datetime, *, metric: str, text: str) -> Fact:
    return Fact(
        id=f"sec:{filing.accession_number}:{filing.symbol}:{metric}",
        symbol=filing.symbol,
        source=SOURCE,
        source_url=document_url(filing),
        metric=metric,
        text=text,
        published_at=public_at(filing.public_on),
        retrieved_at=retrieved_at,
    )
