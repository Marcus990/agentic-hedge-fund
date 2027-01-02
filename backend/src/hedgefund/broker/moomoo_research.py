"""Research that moomoo publishes about a share. It reads nothing about an account."""

from collections.abc import Callable

from hedgefund.broker.base import AccountDataError
from hedgefund.broker.moomoo_cloud import BusyError, MoomooTransport, us_code
from hedgefund.collectors.records.quotes import QuotesError

_ATTEMPTS = 3
_PAUSE_SECONDS = 15.0


class MoomooResearch:
    def __init__(self, transport: MoomooTransport, sleep: Callable[[float], None]) -> None:
        self._transport = transport
        self._sleep = sleep

    def read[Answer](
        self, symbol: str, path: str, shape: type[Answer], **parameters: str
    ) -> Answer | None:
        address = f"/api/v1.0/quote/{us_code(symbol)}/{path}"
        for attempt in range(1, _ATTEMPTS + 1):
            try:
                return self._transport.research(address, shape, parameters)
            except BusyError as error:
                if attempt == _ATTEMPTS:
                    raise QuotesError(str(error)) from None
                self._sleep(_PAUSE_SECONDS)
            except AccountDataError as error:
                raise QuotesError(str(error)) from None
        raise AssertionError("unreachable")  # pragma: no cover
