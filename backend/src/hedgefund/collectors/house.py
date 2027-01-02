"""Trades of US House members, from the Clerk of the House.

Members have up to 45 days to report a trade, and they give a range instead of an amount.
Reports on paper are pictures without text, so they are left out.
"""

import io
import re
import zipfile
from collections.abc import Iterator
from datetime import date
from http import HTTPStatus
from xml.etree.ElementTree import ParseError

from defusedxml.ElementTree import fromstring
from pydantic import TypeAdapter, ValidationError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from hedgefund.collectors.http import SourceClient, SourceError
from hedgefund.collectors.records.base import RecordFormatError
from hedgefund.db.congress import Chamber, CongressReport, CongressTrade
from hedgefund.domain.base import Symbol

SITE = "https://disclosures-clerk.house.gov/public_disc"
_LARGEST_INDEX = 20_000_000
_TRADE_REPORT = "P"
_ELECTRONIC = re.compile(r"2\d{7}")
"""Numbers of reports that were typed in and not scanned."""
_SHARES = re.compile(
    r"\((?P<symbol>[A-Za-z.\-/]{1,8})\)\s*\[ST\]\s*"
    r"(?P<side>[PS])(?:\s*\(partial\))?\s+"
    r"(?P<traded>\d{2}/\d{2}/\d{4})\s*\d{2}/\d{2}/\d{4}\s*"
    r"(?P<amount>\$[\d,]+\s*-\s*\$[\d,]+|Over\s+\$[\d,]+)"
    r"(?=(?P<rest>[^\[]{0,80}))"  # Only looked at, because the next trade begins in it.
)
_DELETED = re.compile(r"\bS\s*:\s*Deleted")
_SYMBOL: TypeAdapter[str] = TypeAdapter(Symbol)


class HouseReports:
    chamber = Chamber.HOUSE

    def __init__(self, client: SourceClient) -> None:
        self._client = client

    def published(self, since: date, today: date) -> tuple[CongressReport, ...]:
        """Every typed report of trades, the oldest first."""
        found = [
            report
            for year in range(since.year, today.year + 1)
            for report in self._listed(year)
            if since <= report.published_on <= today
        ]
        return tuple(sorted(found, key=lambda report: (report.published_on, report.id)))

    def trades(self, report: CongressReport) -> tuple[CongressTrade, ...]:
        """Trades in shares. Funds, bonds and options are left out."""
        text = _text(self._client.get(report_url(report)).content)
        return tuple(dict.fromkeys(_trades(text)))

    def _listed(self, year: int) -> Iterator[CongressReport]:
        try:
            content = self._client.get(f"{SITE}/financial-pdfs/{year}FD.zip").content
        except SourceError as error:
            if error.status == HTTPStatus.NOT_FOUND:  # The year has only just begun.
                return
            raise
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                file = archive.getinfo(f"{year}FD.xml")
                if file.file_size > _LARGEST_INDEX:
                    raise RecordFormatError("the list of House reports is far too large")
                rows = fromstring(archive.read(file), forbid_dtd=True).iter("Member")
            for row in rows:
                number = row.findtext("DocID") or ""
                if row.findtext("FilingType") != _TRADE_REPORT or not _ELECTRONIC.fullmatch(number):
                    continue
                names = (row.findtext("First") or "", row.findtext("Last") or "")
                yield CongressReport(
                    id=number,
                    chamber=self.chamber,
                    member=" ".join(" ".join(names).split()),
                    published_on=_day(row.findtext("FilingDate") or ""),
                )
        except (zipfile.BadZipFile, KeyError, ParseError, ValueError) as error:
            raise RecordFormatError("the list of House reports has an unknown format") from error


def report_url(report: CongressReport) -> str:
    return f"{SITE}/ptr-pdfs/{report.published_on.year}/{report.id}.pdf"


def _text(document: bytes) -> str:
    try:
        pages = [page.extract_text() for page in PdfReader(io.BytesIO(document)).pages]
    except (PyPdfError, ValueError, KeyError, TypeError) as error:
        raise RecordFormatError("a House report cannot be read") from error
    return "\n".join(pages).replace("\0", "")


def _trades(text: str) -> Iterator[CongressTrade]:
    for match in _SHARES.finditer(text):
        if _DELETED.search(match["rest"]):
            continue
        try:
            symbol = _SYMBOL.validate_python(match["symbol"].upper().replace("/", "."))
            traded_on = _day(match["traded"])
        except (ValidationError, ValueError):
            continue  # A slip of the pen in one line says nothing about the others.
        yield CongressTrade(
            symbol=symbol,
            side="bought" if match["side"] == "P" else "sold",
            traded_on=traded_on,
            amount=" ".join(match["amount"].split()),
        )


def _day(text: str) -> date:
    month, day, year = map(int, text.split("/"))
    return date(year, month, day)
