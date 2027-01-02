"""How a source asks a broker for market data, without knowing the broker."""

from typing import Protocol


class QuotesError(RuntimeError):
    """The broker gave no usable answer."""


class QuoteReader(Protocol):
    """Reads market data about one share. It cannot see an account or send an order."""

    def read[Answer](
        self, symbol: str, path: str, shape: type[Answer], **parameters: str
    ) -> Answer | None:
        """`None` if the broker knows nothing about this share."""
        ...
