"""What the API needs from the rest of the system, and how routes reach it."""

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from hedgefund.api.errors import ApiError
from hedgefund.api.readers import OrderReader, PerformanceReader, ResearchReader, RunReader
from hedgefund.approvals.closing import ClosingService, PositionBook
from hedgefund.approvals.execution import (
    ExecutionService,
    OrderExecutor,
    RiskGate,
    TicketReader,
)
from hedgefund.approvals.kill_switch import KillSwitch
from hedgefund.approvals.pairing import PairingService
from hedgefund.approvals.preferences import PreferencesService
from hedgefund.approvals.selling import SalesDesk, SellingService
from hedgefund.approvals.service import ApprovalService
from hedgefund.clock import Clock
from hedgefund.db.approvals import ApprovalRepository
from hedgefund.db.devices import Device
from hedgefund.db.facts import FactRepository
from hedgefund.db.listings import ListingRepository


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
    orders: OrderReader
    performance: PerformanceReader
    positions: PositionBook
    sales: SalesDesk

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
    def closing(self) -> ClosingService:
        return ClosingService(self.connection, self.clock, self.positions)

    @property
    def selling(self) -> SellingService:
        return SellingService(self.connection, self.clock, self.sales, self.approvals)

    @property
    def preferences(self) -> PreferencesService:
        return PreferencesService(self.connection, self.clock)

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
