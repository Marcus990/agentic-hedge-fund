"""What the rules and brokers need to know about a security right now."""

from datetime import datetime, timedelta

from hedgefund.domain.base import DomainModel, NonEmptyStr, Price, Symbol, UtcDatetime
from hedgefund.domain.portfolio import AssetKind


class Quote(DomainModel):
    symbol: Symbol
    price: Price
    as_of: UtcDatetime

    def is_fresh(self, now: datetime, max_age: timedelta) -> bool:
        """False for old prices and for prices dated in the future."""
        return timedelta(0) <= now - self.as_of <= max_age


class SecurityProfile(DomainModel):
    """What kind of security this is. `None` means unknown, never "fine"."""

    symbol: Symbol
    name: NonEmptyStr | None = None
    kind: AssetKind | None = None
    us_listed: bool | None = None
    sector: NonEmptyStr | None = None
