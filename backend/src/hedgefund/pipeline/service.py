"""Connects the phone's API to the paper account."""

from collections.abc import Iterator
from contextlib import closing, contextmanager

from hedgefund.api.dependencies import Dependencies, DependencyProvider
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.connection import connect
from hedgefund.db.dividends import DividendRepository
from hedgefund.db.prices import PriceRepository
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.pipeline.desk import PaperDesk
from hedgefund.pipeline.dividends import DividendBook
from hedgefund.pipeline.performance import StoredPerformance
from hedgefund.pipeline.reports import StoredRuns
from hedgefund.pipeline.scorer import StoredScorer


def api_dependencies(settings: Settings, clock: Clock) -> DependencyProvider:
    """Give every request its own connection. The database must already be migrated."""

    @contextmanager
    def provide() -> Iterator[Dependencies]:
        with closing(connect(settings.database_path)) as connection:
            desk = PaperDesk(connection, clock, settings, account_id=PRACTICE_ACCOUNT_ID)
            prices = PriceRepository(connection)
            yield Dependencies(
                connection=connection,
                clock=clock,
                tickets=desk.orders,
                risk=desk,
                executor=desk,
                research=desk.research,
                runs=StoredRuns(connection, desk.research, clock),
                orders=desk,
                positions=desk,
                sales=desk,
                performance=StoredPerformance(
                    desk.orders,
                    desk.research,
                    StoredScorer(
                        prices,
                        DividendBook(DividendRepository(connection), desk.orders, prices),
                        index_symbol=settings.index_symbol,
                    ),
                ),
            )

    return provide
