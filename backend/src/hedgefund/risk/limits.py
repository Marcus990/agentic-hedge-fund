"""How a time horizon tightens the configured limits. It can never loosen them."""

from decimal import Decimal

from hedgefund.domain.portfolio import Preferences

_SHORT_HORIZON_YEARS = 3
_MEDIUM_HORIZON_YEARS = 5
_MEDIUM_HORIZON_CAP = Decimal("0.10")
_ABSOLUTE_CAP = Decimal("0.20")


def pick_sleeve_limit(preferences: Preferences) -> Decimal:
    """Largest share of the account that individual picks may reach."""
    if preferences.horizon_years < _SHORT_HORIZON_YEARS:
        cap = Decimal(0)
    elif preferences.horizon_years <= _MEDIUM_HORIZON_YEARS:
        cap = _MEDIUM_HORIZON_CAP
    else:
        cap = _ABSOLUTE_CAP
    return min(preferences.limits.max_pick_sleeve, cap)


def position_limit(preferences: Preferences) -> Decimal:
    """Largest share for one position, which can never exceed the whole sleeve."""
    return min(preferences.limits.max_position, pick_sleeve_limit(preferences))
