"""Open jobs of companies that publish them on a public job board."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from types import MappingProxyType
from typing import Protocol

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter

from hedgefund.collectors.http import SourceClient, SourceError
from hedgefund.collectors.records.base import Record, read, shorten
from hedgefund.collectors.records.names import brand, is_same_company
from hedgefund.domain.checkups import Subject

GREENHOUSE_URL = "https://boards-api.greenhouse.io/v1/boards"
LEVER_URL = "https://api.lever.co/v0/postings"
NEW = timedelta(days=30)
_TITLES = 5

LEVER_BOARDS: Mapping[str, str] = MappingProxyType({"PLTR": "palantir"})
"""Lever does not say whose board it is, so each of these was checked by hand."""


class _Board(BaseModel):
    name: str


class _GreenhouseJob(BaseModel):
    title: str
    opened_at: AwareDatetime | None = Field(None, alias="first_published")


class _GreenhouseJobs(BaseModel):
    jobs: list[_GreenhouseJob]


class _LeverJob(BaseModel):
    title: str = Field(alias="text")
    opened_at: AwareDatetime | None = Field(None, alias="createdAt")
    """Lever gives milliseconds, which pydantic recognises."""


_BOARD = TypeAdapter(_Board)
_GREENHOUSE = TypeAdapter(_GreenhouseJobs)
_LEVER = TypeAdapter(list[_LeverJob])


class _Job(Protocol):
    @property
    def title(self) -> str: ...

    @property
    def opened_at(self) -> datetime | None: ...


class JobPostings:
    name = "jobs"

    def __init__(self, client: SourceClient) -> None:
        self._client = client

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        """One summary of the company's board, or nothing if it has none that we know."""
        board = LEVER_BOARDS.get(company.symbol)
        if board is not None:
            jobs: Sequence[_Job] = read(_LEVER, self._client.get(f"{LEVER_URL}/{board}"))
            return _summary(company, jobs, f"https://jobs.lever.co/{board}", now)
        return self._greenhouse(company, now)

    def _greenhouse(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        """Boards are mostly named after the company, and each says whose it is."""
        board = "".join(brand(company.name)).replace("&", "")
        try:
            owner = read(_BOARD, self._client.get(f"{GREENHOUSE_URL}/{board}")).name
        except SourceError as error:
            if error.status == HTTPStatus.NOT_FOUND:
                return ()
            raise
        if not is_same_company(company.name, owner):
            return ()
        found = read(_GREENHOUSE, self._client.get(f"{GREENHOUSE_URL}/{board}/jobs")).jobs
        return _summary(company, found, f"https://job-boards.greenhouse.io/{board}", now)


def _summary(company: Subject, jobs: Sequence[_Job], url: str, now: datetime) -> tuple[Record, ...]:
    """An empty board may only mean that the company moved to another one."""
    if not jobs:
        return ()
    dated = [(job.opened_at, job.title) for job in jobs if job.opened_at is not None]
    newest = sorted((item for item in dated if now - item[0] <= NEW), reverse=True)
    titles = "; ".join(shorten(title, 80) for _, title in newest[:_TITLES])
    return (
        Record(
            kind="open",
            text=(
                f"{company.symbol} listed {len(jobs):,} open jobs on {now.astimezone(UTC).date()}, "
                f"{len(newest):,} of them opened in the last {NEW.days} days."
                + (f" Newest: {titles}" if titles else "")
            ),
            published_on=now.date(),
            url=url,
        ),
    )
