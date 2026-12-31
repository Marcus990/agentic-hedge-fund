"""Trading costs, estimated the same way by risk rules, paper fills and scoring."""

from decimal import ROUND_HALF_UP, Decimal

from hedgefund.domain.base import DomainModel, Money

_CENT = Decimal("0.01")


class FeeSchedule(DomainModel):
    """Per-share fees with minimums, charged on every buy and every sell.

    The defaults approximate moomoo Canada's US stock pricing in US dollars.
    Small regulatory fees on sells and currency conversion are not modelled, so
    real costs can be slightly higher.
    """

    commission_per_share: Money = Decimal("0.0049")
    commission_minimum: Money = Decimal("0.99")
    platform_per_share: Money = Decimal("0.005")
    platform_minimum: Money = Decimal("1.00")

    def fee(self, quantity: int) -> Decimal:
        """Cost of one order, never lower for a larger quantity."""
        if quantity < 1:
            raise ValueError("an order needs at least one share")
        commission = max(self.commission_per_share * quantity, self.commission_minimum)
        platform = max(self.platform_per_share * quantity, self.platform_minimum)
        return sum(
            (part.quantize(_CENT, rounding=ROUND_HALF_UP) for part in (commission, platform)),
            Decimal(0),
        )
