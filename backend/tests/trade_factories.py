"""Synthetic trades for risk and broker tests. The base buy passes every rule."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.domain.portfolio import (
    AssetKind,
    Holding,
    OrderSide,
    PortfolioSnapshot,
    Preferences,
    RiskLimits,
)
from hedgefund.domain.research import Direction, Evidence, EvidenceKind, Pitch
from hedgefund.risk.context import RiskPolicy, TradeContext

NOW = datetime(2026, 1, 5, 14, 0, tzinfo=UTC)


@dataclass(frozen=True)
class PastTrade:
    filled_at: datetime
    side: OrderSide = OrderSide.BUY
    symbol: str = "OTHR"


def past_trades(count: int, age: timedelta = timedelta(days=1)) -> tuple[PastTrade, ...]:
    return tuple(PastTrade(NOW - age) for _ in range(count))


def make_evidence(
    kind: EvidenceKind, *facts: str, direction: Direction = Direction.SUPPORTS
) -> Evidence:
    return Evidence(kind=kind, direction=direction, statement="Synthetic.", fact_ids=facts)


GOOD_EVIDENCE = (
    make_evidence(EvidenceKind.FUNDAMENTALS, "fact-1"),
    make_evidence(EvidenceKind.PRODUCT_DEMAND, "fact-2"),
)


def make_pitch(**changes: Any) -> Pitch:
    values: dict[str, Any] = {
        "symbol": "ACME",
        "company_name": "Acme",
        "created_at": NOW,
        "business": "Makes anvils.",
        "variant_view": "Anvils are underrated.",
        "evidence": GOOD_EVIDENCE,
        "bear_case": "Anvils are heavy.",
        "response_to_skeptic": "So are margins.",
        "kill_criteria": ("Demand falls.",),
        "review_on": date(2026, 4, 1),
        "suggested_weight": Decimal("0.05"),
    }
    return Pitch(**values | changes)


def make_holding(symbol: str = "OTHR", value: int = 500, **changes: Any) -> Holding:
    """A holding worth `value` dollars, at US$1 a share."""
    values: dict[str, Any] = {
        "symbol": symbol,
        "kind": AssetKind.STOCK,
        "quantity": Decimal(value),
        "average_cost": Decimal(1),
        "market_price": Decimal(1),
        "sector": "Energy",
        "opened_at": NOW - timedelta(days=200),
    }
    return Holding(**values | changes)


def make_portfolio(*holdings: Holding, total: int = 10_000, **changes: Any) -> PortfolioSnapshot:
    """An account worth `total`, with everything not in `holdings` in cash."""
    invested = sum((holding.market_value for holding in holdings), Decimal(0))
    values: dict[str, Any] = {"as_of": NOW, "cash": total - invested, "holdings": holdings}
    return PortfolioSnapshot(**values | changes)


def make_preferences(horizon_years: int = 10, **limits: Any) -> Preferences:
    return Preferences(horizon_years=horizon_years, limits=RiskLimits(**limits))


def make_trade(**changes: Any) -> TradeContext:
    symbol = changes.get("symbol", "ACME")
    values: dict[str, Any] = {
        "symbol": symbol,
        "side": OrderSide.BUY,
        "quantity": 40,
        "limit_price": Decimal(10),
        "as_of": NOW,
        "portfolio": make_portfolio(),
        "preferences": Preferences(),
        "policy": RiskPolicy(),
        "trades": (),
        "pick_gap": Decimal(0),
        "pitch": make_pitch(symbol=symbol),
        "security": SecurityProfile(
            symbol=symbol, kind=AssetKind.STOCK, us_listed=True, sector="Industrials"
        ),
        "quote": Quote(symbol=symbol, price=Decimal(10), as_of=NOW),
    }
    return TradeContext(**values | changes)


def make_sell(**changes: Any) -> TradeContext:
    values: dict[str, Any] = {
        "side": OrderSide.SELL,
        "portfolio": make_portfolio(make_holding("ACME", 500)),
        "pitch": None,
    }
    return make_trade(**values | changes)
