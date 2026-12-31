"""Commands to run on the Mac: `python -m hedgefund serve`."""

import argparse
import sqlite3
import sys
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import uvicorn

from hedgefund.agents.model import ModelSetupError
from hedgefund.api import cli as api_cli
from hedgefund.api.app import create_app
from hedgefund.api.server import server_config
from hedgefund.broker.base import AccountDataError
from hedgefund.clock import Clock
from hedgefund.collectors.massive import MARKET_TIME
from hedgefund.collectors.sec.client import SecConfigurationError
from hedgefund.config import Settings
from hedgefund.db.connection import connect
from hedgefund.db.daily_runs import (
    DailyRun,
    DailyRunRepository,
    RunInProgressError,
    RunStatus,
    StepStatus,
)
from hedgefund.db.migrate import migrate
from hedgefund.db.orders import CashMovement, CashReason, OrderRepository
from hedgefund.pipeline.collection import CollectionPlan
from hedgefund.pipeline.daily import DailyWork, open_team
from hedgefund.pipeline.desk import PaperDesk
from hedgefund.pipeline.service import api_dependencies
from hedgefund.pipeline.sources import MissingSettingError, open_sources

_PHONE_COMMANDS = ("pair", "devices", "revoke")
_CANNOT_START = (
    MissingSettingError,
    ModelSetupError,
    RunInProgressError,
    SecConfigurationError,
)


def _run_server(config: uvicorn.Config) -> None:  # pragma: no cover
    uvicorn.Server(config).run()


def _run_day(connection: sqlite3.Connection, settings: Settings, clock: Clock) -> DailyRun:
    team = open_team(connection, settings, clock)
    desk = PaperDesk(connection, clock, settings)
    with open_sources(settings, clock) as sources:
        plan = CollectionPlan()
        return DailyWork(connection, clock, desk=desk, sources=sources, team=team, plan=plan).run()


@dataclass(frozen=True)
class Actions:
    """The long-running work, replaceable in tests."""

    serve: Callable[[uvicorn.Config], None] = _run_server
    run_day: Callable[[sqlite3.Connection, Settings, Clock], DailyRun] = _run_day


def main(
    arguments: Sequence[str], settings: Settings, clock: Clock, actions: Actions | None = None
) -> int:
    if arguments and arguments[0] in _PHONE_COMMANDS:
        return api_cli.main(arguments, settings, clock)
    actions = actions or Actions()
    options = _parser().parse_args(arguments)
    with closing(connect(settings.database_path)) as connection:
        migrate(connection)
        match options.command:
            case "deposit":
                _deposit(connection, options.amount, clock)
                return _show_account(PaperDesk(connection, clock, settings))
            case "account":
                return _show_account(PaperDesk(connection, clock, settings))
            case "status":
                return _show_run(DailyRunRepository(connection).latest())
            case "run":
                return _start_day(connection, settings, clock, actions, again=options.again)
    actions.serve(server_config(create_app(api_dependencies(settings, clock))))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hedgefund")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="collect data and research today's ideas")
    run.add_argument("--again", action="store_true", help="run even if today is already done")
    commands.add_parser("status", help="show what the latest run did")
    commands.add_parser("serve", help="let paired phones connect")
    commands.add_parser("account", help="show the paper account")
    deposit = commands.add_parser("deposit", help="add practice money, in US dollars")
    deposit.add_argument("amount", type=_dollars)
    commands.add_parser("pair", help="show a one-time code for a new phone")
    commands.add_parser("devices", help="list paired phones")
    commands.add_parser("revoke", help="block a phone")
    return parser


def _start_day(
    connection: sqlite3.Connection,
    settings: Settings,
    clock: Clock,
    actions: Actions,
    *,
    again: bool,
) -> int:
    """Run once a day, because every run spends model budget."""
    latest = DailyRunRepository(connection).latest()
    if latest is not None and not again:
        done = latest.status in {RunStatus.COMPLETE, RunStatus.INCOMPLETE}
        if done and _market_day(latest.started_at) == _market_day(clock.now()):
            print("Today's run is already done. Use --again to repeat it.")
            return 0
    try:
        return _show_run(actions.run_day(connection, settings, clock))
    except _CANNOT_START as error:
        print(f"The run did not start: {error}", file=sys.stderr)
        return 1


def _market_day(moment: datetime) -> date:
    return moment.astimezone(MARKET_TIME).date()


def _show_run(run: DailyRun | None) -> int:
    if run is None:
        print("There has been no run yet.")
        return 0
    print(f"Run started {run.started_at:%Y-%m-%d %H:%M} UTC: {run.status}")
    for step in run.steps:
        mark = "ok    " if step.status is StepStatus.DONE else "FAILED"
        print(f"  {mark} {step.name}: {step.detail}")
    return 1 if run.status is RunStatus.FAILED else 0


def _deposit(connection: sqlite3.Connection, amount: Decimal, clock: Clock) -> None:
    movement = CashMovement(reason=CashReason.DEPOSIT, amount=amount, occurred_at=clock.now())
    OrderRepository(connection).add_cash(movement)


def _show_account(desk: PaperDesk) -> int:
    try:
        account = desk.snapshot()
    except AccountDataError as error:
        print(f"The account cannot be valued: {error}", file=sys.stderr)
        return 1
    print(f"Paper account: US${account.total_value:,.2f}, of which US${account.cash:,.2f} is cash.")
    for holding in account.holdings:
        print(f"{holding.symbol:6} {holding.quantity} shares, US${holding.market_value:,.2f}")
    return 0


def _dollars(text: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation as error:
        raise argparse.ArgumentTypeError("enter an amount such as 10000") from error
    if not amount.is_finite() or amount <= 0:
        raise argparse.ArgumentTypeError("the amount must be more than zero")
    return amount
