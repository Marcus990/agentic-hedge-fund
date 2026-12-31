"""The interface every trend source shares, and the loop that saves their data."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from hedgefund.collectors.http import SourceError
from hedgefund.db.trends import TrendRepository, TrendSnapshot

_logger = logging.getLogger(__name__)


class TrendSource(Protocol):
    @property
    def name(self) -> str:
        """Stable identifier stored with every snapshot."""
        ...

    def series(self) -> tuple[str, ...]:
        """The series this source collects, each fetched and stored separately."""
        ...

    def fetch(self, series: str) -> tuple[TrendSnapshot, ...]:
        """Return complete snapshots, at most one per day, or raise `SourceError`."""
        ...


@dataclass(frozen=True, slots=True)
class CollectionFailure:
    source: str
    series: str
    reason: str


@dataclass(frozen=True, slots=True)
class CollectionReport:
    """`already_stored` counts days that an earlier run had saved."""

    stored: int
    already_stored: int
    failures: tuple[CollectionFailure, ...]


def collect_trends(sources: Iterable[TrendSource], repository: TrendRepository) -> CollectionReport:
    """Save every series. One failure is reported and does not stop the others."""
    stored = already_stored = 0
    failures: list[CollectionFailure] = []
    for source in sources:
        for series in source.series():
            try:
                snapshots = source.fetch(series)
            except SourceError as error:
                _logger.warning("trend source %s failed for %s: %s", source.name, series, error)
                failures.append(CollectionFailure(source.name, series, str(error)))
                continue
            for snapshot in snapshots:
                if repository.add(snapshot):
                    stored += 1
                else:
                    already_stored += 1
    return CollectionReport(stored, already_stored, tuple(failures))


def parse_response[T: BaseModel](response: httpx.Response, model: type[T]) -> T:
    """Validate a JSON body. The error leaves out the body, which is untrusted."""
    try:
        return model.model_validate_json(response.content)
    except ValidationError as error:
        problem = error.errors(include_input=False, include_url=False)[0]
        where = ".".join(str(part) for part in problem["loc"])
        reason = f"unexpected response at {where or 'top level'}: {problem['type']}"
        raise SourceError(response.request.url, reason) from None
