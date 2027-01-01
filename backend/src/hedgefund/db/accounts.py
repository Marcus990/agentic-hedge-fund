"""Storage for accounts."""

import sqlite3
from uuid import UUID

from hedgefund.domain.accounts import Account
from hedgefund.domain.base import UtcDatetime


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

    def link(self, account_id: UUID, broker_account_id: str, linked_at: UtcDatetime) -> None:
        """Connect a live account to the one at moomoo that it stands for."""
        self._connection.execute(
            "INSERT INTO broker_links (account_id, broker, broker_account_id, linked_at) "
            "VALUES (?, 'moomoo', ?, ?)",
            (str(account_id), broker_account_id, linked_at.isoformat()),
        )

    def linked_to(self, account_id: UUID) -> str | None:
        """The broker's number for an account. Never show it or log it."""
        row = self._connection.execute(
            "SELECT broker_account_id FROM broker_links WHERE account_id = ?", (str(account_id),)
        ).fetchone()
        return None if row is None else str(row["broker_account_id"])

    def find_link(self, broker_account_id: str) -> Account | None:
        row = self._connection.execute(
            "SELECT account_id FROM broker_links WHERE broker_account_id = ?",
            (broker_account_id,),
        ).fetchone()
        return None if row is None else self.get(UUID(row["account_id"]))

    def add(self, account: Account) -> None:
        self._check_name(account)
        self._connection.execute(
            "INSERT INTO accounts (id, name, mode, created_at) "
            "VALUES (:id, :name, :mode, :created_at)",
            account.model_dump(mode="json"),
        )

    def rename(self, account: Account) -> None:
        """Store the name that `account` has now. Nothing else about it can change."""
        self._check_name(account)
        self._connection.execute(
            "UPDATE accounts SET name = ? WHERE id = ?", (account.name, str(account.id))
        )

    def _check_name(self, account: Account) -> None:
        taken = self._connection.execute(
            "SELECT 1 FROM accounts WHERE name = ? AND id != ?", (account.name, str(account.id))
        ).fetchone()
        if taken is not None:
            raise DuplicateAccountNameError(f"there is already an account named {account.name}")
