"""Research that moomoo publishes about a share. It reads nothing about an account."""

from hedgefund.broker.base import AccountDataError
from hedgefund.broker.moomoo_cloud import MoomooTransport, us_code
from hedgefund.collectors.records.quotes import QuotesError


class MoomooResearch:
    def __init__(self, transport: MoomooTransport) -> None:
        self._transport = transport

    def read[Answer](
        self, symbol: str, path: str, shape: type[Answer], **parameters: str
    ) -> Answer | None:
        address = f"/api/v1.0/quote/{us_code(symbol)}/{path}"
        try:
            return self._transport.research(address, shape, parameters)
        except AccountDataError as error:
            raise QuotesError(str(error)) from None
