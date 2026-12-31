"""Citable facts for shortlisted symbols, derived from stored prices.

Only the shortlist gets facts. The raw bars stay in their own table.
"""

from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal

from hedgefund.collectors.massive import final_at
from hedgefund.db.prices import PriceSummary
from hedgefund.domain.research import Fact


def price_facts(summaries: Iterable[PriceSummary], *, retrieved_at: datetime) -> tuple[Fact, ...]:
    """Describe each summary's price, liquidity and, when known, momentum.

    The value is part of the id. If a late split correction changes a result,
    the new figure becomes a new fact instead of conflicting with the old one.
    """
    facts: list[Fact] = []
    for summary in summaries:
        measures = [
            ("close", "USD", summary.close),
            ("average_dollar_volume", "USD", summary.average_dollar_volume.quantize(Decimal(1))),
        ]
        if summary.momentum is not None:
            momentum = summary.momentum.quantize(Decimal("0.000001"))
            measures.append(("momentum_excluding_latest_month", "fraction", momentum))
        facts += (
            Fact(
                id=f"massive:{summary.symbol}:{metric}:{summary.as_of}:{value:f}",
                symbol=summary.symbol,
                source="massive",
                metric=metric,
                value=value,
                unit=unit,
                published_at=final_at(summary.as_of),
                retrieved_at=retrieved_at,
            )
            for metric, unit, value in measures
        )
    return tuple(facts)
