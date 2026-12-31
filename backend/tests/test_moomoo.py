import ast
import re
import sys
from collections.abc import Collection
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import hedgefund
from hedgefund.broker.base import AccountDataError, AccountReader
from hedgefund.broker.market import SecurityProfile
from hedgefund.broker.moomoo import MoomooAccount, MoomooMarket, connect_moomoo
from hedgefund.domain.portfolio import AssetKind

ACCOUNT_NUMBER = 9876543210


class Table:
    """Stands in for the pandas table the SDK returns."""

    def __init__(self, *rows: dict[str, Any]) -> None:
        self._rows = rows

    def to_dict(self, orient: str) -> list[dict[str, Any]]:
        assert orient == "records"
        return list(self._rows)


TFSA = {
    "acc_id": ACCOUNT_NUMBER,
    "trd_env": "REAL",
    "acc_type": "TFSA",
    "security_firm": "FUTUCA",
    "acc_status": "ACTIVE",
}
OTHER_ACCOUNTS = (
    TFSA | {"acc_id": 1, "acc_type": "MARGIN"},
    TFSA | {"acc_id": 2, "trd_env": "SIMULATE"},
    TFSA | {"acc_id": 3, "acc_status": "DISABLED"},
    TFSA | {"acc_id": 4, "security_firm": "FUTUINC"},
)
POSITION = {
    "code": "US.ACME",
    "position_side": "LONG",
    "currency": "USD",
    "qty": 10.5,
    "average_cost": 9.1,
    "nominal_price": 10.1,
}


class FakeTrade:
    """Has only the read methods, so any other call fails the test."""

    def __init__(self) -> None:
        self.accounts: tuple[int, Any] = (0, Table(TFSA, *OTHER_ACCOUNTS))
        self.funds: tuple[int, Any] = (0, Table({"us_cash": 250.25, "cash": 999.0}))
        self.positions: tuple[int, Any] = (0, Table(POSITION, POSITION | {"code": "X", "qty": 0}))
        self.closed = False

    def get_acc_list(self) -> tuple[int, Any]:
        return self.accounts

    def accinfo_query(self, **query: Any) -> tuple[int, Any]:
        assert query == {
            "trd_env": "REAL",
            "acc_id": ACCOUNT_NUMBER,
            "refresh_cache": True,
            "currency": "USD",
        }
        return self.funds

    def position_list_query(self, **query: Any) -> tuple[int, Any]:
        assert query == {"trd_env": "REAL", "acc_id": ACCOUNT_NUMBER, "refresh_cache": True}
        return self.positions

    def close(self) -> None:
        self.closed = True


class FakeQuotes:
    def __init__(self, *rows: dict[str, Any]) -> None:
        self.rows = rows
        self.requests: list[list[str]] = []

    def get_market_snapshot(self, code_list: list[str]) -> tuple[int, Any]:
        self.requests.append(code_list)
        return 0, Table(*(row for row in self.rows if row["code"] in code_list))

    def get_stock_basicinfo(
        self, market: str, stock_type: str, code_list: list[str]
    ) -> tuple[int, Any]:
        assert market == "US"
        matches = (r for r in self.rows if r["code"] in code_list and r["stock_type"] == stock_type)
        return 0, Table(*matches)


class FakeDirectory:
    kind: AssetKind | None = AssetKind.STOCK

    def profiles(self, symbols: Collection[str]) -> dict[str, SecurityProfile]:
        return {s: SecurityProfile(symbol=s, kind=self.kind, sector="Energy") for s in symbols}


@pytest.fixture
def trade() -> FakeTrade:
    return FakeTrade()


@pytest.fixture
def account(trade: FakeTrade, now: datetime) -> AccountReader:
    return MoomooAccount(trade, FakeDirectory(), SimpleNamespace(now=lambda: now))


def test_snapshot_reads_only_the_tfsa(account: AccountReader, now: datetime) -> None:
    snapshot = account.snapshot()
    assert (snapshot.as_of, snapshot.cash) == (now, Decimal("250.25"))
    (holding,) = snapshot.holdings
    assert (holding.symbol, holding.quantity) == ("ACME", Decimal("10.5"))
    assert (holding.average_cost, holding.market_price) == (Decimal("9.1"), Decimal("10.1"))
    assert (holding.sector, holding.opened_at) == ("Energy", None)


def test_empty_account(account: AccountReader, trade: FakeTrade) -> None:
    trade.positions = (0, Table())
    assert account.snapshot().holdings == ()


@pytest.mark.parametrize(
    ("field", "reply"),
    [
        ("accounts", (0, Table(*OTHER_ACCOUNTS))),
        ("accounts", (0, Table(TFSA, TFSA))),
        ("funds", (0, Table())),
        ("funds", (0, Table({"us_cash": "N/A"}))),
        ("funds", (0, Table({"us_cash": -5.0}))),
        ("positions", (0, Table(POSITION, POSITION))),
        ("positions", (0, Table(POSITION | {"position_side": "SHORT"}))),
        ("positions", (0, Table(POSITION | {"currency": "CAD"}))),
        ("positions", (0, Table(POSITION | {"code": "CA.ACME"}))),
        ("positions", (0, Table(POSITION | {"code": "US.ACME260116C00100000"}))),
        ("positions", (0, Table(POSITION | {"nominal_price": float("nan")}))),
        ("positions", (0, Table(POSITION | {"average_cost": "N/A"}))),
        ("accounts", (-1, f"account {ACCOUNT_NUMBER} failed")),
        ("funds", (-1, f"account {ACCOUNT_NUMBER} failed")),
        ("positions", (-1, f"account {ACCOUNT_NUMBER} failed")),
    ],
)
def test_unusable_data_fails_without_revealing_the_account(
    account: AccountReader, trade: FakeTrade, field: str, reply: tuple[int, Any]
) -> None:
    setattr(trade, field, reply)
    with pytest.raises(AccountDataError) as caught:
        account.snapshot()
    assert str(ACCOUNT_NUMBER) not in str(caught.value)


def test_unknown_security_type_fails(trade: FakeTrade, now: datetime) -> None:
    directory = FakeDirectory()
    directory.kind = None
    account = MoomooAccount(trade, directory, SimpleNamespace(now=lambda: now))
    with pytest.raises(AccountDataError, match="security type"):
        account.snapshot()


def quote_row(code: str, **changes: Any) -> dict[str, Any]:
    row = {"code": code, "last_price": 10.1, "update_time": "2026-01-05 09:30:00"}
    return row | {"suspension": False} | changes


def test_quotes_use_new_york_time() -> None:
    fake = FakeQuotes(
        quote_row("US.ACM.B"),
        quote_row("US.SUMR", update_time="2026-07-06 09:30:00.250"),
        quote_row("US.HALT", suspension=True),
        quote_row("US.ZERO", last_price=0.0),
        quote_row("US.NONE", last_price="N/A"),
    )
    quotes = MoomooMarket(fake).quotes(["ACM-B", "SUMR", "HALT", "ZERO", "NONE", "GONE"])
    assert set(quotes) == {"ACM-B", "SUMR"}
    assert quotes["ACM-B"].price == Decimal("10.1")
    assert quotes["ACM-B"].as_of == datetime(2026, 1, 5, 14, 30, tzinfo=UTC)
    assert quotes["SUMR"].as_of == datetime(2026, 7, 6, 13, 30, 0, 250_000, tzinfo=UTC)


def test_quotes_are_requested_in_batches() -> None:
    fake = FakeQuotes()
    MoomooMarket(fake).quotes([f"A{n}" for n in range(401)])
    assert [len(codes) for codes in fake.requests] == [400, 1]


def test_invalid_quote_time_fails() -> None:
    with pytest.raises(AccountDataError, match="time"):
        MoomooMarket(FakeQuotes(quote_row("US.ACME", update_time="N/A"))).quotes(["ACME"])


@pytest.mark.parametrize(
    ("stock_type", "exchange", "delisting", "kind", "listed"),
    [
        ("STOCK", "US_NYSE", False, AssetKind.STOCK, True),
        ("ETF", "US_AMEX", False, AssetKind.ETF, True),
        ("STOCK", "US_PINK", False, AssetKind.STOCK, False),
        ("STOCK", "US_NASDAQ", True, AssetKind.STOCK, False),
        ("STOCK", "N/A", False, AssetKind.STOCK, None),
    ],
)
def test_profiles(
    stock_type: str, exchange: str, delisting: bool, kind: AssetKind, listed: bool | None
) -> None:
    row = {
        "code": "US.ACME",
        "stock_type": stock_type,
        "exchange_type": exchange,
        "delisting": delisting,
    }
    market = MoomooMarket(FakeQuotes(row))
    expected = SecurityProfile(symbol="ACME", kind=kind, us_listed=listed)
    assert market.profiles(["ACME", "GONE"]) == {"ACME": expected}
    assert market.profiles([]) == {}


def test_connection_is_lazy_and_always_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    trade, quote = FakeTrade(), FakeTrade()
    sdk = SimpleNamespace(
        TrdMarket=SimpleNamespace(US="US"),
        SecurityFirm=SimpleNamespace(FUTUCA="FUTUCA"),
        OpenSecTradeContext=lambda **_: trade,
        OpenQuoteContext=lambda **_: quote,
    )
    monkeypatch.setitem(sys.modules, "moomoo", sdk)
    with pytest.raises(RuntimeError), connect_moomoo() as contexts:
        assert contexts == (trade, quote)
        raise RuntimeError
    assert trade.closed
    assert quote.closed


def test_missing_sdk_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "moomoo", None)
    with pytest.raises(AccountDataError, match="not installed"), connect_moomoo():
        pass


SOURCE = Path(hedgefund.__file__).parent
FORBIDDEN = re.compile(r"(place|modify|cancel|change)\w*order|unlock", re.IGNORECASE)


def names_and_strings(tree: ast.AST) -> set[str]:
    """Identifiers and string values, without docstrings."""
    nodes = list(ast.walk(tree))
    docstrings = {id(node.value) for node in nodes if isinstance(node, ast.Expr)}
    found: set[str] = set()
    for node in nodes:
        if id(node) in docstrings:
            continue
        match node:
            case ast.Attribute(attr=name) | ast.Name(id=name) | ast.FunctionDef(name=name):
                found.add(name)
            case ast.alias(name=name) | ast.keyword(arg=str(name)):
                found.add(name)
            case ast.Constant(value=str(text)):
                found.add(text)
    return found


def test_scan_catches_every_way_to_name_a_call() -> None:
    for code in ("c.place_order()", "getattr(c, 'unlock_trade')", "from m import modify_order"):
        assert any(FORBIDDEN.search(name) for name in names_and_strings(ast.parse(code)))


def test_source_has_no_order_or_unlock_calls() -> None:
    for path in SOURCE.rglob("*.py"):
        names = names_and_strings(ast.parse(path.read_text(encoding="utf-8")))
        assert not {name for name in names if FORBIDDEN.search(name)}, path


def test_connector_cannot_log_or_reach_methods_dynamically() -> None:
    tree = ast.parse((SOURCE / "broker" / "moomoo.py").read_text(encoding="utf-8"))
    forbidden = {"logging", "print", "getattr", "eval", "exec", "submit"}
    assert not names_and_strings(tree) & forbidden
