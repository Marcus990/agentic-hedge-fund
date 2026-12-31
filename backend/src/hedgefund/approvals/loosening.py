"""Decides whether a change of settings allows more risk than before."""

from collections.abc import Iterator, Mapping
from enum import StrEnum
from typing import Any

from pydantic import BaseModel


class LooserWhen(StrEnum):
    HIGHER = "higher"
    LOWER = "lower"
    ITEMS_REMOVED = "items_removed"


DIRECTIONS: Mapping[str, LooserWhen] = {
    "horizon_years": LooserWhen.HIGHER,  # a longer horizon allows more stock picks
    "excluded_symbols": LooserWhen.ITEMS_REMOVED,
    "excluded_sectors": LooserWhen.ITEMS_REMOVED,
    "limits.max_pick_sleeve": LooserWhen.HIGHER,
    "limits.max_position": LooserWhen.HIGHER,
    "limits.max_sector": LooserWhen.HIGHER,
    "limits.min_order_value": LooserWhen.LOWER,  # small orders lose more to fees
    "limits.warn_trades_per_week": LooserWhen.HIGHER,
    "limits.max_trades_per_week": LooserWhen.HIGHER,
    "limits.max_trades_per_year": LooserWhen.HIGHER,
    "limits.warn_sell_within_days": LooserWhen.LOWER,
}
"""Which way each setting gets looser. A setting missing here always counts as looser."""


def changed_fields(before: BaseModel, after: BaseModel) -> tuple[str, ...]:
    return tuple(name for name, _, _ in _changes(before, after))


def loosened_fields(
    before: BaseModel, after: BaseModel, directions: Mapping[str, LooserWhen] = DIRECTIONS
) -> tuple[str, ...]:
    return tuple(
        name
        for name, old, new in _changes(before, after)
        if _is_looser(directions.get(name), old, new)
    )


def _changes(
    before: BaseModel, after: BaseModel, prefix: str = ""
) -> Iterator[tuple[str, Any, Any]]:
    for name in type(after).model_fields:
        old, new = getattr(before, name), getattr(after, name)
        if isinstance(old, BaseModel) and isinstance(new, BaseModel):
            yield from _changes(old, new, f"{prefix}{name}.")
        elif old != new:
            yield f"{prefix}{name}", old, new


def _is_looser(direction: LooserWhen | None, old: Any, new: Any) -> bool:  # noqa: ANN401
    match direction:
        case LooserWhen.HIGHER:
            return bool(new > old)
        case LooserWhen.LOWER:
            return bool(new < old)
        case LooserWhen.ITEMS_REMOVED:
            return not old <= new
        case None:
            return True
