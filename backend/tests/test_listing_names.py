import pytest

from hedgefund.db.listings import Listing


@pytest.mark.parametrize(
    ("listed", "company"),
    [
        ("Valero Energy Corporation", "Valero Energy Corporation"),
        ("Sandisk Corporation Common Stock", "Sandisk Corporation"),
        ("Acme, Inc. Class A Common Stock", "Acme, Inc."),
        ("Acme Ltd. Ordinary Shares", "Acme Ltd."),
        ("Acme plc American Depositary Shares, each of one share", "Acme plc"),
        ("Acme AG American Depository Shares", "Acme AG"),
        ("Common Stock", "Common Stock"),
        ("World Class Foods Inc.", "World Class Foods Inc."),
    ],
)
def test_the_kind_of_share_is_not_part_of_the_name(listed: str, company: str) -> None:
    assert Listing(symbol="ACME", name=listed).company_name == company
