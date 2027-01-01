from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from hedgefund.clock import SystemClock
from hedgefund.config import Settings
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.domain.portfolio import (
    AssetKind,
    Holding,
    OrderSide,
    OrderTicket,
    PortfolioSnapshot,
    RiskLimits,
)
from hedgefund.domain.research import (
    CitedNumber,
    Direction,
    Evidence,
    EvidenceKind,
    Fact,
    Pitch,
    Valuation,
)


def make_ticket(now: datetime, **changes: Any) -> OrderTicket:
    values: dict[str, Any] = {
        "account_id": PRACTICE_ACCOUNT_ID,
        "symbol": "ACME",
        "side": OrderSide.BUY,
        "quantity": 10,
        "limit_price": Decimal("42.50"),
        "created_at": now,
        "expires_at": now + timedelta(minutes=15),
    }
    return OrderTicket(**(values | changes))


def make_evidence(
    kind: EvidenceKind = EvidenceKind.FUNDAMENTALS, direction: Direction = Direction.SUPPORTS
) -> Evidence:
    return Evidence(kind=kind, direction=direction, statement="Margins rose", fact_ids=("f1",))


@pytest.mark.parametrize("mode", ["live", "LIVE", "", None])
def test_only_paper_orders_can_exist(now: datetime, mode: object) -> None:
    with pytest.raises(ValidationError):
        make_ticket(now, mode=mode)


@pytest.mark.parametrize(
    "changes",
    [
        {"symbol": "OTHER"},
        {"side": OrderSide.SELL},
        {"quantity": 11},
        {"limit_price": Decimal("42.51")},
        {"expires_at": datetime(2026, 1, 5, 15, 0, tzinfo=UTC)},
    ],
)
def test_digest_changes_with_every_order_field(now: datetime, changes: dict[str, Any]) -> None:
    ticket = make_ticket(now)
    assert ticket.digest() != ticket.model_copy(update=changes).digest()


def test_digest_ignores_how_a_price_is_written(now: datetime) -> None:
    ticket = make_ticket(now)
    same_price = ticket.model_copy(update={"limit_price": Decimal("42.5")})
    assert ticket.digest() == same_price.digest()


def test_ticket_expires_exactly_on_time(now: datetime) -> None:
    ticket = make_ticket(now)
    assert not ticket.is_expired(ticket.expires_at - timedelta(microseconds=1))
    assert ticket.is_expired(ticket.expires_at)


def test_ticket_cannot_expire_before_creation(now: datetime) -> None:
    with pytest.raises(ValidationError, match="expire"):
        make_ticket(now, expires_at=now)


@pytest.mark.parametrize("symbol", ["acme", "", "TOOLONGNAME", "A B", "A;B"])
def test_invalid_symbols_are_rejected(now: datetime, symbol: str) -> None:
    with pytest.raises(ValidationError):
        make_ticket(now, symbol=symbol)


@pytest.mark.parametrize("symbol", ["A", "BRK.B", "BF-B"])
def test_share_classes_are_accepted(now: datetime, symbol: str) -> None:
    assert make_ticket(now, symbol=symbol).symbol == symbol


def test_times_need_a_zone_and_become_utc(now: datetime) -> None:
    with pytest.raises(ValidationError):
        make_ticket(now, created_at=now.replace(tzinfo=None))
    eastern = now.astimezone(timezone(timedelta(hours=-5)))
    assert make_ticket(now, created_at=eastern).created_at.tzinfo is UTC


def test_evidence_must_cite_the_facts_behind_its_numbers() -> None:
    with pytest.raises(ValidationError, match="cited fact"):
        Evidence(
            kind=EvidenceKind.FUNDAMENTALS,
            direction=Direction.SUPPORTS,
            statement="Revenue grew",
            fact_ids=("f1",),
            numbers=(CitedNumber(fact_id="f2", value=Decimal(1)),),
        )


def test_fact_needs_content(now: datetime) -> None:
    with pytest.raises(ValidationError, match="value or text"):
        Fact(id="x", source="s", metric="m", published_at=now, retrieved_at=now)


def test_only_supporting_countable_evidence_counts(now: datetime) -> None:
    pitch = Pitch(
        symbol="ACME",
        company_name="Acme",
        created_at=now,
        business="Makes anvils",
        variant_view="Demand is underestimated",
        evidence=(
            make_evidence(),
            make_evidence(EvidenceKind.CREATOR_ATTENTION),
            make_evidence(EvidenceKind.PRODUCT_DEMAND, Direction.OPPOSES),
        ),
        bear_case="Customers may leave",
        response_to_skeptic="Contracts run two years",
        kill_criteria=("Margins fall below 10%",),
        review_on=date(2026, 7, 1),
        suggested_weight=Decimal("0.04"),
    )
    assert pitch.supporting_kinds() == {EvidenceKind.FUNDAMENTALS}


def test_valuation_must_be_ordered() -> None:
    with pytest.raises(ValidationError, match="bear <= base <= bull"):
        Valuation(bear=Decimal(3), base=Decimal(2), bull=Decimal(4), method="multiple")


def test_portfolio_total_and_unique_symbols(now: datetime) -> None:
    holding = Holding(
        symbol="ACME",
        kind=AssetKind.STOCK,
        quantity=Decimal("1.5"),
        average_cost=Decimal(10),
        market_price=Decimal(20),
    )
    snapshot = PortfolioSnapshot(as_of=now, cash=Decimal(70), holdings=(holding,))
    assert snapshot.total_value == Decimal(100)
    with pytest.raises(ValidationError, match="only once"):
        PortfolioSnapshot(as_of=now, cash=Decimal(0), holdings=(holding, holding))


def test_weekly_warning_cannot_exceed_limit() -> None:
    with pytest.raises(ValidationError, match="weekly"):
        RiskLimits(warn_trades_per_week=6, max_trades_per_week=5)


def test_settings_hide_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEDGEFUND_MASSIVE_API_KEY", "not-a-real-key")
    monkeypatch.setenv("HEDGEFUND_ANTHROPIC_API_KEY", "")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert "not-a-real-key" not in repr(settings)
    assert settings.anthropic_api_key is None


def test_system_clock_is_utc() -> None:
    assert SystemClock().now().tzinfo is UTC
