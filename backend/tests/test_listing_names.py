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


@pytest.mark.parametrize(
    ("listed", "is_common"),
    [
        ("Acme Inc. Class A Common Stock", True),
        ("Acme plc American Depositary Shares, each of one share", True),
        ("Acme LP Common Units representing limited partner interests", True),
        ("Preferred Bank", True),
        ("Acme Inc. Depositary Shares, 1/20th of a Share of Series A Preferred Stock", False),
        ("Acme Inc. Depositary Shares 6.75% Non-Cum Pfd Series B", False),
        ("Acme Inc. Senior Notes due 2051", False),
        ("Acme Inc. 7.50% Capital Securities", False),
    ],
)
def test_bonds_and_preferred_shares_are_told_apart(listed: str, is_common: bool) -> None:
    assert Listing(symbol="ACME", name=listed).is_common is is_common
