"""What the API needs from the rest of the system, and how routes reach it."""

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from hedgefund.agents.selection import ModelDefaults
from hedgefund.api.errors import ApiError
from hedgefund.api.readers import (
    BrokerDirectory,
    OrderReader,
    PerformanceReader,
    ResearchReader,
    RunReader,
)
from hedgefund.approvals.accounts import AccountService
from hedgefund.approvals.closing import ClosingService, PositionBook
from hedgefund.approvals.execution import (
    ExecutionService,
    OrderExecutor,
    RiskGate,
    TicketReader,
)
from hedgefund.approvals.kill_switch import KillSwitch
from hedgefund.approvals.live_trading import LiveTrading
from hedgefund.approvals.pairing import PairingService
from hedgefund.approvals.preferences import PreferencesService
from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.approvals.selling import SalesDesk, SellingService
from hedgefund.approvals.service import ApprovalService
from hedgefund.clock import Clock
from hedgefund.db.approvals import ApprovalRepository
from hedgefund.db.devices import Device
from hedgefund.db.facts import FactRepository
from hedgefund.db.influence import InfluenceRepository
from hedgefund.db.listings import ListingRepository
from hedgefund.domain.accounts import Account


@dataclass(frozen=True)
class AccountDesk:
    """What one account holds, and what can be done in it."""

    account: Account
    orders: OrderReader
    positions: PositionBook | None
    """None for an account that only the broker can correct."""
    sales: SalesDesk | None
    """None for an account that can only be read."""


@dataclass(frozen=True)
class Dependencies:
    """Everything one request may use, built around its own database connection."""

    connection: sqlite3.Connection
    clock: Clock
    tickets: TicketReader
    risk: RiskGate
    executor: OrderExecutor
    research: ResearchReader
    runs: RunReader
    performance: PerformanceReader
    open_desk: Callable[[Account], AccountDesk]
    broker: BrokerDirectory
    model_defaults: ModelDefaults

    @property
    def pairing(self) -> PairingService:
        return PairingService(self.connection, self.clock)

    @property
    def kill_switch(self) -> KillSwitch:
        return KillSwitch(self.connection, self.clock)

    @property
    def executions(self) -> ExecutionService:
        return ExecutionService(self.connection, self.clock, self.tickets, self.risk, self.executor)

    @property
    def approvals(self) -> ApprovalService:
        return ApprovalService(self.connection, self.clock, self.tickets, self.executions)

    @property
    def accounts(self) -> AccountService:
        return AccountService(self.connection, self.clock)

    def live_trading(self, account_id: UUID) -> LiveTrading:
        return LiveTrading(self.connection, self.clock, self.accounts.get(account_id))

    def closing(self, desk: AccountDesk) -> ClosingService:
        if desk.positions is None:
            raise RefusedError(Refusal.ACCOUNT_IS_READ_ONLY)
        return ClosingService(self.connection, self.clock, desk.positions)

    def selling(self, desk: AccountDesk) -> SellingService:
        if desk.sales is None:
            raise RefusedError(Refusal.ACCOUNT_IS_READ_ONLY)
        return SellingService(self.connection, self.clock, desk.sales, self.approvals)

    @property
    def preferences(self) -> PreferencesService:
        return PreferencesService(self.connection, self.clock)

    @property
    def influence(self) -> InfluenceRepository:
        return InfluenceRepository(self.connection)

    @property
    def facts(self) -> FactRepository:
        return FactRepository(self.connection)

    @property
    def listings(self) -> ListingRepository:
        return ListingRepository(self.connection)

    @property
    def activity(self) -> ApprovalRepository:
        return ApprovalRepository(self.connection)


type DependencyProvider = Callable[[], AbstractContextManager[Dependencies]]
"""Opened once per request. Requests run on separate threads, and SQLite transactions
belong to a connection, so sharing one connection would mix up their transactions."""


def _open(request: Request) -> Iterator[Dependencies]:
    provider: DependencyProvider = request.app.state.dependencies
    with provider() as dependencies:
        yield dependencies


Needs = Annotated[Dependencies, Depends(_open)]


def chosen_desk(account_id: UUID, needs: Needs) -> AccountDesk:
    """The account is always named, so nothing ever lands in a default one."""
    return needs.open_desk(needs.accounts.get(account_id))


ChosenDesk = Annotated[AccountDesk, Depends(chosen_desk)]

_bearer = HTTPBearer(auto_error=False, description="The token returned once by pairing.")


def current_device(
    needs: Needs,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Device:
    device = None if credentials is None else needs.pairing.authenticate(credentials.credentials)
    if device is None:
        raise ApiError(HTTPStatus.UNAUTHORIZED, "unauthorized", "Pair this device again.")
    return device


CurrentDevice = Annotated[Device, Depends(current_device)]
