import random
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID
from hedgefund.domain.portfolio import OrderSide
from hedgefund.risk.context import RiskPolicy, TradeContext
from hedgefund.risk.engine import RiskEngine
from hedgefund.risk.results import Outcome, RiskCode, RiskReport, RuleResult
from hedgefund.risk.sizing import SizedPitch, size_pitch
from trade_factories import (
    NOW,
    make_holding,
    make_pitch,
    make_portfolio,
    make_preferences,
    make_sell,
    make_trade,
    past_trades,
)

PASS, WARN, RESIZE, BLOCK = Outcome


def result(outcome: Outcome, maximum: int | None = None) -> RuleResult:
    return RuleResult(code=RiskCode.CASH, outcome=outcome, reason="Because.", max_quantity=maximum)


def codes(report: RiskReport, outcome: Outcome) -> set[RiskCode]:
    return {item.code for item in report.with_outcome(outcome)}


def test_clean_trade_is_executable() -> None:
    report = RiskEngine().evaluate(make_trade())
    assert (report.outcome, report.approved_quantity, report.is_executable) == (PASS, 40, True)


def test_warning_keeps_the_quantity() -> None:
    report = RiskEngine().evaluate(make_trade(trades=past_trades(3)))
    assert (report.outcome, report.approved_quantity, report.is_executable) == (WARN, 40, True)
    assert codes(report, WARN) == {RiskCode.WEEKLY_TRADES}


def test_resize_uses_the_tightest_limit_and_is_not_executable() -> None:
    account = make_portfolio(make_holding(value=550))
    preferences = make_preferences(max_position="0.10")
    report = RiskEngine().evaluate(
        make_trade(quantity=200, portfolio=account, preferences=preferences)
    )
    assert (report.outcome, report.approved_quantity, report.is_executable) == (RESIZE, 44, False)
    assert codes(report, RESIZE) == {
        RiskCode.POSITION_LIMIT,
        RiskCode.PICK_SLEEVE_LIMIT,
        RiskCode.SECTOR_LIMIT,
    }


def test_resizing_below_the_minimum_order_blocks() -> None:
    report = RiskEngine().evaluate(
        make_trade(quantity=60, portfolio=make_portfolio(make_holding(value=650)))
    )
    assert (report.outcome, report.approved_quantity) == (BLOCK, 0)
    assert codes(report, BLOCK) == {RiskCode.MINIMUM_ORDER}
    assert RiskCode.PICK_SLEEVE_LIMIT in codes(report, RESIZE)


def test_every_block_is_reported() -> None:
    report = RiskEngine().evaluate(
        make_trade(pitch=None, quote=None, security=None, trades=past_trades(24))
    )
    assert codes(report, BLOCK) == {
        RiskCode.EVIDENCE,
        RiskCode.PRICE_FRESHNESS,
        RiskCode.SECURITY_TYPE,
        RiskCode.SECTOR_UNKNOWN,
        RiskCode.WEEKLY_TRADES,
        RiskCode.YEARLY_TRADES,
    }


def test_oversized_sell_blocks_instead_of_shrinking() -> None:
    report = RiskEngine().evaluate(make_sell(quantity=501))
    assert codes(report, BLOCK) == {RiskCode.SHARES_HELD}


def test_engine_rejects_missing_or_faulty_rules() -> None:
    with pytest.raises(ValueError, match="without rules"):
        RiskEngine(())
    with pytest.raises(ValueError, match="must reduce"):
        RiskEngine((lambda _: result(RESIZE, 40),)).evaluate(make_trade())


@pytest.mark.parametrize(
    ("outcome", "maximum"), [(RESIZE, None), (BLOCK, 5), (PASS, 5), (RESIZE, 0)]
)
def test_only_a_resize_has_a_maximum(outcome: Outcome, maximum: int | None) -> None:
    with pytest.raises(ValidationError):
        result(outcome, maximum)


@pytest.mark.parametrize(
    ("item", "approved"),
    [(result(BLOCK), 10), (result(RESIZE, 5), 10), (result(RESIZE, 5), 0), (result(PASS), 5)],
)
def test_report_cannot_contradict_its_results(item: RuleResult, approved: int) -> None:
    with pytest.raises(ValidationError, match="contradicts"):
        RiskReport(requested_quantity=10, approved_quantity=approved, results=(item,))


def test_random_buys_never_break_a_limit() -> None:
    """Whatever the inputs, an approved size satisfies every limit after the trade."""
    generator = random.Random(7)  # noqa: S311
    engine = RiskEngine()
    approved = 0
    for _ in range(300):
        price = Decimal(generator.randint(100, 20_000)) / 100
        account = make_portfolio(
            make_holding("ACME", generator.randint(1, 600), sector="Industrials"),
            make_holding("OTHR", generator.randint(1, 1500)),
            total=generator.randint(3_000, 60_000),
        )
        trade = make_trade(
            quantity=generator.randint(1, 500),
            limit_price=price,
            portfolio=account,
            preferences=make_preferences(max_pick_sleeve="0.20"),
        )
        report = engine.evaluate(trade)
        assert report == engine.evaluate(trade)
        quantity = report.approved_quantity
        if quantity == 0:
            assert report.with_outcome(BLOCK)
            continue
        approved += 1
        cost = quantity * price
        fee = trade.policy.fees.fee(quantity)
        total = account.total_value - fee
        acme, other = (holding.market_value for holding in account.holdings)
        assert cost >= 400
        assert cost + fee <= account.cash
        assert acme + cost <= total * Decimal("0.05")
        assert acme + cost <= total * Decimal("0.10")
        assert acme + other + cost <= total * Decimal("0.20")
    assert approved > 30


def size(weight: str = "0.05", **changes: Any) -> SizedPitch:
    base: TradeContext = make_trade(**changes)
    return size_pitch(
        RiskEngine(),
        make_pitch(suggested_weight=Decimal(weight)),
        account_id=PRACTICE_ACCOUNT_ID,
        limit_price=base.limit_price,
        as_of=base.as_of,
        portfolio=base.portfolio,
        preferences=base.preferences,
        policy=base.policy,
        trades=base.trades,
        pick_gap=base.pick_gap,
        security=base.security,
        quote=base.quote,
    )


def test_sizing_rounds_down_to_whole_shares() -> None:
    sized = size("0.045", limit_price=Decimal(11))
    ticket = sized.ticket
    assert ticket is not None
    assert (ticket.quantity, ticket.side, ticket.limit_price) == (40, OrderSide.BUY, Decimal(11))
    assert ticket.expires_at - ticket.created_at == timedelta(minutes=15)
    assert ticket.created_at == NOW
    assert ticket.pitch_id is not None
    assert sized.report.is_executable


def test_sizing_counts_shares_already_held() -> None:
    account = make_portfolio(make_holding("ACME", 1000, sector="Industrials"), total=100_000)
    ticket = size("0.02", portfolio=account).ticket
    assert ticket is not None
    assert ticket.quantity == 100


def test_sizing_never_exceeds_the_limits() -> None:
    sized = size("0.50")
    assert sized.ticket is not None
    assert sized.report.outcome is RESIZE
    assert sized.ticket.quantity == sized.report.approved_quantity == 49


def test_blocked_pitch_gets_no_ticket() -> None:
    sized = size(quote=None)
    assert sized.ticket is None
    assert codes(sized.report, BLOCK) == {RiskCode.PRICE_FRESHNESS}


@pytest.mark.parametrize(
    "changes",
    [
        {"limit_price": Decimal(501)},
        {"portfolio": make_portfolio(make_holding("ACME", 900))},
        {"portfolio": make_portfolio(total=0)},
    ],
)
def test_no_room_for_a_share_still_reports_other_blocks(changes: dict[str, Any]) -> None:
    sized = size(quote=None, policy=RiskPolicy(), **changes)
    assert sized.ticket is None
    assert {RiskCode.BELOW_ONE_SHARE, RiskCode.PRICE_FRESHNESS} <= codes(sized.report, BLOCK)
