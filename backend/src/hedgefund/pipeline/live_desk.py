"""A real account at the broker. This desk only looks."""

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol

from hedgefund.domain.portfolio import OrderTicket, PortfolioSnapshot
from hedgefund.risk.context import Trade


class AccountSource(Protocol):
    def snapshot(self, account_id: str) -> PortfolioSnapshot: ...


class LiveDesk:
    """Reads everything from the broker, because the real account is the only truth."""

    def __init__(self, source: AccountSource, broker_account_id: str) -> None:
        self._source = source
        self._broker_account_id = broker_account_id

    def portfolio_snapshot(self) -> PortfolioSnapshot:
        """The broker's figures now, or `AccountDataError` with the reason."""
        return self._source.snapshot(self._broker_account_id)

    def reviews(self, account: PortfolioSnapshot) -> Mapping[str, tuple[str, ...]]:  # noqa: ARG002
        """None yet: reviews compare with what this app bought, which is nothing."""
        return {}

    def tickets_since(self, moment: datetime) -> tuple[OrderTicket, ...]:  # noqa: ARG002
        return ()

    def trades_since(self, moment: datetime) -> tuple[Trade, ...]:  # noqa: ARG002
        return ()
