"""Links products to listed companies, using reviewed data rather than guesses.

The links live in `products.toml`, so every change goes through code review.
Each one names its public sources and expires, which forces a fresh check
because products get sold and companies get acquired or delisted.
"""

import tomllib
from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from importlib.resources import files
from itertools import pairwise
from typing import Annotated, Self

from pydantic import Field, StringConstraints, TypeAdapter, model_validator

from hedgefund.domain.base import DomainModel, Fraction, NonEmptyStr, Symbol

MIN_CONFIDENCE = Decimal("0.8")


class TrackedItem(DomainModel):
    """One product as one trend source knows it."""

    source: NonEmptyStr
    item: NonEmptyStr


class Product(DomainModel):
    """`valid_from` and `valid_to` are the first and last days the link may be used."""

    name: NonEmptyStr
    company: NonEmptyStr
    symbol: Symbol
    confidence: Fraction
    valid_from: date
    valid_to: date
    references: Annotated[
        tuple[Annotated[str, StringConstraints(pattern=r"^https://\S+$")], ...],
        Field(min_length=1),
    ]
    tracked: Annotated[tuple[TrackedItem, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _dates_are_ordered(self) -> Self:
        if self.valid_to < self.valid_from:
            raise ValueError("valid_to must not precede valid_from")
        return self


class ProductMap:
    def __init__(self, products: Iterable[Product]) -> None:
        by_item: defaultdict[TrackedItem, list[Product]] = defaultdict(list)
        for product in products:
            for tracked in product.tracked:
                by_item[tracked].append(product)
        for tracked, owners in by_item.items():
            owners.sort(key=lambda owner: owner.valid_from)
            if any(later.valid_from <= earlier.valid_to for earlier, later in pairwise(owners)):
                raise ValueError(f"{tracked.source}:{tracked.item} has two owners on one day")
        self._by_item = dict(by_item)

    def find(
        self, source: str, item: str, *, on: date, min_confidence: Decimal = MIN_CONFIDENCE
    ) -> Product | None:
        """The product's reviewed link on that day.

        None means unmapped, expired or not confident enough. Callers must then
        name no stock at all.
        """
        for product in self._by_item.get(TrackedItem(source=source, item=item), ()):
            if product.valid_from <= on <= product.valid_to:
                return product if product.confidence >= min_confidence else None
        return None

    def items(self, source: str) -> tuple[str, ...]:
        """Everything to collect from a source.

        Expired and uncertain products stay, because a gap in their history
        could never be filled once the link is reviewed again.
        """
        return tuple(sorted(t.item for t in self._by_item if t.source == source))


def load_products() -> ProductMap:
    content = (files("hedgefund.collectors.trends") / "products.toml").read_text("utf-8")
    products = TypeAdapter(tuple[Product, ...]).validate_python(tomllib.loads(content)["products"])
    return ProductMap(products)
