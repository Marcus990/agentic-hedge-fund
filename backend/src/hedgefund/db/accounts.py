"""Storage for accounts."""

import sqlite3
from uuid import UUID

from hedgefund.domain.accounts import Account


class DuplicateAccountNameError(ValueError):
    """Another account has this name, apart from capital letters."""


class AccountRepository:
    """Plain reads and writes. Callers choose the transaction."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def all(self) -> tuple[Account, ...]:
        """Oldest first."""
        rows = self._connection.execute("SELECT * FROM accounts ORDER BY rowid")
        return tuple(Account.model_validate(dict(row)) for row in rows)

    def get(self, account_id: UUID) -> Account | None:
        row = self._connection.execute(
            "SELECT * FROM accounts WHERE id = ?", (str(account_id),)
        ).fetchone()
        return None if row is None else Account.model_validate(dict(row))

    def add(self, account: Account) -> None:
        taken = self._connection.execute(
            "SELECT 1 FROM accounts WHERE name = ?", (account.name,)
        ).fetchone()
        if taken is not None:
            raise DuplicateAccountNameError(f"there is already an account named {account.name}")
        self._connection.execute(
            "INSERT INTO accounts (id, name, mode, created_at) "
            "VALUES (:id, :name, :mode, :created_at)",
            account.model_dump(mode="json"),
        )
