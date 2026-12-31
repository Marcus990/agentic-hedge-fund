from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from hedgefund.collectors.trends.products import MIN_CONFIDENCE, Product, ProductMap, load_products

START, END = date(2026, 1, 1), date(2026, 12, 31)


def make_product(**changes: object) -> Product:
    values: dict[str, object] = {
        "name": "Acme Game",
        "company": "Acme Corp",
        "symbol": "ACME",
        "confidence": Decimal("0.9"),
        "valid_from": START,
        "valid_to": END,
        "references": ("https://example.com/acme",),
        "tracked": ({"source": "steam", "item": "10"},),
    }
    return Product.model_validate(values | changes)


@pytest.mark.parametrize(
    ("day", "found"),
    [
        (date(2025, 12, 31), False),
        (START, True),
        (END, True),
        (date(2027, 1, 1), False),
    ],
)
def test_links_apply_only_while_valid(day: date, found: bool) -> None:
    product = ProductMap([make_product()]).find("steam", "10", on=day)
    assert (product is not None) is found


def test_unmapped_items_name_no_company() -> None:
    products = ProductMap([make_product()])
    assert products.find("steam", "11", on=START) is None
    assert products.find("wikipedia", "10", on=START) is None


@pytest.mark.parametrize(("confidence", "found"), [("0.79", False), ("0.8", True)])
def test_low_confidence_names_no_company(confidence: str, found: bool) -> None:
    products = ProductMap([make_product(confidence=confidence)])
    assert (products.find("steam", "10", on=START) is not None) is found


def test_a_sold_product_moves_to_its_new_owner() -> None:
    sold_on = date(2026, 6, 1)
    old = make_product(valid_to=date(2026, 5, 31))
    new = make_product(symbol="NEWCO", valid_from=sold_on)
    products = ProductMap([new, old])
    before = products.find("steam", "10", on=date(2026, 5, 31))
    after = products.find("steam", "10", on=sold_on)
    assert before is not None
    assert after is not None
    assert (before.symbol, after.symbol) == ("ACME", "NEWCO")


def test_two_owners_on_one_day_are_rejected() -> None:
    with pytest.raises(ValueError, match="two owners"):
        ProductMap([make_product(), make_product(symbol="NEWCO", valid_from=END)])


def test_uncertain_products_are_still_collected() -> None:
    uncertain = make_product(confidence="0.1", tracked=({"source": "steam", "item": "9"},))
    products = ProductMap([make_product(), uncertain])
    assert products.items("steam") == ("10", "9")
    assert products.items("wikipedia") == ()


@pytest.mark.parametrize(
    "changes",
    [
        {"references": ()},
        {"references": ("http://example.com",)},
        {"tracked": ()},
        {"valid_to": date(2025, 12, 31)},
        {"confidence": "1.1"},
        {"symbol": "acme"},
    ],
)
def test_incomplete_links_are_rejected(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_product(**changes)


def test_the_reviewed_file_is_usable() -> None:
    products = load_products()
    sources = ("apple_charts", "steam", "wikipedia")
    assert all(products.items(source) for source in sources)
    reviewed_on = date(2026, 12, 31)
    for source in sources:
        for item in products.items(source):
            product = products.find(source, item, on=reviewed_on)
            assert product is not None
            assert product.confidence >= MIN_CONFIDENCE
