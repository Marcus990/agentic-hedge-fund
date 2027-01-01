"""Storage for whether an account may send real orders."""

import sqlite3
from uuid import UUID

from hedgefund.domain.accounts import LiveLimits
from hedgefund.domain.base import DomainModel, UtcDatetime


class LiveTradingChange(DomainModel):
    id: int
    limits: LiveLimits | None
    """None while real orders are off."""
    changed_at: UtcDatetime


class LiveTradingRepository:
    """Plain reads and writes. Callers choose the transaction."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def latest(self, account_id: UUID) -> LiveTradingChange | None:
        row = self._connection.execute(
            "SELECT id, largest_order, largest_day, changed_at FROM live_trading_changes "
            "WHERE account_id = ? ORDER BY id DESC LIMIT 1",
            (str(account_id),),
        ).fetchone()
        if row is None:
            return None
        limits = None
        if row["largest_order"] is not None:
            limits = LiveLimits(largest_order=row["largest_order"], largest_day=row["largest_day"])
        return LiveTradingChange(id=row["id"], limits=limits, changed_at=row["changed_at"])

    def add(
        self,
        account_id: UUID,
        limits: LiveLimits | None,
        *,
        changed_at: UtcDatetime,
        device_id: UUID,
        nonce: str | None,
    ) -> None:
        values = {"largest_order": None, "largest_day": None}
        if limits is not None:
            values = limits.model_dump(mode="json")
        self._connection.execute(
            "INSERT INTO live_trading_changes "
            "(account_id, largest_order, largest_day, changed_at, device_id, nonce) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                str(account_id),
                values["largest_order"],
                values["largest_day"],
                changed_at.isoformat(),
                str(device_id),
                nonce,
            ),
        )
