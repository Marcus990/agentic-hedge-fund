"""Trades of US senators, from a public copy of the Senate's own records.

The Senate's site does not admit automated readers. Volunteers publish what it shows every
few hours, with the number of each report, so that anyone can compare it with the original.
Nothing in the copy is trusted: text that does not look like a name, a share or an amount
is left out, and the address of a report is built here.
"""

from collections.abc import Iterator
from datetime import date, timedelta
from functools import cached_property
from typing import Annotated

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
)

from hedgefund.clock import Clock
from hedgefund.collectors.http import SourceClient
from hedgefund.collectors.records.base import RecordFormatError, read
from hedgefund.db.congress import Chamber, CongressReport, CongressTrade
from hedgefund.domain.base import Symbol

COPY = "https://raw.githubusercontent.com/matr-co/senate-ptr/main/senate_ptrs.json"
SITE = "https://efdsearch.senate.gov/search/view/ptr"
_TOO_OLD = timedelta(days=5)
"""The copy is renewed every day, even without a new report."""
_SIDES = {"Purchase": "bought", "Sale (Full)": "sold", "Sale (Partial)": "sold"}


class _Trade(BaseModel):
    date: date
    ticker: str | None
    asset_type: str | None
    type: str
    lo: float | None
    hi: float | None


class _Report(BaseModel):
    id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")]
    name: Annotated[str, StringConstraints(pattern=r"^[^\W\d_][\w .,'\u2019()-]*$", max_length=60)]
    filed: date
    url: str
    trades: list[_Trade]


class _Copy(BaseModel):
    updated: AwareDatetime
    reports: Annotated[list[dict[str, object]], Field(min_length=1)]


_COPY = TypeAdapter(_Copy)
_SYMBOL: TypeAdapter[str] = TypeAdapter(Symbol)


class SenateReports:
    chamber = Chamber.SENATE

    def __init__(self, client: SourceClient, clock: Clock) -> None:
        self._client = client
        self._clock = clock

    def published(self, since: date, today: date) -> tuple[CongressReport, ...]:
        """Every typed report of trades, the oldest first."""
        found = [
            CongressReport(
                id=report.id, member=report.name, published_on=report.filed, chamber=self.chamber
            )
            for report in self._reports.values()
            if since <= report.filed <= today and "/ptr/" in report.url
        ]
        return tuple(sorted(found, key=lambda report: (report.published_on, report.id)))

    def trades(self, report: CongressReport) -> tuple[CongressTrade, ...]:
        """Trades in shares. Funds, bonds and options are left out."""
        return tuple(dict.fromkeys(_trades(self._reports[report.id].trades)))

    @cached_property
    def _reports(self) -> dict[str, _Report]:
        copy = read(_COPY, self._client.get(COPY))
        if self._clock.now() - copy.updated > _TOO_OLD:
            raise RecordFormatError(f"the copy of Senate reports ends on {copy.updated:%Y-%m-%d}")
        reports = {}
        for row in copy.reports:
            try:
                report = _Report.model_validate(row)
            except ValidationError:
                continue
            reports[report.id] = report
        if not reports:
            raise RecordFormatError("the copy of Senate reports has an unknown format")
        return reports


def _trades(rows: list[_Trade]) -> Iterator[CongressTrade]:
    for row in rows:
        side, amount = _SIDES.get(row.type), _amount(row.lo, row.hi)
        if row.asset_type != "Stock" or side is None or amount is None:
            continue
        try:
            symbol = _SYMBOL.validate_python((row.ticker or "").upper().replace("/", "."))
        except ValidationError:
            continue
        yield CongressTrade.model_validate(
            {"symbol": symbol, "side": side, "traded_on": row.date, "amount": amount}
        )


def _amount(low: float | None, high: float | None) -> str | None:
    """In the words of the House. The highest range has no upper end."""
    if low is None or high is None or not 0 < low <= high:
        return None
    return f"Over ${low:,.0f}" if low == high else f"${low:,.0f} - ${high:,.0f}"
