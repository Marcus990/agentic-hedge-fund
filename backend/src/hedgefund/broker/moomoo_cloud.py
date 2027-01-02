"""Reads accounts from moomoo's cloud API. Orders are in `moomoo_orders`.

Account numbers never appear in errors or logs, so moomoo's own messages are redacted,
and so are the addresses that the HTTP library logs.
"""

import logging
import re
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Annotated, Any

import httpx
from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    SecretStr,
    TypeAdapter,
    ValidationError,
)

from hedgefund.broker.base import AccountDataError, SecurityDirectory
from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.broker.moomoo_session import HOST, NotConnectedError, Scope, SessionKeeper
from hedgefund.broker.receipts import find_receipts, other_kind
from hedgefund.clock import Clock
from hedgefund.collectors.http import RateLimiter
from hedgefund.domain.base import DomainModel, Symbol
from hedgefund.domain.portfolio import AssetKind, Holding, OtherHolding, PortfolioSnapshot

CANADA = "FUTUCA"
US_MARKET = 2
_US_PREFIX = "US."
_TOO_MANY_REQUESTS = -11
_NOTHING_KNOWN = frozenset({-7, -8, -10})
"""An unknown symbol, a kind of security without this data, and no data."""
_LONG_NUMBER = re.compile(r"\d{4,}")


class _HideAccountNumbers(logging.Filter):
    """moomoo puts the account number in the address of a request."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if HOST in message:
            record.msg, record.args = _LONG_NUMBER.sub("[number]", message), ()
        return True


logging.getLogger("httpx").addFilter(_HideAccountNumbers())
_SYMBOL: TypeAdapter[str] = TypeAdapter(Symbol)


def moomoo_limiter(
    monotonic: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep
) -> RateLimiter:
    """Below moomoo's 100 requests a minute."""
    return RateLimiter(80, 60, monotonic=monotonic, sleep=sleep)


def _blank_is_missing(value: object) -> object:
    return None if value in ("", "N/A") else value


_RATE_PLACES = Decimal("0.000001")
_Amount = Annotated[Decimal, Field(allow_inf_nan=False)]
_MaybeAmount = Annotated[_Amount | None, BeforeValidator(_blank_is_missing)]


class BrokerAccount(DomainModel):
    """An account at moomoo that the owner allowed this app to see."""

    id: str = Field(repr=False)
    """Never show or log all of it."""
    name: str
    is_cash: bool
    """A cash account cannot borrow."""

    @property
    def ending(self) -> str:
        """Enough for the owner to recognise it, as on a bank card."""
        return self.id[-4:]


class _AccountRow(BaseModel):
    account_id_str: str = Field(pattern=r"^\d+$")
    security_firm: str
    enable_market: list[int] | None = None
    acc_type: str = ""
    display_name: str = ""


class _Accounts(BaseModel):
    accounts: list[_AccountRow] = []


class _Total(BaseModel):
    """The whole account, which moomoo converts to the currency asked for."""

    currency: str
    total_assets: _Amount


class _Funds(_Total):
    us_cash: _Amount
    us_net_cash_power: _MaybeAmount = None


class _PositionRow(BaseModel):
    position_side: str
    code: str
    stock_name: str = ""
    security_type: str = ""
    qty: _Amount
    can_sell_qty: _MaybeAmount = None
    currency: str
    nominal_price: _MaybeAmount = None
    cost_price: _MaybeAmount = None
    cost_price_valid: bool = True
    market_val: _MaybeAmount = None
    open_time: int | None = None


class _PriceRow(BaseModel):
    code: str
    last_price: _Amount
    update_time: int = 0
    """In milliseconds, unlike other times at moomoo."""
    suspension: bool = False


class _Prices(BaseModel):
    snapshot_list: list[_PriceRow]


class _PriceAnswer(BaseModel):
    ret_code: int
    data: _Prices | None = None


class _ResearchAnswer(BaseModel):
    ret_code: int
    data: dict[str, object] | None = None


class BusyError(AccountDataError):
    """The same question may work a little later."""


class MoomooTransport:
    """Sends requests with a working token, and turns every failure into one error."""

    def __init__(self, http: httpx.Client, keeper: SessionKeeper, limiter: RateLimiter) -> None:
        self._http = http
        self._keeper = keeper
        self._limiter = limiter

    def get[Result](
        self, path: str, shape: type[Result], params: Mapping[str, str] | None = None
    ) -> Result:
        response = self._get(path, params, Scope.ACCOUNT)
        if not response.is_success:
            raise AccountDataError(f"moomoo answered HTTP {response.status_code}")
        return read_answer(response, shape)

    def research[Result](
        self, path: str, shape: type[Result], params: Mapping[str, str]
    ) -> Result | None:
        """Public data about a share. `None` if moomoo has nothing about it."""
        response = self._get(path, params, Scope.QUOTES)
        if response.status_code == HTTPStatus.TOO_MANY_REQUESTS or response.is_server_error:
            raise BusyError(f"moomoo answered HTTP {response.status_code}")
        try:
            answer = _ResearchAnswer.model_validate_json(response.content)
            if answer.ret_code == _TOO_MANY_REQUESTS:
                raise BusyError("moomoo is busy, so try again in a minute")
            if answer.ret_code in _NOTHING_KNOWN:
                return None
            if answer.ret_code != 0:
                raise AccountDataError(f"moomoo refused with code {answer.ret_code}")
            return TypeAdapter(shape).validate_python(answer.data or {})
        except ValidationError:
            raise AccountDataError("moomoo sent an answer in an unknown form") from None

    def _get(self, path: str, params: Mapping[str, str] | None, scope: Scope) -> httpx.Response:
        token = self._keeper.token(scope)
        response = self._send(path, params, token)
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            token = self._keeper.token(scope, rejected=token)
            response = self._send(path, params, token)
        if response.status_code in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
            raise NotConnectedError("sign in to moomoo again")
        return response

    def prices(self, codes: Sequence[str]) -> Sequence[_PriceRow]:
        """Only reads, although moomoo takes the codes in a POST."""
        response = self._post("/api/v1.0/quote/snapshot", {"code_list": codes}, Scope.QUOTES)
        try:
            answer = _PriceAnswer.model_validate_json(response.content)
        except ValidationError:
            raise AccountDataError(f"moomoo sent no prices, HTTP {response.status_code}") from None
        if answer.ret_code == _TOO_MANY_REQUESTS:
            raise AccountDataError("moomoo is busy, so try again in a minute")
        return () if answer.data is None else answer.data.snapshot_list

    def post_once(self, path: str, body: Mapping[str, str], scope: Scope) -> httpx.Response:
        """Never repeats a request, because a second one could be a second order.

        After `AccountDataError` nobody knows whether moomoo received it.
        """
        return self._post(path, body, scope)

    def require(self, scope: Scope) -> None:
        """Raise `NotConnectedError` unless the owner has allowed this at moomoo."""
        self._keeper.token(scope)

    def _post(self, path: str, body: Mapping[str, object], scope: Scope) -> httpx.Response:
        token = self._keeper.token(scope)
        self._limiter.wait()
        headers = {"Authorization": f"Bearer {token.get_secret_value()}"}
        try:
            return self._http.post(f"{HOST}{path}", json=dict(body), headers=headers)
        except httpx.TransportError as error:
            raise AccountDataError(f"moomoo did not answer: {type(error).__name__}") from None

    def _send(
        self, path: str, params: Mapping[str, str] | None, token: SecretStr
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token.get_secret_value()}"}
        self._limiter.wait()
        try:
            return self._http.get(f"{HOST}{path}", params=params, headers=headers)
        except httpx.TransportError as error:
            raise AccountDataError(f"moomoo did not answer: {type(error).__name__}") from None


class MoomooQuotes:
    """Current prices. They never leave this computer except to the owner's own phone."""

    def __init__(self, transport: MoomooTransport, clock: Clock) -> None:
        self._transport = transport
        self._clock = clock

    def quotes(self, symbols: Collection[str]) -> Mapping[str, Quote]:
        """Leaves out what has no price, is halted, or is unknown to moomoo."""
        if not symbols:
            return {}
        codes = {us_code(symbol): symbol for symbol in symbols}
        rows = self._transport.prices(sorted(codes))
        now = self._clock.now()
        return {
            codes[row.code]: Quote(
                symbol=codes[row.code],
                price=row.last_price,
                # moomoo's clock may be slightly ahead of this one.
                as_of=min(datetime.fromtimestamp(row.update_time / 1000, UTC), now),
            )
            for row in rows
            if row.code in codes and row.last_price > 0 and row.update_time and not row.suspension
        }


def us_code(symbol: str) -> str:
    """moomoo writes share classes with a dot."""
    return f"{_US_PREFIX}{symbol.replace('-', '.')}"


def read_answer[Result](response: httpx.Response, shape: type[Result]) -> Result:
    """moomoo reports most failures inside a successful response."""
    try:
        body: dict[str, Any] = TypeAdapter(dict[str, Any]).validate_json(response.content)
        if _TOO_MANY_REQUESTS in (body.get("ret_code"), body.get("code")):
            raise AccountDataError("moomoo is busy, so try again in a minute")
        if body.get("s") != "ok":
            raise AccountDataError(f"moomoo refused: {redact(body.get('errmsg'))}")
        return TypeAdapter(shape).validate_python(body.get("d"))
    except ValidationError:
        # The original message would repeat balances, so it is not chained.
        raise AccountDataError("moomoo sent an answer in an unknown form") from None


def redact(message: object) -> str:
    return _LONG_NUMBER.sub("[number]", str(message or "no reason given"))[:200]


class MoomooReader:
    def __init__(
        self, transport: MoomooTransport, directory: SecurityDirectory, clock: Clock
    ) -> None:
        self._transport = transport
        self._directory = directory
        self._clock = clock

    def accounts(self) -> tuple[BrokerAccount, ...]:
        """The owner's Canadian accounts that can hold US stocks."""
        found = self._transport.get("/api/v1.0/accounts/authorized_trd_accs", _Accounts)
        return tuple(
            BrokerAccount(
                id=row.account_id_str,
                name=row.display_name or "moomoo account",
                is_cash=row.acc_type == "cash",
            )
            for row in found.accounts
            if row.security_firm == CANADA and US_MARKET in (row.enable_market or ())
        )

    def snapshot(self, account_id: str) -> PortfolioSnapshot:
        """Cash and holdings in US dollars, and everything else listed apart.

        Of the rest, the rules count only CDRs, and only toward their limits. So the
        account is understated, which can only make an order smaller.
        """
        as_of = self._clock.now()
        path = f"/api/v1.0/accounts/{account_id}"
        funds = self._transport.get(f"{path}/funds", _Funds, {"currency": "USD"})
        if funds.currency != "USD":
            raise AccountDataError("moomoo did not answer in US dollars")
        rows = [
            row
            for row in self._transport.get(f"{path}/positions", list[_PositionRow])
            if row.qty != 0
        ]
        sorted_out = [(_plain_symbol(row), row) for row in rows]
        plain = {symbol: row for symbol, row in sorted_out if symbol is not None}
        others = [row for symbol, row in sorted_out if symbol is None]
        if len(plain) + len(others) != len(rows):
            raise AccountDataError("moomoo sent the same holding twice")
        receipts = find_receipts(
            {row.code: row.stock_name for row in others}, self._directory.profiles
        )
        known = {*plain, *receipts.values()}
        profiles = self._directory.profiles(known) if known else {}
        rates = self._rates(path, funds, {row.currency for row in others})
        try:
            return PortfolioSnapshot(
                as_of=as_of,
                cash=funds.us_cash,
                free_cash=None
                if funds.us_net_cash_power is None
                else max(funds.us_net_cash_power, Decimal(0)),
                holdings=tuple(
                    Holding(
                        symbol=symbol,
                        # The stricter type: only a confirmed ETF can count as the core.
                        kind=_kind(profiles.get(symbol)),
                        quantity=row.qty,
                        average_cost=_known(row.cost_price),
                        market_price=_known(row.nominal_price),
                        sector=_sector(profiles.get(symbol)),
                        opened_at=_opened(row),
                        free_quantity=row.can_sell_qty,
                    )
                    for symbol, row in sorted(plain.items())
                ),
                other_holdings=tuple(
                    OtherHolding(
                        name=row.stock_name or row.code,
                        code=row.code,
                        kind=other_kind(row.code, row.stock_name, row.security_type),
                        quantity=row.qty,
                        currency=row.currency,
                        average_cost=row.cost_price if row.cost_price_valid else None,
                        market_price=row.nominal_price,
                        market_value=row.market_val,
                        us_dollars_per_unit=rates.get(row.currency),
                        tracks=receipts.get(row.code),
                        sector=_sector(profiles.get(receipts.get(row.code, ""))),
                    )
                    for row in others
                ),
                reported_total=funds.total_assets,
            )
        except ValidationError:
            raise AccountDataError("moomoo sent an invalid balance or position") from None

    def _rates(
        self, path: str, funds: _Funds, currencies: Collection[str]
    ) -> Mapping[str, Decimal]:
        """US dollars for one unit of each currency, as moomoo itself converts.

        A missing rate only hides a conversion, so it does not fail the whole account.
        """
        rates = {"USD": Decimal(1)}
        for currency in sorted(set(currencies) - rates.keys()):
            try:
                total = self._transport.get(f"{path}/funds", _Total, {"currency": currency})
            except AccountDataError:
                continue
            if total.currency == currency and total.total_assets > 0 and funds.total_assets > 0:
                rates[currency] = (funds.total_assets / total.total_assets).quantize(_RATE_PLACES)
        return rates


def _plain_symbol(row: _PositionRow) -> str | None:
    """The symbol of a long US stock or ETF with a price and a cost. None for the rest."""
    is_plain = (
        row.position_side == "LONG"
        and row.currency == "USD"
        and row.security_type == "STOCK"
        and row.code.startswith(_US_PREFIX)
        and row.qty > 0
        and row.nominal_price is not None
        and row.cost_price is not None
        and row.cost_price_valid
        and row.cost_price > 0
    )
    if not is_plain:
        return None
    try:
        return _SYMBOL.validate_python(row.code.removeprefix(_US_PREFIX))
    except ValidationError:
        return None


def _kind(profile: SecurityProfile | None) -> AssetKind:
    """A stock unless it is a known fund, because stocks have the stricter rules."""
    return AssetKind.STOCK if profile is None or profile.kind is None else profile.kind


def _sector(profile: SecurityProfile | None) -> str | None:
    return None if profile is None else profile.sector


def _known(amount: Decimal | None) -> Decimal:
    if amount is None:  # pragma: no cover - `_plain_symbol` has checked it
        raise AccountDataError("moomoo left out a price")
    return amount


def _opened(row: _PositionRow) -> datetime | None:
    return None if not row.open_time else datetime.fromtimestamp(row.open_time, UTC)
