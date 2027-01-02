"""How many large investors hold a share, from the SEC's quarterly files of Form 13F.

Investors with more than 100 million dollars report what they hold up to 45 days after
each quarter. Studies looked at how many of them hold a share and not at how much,
which also avoids the trap that a share split looks like a purchase.
"""

import io
import re
import zipfile
from collections import Counter
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import NamedTuple

from pydantic import TypeAdapter, ValidationError

from hedgefund.collectors.records.base import Record
from hedgefund.collectors.sec.client import WWW, SecClient, SecFormatError
from hedgefund.db.big_funds import BigFundRepository, FundQuarter, Holders
from hedgefund.domain.base import Symbol
from hedgefund.domain.checkups import Subject

HOLDINGS_PAGE = f"{WWW}/data-research/sec-markets-data/form-13f-data-sets"
SYMBOLS_PAGE = f"{WWW}/data-research/sec-markets-data/fails-deliver-data"
"""The SEC's only free list with both a CUSIP, which Form 13F uses, and a symbol."""
MIN_HOLDERS = 20
"""With fewer, one investor more or less would look like a trend."""
_SYMBOL_FILES = 4
"""A file names only the shares of its two weeks, so several are combined."""
_ORIGINAL = "13F-HR"
_LINK = re.compile(r'href="(/files/[^"]+\.zip)"')
_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
_SYMBOL: TypeAdapter[str] = TypeAdapter(Symbol)


class _Quarter(NamedTuple):
    day: date
    published_on: date
    reports: Mapping[str, str]
    """The investor behind each report."""


def newest_file(client: SecClient) -> str:
    return _links(client, HOLDINGS_PAGE)[0]


def count_holders(client: SecClient) -> tuple[FundQuarter, dict[str, Holders]]:
    """Compare the two newest quarters. This reads files of about 100 MB each."""
    links = _links(client, HOLDINGS_PAGE)
    if len(links) < 2:  # noqa: PLR2004
        raise SecFormatError(f"{HOLDINGS_PAGE} does not list two quarters")
    with _archive(client, links[0]) as new, _archive(client, links[1]) as old:
        quarters = _quarter(new), _quarter(old)
        both = set(quarters[0].reports.values()) & set(quarters[1].reports.values())
        if not both:
            raise SecFormatError("no investor reported in both quarters")
        now, before = (
            _count(archive, {key for key, investor in quarter.reports.items() if investor in both})
            for archive, quarter in zip((new, old), quarters, strict=True)
        )
    holders = {
        symbol: Holders(now[cusip], before[cusip])
        for cusip, symbol in _symbols(client).items()
        if before[cusip] >= MIN_HOLDERS
    }
    compared = FundQuarter(
        file=links[0],
        day=quarters[0].day,
        day_before=quarters[1].day,
        published_on=quarters[0].published_on,
        investors=len(both),
    )
    return compared, holders


class BigFunds:
    """What the stored comparison says about one company."""

    name = "big_funds"

    def __init__(self, stored: BigFundRepository) -> None:
        self._stored = stored

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        quarter = self._stored.quarter()
        holders = self._stored.holders(company.symbol)
        if quarter is None or holders is None or quarter.published_on > now.date():
            return ()
        change = (Decimal(100 * (holders.now - holders.before)) / holders.before).quantize(
            Decimal("0.1")
        )
        return (
            Record(
                kind="holders",
                text=(
                    f"{holders.now:,} large investors held {company.symbol} on {quarter.day}, "
                    f"and {holders.before:,} on {quarter.day_before}, a change of {change}%. "
                    f"Counted are the {quarter.investors:,} who reported both times."
                ),
                published_on=quarter.published_on,
                url=HOLDINGS_PAGE,
                value=change,
                unit="percent",
            ),
        )


def _links(client: SecClient, page: str) -> list[str]:
    found = list(dict.fromkeys(_LINK.findall(client.get_text(page))))
    if not found:
        raise SecFormatError(f"{page} lists no files")
    return [f"{WWW}{path}" for path in found]


@contextmanager
def _archive(client: SecClient, url: str) -> Iterator[zipfile.ZipFile]:
    try:
        with zipfile.ZipFile(io.BytesIO(client.get_bytes(url))) as archive:
            yield archive
    except zipfile.BadZipFile as error:
        raise SecFormatError(f"{url} is not an archive") from error


def _quarter(archive: zipfile.ZipFile) -> _Quarter:
    """The quarter that most reports are about. Late ones about older quarters are left out."""
    columns = ("ACCESSION_NUMBER", "FILING_DATE", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT")
    rows = [row for row in _rows(archive, "SUBMISSION.tsv", columns) if row[2] == _ORIGINAL]
    if not rows:
        raise SecFormatError("a file of Form 13F has no reports")
    period = Counter(row[4] for row in rows).most_common(1)[0][0]
    current = [row for row in rows if row[4] == period]
    return _Quarter(
        day=_day(period),
        published_on=max(_day(row[1]) for row in current),
        reports={row[0]: row[3] for row in current},
    )


def _count(archive: zipfile.ZipFile, reports: set[str]) -> Counter[str]:
    """Investors for each CUSIP. Options and bonds are left out.

    The rows of one report stand together, so remembering the last one is enough to
    count each investor once.
    """
    columns = ("ACCESSION_NUMBER", "CUSIP", "SSHPRNAMTTYPE", "PUTCALL")
    counts: Counter[str] = Counter()
    last: dict[str, str] = {}
    for report, cusip, kind, option in _rows(archive, "INFOTABLE.tsv", columns):
        if kind != "SH" or option or report not in reports or last.get(cusip) == report:
            continue
        last[cusip] = report
        counts[cusip] += 1
    return counts


def _rows(
    archive: zipfile.ZipFile, name: str, columns: tuple[str, ...]
) -> Iterator[tuple[str, ...]]:
    """Chosen columns of one table, read line by line because some are very large."""
    try:
        file = archive.open(next(path for path in archive.namelist() if path.endswith(name)))
    except StopIteration:
        raise SecFormatError(f"a file of Form 13F has no {name}") from None
    with file, io.TextIOWrapper(file, encoding="utf-8", errors="replace", newline="\n") as lines:
        header = next(lines, "").rstrip("\r\n").split("\t")
        if not set(columns) <= set(header):
            raise SecFormatError(f"{name} has unexpected columns")
        places = [header.index(column) for column in columns]
        for line in lines:
            row = line.rstrip("\r\n").split("\t")
            if len(row) == len(header):
                yield tuple(row[place] for place in places)


def _symbols(client: SecClient) -> dict[str, str]:
    """Symbols by CUSIP, the newest name for each. One that two shares claim is left out."""
    found: dict[str, str] = {}
    for link in _links(client, SYMBOLS_PAGE)[:_SYMBOL_FILES]:
        with _archive(client, link) as archive:
            for name in archive.namelist():
                for line in archive.read(name).decode("utf-8", errors="replace").splitlines():
                    _, cusip, symbol, *_ = [*line.split("|"), "", "", ""]
                    if _is_symbol(symbol):
                        found.setdefault(cusip, symbol)
    claimed = Counter(found.values())
    return {cusip: symbol for cusip, symbol in found.items() if claimed[symbol] == 1}


def _is_symbol(text: str) -> bool:
    try:
        _SYMBOL.validate_python(text)
    except ValidationError:
        return False
    return text != "SYMBOL"


def _day(text: str) -> date:
    """Written as 30-SEP-2026."""
    try:
        day, month, year = text.split("-")
        return date(int(year), _MONTHS.index(month) + 1, int(day))
    except ValueError as error:
        raise SecFormatError(f"{text!r} is not a date") from error
