"""Reads the SEC's company facts file and answers what was known on a given day."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from itertools import groupby
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError

from hedgefund.collectors.sec.client import DATA, SecClient, SecFormatError, public_at
from hedgefund.collectors.sec.companies import Company
from hedgefund.collectors.sec.metrics import METRIC_RULES

_ANNUAL_FORMS = frozenset({"10-K", "10-KT", "20-F", "40-F"})
_PERIODIC_FORMS = _ANNUAL_FORMS | {"10-Q", "10-QT"}
_UNITS = {
    tag: rule.unit
    for rule in METRIC_RULES.values()
    for alternative in rule.alternatives
    for tag in alternative
}


@dataclass(frozen=True, order=True)
class Period:
    """Inclusive dates. A balance has the same start and end."""

    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


@dataclass(frozen=True)
class Observation:
    tag: str
    period: Period
    value: Decimal
    filed: date
    in_annual_report: bool = False
    """Some quarterly reports also give twelve-month totals, which are not fiscal years."""


@dataclass(frozen=True)
class Amount:
    """The value in force for one period, and the filing day that established it."""

    value: Decimal
    filed: date
    restated: bool = False


History = Mapping[str, Mapping[Period, Amount]]
"""Amounts by tag and period."""


class _Entry(BaseModel):
    # The file also has `fy` and `fp`, but they describe the filing, not the value: last
    # year's figure repeated in this year's report carries this year's label. Only the
    # dates say which period a value covers, whatever month the fiscal year starts.
    start: date | None = None
    end: date
    val: Annotated[Decimal, Field(allow_inf_nan=False)]
    form: str
    filed: date


class _Concept(BaseModel):
    units: dict[str, list[_Entry]]


class _CompanyFacts(BaseModel):
    cik: int
    facts: dict[str, dict[str, object]]


def company_facts_url(company: Company) -> str:
    return f"{DATA}/api/xbrl/companyfacts/CIK{company.padded_cik}.json"


def fetch_observations(client: SecClient, company: Company) -> tuple[Observation, ...]:
    """Every value the company reported for the tags in `METRIC_RULES`."""
    url = company_facts_url(company)
    try:
        document = _CompanyFacts.model_validate(client.get_json(url))
        concepts = {
            tag: _Concept.model_validate(concept)
            for tag, concept in document.facts.get("us-gaap", {}).items()
            if tag in _UNITS
        }
    except ValidationError as error:
        raise SecFormatError(f"{url} has an unexpected structure") from error
    if document.cik != company.cik:
        raise SecFormatError(f"{url} describes a different company")
    return tuple(
        Observation(
            tag,
            Period(entry.start or entry.end, entry.end),
            entry.val,
            entry.filed,
            in_annual_report=form in _ANNUAL_FORMS,
        )
        for tag, concept in concepts.items()
        for entry in concept.units.get(_UNITS[tag], [])
        if (form := entry.form.removesuffix("/A")) in _PERIODIC_FORMS
        # A period cannot be reported before it ends, so this is a mistyped date.
        and entry.end <= entry.filed
    )


def history_as_of(observations: Iterable[Observation], known_by: datetime) -> History:
    """What a reader could have known at `known_by`.

    The newest filing wins for each period. If filings of one day disagree, the period
    is left out, because nothing says which value is right.
    """
    grouped: defaultdict[tuple[str, Period], list[Observation]] = defaultdict(list)
    for observation in observations:
        if public_at(observation.filed) <= known_by:
            grouped[observation.tag, observation.period].append(observation)
    history: defaultdict[str, dict[Period, Amount]] = defaultdict(dict)
    for (tag, period), versions in grouped.items():
        amount = _amount_in_force(versions)
        if amount is not None:
            history[tag][period] = amount
    return history


def _amount_in_force(versions: list[Observation]) -> Amount | None:
    current: Amount | None = None
    ordered = sorted(versions, key=lambda version: version.filed)
    restated = False
    for filed, same_day in groupby(ordered, key=lambda version: version.filed):
        values = {version.value for version in same_day}
        if len(values) > 1:
            current, restated = None, True
            continue
        value = values.pop()
        if current is None or current.value != value:
            restated = restated or current is not None
            current = Amount(value, filed, restated)
    return current
