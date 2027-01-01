"""Closes a position that no longer trades, at what the company paid for its shares.

There is no market to sell in, so no order can do this. It only corrects the paper
account, and it is refused for anything that still has a price.
"""

import sqlite3
from datetime import date
from decimal import Decimal
from typing import Annotated, Protocol
from uuid import UUID

from pydantic import Field, PlainSerializer

from hedgefund.approvals.challenges import Challenge, SignedActions
from hedgefund.approvals.kill_switch import KillSwitch
from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.approvals.signing import Purpose, SignedAction, content_digest, plain_decimal
from hedgefund.clock import Clock
from hedgefund.db.approvals import ActivityKind, ApprovalRepository
from hedgefund.db.connection import transaction
from hedgefund.db.orders import PositionClosure
from hedgefund.domain.base import DomainModel, Symbol

PaidPerShare = Annotated[
    Decimal,
    Field(ge=0, le=1_000_000, decimal_places=4),
    PlainSerializer(plain_decimal, return_type=str),
]
"""US dollars, and zero if the shares became worthless."""


class SilentPosition(DomainModel):
    """Shares whose stock stopped trading, so that no order can sell them."""

    account_id: UUID
    symbol: Symbol
    quantity: int
    last_traded_on: date


class PositionBook(Protocol):
    def holds(self, symbol: str) -> bool: ...

    def silent_position(self, symbol: str) -> SilentPosition | None:
        """The position, if its stock has had no price for a while."""
        ...

    def close_position(self, closure: PositionClosure) -> None:
        """Runs inside the caller's transaction."""
        ...


class PositionChange(SilentPosition):
    """What the owner sees and signs."""

    price_per_share: PaidPerShare


class ClosingService:
    def __init__(self, connection: sqlite3.Connection, clock: Clock, book: PositionBook) -> None:
        self._connection = connection
        self._clock = clock
        self._book = book
        self._approvals = ApprovalRepository(connection)
        self._signed = SignedActions(connection)
        self._kill_switch = KillSwitch(connection, clock)

    def challenge(
        self, device_id: UUID, symbol: str, price_per_share: Decimal
    ) -> tuple[PositionChange, Challenge]:
        with transaction(self._connection):
            change = self._change(symbol, price_per_share)
            return change, self._signed.issue(device_id, _action(change), self._clock.now())

    def close(
        self, device_id: UUID, symbol: str, price_per_share: Decimal, *, nonce: str, signature: str
    ) -> PositionChange:
        """The position is read again, so a signature never fits a changed one."""
        with transaction(self._connection):
            now = self._clock.now()
            change = self._change(symbol, price_per_share)
            self._signed.redeem(device_id, _action(change), nonce, signature, now)
            self._book.close_position(
                PositionClosure(
                    symbol=change.symbol,
                    quantity=change.quantity,
                    price=change.price_per_share,
                    closed_at=now,
                    nonce=nonce,
                )
            )
            self._approvals.log(
                ActivityKind.POSITION_CLOSED,
                now,
                device_id=device_id,
                details=(
                    f"{change.quantity} shares of {change.symbol}",
                    f"US${plain_decimal(change.price_per_share)} for each share",
                ),
            )
        return change

    def _change(self, symbol: str, price_per_share: Decimal) -> PositionChange:
        if self._kill_switch.state().is_on:
            raise RefusedError(Refusal.KILL_SWITCH_ON)
        position = self._book.silent_position(symbol)
        if position is None:
            held = self._book.holds(symbol)
            raise RefusedError(
                Refusal.POSITION_STILL_TRADES if held else Refusal.POSITION_NOT_FOUND
            )
        return PositionChange(**position.model_dump(), price_per_share=price_per_share)


def _action(change: PositionChange) -> SignedAction:
    digest = content_digest(change.model_dump(mode="json"))
    return SignedAction(Purpose.POSITION_CLOSE, change.symbol, digest, "close")
