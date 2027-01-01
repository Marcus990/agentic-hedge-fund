"""Creates practice accounts. It cannot create one that holds real money."""

import sqlite3
from decimal import Decimal
from uuid import UUID

from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.clock import Clock
from hedgefund.db.accounts import AccountRepository, DuplicateAccountNameError
from hedgefund.db.connection import transaction
from hedgefund.db.orders import CashMovement, CashReason, OrderRepository
from hedgefund.domain.accounts import Account, AccountMode

MOST_ACCOUNTS = 10
"""Every idea is sized for every account, so their number has to stay small."""


class AccountService:
    def __init__(self, connection: sqlite3.Connection, clock: Clock) -> None:
        self._connection = connection
        self._clock = clock
        self._accounts = AccountRepository(connection)

    def all(self) -> tuple[Account, ...]:
        return self._accounts.all()

    def get(self, account_id: UUID) -> Account:
        account = self._accounts.get(account_id)
        if account is None:
            raise RefusedError(Refusal.ACCOUNT_NOT_FOUND)
        return account

    def create_paper(self, name: str, starting_cash: Decimal) -> Account:
        """Open an account with practice money. No signature, because nothing is at risk."""
        now = self._clock.now()
        account = Account(name=name, mode=AccountMode.PAPER, created_at=now)
        deposit = CashMovement(reason=CashReason.DEPOSIT, amount=starting_cash, occurred_at=now)
        with transaction(self._connection):
            if len(self._accounts.all()) >= MOST_ACCOUNTS:
                raise RefusedError(Refusal.TOO_MANY_ACCOUNTS)
            try:
                self._accounts.add(account)
            except DuplicateAccountNameError as error:
                raise RefusedError(Refusal.ACCOUNT_NAME_TAKEN) from error
            OrderRepository(self._connection, account.id).insert_cash(deposit)
        return account
