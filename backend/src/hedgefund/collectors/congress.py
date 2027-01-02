"""What members of both chambers of the US Congress report about their trades."""

from datetime import date, datetime, timedelta
from typing import Protocol

from hedgefund.collectors import house, senate
from hedgefund.collectors.records.base import Record
from hedgefund.db.congress import Chamber, CongressReport, CongressRepository, CongressTrade
from hedgefund.domain.checkups import Subject

LOOKBACK = timedelta(days=180)
_MOST_SHOWN = 5
_TITLES = {Chamber.HOUSE: "Representative", Chamber.SENATE: "Senator"}


class ChamberReports(Protocol):
    @property
    def chamber(self) -> Chamber: ...

    def published(self, since: date, today: date) -> tuple[CongressReport, ...]:
        """Every typed report of trades, the oldest first."""
        ...

    def trades(self, report: CongressReport) -> tuple[CongressTrade, ...]: ...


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
            f"{_TITLES[report.chamber]} {report.member} {trade.side} {trade.amount} "
            f"on {trade.traded_on}, reported on {report.published_on}"
            for report, trade in found[:_MOST_SHOWN]
        )
        newest = found[0][0]
        return (
            Record(
                kind="trades",
                text=(
                    f"Members of the US Congress or their families who reported buying "
                    f"{company.symbol} in the last {LOOKBACK.days} days: {buyers}. "
                    f"Selling: {sellers}. Latest: {latest}"
                ),
                published_on=newest.published_on,
                url=report_url(newest),
            ),
        )


def report_url(report: CongressReport) -> str:
    """The original, on the chamber's own site."""
    if report.chamber is Chamber.SENATE:
        return f"{senate.SITE}/{report.id}/"
    return house.report_url(report)
