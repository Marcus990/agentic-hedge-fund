"""Sectors and listings for the risk rules, from stored SEC data."""

from collections.abc import Collection, Mapping
from datetime import timedelta

from hedgefund.broker.market import SecurityProfile
from hedgefund.clock import Clock
from hedgefund.collectors.sec.sectors import sector_for
from hedgefund.db.securities import SecurityRepository

_LISTED = {"NYSE": True, "NASDAQ": True, "CBOE": True, "OTC": False}
"""Exchange names the SEC uses, in capitals. Any other name leaves the listing unknown."""


class SecSecurityDirectory:
    """Answers from the database, so a lookup never calls the SEC.

    `kind` is always unknown. The SEC describes companies, and one company's symbols can
    be shares, preferred shares, warrants or notes. It marks no fund as an ETF either.
    Take the kind from a source that classifies each security.
    """

    def __init__(self, repository: SecurityRepository, clock: Clock, *, max_age: timedelta) -> None:
        self._repository = repository
        self._clock = clock
        self._max_age = max_age

    def profiles(self, symbols: Collection[str]) -> Mapping[str, SecurityProfile]:
        """Profiles retrieved within `max_age`. Older ones count as unknown."""
        now = self._clock.now()
        found: dict[str, SecurityProfile] = {}
        for symbol in symbols:
            record = self._repository.get(symbol)
            if record is None or not timedelta(0) <= now - record.retrieved_at <= self._max_age:
                continue
            found[symbol] = SecurityProfile(
                symbol=symbol,
                us_listed=_LISTED.get((record.exchange or "").upper()),
                sector=sector_for(record.sic),
            )
        return found
