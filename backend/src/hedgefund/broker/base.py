"""Interfaces for account data, market data and paper execution.

Reading and executing are separate on purpose: a connection to a real account
implements only the reading interfaces.
"""

from collections.abc import Collection, Mapping
from enum import StrEnum
from typing import Protocol

from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.db.orders import Fill
from hedgefund.domain.portfolio import OrderTicket, PortfolioSnapshot


class AccountDataError(RuntimeError):
    """Account or market data is missing, malformed or unavailable."""


class RejectionCode(StrEnum):
    UNKNOWN_TICKET = "unknown_ticket"
    TICKET_CHANGED = "ticket_changed"
    EXPIRED = "expired"
    NO_PRICE = "no_price"
    STALE_PRICE = "stale_price"
    LIMIT_NOT_MET = "limit_not_met"
    INSUFFICIENT_CASH = "insufficient_cash"
    INSUFFICIENT_SHARES = "insufficient_shares"


class OrderRejected(Exception):  # noqa: N818 - an expected answer, not a fault
    """The order was not filled and nothing changed."""

    def __init__(self, code: RejectionCode, reason: str) -> None:
        super().__init__(reason)
        self.code = code


class QuoteSource(Protocol):
    def quotes(self, symbols: Collection[str]) -> Mapping[str, Quote]:
        """Latest known prices. Symbols without one are left out."""
        ...


class SecurityDirectory(Protocol):
    def profiles(self, symbols: Collection[str]) -> Mapping[str, SecurityProfile]:
        """What each security is. Unknown symbols are left out."""
        ...


class AccountReader(Protocol):
    def snapshot(self) -> PortfolioSnapshot:
        """Current cash and holdings, or `AccountDataError`."""
        ...


class Broker(AccountReader, Protocol):
    def submit(self, ticket: OrderTicket) -> Fill:
        """Fill a stored, approved ticket, or raise `OrderRejected`.

        Submitting a filled ticket again returns the original fill.
        """
        ...
