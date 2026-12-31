"""Synthetic inputs shared by the screener tests."""

from datetime import UTC, date, datetime
from decimal import Decimal

from hedgefund.db.prices import PriceSummary, Split, SplitHistory
from hedgefund.screener.models import Fundamentals, ShareCount

PRICE_DAY = date(2025, 12, 31)
KNOWN_BY = datetime(2026, 1, 2, 14, tzinfo=UTC)
HISTORY_START = date(2024, 1, 2)


def make_summary(
    symbol: str = "ACME",
    *,
    close: str = "20",
    volume: str = "50000000",
    momentum: str | None = "0.1",
    as_of: date = PRICE_DAY,
    splits: tuple[Split, ...] = (),
) -> PriceSummary:
    return PriceSummary(
        symbol=symbol,
        as_of=as_of,
        close=Decimal(close),
        average_dollar_volume=Decimal(volume),
        momentum=None if momentum is None else Decimal(momentum),
        splits=SplitHistory(HISTORY_START, as_of, splits),
    )


def make_fundamentals(symbol: str = "ACME", **changes: object) -> Fundamentals:
    values: dict[str, object] = {
        "symbol": symbol,
        "period_end": date(2025, 9, 30),
        "published_at": datetime(2025, 11, 1, tzinfo=UTC),
        "operating_income": Decimal(200),
        "net_income": Decimal(100),
        "total_assets": Decimal(1000),
        "total_debt": Decimal(300),
        "shares": ShareCount(count=Decimal(100), as_of=date(2025, 9, 30)),
        "prior_shares": ShareCount(count=Decimal(100), as_of=date(2024, 9, 30)),
    }
    return Fundamentals.model_validate(values | changes)
