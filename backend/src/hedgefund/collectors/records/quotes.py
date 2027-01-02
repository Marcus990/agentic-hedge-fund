"""How a source asks a broker for market data, without knowing the broker."""

import logging
from collections.abc import Callable, Iterable
from typing import Protocol

from hedgefund.collectors.records.base import Record

_log = logging.getLogger(__name__)


class QuotesError(RuntimeError):
    """The broker gave no usable answer."""


class QuoteReader(Protocol):
    """Reads market data about one share. It cannot see an account or send an order."""

    def read[Answer](
        self, symbol: str, path: str, shape: type[Answer], **parameters: str
    ) -> Answer | None:
        """`None` if the broker knows nothing about this share."""
        ...


def gather(name: str, readers: Iterable[Callable[[], Iterable[Record]]]) -> tuple[Record, ...]:
    """Everything that could be read. One kind of data that fails does not hide the others."""
    found: list[Record] = []
    failures: list[QuotesError] = []
    asked = 0
    for reader in readers:
        asked += 1
        try:
            found += reader()
        except QuotesError as error:
            _log.warning("a part of %s is missing: %s", name, error)
            failures.append(error)
    if failures and len(failures) == asked:
        raise failures[-1]
    return tuple(found)
