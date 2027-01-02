"""The parts of a record that a model may fill in.

Ids, times, symbols and agent names are missing on purpose: code sets them.
Every field is required, because models tend to skip optional ones.
"""

from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import Field, WithJsonSchema

from hedgefund.domain.base import DomainModel, NonEmptyStr, Symbol
from hedgefund.domain.checkups import CheckupStatus
from hedgefund.domain.research import Catalyst, CitedNumber, Evidence

# Decimals travel as text, because JSON numbers can lose digits.
DraftNumber = Annotated[
    Decimal,
    Field(allow_inf_nan=False, max_digits=30),
    WithJsonSchema({"type": "string", "description": "A plain decimal number, such as 1234.5"}),
]
DraftFraction = Annotated[
    Decimal,
    Field(ge=0, le=1, allow_inf_nan=False),
    WithJsonSchema({"type": "string", "description": "A decimal from 0 to 1, such as 0.05"}),
]


class CitedNumberDraft(CitedNumber):
    value: DraftNumber


class EvidenceDraft(Evidence):
    numbers: tuple[CitedNumberDraft, ...]

    def finish(self) -> Evidence:
        return Evidence.model_validate(self.model_dump())


class ScorecardDraft(DomainModel):
    score: Annotated[int, Field(ge=1, le=5)]
    confidence: DraftFraction
    summary: NonEmptyStr
    evidence: tuple[EvidenceDraft, ...]
    warnings: tuple[NonEmptyStr, ...]
    unknowns: tuple[NonEmptyStr, ...]


class SkepticMemoDraft(DomainModel):
    headline: NonEmptyStr
    strongest_case: NonEmptyStr
    evidence: tuple[EvidenceDraft, ...]
    missing_evidence: tuple[NonEmptyStr, ...]
    kill_criteria: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]


class CheckupDraft(DomainModel):
    status: CheckupStatus
    headline: NonEmptyStr
    summary: NonEmptyStr
    evidence: tuple[EvidenceDraft, ...]
    watch_for: Annotated[tuple[NonEmptyStr, ...], Field(max_length=3)]


class CatalystDraft(DomainModel):
    description: NonEmptyStr
    expected_on: date | None

    def finish(self) -> Catalyst:
        return Catalyst(description=self.description, expected_on=self.expected_on)


class IdeaDraft(DomainModel):
    """The manager points to evidence by reference, so it cannot write its own."""

    symbol: Symbol
    evidence_refs: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]
    business: NonEmptyStr
    variant_view: NonEmptyStr
    response_to_skeptic: NonEmptyStr
    catalysts: tuple[CatalystDraft, ...]
    kill_criteria: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]
    unknowns: tuple[NonEmptyStr, ...]
    suggested_weight: DraftFraction


MAX_IDEAS = 3


class DecisionDraft(DomainModel):
    """No ideas is a normal answer."""

    ideas: Annotated[tuple[IdeaDraft, ...], Field(max_length=MAX_IDEAS)]
