"""Company measures behind the screen. None always means unknown."""

from dataclasses import dataclass
from decimal import Decimal

from hedgefund.db.prices import PriceSummary
from hedgefund.screener.models import Component, Flag, Fundamentals, ScreenConfig, ShareCount

_YEAR_APART = range(300, 431)


@dataclass(frozen=True, slots=True)
class Signals:
    values: dict[Component, Decimal | None]
    flags: tuple[Flag, ...]


def measure(
    summary: PriceSummary, fundamentals: Fundamentals | None, config: ScreenConfig
) -> Signals:
    """Calculate every component and flag. Unknown debt or dilution is itself a flag."""
    values: dict[Component, Decimal | None] = {
        Component.MOMENTUM: summary.momentum,
        Component.PROFITABILITY: None,
        Component.VALUE: None,
    }
    debt = growth = None
    if fundamentals is not None:
        assets = fundamentals.total_assets
        values[Component.PROFITABILITY] = _ratio(fundamentals.operating_income, assets)
        values[Component.VALUE] = _ratio(
            fundamentals.net_income, _market_value(summary, fundamentals)
        )
        debt = _ratio(fundamentals.total_debt, assets)
        growth = _share_growth(summary, fundamentals)
    flags = (
        _flag(debt, config.max_debt_to_assets, Flag.HIGH_DEBT, Flag.DEBT_UNKNOWN),
        _flag(growth, config.max_share_growth, Flag.DILUTION, Flag.DILUTION_UNKNOWN),
    )
    return Signals(values, tuple(flag for flag in flags if flag is not None))


def _flag(value: Decimal | None, limit: Decimal, high: Flag, unknown: Flag) -> Flag | None:
    if value is None:
        return unknown
    return high if value > limit else None


def _ratio(numerator: Decimal | None, denominator: Decimal | None) -> Decimal | None:
    return None if numerator is None or denominator is None else numerator / denominator


def _market_value(summary: PriceSummary, fundamentals: Fundamentals) -> Decimal | None:
    shares = _current_shares(summary, fundamentals.shares)
    value = None if shares is None else shares * summary.close
    if value is None or not is_plausible_value(value, fundamentals.net_income):
        return None
    return value


def is_plausible_value(market_value: Decimal, net_income: Decimal | None) -> bool:
    """Whether a company's value fits its yearly profit or loss.

    Some companies report their share count in thousands or millions without saying
    so. They then seem to cost less than one year of profit, and would top any list
    of cheap stocks.
    """
    return net_income is None or market_value > abs(net_income)


def _share_growth(summary: PriceSummary, fundamentals: Fundamentals) -> Decimal | None:
    now, before = fundamentals.shares, fundamentals.prior_shares
    if now is None or before is None or (now.as_of - before.as_of).days not in _YEAR_APART:
        return None
    current, prior = _current_shares(summary, now), _current_shares(summary, before)
    return None if current is None or prior is None else current / prior - 1


def _current_shares(summary: PriceSummary, shares: ShareCount | None) -> Decimal | None:
    """Restate a share count for later splits, so it matches the latest price."""
    if shares is None:
        return None
    factor = summary.splits.share_factor(shares.as_of)
    return None if factor is None else shares.count * factor
