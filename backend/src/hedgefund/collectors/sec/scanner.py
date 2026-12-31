"""Finds new filings for followed companies and reads each one once."""

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from http import HTTPStatus

from hedgefund.clock import Clock
from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.client import SecClient, SecFormatError
from hedgefund.collectors.sec.companies import Company
from hedgefund.collectors.sec.events import FilingHandler
from hedgefund.collectors.sec.failures import PageFailures
from hedgefund.collectors.sec.index import index_url, parse_index, published_days, quarter_of
from hedgefund.db.facts import FactRepository
from hedgefund.db.filings import Filing, FilingKind, FilingRepository

_log = logging.getLogger(__name__)
_SATURDAY = 5
_NEW_QUARTER = timedelta(days=7)


@dataclass(frozen=True)
class Discovery:
    new_filings: int
    days_without_index: tuple[date, ...]
    """Weekdays with no index: a holiday, or a day the SEC has not published yet."""


@dataclass(frozen=True)
class Processing:
    processed: int
    failed: tuple[Filing, ...]
    """Filings that could not be read. They stay pending; see `FilingRepository.failures`."""


class FilingScanner:
    """Both steps save as they go, so either can stop anywhere and simply be run again."""

    def __init__(
        self,
        client: SecClient,
        filings: FilingRepository,
        facts: FactRepository,
        handlers: Mapping[FilingKind, FilingHandler],
        clock: Clock,
    ) -> None:
        self._client = client
        self._filings = filings
        self._facts = facts
        self._handlers = handlers
        self._clock = clock

    def discover(self, companies: Collection[Company], since: date, until: date) -> Discovery:
        """Search each daily index in the range for companies not yet searched there."""
        if since > until:
            raise ValueError("since must not be after until")
        weekdays = [
            day
            for offset in range((until - since).days + 1)
            if (day := since + timedelta(days=offset)).weekday() < _SATURDAY
        ]
        published: dict[tuple[int, int], frozenset[date]] = {}
        without_index = []
        new = 0
        for day in weekdays:
            searched = self._filings.searched_on(day)
            unsearched = [c for c in companies if (c.symbol, c.cik) not in searched]
            if not unsearched:
                continue
            quarter = quarter_of(day)
            if quarter not in published:
                published[quarter] = self._published(quarter, until)
            if day not in published[quarter]:
                without_index.append(day)
                continue
            found = parse_index(self._client.get_text(index_url(day)), day, unsearched)
            followed = [(company.symbol, company.cik) for company in unsearched]
            new += self._filings.record_day(day, followed, found)
        return Discovery(new, tuple(without_index))

    def _published(self, quarter: tuple[int, int], until: date) -> frozenset[date]:
        """Around the start of a quarter, its folder may not exist yet.

        The SEC may answer that with "forbidden", which also means a block. The quarter
        before tells them apart: a blocked client cannot read that one either.
        """
        try:
            return published_days(self._client, *quarter)
        except SourceError as error:
            before = quarter_of(until - _NEW_QUARTER)
            if quarter == before or error.status != HTTPStatus.FORBIDDEN:
                raise
            if not published_days(self._client, *before):
                raise
            return frozenset()

    def process(self) -> Processing:
        """Read every pending filing that has a handler.

        One unreadable filing does not hold up the others, today or on later days.
        """
        processed = 0
        failed = []
        failures = PageFailures()
        known_bad = {filing for filing, _ in self._filings.failures()}
        for filing in self._filings.pending(self._handlers):
            now = self._clock.now()
            try:
                facts = self._handlers[filing.kind](self._client, filing, now)
            except (SecFormatError, SourceError) as error:
                failures.skip_or_raise(error, failed_before=filing in known_bad)
                _log.warning("could not read filing %s: %s", filing.accession_number, error)
                self._filings.mark_failed(filing, str(error))
                failed.append(filing)
                continue
            failures.page_was_read()
            # Facts first: storing them twice is harmless, but skipping them is not.
            self._facts.add_many(facts)
            self._filings.mark_processed(filing, now)
            processed += 1
        return Processing(processed, tuple(failed))
