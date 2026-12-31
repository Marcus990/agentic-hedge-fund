"""Storage for model calls and their cost."""

import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from hedgefund.db.connection import transaction
from hedgefund.domain.spending import BudgetWindow, ModelCall, TokenUsage


class ModelCallRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def add_within(self, call: ModelCall, windows: Iterable[BudgetWindow]) -> BudgetWindow | None:
        """Save a call if every window can afford it, else return the first that cannot.

        Checking and saving share one transaction, so two processes cannot both
        spend the last of a budget.
        """
        with transaction(self._connection):
            for window in windows:
                if not window.allows(self.spent_since(window.since), call.cost_usd):
                    return window
            self._connection.execute(
                "INSERT INTO model_calls (id, model, purpose, created_at, settled_at, "
                "input_tokens, cache_write_tokens, cache_read_tokens, output_tokens, cost_usd) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(call.id),
                    call.model,
                    call.purpose,
                    call.created_at.isoformat(),
                    None if call.settled_at is None else call.settled_at.isoformat(),
                    call.usage.input,
                    call.usage.cache_write,
                    call.usage.cache_read,
                    call.usage.output,
                    str(call.cost_usd),
                ),
            )
        return None

    def settle(self, call: ModelCall) -> None:
        """Replace a reservation with what the call really used."""
        if call.settled_at is None:
            raise ValueError("a settled call needs a settlement time")
        updated = self._connection.execute(
            "UPDATE model_calls SET settled_at = ?, input_tokens = ?, cache_write_tokens = ?, "
            "cache_read_tokens = ?, output_tokens = ?, cost_usd = ? WHERE id = ?",
            (
                call.settled_at.isoformat(),
                call.usage.input,
                call.usage.cache_write,
                call.usage.cache_read,
                call.usage.output,
                str(call.cost_usd),
                str(call.id),
            ),
        )
        if updated.rowcount != 1:
            raise LookupError(f"model call {call.id} was never reserved")

    def get(self, call_id: UUID) -> ModelCall | None:
        row = self._connection.execute(
            "SELECT * FROM model_calls WHERE id = ?", (str(call_id),)
        ).fetchone()
        return None if row is None else _to_call(row)

    def since(self, moment: datetime) -> tuple[ModelCall, ...]:
        """Calls created at or after `moment`, oldest first."""
        # Times are stored as UTC ISO strings, which sort in time order.
        rows = self._connection.execute(
            "SELECT * FROM model_calls WHERE created_at >= ? ORDER BY created_at, rowid",
            (moment.astimezone(UTC).isoformat(),),
        )
        return tuple(_to_call(row) for row in rows)

    def spent_since(self, moment: datetime) -> Decimal:
        return sum((call.cost_usd for call in self.since(moment)), Decimal(0))


def _to_call(row: sqlite3.Row) -> ModelCall:
    return ModelCall(
        id=UUID(row["id"]),
        model=row["model"],
        purpose=row["purpose"],
        created_at=row["created_at"],
        settled_at=row["settled_at"],
        usage=TokenUsage(
            input=row["input_tokens"],
            cache_write=row["cache_write_tokens"],
            cache_read=row["cache_read_tokens"],
            output=row["output_tokens"],
        ),
        cost_usd=Decimal(row["cost_usd"]),
    )
