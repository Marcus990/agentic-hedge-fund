"""Storage for which real orders were sent, written before each one goes out."""

import sqlite3
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from hedgefund.clock import market_date
from hedgefund.db.approvals import ExecutionStatus


class LiveSendRepository:
    """Plain reads and writes. Callers choose the transaction."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def sent_at(self, ticket_id: UUID) -> datetime | None:
        row = self._connection.execute(
            "SELECT sent_at FROM live_sends WHERE ticket_id = ?", (str(ticket_id),)
        ).fetchone()
        return None if row is None else datetime.fromisoformat(row["sent_at"])

    def add(self, ticket_id: UUID, sent_at: datetime) -> None:
        self._connection.execute(
            "INSERT INTO live_sends (ticket_id, sent_at) VALUES (?, ?)",
            (str(ticket_id), sent_at.isoformat()),
        )

    def first_sent_at(self, account_id: UUID) -> datetime | None:
        row = self._connection.execute(
            "SELECT MIN(sent_at) AS first FROM live_sends "
            "JOIN order_tickets ON order_tickets.id = live_sends.ticket_id WHERE account_id = ?",
            (str(account_id),),
        ).fetchone()
        return None if row["first"] is None else datetime.fromisoformat(row["first"])

    def value_sent(self, account_id: UUID, day: date) -> Decimal:
        """The worth of a market day's orders, except those the broker surely refused."""
        rows = self._connection.execute(
            "SELECT quantity, limit_price, sent_at FROM live_sends "
            "JOIN order_tickets ON order_tickets.id = live_sends.ticket_id "
            "LEFT JOIN executions ON executions.ticket_id = live_sends.ticket_id "
            "WHERE account_id = ? AND status IS NOT ?",
            (str(account_id), ExecutionStatus.REJECTED.value),
        )
        return sum(
            (
                row["quantity"] * Decimal(row["limit_price"])
                for row in rows
                if market_date(datetime.fromisoformat(row["sent_at"])) == day
            ),
            Decimal(0),
        )
