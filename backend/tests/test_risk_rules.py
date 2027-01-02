from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from hedgefund.broker.fees import FeeSchedule
from hedgefund.broker.market import Quote, SecurityProfile
from hedgefund.domain.portfolio import (
    AssetKind,
    OrderSide,
    OtherHolding,
    OtherKind,
    Preferences,
)
from hedgefund.domain.research import Direction, EvidenceKind
from hedgefund.risk import rules
from hedgefund.risk.context import RiskPolicy, TradeContext
from hedgefund.risk.limits import pick_sleeve_limit, position_limit
from hedgefund.risk.results import Outcome, RiskCode
from trade_factories import (
    GOOD_EVIDENCE,
    NOW,
    PastTrade,
    make_evidence,
    make_holding,
    make_pitch,
    make_portfolio,
    make_preferences,
    make_sell,
    make_trade,
    past_trades,
)

PASS, WARN, RESIZE, BLOCK = Outcome
SECOND = timedelta(seconds=1)
CORE = RiskPolicy(core_symbols=frozenset({"INDX"}))
NO_FEES = RiskPolicy(
    fees=FeeSchedule(
        commission_per_share=Decimal(0),
        commission_minimum=Decimal(0),
        platform_per_share=Decimal(0),
        platform_minimum=Decimal(0),
    )
)


def etf(symbol: str) -> SecurityProfile:
    return SecurityProfile(symbol=symbol, kind=AssetKind.ETF, us_listed=True)


def stock(**changes: Any) -> SecurityProfile:
    values = {"symbol": "ACME", "kind": AssetKind.STOCK, "us_listed": True, "sector": "Industrials"}
    return SecurityProfile.model_validate(values | changes)


@pytest.mark.parametrize(
    ("quantity", "fee"),
    [(1, "1.99"), (200, "1.99"), (201, "2.00"), (202, "2.00"), (203, "2.01"), (1000, "9.90")],
)
def test_fee_schedule(quantity: int, fee: str) -> None:
    assert FeeSchedule().fee(quantity) == Decimal(fee)


def test_fee_needs_a_share() -> None:
    with pytest.raises(ValueError, match="at least one"):
        FeeSchedule().fee(0)


def test_base_trades_pass_every_rule() -> None:
    for trade in (make_trade(), make_sell()):
        assert {rule(trade).outcome for rule in rules.DEFAULT_RULES} == {PASS}


@pytest.mark.parametrize(
    ("security", "outcome"),
    [
        (stock(), PASS),
        (etf("ACME"), PASS),
        (stock(us_listed=False), BLOCK),
        (stock(us_listed=None), BLOCK),
        (stock(kind=None), BLOCK),
        (None, BLOCK),
    ],
)
def test_security_type(security: SecurityProfile | None, outcome: Outcome) -> None:
    assert rules.security_type(make_trade(security=security)).outcome is outcome
    assert rules.security_type(make_sell(security=security)).outcome is PASS


FUNDAMENTALS, INSIDERS, EVENT, DEMAND, CREATOR, *_ = EvidenceKind


@pytest.mark.parametrize(
    ("items", "outcome"),
    [
        (GOOD_EVIDENCE, PASS),
        ([make_evidence(FUNDAMENTALS, "a"), make_evidence(INSIDERS, "b")], PASS),
        ([make_evidence(FUNDAMENTALS, "a", "c"), make_evidence(EVENT, "b", "c")], PASS),
        ([make_evidence(FUNDAMENTALS, "a"), make_evidence(FUNDAMENTALS, "b")], BLOCK),
        ([make_evidence(EVENT, "a"), make_evidence(DEMAND, "b")], BLOCK),
        ([make_evidence(FUNDAMENTALS, "a"), make_evidence(CREATOR, "b")], BLOCK),
        ([make_evidence(FUNDAMENTALS, "a"), make_evidence(EVENT, "a")], BLOCK),
        ([make_evidence(FUNDAMENTALS, "a", "b"), make_evidence(EVENT, "b")], BLOCK),
        (
            [
                make_evidence(FUNDAMENTALS, "a"),
                make_evidence(EVENT, "b", direction=Direction.OPPOSES),
            ],
            BLOCK,
        ),
    ],
)
def test_evidence(items: Any, outcome: Outcome) -> None:
    assert rules.evidence(make_trade(pitch=make_pitch(evidence=items))).outcome is outcome


def test_only_the_confirmed_core_needs_no_pitch() -> None:
    def buy(symbol: str, security: SecurityProfile) -> TradeContext:
        return make_trade(symbol=symbol, security=security, pitch=None, policy=CORE)

    assert rules.evidence(buy("INDX", etf("INDX"))).outcome is PASS
    assert rules.evidence(buy("INDX", stock(symbol="INDX"))).outcome is BLOCK
    assert rules.evidence(buy("THEM", etf("THEM"))).outcome is BLOCK


@pytest.mark.parametrize(
    ("preferences", "symbol", "sector", "outcome"),
    [
        ({"excluded_symbols": {"ACME"}}, "ACME", "Industrials", BLOCK),
        ({"excluded_symbols": {"ACM-B"}}, "ACM.B", "Industrials", BLOCK),
        ({"excluded_symbols": {"OTHR"}}, "ACME", None, PASS),
        ({"excluded_sectors": {"industrials "}}, "ACME", "Industrials", BLOCK),
        ({"excluded_sectors": {"Energy"}}, "ACME", "Industrials", PASS),
        ({"excluded_sectors": {"Energy"}}, "ACME", None, BLOCK),
    ],
)
def test_exclusions(
    preferences: dict[str, Any], symbol: str, sector: str | None, outcome: Outcome
) -> None:
    changes: dict[str, Any] = {
        "symbol": symbol,
        "security": stock(symbol=symbol, sector=sector),
        "preferences": Preferences.model_validate(preferences),
    }
    assert rules.exclusions(make_trade(**changes)).outcome is outcome
    assert rules.exclusions(make_sell(**changes)).outcome is PASS


def test_sector_exclusions_do_not_apply_to_the_core() -> None:
    preferences = Preferences(excluded_sectors=frozenset({"Energy"}))
    trade = make_trade(
        symbol="INDX", security=etf("INDX"), policy=CORE, preferences=preferences, pitch=None
    )
    assert rules.exclusions(trade).outcome is PASS


MAX_AGE = RiskPolicy().max_price_age


@pytest.mark.parametrize(
    ("age", "fresh"),
    [(timedelta(0), True), (MAX_AGE, True), (MAX_AGE + SECOND, False), (-SECOND, False)],
)
def test_data_must_be_current(age: timedelta, fresh: bool) -> None:
    quote = Quote(symbol="ACME", price=Decimal(10), as_of=NOW - age)
    holding = make_holding("ACME", 500)
    account = make_portfolio(holding, as_of=NOW - age)
    for rule, changes in (
        (rules.price_freshness, {"quote": quote}),
        (rules.portfolio_data, {"portfolio": account}),
    ):
        assert rule(make_trade(**changes)).outcome is (PASS if fresh else BLOCK)
        assert rule(make_sell(**changes)).outcome is (PASS if fresh else WARN)


def test_missing_prices_block_buys_only() -> None:
    assert rules.price_freshness(make_trade(quote=None)).outcome is BLOCK
    assert rules.price_freshness(make_sell(quote=None)).outcome is WARN
    account = make_portfolio(make_holding(market_price=Decimal(0)))
    assert rules.portfolio_data(make_trade(portfolio=account)).outcome is BLOCK


@pytest.mark.parametrize(
    ("years", "configured", "sleeve"),
    [
        (0, "0.10", "0"),
        (2, "0.20", "0"),
        (3, "0.20", "0.10"),
        (5, "0.20", "0.10"),
        (3, "0.04", "0.04"),
        (6, "0.10", "0.10"),
        (6, "0.20", "0.20"),
        (6, "0.50", "0.20"),
    ],
)
def test_horizon_only_tightens_limits(years: int, configured: str, sleeve: str) -> None:
    preferences = make_preferences(years, max_pick_sleeve=configured, max_position="0.05")
    assert pick_sleeve_limit(preferences) == Decimal(sleeve)
    assert position_limit(preferences) == min(Decimal(sleeve), Decimal("0.05"))


ACME_400 = make_holding("ACME", 400, sector="Industrials")
OTHER_900 = make_holding("OTHR", 900, sector="Industrials")
UNKNOWN_900 = make_holding("OTHR", 900, sector=None)


@pytest.mark.parametrize(
    ("rule", "code", "holding", "room"),
    [
        # Each case leaves `room` one-dollar shares below its limit on US$10,000.
        (rules.position_size, RiskCode.POSITION_LIMIT, None, 500),
        (rules.position_size, RiskCode.POSITION_LIMIT, ACME_400, 100),
        (rules.pick_sleeve, RiskCode.PICK_SLEEVE_LIMIT, OTHER_900, 100),
        (rules.sector_size, RiskCode.SECTOR_LIMIT, OTHER_900, 100),
        (rules.sector_size, RiskCode.SECTOR_LIMIT, UNKNOWN_900, 100),
        (rules.sector_size, RiskCode.SECTOR_LIMIT, make_holding(value=900), 1000),
    ],
)
def test_weight_limits_after_the_trade(
    rule: rules.Rule, code: RiskCode, holding: Any, room: int
) -> None:
    account = make_portfolio(*([holding] if holding else []))

    def judge(quantity: int, policy: RiskPolicy = NO_FEES) -> Any:
        return rule(
            make_trade(quantity=quantity, limit_price=Decimal(1), portfolio=account, policy=policy)
        )

    assert judge(room).outcome is PASS
    over = judge(room + 1)
    assert (over.code, over.outcome, over.max_quantity) == (code, RESIZE, room)
    assert judge(room, RiskPolicy()).max_quantity == room - 1, "fees shrink the account"


@pytest.mark.parametrize("rule", [rules.position_size, rules.pick_sleeve, rules.sector_size])
def test_weight_limits_block_when_no_share_fits(rule: rules.Rule) -> None:
    full = make_holding("ACME", 1000, sector="Industrials")
    assert rule(make_trade(portfolio=make_portfolio(full))).outcome is BLOCK
    assert rule(make_trade(portfolio=make_portfolio(total=0))).outcome is BLOCK


def make_cdr(tracks: str | None, sector: str | None, **changes: Any) -> OtherHolding:
    """A CDR worth US$400."""
    values: dict[str, Any] = {
        "name": "A CDR",
        "code": "CA.CDR",
        "kind": OtherKind.CDR,
        "quantity": Decimal(10),
        "currency": "CAD",
        "market_value": Decimal(500),
        "us_dollars_per_unit": Decimal("0.8"),
        "tracks": tracks,
        "sector": sector,
    }
    return OtherHolding(**values | changes)


@pytest.mark.parametrize(
    ("rule", "tracks", "sector", "room"),
    [
        (rules.position_size, "ACME", "Industrials", 100),
        (rules.position_size, None, None, 500),
        (rules.pick_sleeve, "OTHR", "Energy", 600),
        (rules.pick_sleeve, None, None, 600),
        (rules.sector_size, "OTHR", "Industrials", 600),
        (rules.sector_size, "OTHR", "Energy", 1000),
        (rules.sector_size, None, None, 600),
    ],
)
def test_a_cdr_uses_up_the_limits_of_its_company(
    rule: rules.Rule, tracks: str | None, sector: str | None, room: int
) -> None:
    account = make_portfolio(other_holdings=(make_cdr(tracks, sector),))

    def judge(quantity: int) -> Outcome:
        trade = make_trade(
            quantity=quantity, limit_price=Decimal(1), portfolio=account, policy=NO_FEES
        )
        return rule(trade).outcome

    assert judge(room) is PASS
    assert judge(room + 1) is RESIZE


def test_a_cdr_without_a_value_stops_new_purchases_only() -> None:
    unknown = make_cdr("OTHR", "Energy", us_dollars_per_unit=None)
    account = make_portfolio(other_holdings=(unknown,))
    assert rules.portfolio_data(make_trade(portfolio=account)).outcome is BLOCK
    assert rules.portfolio_data(make_sell(portfolio=account)).outcome is not BLOCK
    fund = make_cdr(None, None, kind=OtherKind.FUND, us_dollars_per_unit=None)
    account = make_portfolio(other_holdings=(fund,))
    assert rules.portfolio_data(make_trade(portfolio=account)).outcome is PASS


def test_limits_treat_the_core_separately() -> None:
    core = make_holding("INDX", 9000, kind=AssetKind.ETF, sector=None)
    account = make_portfolio(core)
    assert rules.pick_sleeve(make_trade(portfolio=account, policy=CORE)).outcome is PASS
    assert rules.pick_sleeve(make_trade(portfolio=account)).outcome is BLOCK, "core not configured"
    assert rules.sector_size(make_trade(portfolio=account)).outcome is PASS

    more = make_trade(symbol="INDX", security=etf("INDX"), portfolio=account, policy=CORE)
    assert rules.position_size(more).outcome is PASS
    other = make_trade(symbol="THEM", security=etf("THEM"), quantity=51, policy=CORE)
    assert rules.position_size(other).outcome is RESIZE
    assert rules.sector_size(other).outcome is PASS


def test_themed_etfs_share_the_pick_sleeve_with_stocks() -> None:
    account = make_portfolio(
        make_holding("THEM", 600, kind=AssetKind.ETF, sector=None),
        make_holding("OTHR", 400, sector="Energy"),
    )
    another = make_trade(symbol="NEWT", security=etf("NEWT"), portfolio=account, policy=CORE)
    assert rules.pick_sleeve(another).outcome is BLOCK
    assert rules.pick_sleeve(make_trade(portfolio=account, policy=CORE)).outcome is BLOCK


def test_short_horizon_allows_only_the_core() -> None:
    short = make_preferences(2)
    assert rules.pick_sleeve(make_trade(preferences=short)).outcome is BLOCK
    themed = make_trade(symbol="THEM", security=etf("THEM"), preferences=short)
    assert rules.position_size(themed).outcome is BLOCK
    core = make_trade(symbol="INDX", security=etf("INDX"), preferences=short, policy=CORE)
    assert {rules.position_size(core).outcome, rules.pick_sleeve(core).outcome} == {PASS}


@pytest.mark.parametrize("security", [None, stock(sector=None)])
def test_unknown_sector_blocks_a_stock(security: SecurityProfile | None) -> None:
    result = rules.sector_size(make_trade(security=security))
    assert (result.code, result.outcome) == (RiskCode.SECTOR_UNKNOWN, BLOCK)


def test_minimum_order() -> None:
    assert rules.minimum_order(make_trade(quantity=40)).outcome is PASS
    assert rules.minimum_order(make_trade(quantity=39)).outcome is BLOCK
    assert rules.minimum_order(make_sell(quantity=39)).outcome is WARN


@pytest.mark.parametrize(
    ("available", "outcome", "maximum"),
    [("401.99", PASS, None), ("401.98", RESIZE, 39), ("11.99", RESIZE, 1), ("11.98", BLOCK, None)],
)
def test_cash_includes_fees(available: str, outcome: Outcome, maximum: int | None) -> None:
    result = rules.cash(make_trade(portfolio=make_portfolio(cash=Decimal(available))))
    assert (result.outcome, result.max_quantity) == (outcome, maximum)


def test_sell_must_cover_its_own_fees() -> None:
    account = make_portfolio(make_holding("ACME", 500), cash=Decimal(0))
    sell = {"portfolio": account, "quantity": 1}
    assert rules.cash(make_sell(**sell, limit_price=Decimal("1.99"))).outcome is PASS
    assert rules.cash(make_sell(**sell, limit_price=Decimal("1.98"))).outcome is BLOCK


@pytest.mark.parametrize(("held", "outcome"), [("40", PASS), ("40.5", PASS), ("39.9", BLOCK)])
def test_cannot_sell_more_than_is_held(held: str, outcome: Outcome) -> None:
    account = make_portfolio(make_holding("ACME", quantity=Decimal(held)))
    assert rules.shares_held(make_sell(portfolio=account)).outcome is outcome
    assert rules.shares_held(make_sell(portfolio=make_portfolio())).outcome is BLOCK


@pytest.mark.parametrize(
    ("rule", "count", "buy", "sell"),
    [
        (rules.weekly_trades, 2, PASS, PASS),
        (rules.weekly_trades, 3, WARN, WARN),
        (rules.weekly_trades, 4, WARN, WARN),
        (rules.weekly_trades, 5, BLOCK, WARN),
        (rules.yearly_trades, 23, PASS, PASS),
        (rules.yearly_trades, 24, BLOCK, WARN),
    ],
)
def test_trade_frequency(rule: rules.Rule, count: int, buy: Outcome, sell: Outcome) -> None:
    trades = past_trades(count)
    assert rule(make_trade(trades=trades)).outcome is buy
    assert rule(make_sell(trades=trades)).outcome is sell


@pytest.mark.parametrize(
    ("rule", "window", "count"),
    [(rules.weekly_trades, rules.WEEK, 5), (rules.yearly_trades, rules.YEAR, 24)],
)
def test_frequency_windows_roll(rule: rules.Rule, window: timedelta, count: int) -> None:
    assert rule(make_trade(trades=past_trades(count, window - SECOND))).outcome is BLOCK
    assert rule(make_trade(trades=past_trades(count, window))).outcome is PASS


@pytest.mark.parametrize(("days", "outcome"), [(1, WARN), (90, WARN), (91, PASS)])
def test_quick_sells_only_warn(days: int, outcome: Outcome) -> None:
    opened = make_holding("ACME", opened_at=NOW - timedelta(days=days))
    assert rules.holding_period(make_sell(portfolio=make_portfolio(opened))).outcome is outcome
    topped_up = (PastTrade(NOW - timedelta(days=days), symbol="ACME"),)
    assert rules.holding_period(make_sell(trades=topped_up)).outcome is outcome


def test_unknown_purchase_date_warns_on_sell() -> None:
    account = make_portfolio(make_holding("ACME", opened_at=None))
    assert rules.holding_period(make_sell(portfolio=account)).outcome is WARN


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"quantity": 0}, "one share"),
        ({"limit_price": Decimal(0)}, "positive"),
        ({"limit_price": Decimal("NaN")}, "positive"),
        ({"as_of": NOW.replace(tzinfo=None)}, "timezone"),
        ({"pitch": make_pitch(symbol="OTHR")}, "different symbol"),
        ({"security": etf("OTHR")}, "different symbol"),
        ({"quote": Quote(symbol="OTHR", price=Decimal(1), as_of=NOW)}, "different symbol"),
    ],
)
def test_inconsistent_trades_are_rejected(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        make_trade(**changes)


def test_frequency_and_concentration_never_block_a_sell() -> None:
    crowded = make_portfolio(make_holding("ACME", 9000, sector=None), as_of=NOW - rules.WEEK)
    sell = make_sell(
        portfolio=crowded,
        trades=past_trades(100),
        security=None,
        quote=None,
        quantity=1,
        limit_price=Decimal(5),
        preferences=Preferences(horizon_years=0, excluded_symbols=frozenset({"ACME"})),
    )
    assert BLOCK not in {rule(sell).outcome for rule in rules.DEFAULT_RULES}
    assert sell.side is OrderSide.SELL


@pytest.mark.parametrize(
    ("gap", "outcome"), [("0.3", PASS), ("-0.1499", PASS), ("-0.15", BLOCK), (None, BLOCK)]
)
def test_emergency_brake_stops_only_new_picks(gap: str | None, outcome: Outcome) -> None:
    pick_gap = None if gap is None else Decimal(gap)
    assert rules.emergency_brake(make_trade(pick_gap=pick_gap)).outcome is outcome
    assert rules.emergency_brake(make_sell(pick_gap=pick_gap)).outcome is PASS
    core = make_trade(symbol="INDX", security=etf("INDX"), policy=CORE, pick_gap=pick_gap)
    assert rules.emergency_brake(core).outcome is PASS
