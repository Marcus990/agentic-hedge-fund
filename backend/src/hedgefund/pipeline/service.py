"""Connects the phone's API to the paper account."""

from collections.abc import Iterator
from contextlib import closing, contextmanager

from hedgefund.api.dependencies import Dependencies, DependencyProvider
from hedgefund.api.readers import PerformanceReader, TrackRecord
from hedgefund.clock import Clock
from hedgefund.config import Settings
from hedgefund.db.connection import connect
from hedgefund.pipeline.desk import PaperDesk


class NoResultsYet(PerformanceReader):
    def track_records(self) -> tuple[TrackRecord, ...]:
        return ()


def api_dependencies(settings: Settings, clock: Clock) -> DependencyProvider:
    """Give every request its own connection. The database must already be migrated."""

    @contextmanager
    def provide() -> Iterator[Dependencies]:
        with closing(connect(settings.database_path)) as connection:
            desk = PaperDesk(connection, clock, settings)
            yield Dependencies(
                connection=connection,
                clock=clock,
                tickets=desk.orders,
                risk=desk,
                executor=desk,
                research=desk.research,
                orders=desk,
                performance=NoResultsYet(),
            )

    return provide
