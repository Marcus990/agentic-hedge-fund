"""Medical studies that a company pays for, from clinicaltrials.gov."""

from datetime import date, datetime, timedelta

from pydantic import AliasPath, BaseModel, Field, TypeAdapter

from hedgefund.collectors.http import SourceClient
from hedgefund.collectors.records.base import MOST_RECORDS, Record, read, shorten
from hedgefund.collectors.records.names import brand, is_same_company
from hedgefund.domain.checkups import Subject

URL = "https://clinicaltrials.gov/api/v2/studies"
LOOKBACK = timedelta(days=90)
_STOPPED = frozenset({"TERMINATED", "WITHDRAWN", "SUSPENDED"})
_LATE_PHASES = frozenset({"PHASE2", "PHASE3"})
_FIELDS = (
    "NCTId,BriefTitle,OverallStatus,Phase,LeadSponsorName,LastUpdatePostDate,"
    "PrimaryCompletionDate,WhyStopped"
)
_PAGE_SIZE = 50


def _path(*names: str) -> AliasPath:
    return AliasPath("protocolSection", *names)


class _Study(BaseModel):
    id: str = Field(validation_alias=_path("identificationModule", "nctId"))
    title: str = Field(validation_alias=_path("identificationModule", "briefTitle"))
    status: str = Field(validation_alias=_path("statusModule", "overallStatus"))
    why_stopped: str | None = Field(None, validation_alias=_path("statusModule", "whyStopped"))
    updated_on: date = Field(
        validation_alias=_path("statusModule", "lastUpdatePostDateStruct", "date")
    )
    results_due: str | None = Field(
        None, validation_alias=_path("statusModule", "primaryCompletionDateStruct", "date")
    )
    sponsor: str = Field(
        validation_alias=_path("sponsorCollaboratorsModule", "leadSponsor", "name")
    )
    phases: list[str] = Field(
        default_factory=list, validation_alias=_path("designModule", "phases")
    )

    @property
    def importance(self) -> tuple[bool, bool]:
        """Sorts stopped studies first, then the ones that decide about approval."""
        return self.status not in _STOPPED, not _LATE_PHASES & set(self.phases)


class _Page(BaseModel):
    studies: list[_Study]


_PAGE = TypeAdapter(_Page)


class DrugTrials:
    name = "trials"

    def __init__(self, client: SourceClient) -> None:
        self._client = client

    def records(self, company: Subject, now: datetime) -> tuple[Record, ...]:
        """Studies that changed lately. Stopped ones come first, then late phases."""
        params: dict[str, str | int] = {
            "query.spons": " ".join(brand(company.name)),
            "sort": "LastUpdatePostDate:desc",
            "pageSize": _PAGE_SIZE,
            "fields": _FIELDS,
        }
        found = read(_PAGE, self._client.get(URL, params=params)).studies
        since = now.date() - LOOKBACK
        recent = [
            study
            for study in found
            if study.updated_on >= since and is_same_company(company.name, study.sponsor)
        ]
        recent.sort(key=lambda study: study.importance)
        return tuple(_record(study) for study in recent[:MOST_RECORDS])


def _record(study: _Study) -> Record:
    phase = " and ".join(study.phases).replace("PHASE", "phase ").replace("NA", "no phase")
    status = study.status.replace("_", " ").lower()
    parts = [
        f"{shorten(study.title)} ({phase or 'no phase'}), run by {study.sponsor.rstrip('.')}.",
        f"Status: {status}, as last updated on {study.updated_on}.",
    ]
    if study.why_stopped:
        parts.append(f"Why it stopped: {shorten(study.why_stopped)}")
    if study.results_due is not None:
        parts.append(f"Main data complete: {study.results_due}.")
    return Record(
        kind="stopped" if study.status in _STOPPED else "study",
        text=" ".join(parts),
        published_on=study.updated_on,
        url=f"https://clinicaltrials.gov/study/{study.id}",
    )
