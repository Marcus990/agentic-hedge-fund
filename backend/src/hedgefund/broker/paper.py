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
from hedgefund.domain.portfolio import AssetKind, OrderSide, OrderTicket, PortfolioSnapshot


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
        last_known: QuoteSource | None = None,
    ) -> None:
        self._orders = orders
        self._quotes = quotes
        self._directory = directory
        self._clock = clock
        self._fees = fees
        self._max_price_age = max_price_age
        self._last_known = last_known

    def snapshot(self) -> PortfolioSnapshot:
        """Value the account as of its oldest price, so stale data stays visible.

        One holding that stopped trading must not hide the rest of the account. It
        keeps its last known price, and the old date stops new purchases.
        """
        now = self._clock.now()
        symbols = self._orders.positions(now).keys()
        quotes = dict(self._quotes.quotes(symbols)) if symbols else {}
        unpriced = symbols - quotes.keys()
        if unpriced and self._last_known is not None:
            quotes |= self._last_known.quotes(unpriced)
        profiles = self._directory.profiles(symbols) if symbols else {}
        marks: dict[str, Mark] = {}
        for symbol in symbols:
            quote, profile = quotes.get(symbol), profiles.get(symbol)
            if quote is None:
                raise AccountDataError(f"no price for {symbol}")
            marks[symbol] = Mark(
                price=quote.price,
                # The stricter type: only a confirmed ETF can count as the index core.
                kind=(profile and profile.kind) or AssetKind.STOCK,
                sector=profile and profile.sector,
            )
        as_of = min([now, *(quotes[symbol].as_of for symbol in symbols)])
        return self._orders.snapshot(as_of=as_of, marks=marks, held_at=now)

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
