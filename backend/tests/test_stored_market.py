import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from agent_desk import FixedClock
from hedgefund.broker.market import SecurityProfile
from hedgefund.broker.stored import (
    CombinedDirectory,
    LastKnownPrices,
    ListedSecurities,
    StoredQuotes,
)
from hedgefund.db.listings import Listing, ListingRepository, SuspiciousListError
from hedgefund.db.prices import PriceBar, PriceRepository, Split
from hedgefund.domain.portfolio import AssetKind
from hedgefund.market_days import closed_at

FRIDAY = date(2026, 1, 2)
MONDAY_MORNING = datetime(2026, 1, 5, 14, tzinfo=UTC)
WEEK = timedelta(days=7)


class FixedDirectory:
    def __init__(self, *profiles: SecurityProfile) -> None:
        self._profiles = {profile.symbol: profile for profile in profiles}

    def profiles(self, symbols: object) -> dict[str, SecurityProfile]:  # noqa: ARG002
        return self._profiles


def store_close(database: sqlite3.Connection, *symbols: str) -> PriceRepository:
    prices = PriceRepository(database)
    ten = Decimal(10)
    bars = [PriceBar(symbol, ten, ten, ten, ten, Decimal(1000)) for symbol in symbols]
    prices.record_open_day(FRIDAY, bars, MONDAY_MORNING)
    return prices


def test_quote_is_the_last_close_dated_at_the_close(database: sqlite3.Connection) -> None:
    prices = store_close(database, "ACME")
    quotes = StoredQuotes(prices, FixedClock(MONDAY_MORNING)).quotes(["ACME", "GONE"])
    assert set(quotes) == {"ACME"}
    assert quotes["ACME"].price == 10
    assert quotes["ACME"].as_of == datetime(2026, 1, 2, 21, tzinfo=UTC)


def test_no_prices_means_no_quotes(database: sqlite3.Connection) -> None:
    empty = StoredQuotes(PriceRepository(database), FixedClock(MONDAY_MORNING))
    assert empty.quotes(["ACME"]) == {}


@pytest.mark.parametrize(
    ("split_on", "has_quote"),
    [(FRIDAY, True), (date(2026, 1, 5), False), (date(2026, 1, 6), True)],
    ids=["already in the close", "between the close and now", "still ahead"],
)
def test_a_price_from_before_a_split_is_not_used(
    database: sqlite3.Connection, split_on: date, has_quote: bool
) -> None:
    prices = store_close(database, "ACME")
    split = Split("s", "ACME", split_on, Decimal(1), Decimal(10))
    prices.replace_splits([split], since=FRIDAY, through=FRIDAY, retrieved_at=MONDAY_MORNING)
    quotes = StoredQuotes(prices, FixedClock(MONDAY_MORNING)).quotes(["ACME"])
    assert ("ACME" in quotes) is has_quote


def test_close_follows_daylight_saving_time() -> None:
    assert closed_at(date(2026, 7, 1)) == datetime(2026, 7, 1, 20, tzinfo=UTC)


@pytest.mark.parametrize(
    ("type_code", "exchange", "kind", "listed"),
    [
        ("CS", "XNYS", AssetKind.STOCK, True),
        ("ADRC", "XNAS", AssetKind.STOCK, True),
        ("ETF", "ARCX", AssetKind.ETF, True),
        ("WARRANT", "XNAS", None, True),
        (None, None, None, None),
        ("CS", "XXXX", AssetKind.STOCK, None),
    ],
)
def test_only_plain_shares_and_etfs_are_recognised(
    database: sqlite3.Connection,
    type_code: str | None,
    exchange: str | None,
    kind: AssetKind | None,
    listed: bool | None,
) -> None:
    listings = ListingRepository(database, min_size=1)
    item = Listing(symbol="ACME", name="Acme", type_code=type_code, exchange=exchange)
    listings.replace([item], MONDAY_MORNING)
    directory = ListedSecurities(listings, FixedClock(MONDAY_MORNING), max_age=WEEK)
    profiles = directory.profiles(["ACME", "GONE"])
    expected = SecurityProfile(symbol="ACME", name="Acme", kind=kind, us_listed=listed)
    assert profiles == {"ACME": expected}


@pytest.mark.parametrize(("type_code", "kind"), [("CS", None), ("ADRC", AssetKind.STOCK)])
def test_a_preferred_share_sold_as_common_stock_has_no_kind(
    database: sqlite3.Connection, type_code: str, kind: AssetKind | None
) -> None:
    listings = ListingRepository(database, min_size=1)
    name = "Acme Depositary Shares, each of one Preferred Share"
    listings.replace([Listing(symbol="ACME", name=name, type_code=type_code)], MONDAY_MORNING)
    directory = ListedSecurities(listings, FixedClock(MONDAY_MORNING), max_age=WEEK)
    assert directory.profiles(["ACME"])["ACME"].kind is kind


def test_an_old_or_missing_list_tells_nothing(database: sqlite3.Connection) -> None:
    listings = ListingRepository(database, min_size=1)
    now = FixedClock(MONDAY_MORNING)
    assert ListedSecurities(listings, now, max_age=WEEK).profiles(["ACME"]) == {}
    listings.replace([Listing(symbol="ACME", name="Acme")], MONDAY_MORNING - WEEK)
    assert ListedSecurities(listings, now, max_age=WEEK).profiles(["ACME"])
    assert ListedSecurities(listings, now, max_age=WEEK - timedelta(1)).profiles(["ACME"]) == {}


def test_a_new_list_replaces_the_old_unless_it_is_too_short(database: sqlite3.Connection) -> None:
    listings = ListingRepository(database, min_size=1)
    listings.replace([Listing(symbol="OLD", name="Old")], MONDAY_MORNING)
    listings.replace([Listing(symbol="NEW", name="New")], MONDAY_MORNING)
    assert listings.get("OLD") is None
    with pytest.raises(SuspiciousListError):
        listings.replace([], MONDAY_MORNING)
    assert listings.get("NEW") is not None


def test_directories_fill_gaps_and_disagreement_is_unknown() -> None:
    first = FixedDirectory(
        SecurityProfile(symbol="ACME", kind=AssetKind.STOCK, us_listed=True),
        SecurityProfile(symbol="ODD", us_listed=True),
    )
    second = FixedDirectory(
        SecurityProfile(symbol="ACME", sector="Energy"),
        SecurityProfile(symbol="ODD", us_listed=False),
    )
    profiles = CombinedDirectory(first, second).profiles(["ACME", "ODD", "GONE"])
    assert profiles == {
        "ACME": SecurityProfile(
            symbol="ACME", kind=AssetKind.STOCK, us_listed=True, sector="Energy"
        ),
        "ODD": SecurityProfile(symbol="ODD"),
    }


def test_the_last_known_price_is_old_but_follows_splits(database: sqlite3.Connection) -> None:
    prices = store_close(database, "GONE")
    today = date(2026, 3, 2)
    splits = [
        Split("a", "GONE", FRIDAY, Decimal(1), Decimal(3)),
        Split("b", "GONE", date(2026, 2, 2), Decimal(1), Decimal(2)),
        Split("c", "GONE", date(2026, 4, 1), Decimal(1), Decimal(5)),
    ]
    prices.replace_splits(splits, since=FRIDAY, through=today, retrieved_at=MONDAY_MORNING)
    clock = FixedClock(datetime(2026, 3, 2, 14, tzinfo=UTC))
    quotes = LastKnownPrices(prices, clock).quotes(["GONE", "NONE"])
    assert set(quotes) == {"GONE"}
    assert quotes["GONE"].price == 5
    assert quotes["GONE"].as_of == closed_at(FRIDAY)
