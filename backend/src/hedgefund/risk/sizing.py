"""Turns a pitch into an exact ticket, never larger than the pitch suggested."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.domain.accounts import AccountMode
from hedgefund.domain.portfolio import OrderSide, OrderTicket, PortfolioSnapshot, Preferences
from hedgefund.domain.research import Pitch
from hedgefund.risk.context import RiskPolicy, Trade, TradeContext
from hedgefund.risk.engine import RiskEngine
from hedgefund.risk.results import Outcome, RiskCode, RiskReport, RuleResult

TICKET_LIFETIME = timedelta(minutes=15)


@dataclass(frozen=True)
class SizedPitch:
    """`ticket` is `None` exactly when the report contains a block."""

    report: RiskReport
    ticket: OrderTicket | None


def size_pitch(
    engine: RiskEngine,
    pitch: Pitch,
    *,
    account_id: UUID,
    limit_price: Decimal,
    as_of: datetime,
    portfolio: PortfolioSnapshot,
    preferences: Preferences,
    policy: RiskPolicy,
    trades: Sequence[Trade],
    pick_gap: Decimal | None,
    security: SecurityProfile | None,
    quote: Quote | None,
    lifetime: timedelta = TICKET_LIFETIME,
    mode: AccountMode = AccountMode.PAPER,
    largest_order: Decimal | None = None,
) -> SizedPitch:
    """Buy whole shares toward the suggested weight, counting shares already held.

    `largest_order` may make the order smaller, and never larger.
    """
    one_share = TradeContext(
        symbol=pitch.symbol,
        side=OrderSide.BUY,
        quantity=1,
        limit_price=limit_price,
        as_of=as_of,
        portfolio=portfolio,
        preferences=preferences,
        policy=policy,
        trades=trades,
        pick_gap=pick_gap,
        pitch=pitch,
        security=security,
        quote=quote,
    )
    held = sum((holding.market_value for holding in one_share.held), Decimal(0))
    room = pitch.suggested_weight * portfolio.total_value - held
    if largest_order is not None:
        room = min(room, largest_order)
    quantity = int(room // limit_price)
    if quantity < 1:
        return SizedPitch(_too_small(engine.evaluate(one_share)), None)

    report = engine.evaluate(replace(one_share, quantity=quantity))
    if report.outcome is Outcome.BLOCK:
        return SizedPitch(report, None)
    ticket = OrderTicket(
        account_id=account_id,
        mode=mode,
        pitch_id=pitch.id,
        symbol=pitch.symbol,
        side=OrderSide.BUY,
        quantity=report.approved_quantity,
        limit_price=limit_price,
        created_at=as_of,
        expires_at=as_of + lifetime,
    )
    return SizedPitch(report, ticket)


def _too_small(report: RiskReport) -> RiskReport:
    """Add the sizing block to whatever the rules said about a single share."""
    result = RuleResult(
        code=RiskCode.BELOW_ONE_SHARE,
        outcome=Outcome.BLOCK,
        reason="The suggested size leaves no room for one more whole share.",
    )
    return RiskReport(
        requested_quantity=report.requested_quantity,
        approved_quantity=0,
        results=(*report.results, result),
    )
