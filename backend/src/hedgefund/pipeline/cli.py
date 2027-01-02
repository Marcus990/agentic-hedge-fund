"""Commands to run on the Mac: `python -m hedgefund serve`."""

import argparse
import sqlite3
import sys
from collections.abc import Callable, Collection, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

import uvicorn
from pydantic import ValidationError

from hedgefund.agents.model import ModelSetupError
from hedgefund.api import cli as api_cli
from hedgefund.api.app import create_app
from hedgefund.api.private_address import FindAddress, find_private_address
from hedgefund.api.server import server_config
from hedgefund.broker.base import AccountDataError
from hedgefund.broker.moomoo_session import READING, TRADING, Scope, SignInError
from hedgefund.clock import Clock, market_date
from hedgefund.collectors.sec.client import SecConfigurationError
from hedgefund.config import Settings
from hedgefund.db.connection import connect
from hedgefund.db.creators import CreatorCall, CreatorCallRepository, Stance
from hedgefund.db.daily_runs import (
    DailyRun,
    DailyRunRepository,
    RunInProgressError,
    RunStatus,
    StepStatus,
)
from hedgefund.db.migrate import migrate
from hedgefund.db.orders import CashMovement, CashReason, OrderRepository
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.pipeline.background import (
    DAILY_RUN,
    SERVER,
    START_HOURS,
    Background,
    BackgroundError,
    Job,
    run_launchctl,
)
from hedgefund.pipeline.benchmark import Benchmark, describe, saved_cases
from hedgefund.pipeline.collection import CollectionPlan
from hedgefund.pipeline.daily import DailyWork, open_team
from hedgefund.pipeline.desk import PaperDesk
from hedgefund.pipeline.desks import Desks
from hedgefund.pipeline.models import ModelShelf
from hedgefund.pipeline.moomoo import Connected, MoomooConnection, sign_in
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
    broker = MoomooConnection(settings, clock)
    desks = Desks(connection, clock, settings, broker=broker)
    with open_sources(settings, clock, broker.research()) as sources:
        plan = CollectionPlan(index_symbol=settings.index_symbol)
        return DailyWork(
            connection, clock, desks=desks, sources=sources, team=team, plan=plan
        ).run()


@dataclass(frozen=True)
class Actions:
    """What reaches beyond the database, replaceable in tests."""

    serve: Callable[[uvicorn.Config], None] = _run_server
    run_day: Callable[[sqlite3.Connection, Settings, Clock], DailyRun] = _run_day
    find_address: FindAddress = find_private_address
    sign_in: Callable[[Settings, Clock, Collection[Scope]], Connected] = sign_in
    background: Callable[[], Background] = lambda: Background(run_launchctl)


def main(
    arguments: Sequence[str], settings: Settings, clock: Clock, actions: Actions | None = None
) -> int:
    actions = actions or Actions()
    if arguments and arguments[0] in _PHONE_COMMANDS:
        return api_cli.main(arguments, settings, clock, actions.find_address)
    options = _parser().parse_args(arguments)
    with closing(connect(settings.database_path)) as connection:
        migrate(connection)
        match options.command:
            case "deposit":
                _deposit(connection, options.amount, clock)
                result = _show_accounts(Desks(connection, clock, settings))
            case "account":
                result = _show_accounts(Desks(connection, clock, settings))
            case "creator-call":
                result = _log_call(connection, options, clock)
            case "connect-moomoo":
                result = _connect_moomoo(
                    settings, clock, actions, allow_orders=options.allow_orders
                )
            case "status":
                result = _show_run(DailyRunRepository(connection).latest())
            case "benchmark":
                result = _benchmark(connection, settings, clock, options)
            case "run":
                result = _start_day(connection, settings, clock, actions, again=options.again)
            case "schedule" | "keep-serving":
                job = DAILY_RUN if options.command == "schedule" else SERVER
                result = _set_background(actions.background(), job, turn_off=options.off)
            case _:
                actions.serve(server_config(create_app(api_dependencies(settings, clock))))
                result = 0
    return result


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hedgefund")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="collect data and research today's ideas")
    run.add_argument("--again", action="store_true", help="run even if today is already done")
    schedule = commands.add_parser("schedule", help="start the run every weekday morning")
    schedule.add_argument("--off", action="store_true", help="stop doing that")
    serving = commands.add_parser(
        "keep-serving", help="start the server at login, or restart it after an update"
    )
    serving.add_argument("--off", action="store_true", help="stop the server and doing that")
    benchmark = commands.add_parser(
        "benchmark", help="compare models on companies that were already studied"
    )
    benchmark.add_argument("models", nargs="+", metavar="MODEL")
    benchmark.add_argument("--companies", type=_count, default=3)
    commands.add_parser("status", help="show what the latest run did")
    commands.add_parser("serve", help="let paired phones connect")
    commands.add_parser("account", help="show every account")
    moomoo = commands.add_parser("connect-moomoo", help="sign in to moomoo, to read your accounts")
    moomoo.add_argument(
        "--allow-orders", action="store_true", help="also let orders be sent that you approve"
    )
    deposit = commands.add_parser(
        "deposit", help="add money to the first practice account, in US dollars"
    )
    deposit.add_argument("amount", type=_dollars)
    call = commands.add_parser("creator-call", help="log what a creator said about a stock")
    call.add_argument("creator")
    call.add_argument("symbol", type=str.upper)
    call.add_argument("stance", choices=[stance.value for stance in Stance])
    call.add_argument("link", help="where they said it")
    call.add_argument("--said-on", type=date.fromisoformat, help="YYYY-MM-DD, today if left out")
    call.add_argument("--sponsor", help="any sponsorship they disclosed")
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
        if done and market_date(latest.started_at) == market_date(clock.now()):
            print("Today's run is already done. Use --again to repeat it.")
            return 0
    try:
        return _show_run(actions.run_day(connection, settings, clock))
    except _CANNOT_START as error:
        print(f"The run did not start: {error}", file=sys.stderr)
        return 1


_ON = {
    DAILY_RUN: f"The team runs Monday to Friday at {START_HOURS[0]}:00, on this Mac's clock.",
    SERVER: "The server is running. It starts when you log in, and again if it stops.",
}
_OFF = {
    DAILY_RUN: "The team no longer runs by itself.",
    SERVER: "The server is off, so phones cannot connect.",
}


def _set_background(background: Background, job: Job, *, turn_off: bool) -> int:
    if turn_off:
        background.turn_off(job)
        print(_OFF[job])
        return 0
    try:
        background.turn_on(job)
    except BackgroundError as error:
        print(f"Not turned on: {error}", file=sys.stderr)
        return 1
    print(_ON[job])
    print(f"What it prints goes to {background.log(job)}")
    return 0


def _benchmark(
    connection: sqlite3.Connection, settings: Settings, clock: Clock, options: argparse.Namespace
) -> int:
    cases = saved_cases(connection, options.companies)
    if not cases:
        print("There is nothing to compare yet. Finish one daily run first.", file=sys.stderr)
        return 1
    try:
        shelf = ModelShelf(connection, settings, clock)
        models = {name: shelf.open(name) for name in options.models}
    except ModelSetupError as error:
        print(f"The benchmark did not start: {error}", file=sys.stderr)
        return 1
    print(f"Each model studies {', '.join(case.symbol for case in cases)}. This takes a while.\n")
    scores = Benchmark(connection, clock).compare(models, cases)
    print(describe(scores))
    print("\nThis shows reliability, cost and speed, not which model picks better stocks.")
    return 1 if any(score.stopped for score in scores) else 0


def _show_run(run: DailyRun | None) -> int:
    if run is None:
        print("There has been no run yet.")
        return 0
    print(f"Run started {run.started_at:%Y-%m-%d %H:%M} UTC: {run.status}")
    for step in run.steps:
        mark = "ok    " if step.status is StepStatus.DONE else "FAILED"
        print(f"  {mark} {step.name}: {step.detail}")
    return 1 if run.status is RunStatus.FAILED else 0


def _log_call(connection: sqlite3.Connection, options: argparse.Namespace, clock: Clock) -> int:
    """Calls are never evidence. They measure attention and score the creator."""
    now = clock.now()
    try:
        call = CreatorCall(
            creator=options.creator,
            symbol=options.symbol,
            stance=options.stance,
            said_on=options.said_on or now.date(),
            link=options.link,
            entered_by="owner",
            sponsorship=options.sponsor,
            logged_at=now,
        )
    except ValidationError as error:
        problems = "; ".join(problem["msg"] for problem in error.errors())
        print(f"Not logged: {problems}", file=sys.stderr)
        return 1
    added = CreatorCallRepository(connection).add(call)
    print("Logged." if added else "This call was already logged.")
    return 0


def _connect_moomoo(
    settings: Settings, clock: Clock, actions: Actions, *, allow_orders: bool
) -> int:
    try:
        found = actions.sign_in(settings, clock, TRADING if allow_orders else READING)
    except (SignInError, AccountDataError) as error:
        print(f"Not connected: {error}", file=sys.stderr)
        return 1
    print(
        "Connected to moomoo. Real orders still need turning on in the app, and your Face ID."
        if allow_orders
        else "Connected to moomoo, for reading only."
    )
    for account in found:
        kind = "cash account" if account.is_cash else "account that can borrow"
        print(f"  {account.name}, {kind}, number ending in {account.ending}")
    if not found:
        print("  It shows no Canadian account that can hold US stocks.")
    return 0


def _deposit(connection: sqlite3.Connection, amount: Decimal, clock: Clock) -> None:
    movement = CashMovement(reason=CashReason.DEPOSIT, amount=amount, occurred_at=clock.now())
    OrderRepository(connection, PRACTICE_ACCOUNT_ID).add_cash(movement)


def _show_accounts(desks: Desks) -> int:
    return max([_show_account(desk) for desk in desks.all()])


def _show_account(desk: PaperDesk) -> int:
    try:
        account = desk.snapshot()
    except AccountDataError as error:
        print(f"{desk.account.name} cannot be valued: {error}", file=sys.stderr)
        return 1
    print(
        f"{desk.account.name} ({desk.account.mode}): US${account.total_value:,.2f}, "
        f"of which US${account.cash:,.2f} is cash."
    )
    reviews = desk.reviews(account)
    for holding in account.holdings:
        print(f"{holding.symbol:6} {holding.quantity} shares, US${holding.market_value:,.2f}")
        for reason in reviews.get(holding.symbol, ()):
            print(f"       Review: {reason}")
    return 0


def _count(text: str) -> int:
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError("enter a whole number of at least 1")
    return int(text)


def _dollars(text: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation as error:
        raise argparse.ArgumentTypeError("enter an amount such as 10000") from error
    if not amount.is_finite() or amount <= 0:
        raise argparse.ArgumentTypeError("the amount must be more than zero")
    return amount
