"""Synthetic records shared by the agent tests."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from hedgefund.domain.research import (
    AgentRole,
    CitedNumber,
    Direction,
    Evidence,
    EvidenceKind,
    Fact,
    Pitch,
    Scorecard,
    SkepticMemo,
)


def make_fact(now: datetime, **changes: Any) -> Fact:
    values: dict[str, Any] = {
        "id": "revenue",
        "symbol": "ACME",
        "source": "sec_companyfacts",
        "metric": "revenue",
        "value": Decimal("1234567890"),
        "unit": "USD",
        "published_at": now - timedelta(days=1),
        "retrieved_at": now,
    }
    return Fact.model_validate(values | changes)


def make_evidence(**changes: Any) -> Evidence:
    values: dict[str, Any] = {
        "kind": EvidenceKind.FUNDAMENTALS,
        "direction": Direction.SUPPORTS,
        "statement": "Revenue was $1.23 billion",
        "fact_ids": ("revenue",),
        "numbers": (CitedNumber(fact_id="revenue", value=Decimal("1234567890")),),
    }
    return Evidence.model_validate(values | changes)


def make_scorecard(now: datetime, **changes: Any) -> Scorecard:
    values: dict[str, Any] = {
        "agent": AgentRole.FUNDAMENTALS,
        "symbol": "ACME",
        "created_at": now,
        "score": 4,
        "confidence": Decimal("0.6"),
        "summary": "A steady business",
        "evidence": (make_evidence(),),
    }
    return Scorecard.model_validate(values | changes)


def make_memo(now: datetime, **changes: Any) -> SkepticMemo:
    values: dict[str, Any] = {
        "symbol": "ACME",
        "created_at": now,
        "headline": "Demand may not last",
        "strongest_case": "Demand may be temporary",
        "evidence": (make_evidence(direction=Direction.OPPOSES),),
        "kill_criteria": ("Revenue shrinks",),
    }
    return SkepticMemo.model_validate(values | changes)


def make_pitch(now: datetime, **changes: Any) -> Pitch:
    values: dict[str, Any] = {
        "symbol": "ACME",
        "company_name": "Acme",
        "created_at": now,
        "business": "Makes anvils",
        "variant_view": "Demand is underestimated",
        "evidence": (make_evidence(),),
        "bear_case": "Demand may be temporary",
        "response_to_skeptic": "Contracts are long",
        "kill_criteria": ("Revenue shrinks",),
        "review_on": date(2026, 4, 6),
        "suggested_weight": Decimal("0.04"),
    }
    return Pitch.model_validate(values | changes)
