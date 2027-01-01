"""The rules. Each is a pure function from a proposed trade to one result.

Buys fail closed on missing data. Sells are blocked only when they are impossible,
because being unable to reduce a position is itself a risk.
"""

from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal

from hedgefund.domain.portfolio import AssetKind, OrderSide
from hedgefund.domain.research import COUNTABLE_EVIDENCE, HARD_EVIDENCE, Direction, EvidenceKind
from hedgefund.risk.context import TradeContext, canonical_symbol
from hedgefund.risk.limits import pick_sleeve_limit, position_limit
from hedgefund.risk.results import Outcome, RiskCode, RuleResult

Rule = Callable[[TradeContext], RuleResult]

WEEK = timedelta(days=7)
YEAR = timedelta(days=365)


def _pass(code: RiskCode, reason: str) -> RuleResult:
    return RuleResult(code=code, outcome=Outcome.PASS, reason=reason)


def _warn(code: RiskCode, reason: str) -> RuleResult:
    return RuleResult(code=code, outcome=Outcome.WARN, reason=reason)


def _block(code: RiskCode, reason: str) -> RuleResult:
    return RuleResult(code=code, outcome=Outcome.BLOCK, reason=reason)


def _block_buy(trade: TradeContext, code: RiskCode, reason: str) -> RuleResult:
    """Block a buy, but only warn on a sell."""
    return _block(code, reason) if trade.is_buy else _warn(code, reason)


def _fit(
    trade: TradeContext, code: RiskCode, reason: str, fits: Callable[[int], bool]
) -> RuleResult:
    """Pass, or find the largest quantity that fits, or block if not even one share does.

    `fits` must stay false once it becomes false as the quantity grows.
    """
    if fits(trade.quantity):
        return _pass(code, "Within the limit.")
    low, high = 0, trade.quantity - 1
    while low < high:
        middle = (low + high + 1) // 2
        if fits(middle):
            low = middle
        else:
            high = middle - 1
    if low == 0:
        return _block(code, reason)
    return RuleResult(code=code, outcome=Outcome.RESIZE, reason=reason, max_quantity=low)


def _fit_weight(
    trade: TradeContext, code: RiskCode, label: str, existing: Decimal, limit: Decimal
) -> RuleResult:
    """Compare a weight after the trade with a limit.

    Buying moves value from cash to shares, so only the fee changes the total.
    """

    def value_after(quantity: int) -> Decimal:
        return existing + quantity * trade.limit_price

    def total_after(quantity: int) -> Decimal:
        return trade.portfolio.total_value - trade.policy.fees.fee(quantity)

    reason = (
        f"{label} would reach US${value_after(trade.quantity):,.2f} of a "
        f"US${total_after(trade.quantity):,.2f} account; the limit is {limit:.2%}."
    )
    return _fit(trade, code, reason, lambda q: value_after(q) <= limit * total_after(q))


def security_type(trade: TradeContext) -> RuleResult:
    code = RiskCode.SECURITY_TYPE
    if not trade.is_buy:
        return _pass(code, "Existing holdings can always be sold.")
    if trade.security is None or trade.security.kind is None or trade.security.us_listed is None:
        return _block(code, "The security type or listing is unknown.")
    if not trade.security.us_listed:
        return _block(code, "Only US-listed stocks and ETFs are allowed.")
    return _pass(code, "US-listed stock or ETF.")


def evidence(trade: TradeContext) -> RuleResult:
    """Require two evidence families, one from filings, that do not lean on the same facts."""
    code = RiskCode.EVIDENCE
    if not trade.is_buy or trade.is_core:
        return _pass(code, "Evidence is required only when buying a pick.")
    if trade.pitch is None:
        return _block(code, "There is no pitch supporting this buy.")
    facts: dict[EvidenceKind, set[str]] = {}
    for item in trade.pitch.evidence:
        if item.direction is Direction.SUPPORTS and item.kind in COUNTABLE_EVIDENCE:
            facts.setdefault(item.kind, set()).update(item.fact_ids)
    if not HARD_EVIDENCE & facts.keys():
        return _block(code, "No supporting evidence comes from filings.")
    independent = any(
        facts[hard] - facts[other] and facts[other] - facts[hard]
        for hard in HARD_EVIDENCE & facts.keys()
        for other in facts.keys() - {hard}
    )
    if not independent:
        return _block(code, "The pitch needs two independent kinds of supporting evidence.")
    return _pass(code, "At least two independent kinds of evidence, one from filings.")


def exclusions(trade: TradeContext) -> RuleResult:
    code = RiskCode.EXCLUSION
    if not trade.is_buy:
        return _pass(code, "Exclusions do not prevent selling.")
    excluded_symbols = {canonical_symbol(s) for s in trade.preferences.excluded_symbols}
    if canonical_symbol(trade.symbol) in excluded_symbols:
        return _block(code, f"{trade.symbol} is on your exclusion list.")
    excluded_sectors = {_sector_key(s) for s in trade.preferences.excluded_sectors}
    if trade.is_core or not excluded_sectors:
        return _pass(code, "Not excluded.")
    sector = None if trade.security is None else trade.security.sector
    if sector is None:
        return _block(code, "The sector is unknown, so your sector exclusions cannot be checked.")
    if _sector_key(sector) in excluded_sectors:
        return _block(code, f"The {sector} sector is on your exclusion list.")
    return _pass(code, "Not excluded.")


def price_freshness(trade: TradeContext) -> RuleResult:
    code = RiskCode.PRICE_FRESHNESS
    if trade.quote is None:
        return _block_buy(trade, code, "There is no market price.")
    if not trade.quote.is_fresh(trade.as_of, trade.policy.max_price_age):
        return _block_buy(trade, code, "The market price is out of date.")
    return _pass(code, "The market price is current.")


def portfolio_data(trade: TradeContext) -> RuleResult:
    """Weights are only as good as the account data behind them."""
    code = RiskCode.PORTFOLIO_DATA
    age = trade.as_of - trade.portfolio.as_of
    if not timedelta(0) <= age <= trade.policy.max_price_age:
        return _block_buy(trade, code, "The account data is out of date.")
    if any(holding.market_price == 0 for holding in trade.portfolio.holdings):
        return _block_buy(trade, code, "At least one holding has no market price.")
    return _pass(code, "The account data is current.")


def position_size(trade: TradeContext) -> RuleResult:
    code = RiskCode.POSITION_LIMIT
    if not trade.is_buy or trade.is_core:
        return _pass(code, "The position limit applies only when buying outside the index core.")
    existing = sum((holding.market_value for holding in trade.held), Decimal(0))
    return _fit_weight(trade, code, trade.symbol, existing, position_limit(trade.preferences))


def pick_sleeve(trade: TradeContext) -> RuleResult:
    """Limit everything outside the index core, so themed ETFs cannot bypass the sleeve."""
    code = RiskCode.PICK_SLEEVE_LIMIT
    if not trade.is_buy or trade.is_core:
        return _pass(code, "The pick limit applies only when buying outside the index core.")
    limit = pick_sleeve_limit(trade.preferences)
    if limit == 0:
        return _block(code, "Your settings or time horizon allow no picks outside the index core.")
    existing = sum(
        (
            holding.market_value
            for holding in trade.portfolio.holdings
            if not trade.policy.is_core(holding.symbol, holding.kind)
        ),
        Decimal(0),
    )
    return _fit_weight(trade, code, "Holdings outside the index core", existing, limit)


def sector_size(trade: TradeContext) -> RuleResult:
    """Limit one sector. Stocks held with an unknown sector count toward every sector."""
    if not trade.is_buy or trade.is_known_etf:
        reason = "The sector limit applies only when buying individual stocks."
        return _pass(RiskCode.SECTOR_LIMIT, reason)
    sector = None if trade.security is None else trade.security.sector
    if sector is None:
        return _block(RiskCode.SECTOR_UNKNOWN, "The company's sector is unknown.")
    existing = sum(
        (
            holding.market_value
            for holding in trade.portfolio.holdings
            if holding.kind is AssetKind.STOCK
            and (not holding.sector or _sector_key(holding.sector) == _sector_key(sector))
        ),
        Decimal(0),
    )
    limit = trade.preferences.limits.max_sector
    return _fit_weight(trade, RiskCode.SECTOR_LIMIT, f"The {sector} sector", existing, limit)


def minimum_order(trade: TradeContext) -> RuleResult:
    code = RiskCode.MINIMUM_ORDER
    minimum = trade.preferences.limits.min_order_value
    if trade.notional < minimum:
        reason = f"US${trade.notional:,.2f} is below the US${minimum:,.2f} minimum order."
        return _block_buy(trade, code, reason)
    return _pass(code, "Large enough to keep fees small.")


def cash(trade: TradeContext) -> RuleResult:
    code = RiskCode.CASH
    fee = trade.policy.fees.fee
    available = trade.portfolio.spendable
    if not trade.is_buy:
        if available + trade.notional < fee(trade.quantity):
            return _block(code, "The proceeds and cash would not cover the fees.")
        return _pass(code, "The proceeds and cash cover the fees.")
    needed = trade.notional + fee(trade.quantity)
    reason = f"US${needed:,.2f} is needed including fees; US${available:,.2f} is available."
    return _fit(trade, code, reason, lambda q: q * trade.limit_price + fee(q) <= available)


def shares_held(trade: TradeContext) -> RuleResult:
    code = RiskCode.SHARES_HELD
    if trade.is_buy:
        return _pass(code, "Applies only to sells.")
    free = sum((holding.sellable for holding in trade.held), Decimal(0))
    if trade.quantity > free:
        return _block(code, f"Cannot sell {trade.quantity} shares when {free:f} are held.")
    return _pass(code, "Enough shares are held.")


def weekly_trades(trade: TradeContext) -> RuleResult:
    """Count trades already executed in the rolling 7 days before this one."""
    code = RiskCode.WEEKLY_TRADES
    limits = trade.preferences.limits
    count = _executed_within(trade, WEEK)
    reason = f"{count} trades were already made in the last 7 days."
    if count >= limits.max_trades_per_week:
        return _block_buy(trade, code, reason)
    if count >= limits.warn_trades_per_week:
        return _warn(code, reason)
    return _pass(code, reason)


def yearly_trades(trade: TradeContext) -> RuleResult:
    """Count trades already executed in the rolling 365 days before this one."""
    code = RiskCode.YEARLY_TRADES
    count = _executed_within(trade, YEAR)
    reason = f"{count} trades were already made in the last 365 days."
    if count >= trade.preferences.limits.max_trades_per_year:
        return _block_buy(trade, code, reason)
    return _pass(code, reason)


def holding_period(trade: TradeContext) -> RuleResult:
    """Warn on quick sells, measured from the latest known purchase."""
    code = RiskCode.HOLDING_PERIOD
    if trade.is_buy:
        return _pass(code, "Applies only to sells.")
    purchases = [h.opened_at for h in trade.held if h.opened_at is not None]
    purchases += [t.filled_at for t in trade.own_trades if t.side is OrderSide.BUY]
    if not purchases:
        return _warn(code, "The purchase date is unknown, so the holding time cannot be checked.")
    days = trade.preferences.limits.warn_sell_within_days
    if trade.as_of - max(purchases) <= timedelta(days=days):
        return _warn(code, f"The latest purchase was within the last {days} days.")
    return _pass(code, f"Held for more than {days} days.")


def emergency_brake(trade: TradeContext) -> RuleResult:
    """Pause new picks when the ones so far did much worse than the index."""
    code = RiskCode.EMERGENCY_BRAKE
    if not trade.is_buy or trade.is_core:
        return _pass(code, "Applies only when buying a pick.")
    if trade.pick_gap is None:
        return _block(code, "Your picks cannot be compared with the index right now.")
    limit = trade.policy.pause_picks_at_gap
    if trade.pick_gap <= -limit:
        return _block(
            code,
            f"New picks are paused: yours are {-trade.pick_gap:.0%} behind the index, "
            f"and the limit is {limit:.0%}.",
        )
    return _pass(code, f"Picks are less than {limit:.0%} behind the index.")


def _executed_within(trade: TradeContext, window: timedelta) -> int:
    """Count trades after `as_of - window`. Exactly one window ago no longer counts."""
    start = trade.as_of - window
    return sum(executed.filled_at > start for executed in trade.trades)


def _sector_key(sector: str) -> str:
    return " ".join(sector.casefold().split())


DEFAULT_RULES: tuple[Rule, ...] = (
    security_type,
    evidence,
    exclusions,
    price_freshness,
    portfolio_data,
    position_size,
    pick_sleeve,
    sector_size,
    minimum_order,
    cash,
    shares_held,
    weekly_trades,
    yearly_trades,
    holding_period,
    emergency_brake,
)
