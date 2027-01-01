"""Citable facts for shortlisted symbols, derived from stored prices.

Only the shortlist gets facts. The raw bars stay in their own table.
"""

import hashlib
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal

from hedgefund.collectors.massive import final_at
from hedgefund.db.prices import PriceSummary
from hedgefund.domain.research import Fact


def price_facts(summaries: Iterable[PriceSummary], *, retrieved_at: datetime) -> tuple[Fact, ...]:
    """Describe each summary's price, liquidity and, when known, momentum.

    The text names the trading day, because agents may cite only dates that a fact
    states. The id covers the content, so a late split correction is a new fact.
    """
    facts: list[Fact] = []
    for summary in summaries:
        day = summary.as_of
        volume = summary.average_dollar_volume.quantize(Decimal(1))
        measures = [
            ("close", "USD", summary.close, f"closing price on {day}"),
            ("average_dollar_volume", "USD", volume, f"recent daily average, through {day}"),
        ]
        if summary.momentum is not None:
            momentum = summary.momentum.quantize(Decimal("0.000001"))
            text = f"price change over about a year, without the latest month, as of {day}"
            measures.append(("momentum_excluding_latest_month", "fraction", momentum, text))
        facts += (
            Fact(
                id=f"massive:{summary.symbol}:{metric}:{day}:{_digest(value, text)}",
                symbol=summary.symbol,
                source="massive",
                metric=metric,
                value=value,
                text=text,
                unit=unit,
                published_at=final_at(summary.as_of),
                retrieved_at=retrieved_at,
            )
            for metric, unit, value, text in measures
        )
    return tuple(facts)


def _digest(value: Decimal, text: str) -> str:
    return hashlib.sha256(f"{value:f}|{text}".encode()).hexdigest()[:16]
