"""Trades of US House members, from the Clerk of the House.

Members have up to 45 days to report a trade, and they give a range instead of an amount.
Reports on paper are pictures without text, so they are left out. So is the Senate, whose
site does not admit automated readers.
"""

import io
import re
import zipfile
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from http import HTTPStatus
from xml.etree.ElementTree import ParseError

from defusedxml.ElementTree import fromstring
from pydantic import TypeAdapter, ValidationError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from hedgefund.collectors.http import SourceClient, SourceError
from hedgefund.collectors.records.base import Record, RecordFormatError
from hedgefund.db.congress import CongressReport, CongressRepository, CongressTrade
from hedgefund.domain.base import Symbol
from hedgefund.domain.checkups import Subject

SITE = "https://disclosures-clerk.house.gov/public_disc"
LOOKBACK = timedelta(days=180)
_MOST_SHOWN = 5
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
                    member=" ".join(" ".join(names).split()),
                    published_on=_day(row.findtext("FilingDate") or ""),
                )
        except (zipfile.BadZipFile, KeyError, ParseError, ValueError) as error:
            raise RecordFormatError("the list of House reports has an unknown format") from error


class CongressTrades:
    """What the stored reports say about one company."""

    name = "congress"

    def __init__(self, reports: CongressRepository) -> None:
        self._reports = reports

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        """One summary, because a single small trade says little."""
        found = self._reports.for_symbol(company.symbol, now.date() - LOOKBACK)
        if not found:
            return ()
        buyers, sellers = (
            len({report.member for report, trade in found if trade.side == side})
            for side in ("bought", "sold")
        )
        latest = "; ".join(
            f"{report.member} {trade.side} {trade.amount} on {trade.traded_on}, "
            f"reported on {report.published_on}"
            for report, trade in found[:_MOST_SHOWN]
        )
        newest = found[0][0]
        return (
            Record(
                kind="trades",
                text=(
                    f"Members of the US House or their families who reported buying "
                    f"{company.symbol} in the last {LOOKBACK.days} days: {buyers}. "
                    f"Selling: {sellers}. Latest: {latest}"
                ),
                published_on=newest.published_on,
                url=report_url(newest),
            ),
        )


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
