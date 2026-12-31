"""Maps ticker symbols to the CIK numbers that EDGAR uses for companies."""

from collections.abc import Iterable
from typing import Annotated

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from hedgefund.collectors.sec.client import WWW, SecClient, SecFormatError
from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol

COMPANY_TICKERS_URL = f"{WWW}/files/company_tickers.json"

Cik = Annotated[int, Field(gt=0, lt=10**10)]


class Company(DomainModel):
    symbol: Symbol
    cik: Cik
    name: NonEmptyStr

    @property
    def padded_cik(self) -> str:
        """The ten-digit form used in data.sec.gov addresses."""
        return f"{self.cik:010d}"


class _Row(BaseModel):
    """One published row. Fields the SEC may add later are ignored."""

    cik_str: Cik
    ticker: NonEmptyStr
    title: NonEmptyStr


_ROWS = TypeAdapter(dict[str, _Row])


def ticker_key(symbol: str) -> str:
    """Share classes are written BRK-B by the SEC and BRK.B by most price sources."""
    return symbol.upper().replace(".", "-")


class CompanyDirectory:
    """Finds companies by symbol. A symbol claimed by two companies matches neither."""

    def __init__(self, rows: Iterable[tuple[str, int, str]]) -> None:
        self._companies: dict[str, tuple[int, str]] = {}
        ambiguous: set[str] = set()
        for ticker, cik, name in rows:
            key = ticker_key(ticker)
            known = self._companies.setdefault(key, (cik, name))
            if known[0] != cik:
                ambiguous.add(key)
        for key in ambiguous:
            del self._companies[key]

    def find(self, symbol: Symbol) -> Company | None:
        """Return the company under the caller's own spelling of the symbol."""
        match = self._companies.get(ticker_key(symbol))
        return None if match is None else Company(symbol=symbol, cik=match[0], name=match[1])


def fetch_company_directory(client: SecClient) -> CompanyDirectory:
    try:
        rows = _ROWS.validate_python(client.get_json(COMPANY_TICKERS_URL))
    except ValidationError as error:
        raise SecFormatError(f"{COMPANY_TICKERS_URL} has an unexpected structure") from error
    if not rows:
        raise SecFormatError(f"{COMPANY_TICKERS_URL} lists no companies")
    return CompanyDirectory((row.ticker, row.cik_str, row.title) for row in rows.values())
