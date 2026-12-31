"""Read-only account and market data from moomoo's OpenD gateway.

This module only asks questions. The protocols below list every SDK method it may
use, so the type checker rejects any other call, and a test scans the source for
order and unlock calls. Trading stays locked in OpenD.

Account numbers must never appear in logs or errors, so nothing here logs and SDK
messages are redacted. The SDK writes its own log files, which this cannot control.

Install with `uv sync --group moomoo`. OpenD must be running and signed in.
"""

import importlib
import re
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal, InvalidOperation
from itertools import batched
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from pydantic import TypeAdapter

from hedgefund.broker.base import AccountDataError, SecurityDirectory
from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.clock import Clock
from hedgefund.domain.base import Symbol
from hedgefund.domain.portfolio import AssetKind, Holding, PortfolioSnapshot

_RET_OK = 0
_REAL = "REAL"
_US_PREFIX = "US."
_SYMBOL: TypeAdapter[str] = TypeAdapter(Symbol)
_NEW_YORK = ZoneInfo("America/New_York")
_MAX_SNAPSHOT_CODES = 400
_KINDS = {"STOCK": AssetKind.STOCK, "ETF": AssetKind.ETF}
_LISTED = {"US_NYSE": True, "US_NASDAQ": True, "US_AMEX": True, "US_PINK": False}
"""Exchanges known to be, or not to be, a US listing. Anything else is unknown."""

type Row = Mapping[str, Any]
type Reply = tuple[int, Any]
"""The SDK returns a status and either a pandas table or an error message."""


class TradeReads(Protocol):
    def get_acc_list(self) -> Reply: ...
    def accinfo_query(
        self, *, trd_env: str, acc_id: int, refresh_cache: bool, currency: str
    ) -> Reply: ...
    def position_list_query(self, *, trd_env: str, acc_id: int, refresh_cache: bool) -> Reply: ...


class QuoteReads(Protocol):
    def get_market_snapshot(self, code_list: list[str]) -> Reply: ...
    def get_stock_basicinfo(self, market: str, stock_type: str, code_list: list[str]) -> Reply: ...


class MoomooMarket:
    """Quotes and security types. Sectors are left unknown.

    moomoo groups companies by its own industry names, which do not match other
    sources. Combine this with a directory that knows sectors before buying stocks.
    """

    def __init__(self, context: QuoteReads) -> None:
        self._context = context

    def quotes(self, symbols: Collection[str]) -> Mapping[str, Quote]:
        """Last prices. Suspended or unpriced securities are left out."""
        by_code = {_to_code(symbol): symbol for symbol in symbols}
        found: dict[str, Quote] = {}
        for codes in batched(by_code, _MAX_SNAPSHOT_CODES, strict=False):
            for row in _rows("quote", self._context.get_market_snapshot(list(codes))):
                price = _decimal(row, "last_price")
                symbol = by_code.get(row["code"])
                if symbol is None or price is None or price <= 0 or row.get("suspension"):
                    continue
                as_of = _new_york_time(row.get("update_time"))
                found[symbol] = Quote(symbol=symbol, price=price, as_of=as_of)
        return found

    def profiles(self, symbols: Collection[str]) -> Mapping[str, SecurityProfile]:
        by_code = {_to_code(symbol): symbol for symbol in symbols}
        found: dict[str, SecurityProfile] = {}
        if not by_code:
            return found
        for stock_type in _KINDS:
            reply = self._context.get_stock_basicinfo("US", stock_type, list(by_code))
            for row in _rows("security", reply):
                symbol = by_code.get(row["code"])
                if symbol is None:
                    continue
                listed = _LISTED.get(row.get("exchange_type", ""))
                found[symbol] = SecurityProfile(
                    symbol=symbol,
                    kind=_KINDS.get(row.get("stock_type", "")),
                    us_listed=False if row.get("delisting") else listed,
                )
        return found


class MoomooAccount:
    """Reads one Canadian TFSA. It cannot submit anything."""

    def __init__(self, context: TradeReads, directory: SecurityDirectory, clock: Clock) -> None:
        self._context = context
        self._directory = directory
        self._clock = clock

    def snapshot(self) -> PortfolioSnapshot:
        """US dollar cash and holdings, priced by moomoo at the time of the request.

        Cash in other currencies is left out, which understates the account and so
        only tightens limits. A holding that cannot be represented is an error,
        because leaving it out would hide risk.
        """
        as_of = self._clock.now()
        account = self._tfsa_id()
        funds = _rows(
            "funds",
            self._context.accinfo_query(
                trd_env=_REAL, acc_id=account, refresh_cache=True, currency="USD"
            ),
        )
        positions = _rows(
            "position",
            self._context.position_list_query(trd_env=_REAL, acc_id=account, refresh_cache=True),
        )
        if len(funds) != 1:
            raise AccountDataError("moomoo returned no single funds record")
        rows = {_to_symbol(row): row for row in positions if _required(row, "qty") != 0}
        if len(rows) != sum(_required(row, "qty") != 0 for row in positions):
            raise AccountDataError("moomoo returned the same position twice")
        profiles = self._directory.profiles(rows.keys()) if rows else {}
        cash = _required(funds[0], "us_cash")
        try:
            return PortfolioSnapshot(
                as_of=as_of,
                cash=cash,
                holdings=tuple(
                    _holding(symbol, row, profiles.get(symbol))
                    for symbol, row in sorted(rows.items())
                ),
            )
        except ValueError:
            # The original message would repeat balances, so it is not chained.
            raise AccountDataError("moomoo returned an invalid balance or position") from None

    def _tfsa_id(self) -> int:
        matches = [
            row
            for row in _rows("account", self._context.get_acc_list())
            if row.get("trd_env") == _REAL
            and row.get("acc_type") == "TFSA"
            and row.get("security_firm") == "FUTUCA"
            and row.get("acc_status") == "ACTIVE"
        ]
        if len(matches) != 1:
            raise AccountDataError(f"expected one active Canadian TFSA, found {len(matches)}")
        return int(matches[0]["acc_id"])


@contextmanager
def connect_moomoo(
    host: str = "127.0.0.1", port: int = 11111
) -> Iterator[tuple[TradeReads, QuoteReads]]:
    """Open both read contexts and always close them.

    The SDK is imported here so the rest of the app works without it.
    """
    try:
        sdk = importlib.import_module("moomoo")
    except ImportError as error:
        raise AccountDataError("the moomoo group is not installed") from error
    trade = sdk.OpenSecTradeContext(
        filter_trdmarket=sdk.TrdMarket.US,
        host=host,
        port=port,
        security_firm=sdk.SecurityFirm.FUTUCA,
    )
    try:
        quote = sdk.OpenQuoteContext(host=host, port=port)
        try:
            yield trade, quote
        finally:
            quote.close()
    finally:
        trade.close()


def _holding(symbol: str, row: Row, profile: SecurityProfile | None) -> Holding:
    if profile is None or profile.kind is None:
        raise AccountDataError(f"the security type of {symbol} is unknown")
    return Holding(
        symbol=symbol,
        kind=profile.kind,
        quantity=_required(row, "qty"),
        average_cost=_required(row, "average_cost"),
        market_price=_required(row, "nominal_price"),
        sector=profile.sector,
    )


def _rows(what: str, reply: Reply) -> list[Row]:
    status, data = reply
    if status != _RET_OK:
        message = re.sub(r"\d{4,}", "[number]", str(data))
        raise AccountDataError(f"moomoo {what} request failed: {message}")
    rows: list[Row] = data.to_dict("records")
    return rows


def _decimal(row: Row, field: str) -> Decimal | None:
    """Convert through text, so 10.1 stays 10.1. moomoo uses "N/A" for missing values."""
    try:
        value = Decimal(str(row.get(field)))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _required(row: Row, field: str) -> Decimal:
    value = _decimal(row, field)
    if value is None:
        raise AccountDataError(f"moomoo did not return {field}")
    return value


def _new_york_time(value: object) -> datetime:
    """US quote times are New York local time without an offset."""
    try:
        return datetime.fromisoformat(str(value)).replace(tzinfo=_NEW_YORK)
    except ValueError as error:
        raise AccountDataError("moomoo returned an invalid quote time") from error


def _to_code(symbol: str) -> str:
    return _US_PREFIX + symbol.replace("-", ".")


def _to_symbol(row: Row) -> str:
    code = str(row.get("code"))
    is_plain = row.get("position_side") == "LONG" and row.get("currency") == "USD"
    if not code.startswith(_US_PREFIX) or not is_plain:
        raise AccountDataError(f"{code} is not a long US dollar holding")
    try:
        return _SYMBOL.validate_python(code.removeprefix(_US_PREFIX))
    except ValueError as error:
        raise AccountDataError(f"{code} is not a stock or ETF") from error
