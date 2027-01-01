"""Connects the phone's API to the accounts."""

from collections.abc import Iterator
from contextlib import closing, contextmanager

from hedgefund.api.dependencies import AccountDesk, Dependencies, DependencyProvider
from hedgefund.broker.moomoo_session import NotConnectedError
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.accounts import AccountRepository
from hedgefund.db.connection import connect
from hedgefund.db.dividends import DividendRepository
from hedgefund.db.prices import PriceRepository
from hedgefund.domain.accounts import Account, AccountMode
from hedgefund.pipeline.desks import Desks
from hedgefund.pipeline.dividends import DividendBook
from hedgefund.pipeline.live_desk import LiveDesk
from hedgefund.pipeline.moomoo import MoomooConnection
from hedgefund.pipeline.performance import StoredPerformance
from hedgefund.pipeline.reports import StoredRuns
from hedgefund.pipeline.scorer import StoredScorer


def api_dependencies(
    settings: Settings, clock: Clock, moomoo: MoomooConnection | None = None
) -> DependencyProvider:
    """Give every request its own connection. The database must already be migrated."""

    broker = moomoo or MoomooConnection(settings, clock)

    @contextmanager
    def provide() -> Iterator[Dependencies]:
        with closing(connect(settings.database_path)) as connection:
            desks = Desks(connection, clock, settings)
            prices = PriceRepository(connection)
            orders = [desk.orders for desk in desks.all()]

            def open_desk(account: Account) -> AccountDesk:
                if account.mode is AccountMode.LIVE:
                    number = AccountRepository(connection).linked_to(account.id)
                    if number is None:
                        raise NotConnectedError("the account is not linked to the broker")
                    live = LiveDesk(broker.reader(connection), number)
                    return AccountDesk(account=account, orders=live, positions=None, sales=None)
                desk = desks.of(account.id)
                return AccountDesk(account=account, orders=desk, positions=desk, sales=desk)

            yield Dependencies(
                connection=connection,
                clock=clock,
                tickets=desks.tickets,
                risk=desks,
                executor=desks,
                research=desks.research,
                runs=StoredRuns(connection, desks.research, clock),
                open_desk=open_desk,
                broker=broker,
                performance=StoredPerformance(
                    orders,
                    desks.research,
                    StoredScorer(
                        prices,
                        DividendBook(DividendRepository(connection), orders[0], prices),
                        index_symbol=settings.index_symbol,
                    ),
                ),
            )

    return provide
