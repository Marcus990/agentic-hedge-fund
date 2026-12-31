"""The parts of a record that a model may fill in.

Ids, times, symbols and agent names are missing on purpose: code sets them.
Every field is required, because models tend to skip optional ones.
"""

from decimal import Decimal
from typing import Annotated

from pydantic import Field, WithJsonSchema

from hedgefund.domain.base import DomainModel, NonEmptyStr
from hedgefund.domain.research import CitedNumber, Evidence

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
