"""Opens practice accounts, and connects real ones that stay at the broker."""

import sqlite3
from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.broker.moomoo_cloud import BrokerAccount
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
            self._add(account)
            OrderRepository(self._connection, account.id).insert_cash(deposit)
        return account

    def connect_live(self, name: str, ending: str, found: Sequence[BrokerAccount]) -> Account:
        """Show a real account from the ones just `found` at the broker.

        No signature, because nothing can be bought or sold in it here.
        """
        matches = [account for account in found if account.ending == ending]
        if len(matches) != 1:
            raise RefusedError(Refusal.BROKER_ACCOUNT_NOT_FOUND)
        now = self._clock.now()
        account = Account(name=name, mode=AccountMode.LIVE, created_at=now)
        with transaction(self._connection):
            if self._accounts.find_link(matches[0].id) is not None:
                raise RefusedError(Refusal.BROKER_ACCOUNT_TAKEN)
            self._add(account)
            self._accounts.link(account.id, matches[0].id, now)
        return account

    def rename(self, account_id: UUID, name: str) -> Account:
        """Only the label changes. Orders, money and the link to the broker stay."""
        with transaction(self._connection):
            account = self.get(account_id).model_copy(update={"name": name})
            try:
                self._accounts.rename(account)
            except DuplicateAccountNameError as error:
                raise RefusedError(Refusal.ACCOUNT_NAME_TAKEN) from error
        return account

    def connected_to(self, broker_account: BrokerAccount) -> Account | None:
        return self._accounts.find_link(broker_account.id)

    def _add(self, account: Account) -> None:
        if len(self._accounts.all()) >= MOST_ACCOUNTS:
            raise RefusedError(Refusal.TOO_MANY_ACCOUNTS)
        try:
            self._accounts.add(account)
        except DuplicateAccountNameError as error:
            raise RefusedError(Refusal.ACCOUNT_NAME_TAKEN) from error
