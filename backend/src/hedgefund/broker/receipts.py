"""Recognises Canadian holdings, above all the CDRs of US companies."""

import re
from collections.abc import Callable, Collection, Mapping

from pydantic import TypeAdapter, ValidationError

from hedgefund.broker.market import SecurityProfile
from hedgefund.domain.base import Symbol
from hedgefund.domain.portfolio import OtherKind

_CANADA = "CA."
_RECEIPT = re.compile(r"\bCDRs?\b|\bcanadian depositary receipt", re.IGNORECASE)
_FUND = re.compile(r"\b(ETFs?|funds?|index|trust units?|asset management)\b", re.IGNORECASE)
_WORD = re.compile(r"[^\W_]+")
_SYMBOL: TypeAdapter[str] = TypeAdapter(Symbol)

Profiles = Callable[[Collection[str]], Mapping[str, SecurityProfile]]


def other_kind(code: str, name: str, security_type: str) -> OtherKind:
    """The broker calls everything on an exchange a stock, so the name has to tell."""
    if security_type == "FUND":
        return OtherKind.FUND
    if security_type != "STOCK":
        return OtherKind.OTHER
    if code.startswith(_CANADA) and _RECEIPT.search(name):
        return OtherKind.CDR
    return OtherKind.FUND if _FUND.search(name) else OtherKind.STOCK


def find_receipts(names: Mapping[str, str], profiles: Profiles) -> dict[str, str]:
    """The US symbol behind each CDR, given the name of each code.

    A CDR usually has the symbol of its US stock. In other cases the same letters can
    mean another company in each country, so the names must begin alike as well.
    """
    symbols = {
        code: symbol
        for code, name in names.items()
        if other_kind(code, name, "STOCK") is OtherKind.CDR
        and (symbol := _us_symbol(code)) is not None
    }
    if not symbols:
        return {}
    known = profiles(set(symbols.values()))
    return {
        code: symbol
        for code, symbol in symbols.items()
        if (profile := known.get(symbol)) is not None
        and profile.name is not None
        and _first_word(profile.name) == _first_word(names[code])
    }


def _us_symbol(code: str) -> str | None:
    try:
        return _SYMBOL.validate_python(code.removeprefix(_CANADA))
    except ValidationError:
        return None


def _first_word(name: str) -> str:
    found = _WORD.search(name)
    return "" if found is None else found.group().casefold()
