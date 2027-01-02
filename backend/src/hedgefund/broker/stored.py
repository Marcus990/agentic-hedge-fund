"""Market data for paper trading from what the collectors already stored.

It needs no broker connection. The price is the last closing price, so a paper
fill can differ from what a real order would have paid.
"""

from collections.abc import Collection, Mapping
from datetime import timedelta

from hedgefund.broker.base import SecurityDirectory
from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.clock import Clock, market_date
from hedgefund.db.listings import Listing, ListingRepository
from hedgefund.db.prices import PriceRepository
from hedgefund.domain.portfolio import AssetKind
from hedgefund.market_days import closed_at

_KINDS = {"CS": AssetKind.STOCK, "ADRC": AssetKind.STOCK, "ETF": AssetKind.ETF}
"""Common shares, depositary receipts for common shares, and ETFs. Everything else,
such as warrants, units, preferred shares and exchange-traded notes, stays unknown."""

_LISTED_ON = frozenset({"XNYS", "XNAS", "XASE", "ARCX", "BATS"})


class StoredQuotes:
    def __init__(self, prices: PriceRepository, clock: Clock) -> None:
        self._prices = prices
        self._clock = clock

    def quotes(self, symbols: Collection[str]) -> Mapping[str, Quote]:
        """The latest close of each symbol, dated when the market closed.

        A symbol is left out if it did not trade that day, or has split since,
        because its price would then be on the wrong basis.
        """
        day = self._prices.latest_open_day()
        if day is None:
            return {}
        today = market_date(self._clock.now())
        found: dict[str, Quote] = {}
        for symbol in symbols:
            bar = self._prices.bar(symbol, day)
            if bar is None or self._prices.has_split(symbol, after=day, through=today):
                continue
            found[symbol] = Quote(symbol=symbol, price=bar.close, as_of=closed_at(day))
        return found


class LastKnownPrices:
    """Values what is already held. Never use these prices to trade."""

    def __init__(self, prices: PriceRepository, clock: Clock) -> None:
        self._prices = prices
        self._clock = clock

    def quotes(self, symbols: Collection[str]) -> Mapping[str, Quote]:
        """The newest close of each symbol, even if it stopped trading long ago."""
        today = market_date(self._clock.now())
        found: dict[str, Quote] = {}
        for symbol in symbols:
            last = self._prices.last_close(symbol, today)
            if last is not None:
                day, price = last
                found[symbol] = Quote(symbol=symbol, price=price, as_of=closed_at(day))
        return found


class ListedSecurities:
    """Knows what kind of security each symbol is, but not its sector."""

    def __init__(self, listings: ListingRepository, clock: Clock, *, max_age: timedelta) -> None:
        self._listings = listings
        self._clock = clock
        self._max_age = max_age

    def profiles(self, symbols: Collection[str]) -> Mapping[str, SecurityProfile]:
        """Profiles from a list retrieved within `max_age`. An older one tells nothing."""
        retrieved_at = self._listings.retrieved_at()
        if retrieved_at is None or self._clock.now() - retrieved_at > self._max_age:
            return {}
        found: dict[str, SecurityProfile] = {}
        for symbol in symbols:
            listing = self._listings.get(symbol)
            if listing is not None:
                found[symbol] = SecurityProfile(
                    symbol=symbol,
                    name=listing.company_name,
                    kind=_kind(listing),
                    us_listed=True if listing.exchange in _LISTED_ON else None,
                )
        return found


class CombinedDirectory:
    """Fills each source's gaps from the others. A disagreement makes a value unknown."""

    def __init__(self, *directories: SecurityDirectory) -> None:
        self._directories = directories

    def profiles(self, symbols: Collection[str]) -> Mapping[str, SecurityProfile]:
        answers = [directory.profiles(symbols) for directory in self._directories]
        return {
            symbol: _combine([answer[symbol] for answer in answers if symbol in answer])
            for symbol in symbols
            if any(symbol in answer for answer in answers)
        }


def _kind(listing: Listing) -> AssetKind | None:
    """None for a bond or preferred share that the source calls common stock.

    Foreign companies may list only their preferred shares, so those stay stocks.
    """
    if listing.type_code == "CS" and not listing.is_common:
        return None
    return _KINDS.get(listing.type_code or "")


def _combine(profiles: list[SecurityProfile]) -> SecurityProfile:
    return SecurityProfile(
        symbol=profiles[0].symbol,
        name=next((profile.name for profile in profiles if profile.name), None),
        kind=_agreed([profile.kind for profile in profiles]),
        us_listed=_agreed([profile.us_listed for profile in profiles]),
        sector=_agreed([profile.sector for profile in profiles]),
    )


def _agreed[T](values: list[T | None]) -> T | None:
    known = {value for value in values if value is not None}
    return known.pop() if len(known) == 1 else None
