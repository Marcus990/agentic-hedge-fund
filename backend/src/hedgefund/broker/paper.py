"""Simulated execution against real or recorded prices."""

from datetime import timedelta

from hedgefund.broker.base import (
    AccountDataError,
    OrderRejected,
    QuoteSource,
    RejectionCode,
    SecurityDirectory,
)
from hedgefund.broker.fees import FeeSchedule
from hedgefund.broker.market import Quote
from hedgefund.clock import Clock
from hedgefund.db.orders import (
    Fill,
    InsufficientCashError,
    InsufficientSharesError,
    Mark,
    OrderRepository,
)
from hedgefund.domain.portfolio import OrderSide, OrderTicket, PortfolioSnapshot


class PaperBroker:
    """Fills whole orders at the market price when it satisfies the limit.

    This is optimistic: it ignores the bid-ask spread and how many shares are
    available. It does not repeat the risk rules or check the human approval.
    Callers must do both immediately before submitting.
    """

    def __init__(
        self,
        orders: OrderRepository,
        quotes: QuoteSource,
        directory: SecurityDirectory,
        clock: Clock,
        *,
        fees: FeeSchedule,
        max_price_age: timedelta,
    ) -> None:
        self._orders = orders
        self._quotes = quotes
        self._directory = directory
        self._clock = clock
        self._fees = fees
        self._max_price_age = max_price_age

    def snapshot(self) -> PortfolioSnapshot:
        """Value the account as of its oldest price, so stale data stays visible."""
        symbols = self._orders.positions(self._clock.now()).keys()
        quotes = self._quotes.quotes(symbols) if symbols else {}
        profiles = self._directory.profiles(symbols) if symbols else {}
        marks: dict[str, Mark] = {}
        for symbol in symbols:
            quote, profile = quotes.get(symbol), profiles.get(symbol)
            if quote is None or profile is None or profile.kind is None:
                raise AccountDataError(f"no price or security type for {symbol}")
            marks[symbol] = Mark(price=quote.price, kind=profile.kind, sector=profile.sector)
        as_of = min([self._clock.now(), *(quotes[symbol].as_of for symbol in symbols)])
        return self._orders.snapshot(as_of=as_of, marks=marks)

    def submit(self, ticket: OrderTicket) -> Fill:
        stored = self._orders.get_ticket(ticket.id)
        if stored is None:
            raise OrderRejected(RejectionCode.UNKNOWN_TICKET, "The ticket was never stored.")
        if stored.digest() != ticket.digest():
            raise OrderRejected(RejectionCode.TICKET_CHANGED, "The ticket changed after storage.")
        existing = self._orders.get_fill(ticket.id)
        if existing is not None:
            return existing

        quote = self._quotes.quotes([ticket.symbol]).get(ticket.symbol)
        now = self._clock.now()  # read after the quote, which may take time to arrive
        if ticket.is_expired(now):
            raise OrderRejected(RejectionCode.EXPIRED, "The ticket has expired.")
        if quote is None:
            raise OrderRejected(RejectionCode.NO_PRICE, "There is no market price.")
        if not quote.is_fresh(now, self._max_price_age):
            raise OrderRejected(RejectionCode.STALE_PRICE, "The market price is out of date.")
        if not _satisfies_limit(ticket, quote):
            raise OrderRejected(
                RejectionCode.LIMIT_NOT_MET,
                f"The market price of US${quote.price} does not meet the limit.",
            )
        try:
            return self._orders.record_fill(
                ticket.id,
                price=quote.price,
                fees=self._fees.fee(ticket.quantity),
                filled_at=now,
            )
        except InsufficientCashError as error:
            raise OrderRejected(RejectionCode.INSUFFICIENT_CASH, str(error)) from error
        except InsufficientSharesError as error:
            raise OrderRejected(RejectionCode.INSUFFICIENT_SHARES, str(error)) from error


def _satisfies_limit(ticket: OrderTicket, quote: Quote) -> bool:
    if ticket.side is OrderSide.BUY:
        return quote.price <= ticket.limit_price
    return quote.price >= ticket.limit_price
