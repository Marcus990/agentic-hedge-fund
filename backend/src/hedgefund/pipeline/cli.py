"""Commands to run on the Mac: `python -m hedgefund serve`."""

import argparse
import sys
from collections.abc import Callable, Sequence
from contextlib import closing
from decimal import Decimal, InvalidOperation

import uvicorn

from hedgefund.api import cli as api_cli
from hedgefund.api.app import create_app
from hedgefund.api.server import server_config
from hedgefund.broker.base import AccountDataError
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.connection import connect
from hedgefund.db.migrate import migrate
from hedgefund.db.orders import CashMovement, CashReason, OrderRepository
from hedgefund.pipeline.desk import PaperDesk
from hedgefund.pipeline.service import api_dependencies

_PHONE_COMMANDS = ("pair", "devices", "revoke")


def _run_server(config: uvicorn.Config) -> None:  # pragma: no cover
    uvicorn.Server(config).run()


def main(
    arguments: Sequence[str],
    settings: Settings,
    clock: Clock,
    *,
    serve: Callable[[uvicorn.Config], None] = _run_server,
) -> int:
    if arguments and arguments[0] in _PHONE_COMMANDS:
        return api_cli.main(arguments, settings, clock)
    parser = argparse.ArgumentParser(prog="hedgefund")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pair", help="show a one-time code for a new phone")
    commands.add_parser("devices", help="list paired phones")
    commands.add_parser("revoke", help="block a phone")
    commands.add_parser("serve", help="let paired phones connect")
    commands.add_parser("account", help="show the paper account")
    deposit = commands.add_parser("deposit", help="add practice money, in US dollars")
    deposit.add_argument("amount", type=_dollars)
    options = parser.parse_args(arguments)

    with closing(connect(settings.database_path)) as connection:
        migrate(connection)
        if options.command == "deposit":
            OrderRepository(connection).add_cash(
                CashMovement(
                    reason=CashReason.DEPOSIT, amount=options.amount, occurred_at=clock.now()
                )
            )
        if options.command in {"deposit", "account"}:
            return _show_account(PaperDesk(connection, clock, settings))
    serve(server_config(create_app(api_dependencies(settings, clock))))
    return 0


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
