import logging
import sqlite3
from collections.abc import Collection
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest

from hedgefund.broker.base import AccountDataError
from hedgefund.broker.market import SecurityProfile
from hedgefund.broker.moomoo_cloud import MoomooReader, MoomooTransport, moomoo_limiter
from hedgefund.broker.moomoo_session import NotConnectedError, SessionKeeper, SessionStore
from hedgefund.config import Settings
from hedgefund.domain.portfolio import AssetKind
from hedgefund.pipeline.moomoo import MoomooConnection
from moomoo_support import (
    ACCOUNT_NUMBER,
    ACCOUNT_ROW,
    FUNDS,
    POSITION,
    FakeMoomoo,
    Owner,
    SetClock,
    no_waiting,
    ok,
)


class Directory:
    def profiles(self, symbols: Collection[str]) -> dict[str, SecurityProfile]:
        known = {
            "ACME": SecurityProfile(symbol="ACME", kind=AssetKind.STOCK, sector="Tools"),
            "VOO": SecurityProfile(symbol="VOO", kind=AssetKind.ETF),
        }
        return {symbol: known[symbol] for symbol in symbols if symbol in known}


@pytest.fixture
def moomoo() -> FakeMoomoo:
    return FakeMoomoo()


@pytest.fixture
def connection(moomoo: FakeMoomoo, now: datetime, tmp_path: Path) -> MoomooConnection:
    settings = Settings(_env_file=None, moomoo_session_path=tmp_path / "moomoo.json")
    made = MoomooConnection(
        settings, SetClock(now), transport=moomoo.transport, limiter=no_waiting()
    )
    owner = Owner()
    made.sign_in(owner.show, owner.answer)
    return made


@pytest.fixture
def reader(
    connection: MoomooConnection, moomoo: FakeMoomoo, now: datetime, tmp_path: Path
) -> MoomooReader:
    assert connection.accounts()
    http = httpx.Client(transport=moomoo.transport)
    clock = SetClock(now)
    keeper = SessionKeeper(http, clock, SessionStore(tmp_path / "moomoo.json"))
    return MoomooReader(MoomooTransport(http, keeper, no_waiting()), Directory(), clock)


def test_stays_below_the_rate_limit_of_moomoo() -> None:
    waits: list[float] = []
    limiter = moomoo_limiter(monotonic=lambda: 0.0, sleep=waits.append)
    for _ in range(101):
        limiter.wait()
    assert waits[-1] > 60


def test_lists_only_canadian_accounts_for_us_stocks(
    reader: MoomooReader, moomoo: FakeMoomoo
) -> None:
    others = [
        ACCOUNT_ROW | {"account_id_str": "1", "security_firm": "FUTUINC"},
        ACCOUNT_ROW | {"account_id_str": "2", "enable_market": None},
        ACCOUNT_ROW | {"account_id_str": "3", "acc_type": "margin", "display_name": ""},
    ]
    moomoo.set("/authorized_trd_accs", ok({"accounts": [ACCOUNT_ROW, *others]}))
    cash, margin = reader.accounts()
    assert (cash.name, cash.is_cash, cash.ending) == ("My account", True, "6543")
    assert (margin.name, margin.is_cash) == ("moomoo account", False)
    assert ACCOUNT_NUMBER not in repr(cash)


def test_reads_cash_and_holdings_in_us_dollars(
    reader: MoomooReader, moomoo: FakeMoomoo, now: datetime
) -> None:
    fund = POSITION | {"code": "US.VOO", "open_time": None}
    unknown = POSITION | {"code": "US.NEW"}
    sold = POSITION | {"code": "US.SOLD", "qty": "0"}
    moomoo.set("/positions", ok([POSITION, fund, unknown, sold]))
    account = reader.snapshot(ACCOUNT_NUMBER)
    assert (account.as_of, account.cash) == (now, Decimal("1200.50"))
    assert account.reported_total == Decimal("2500.25")
    acme, new, voo = account.holdings
    assert (acme.symbol, acme.quantity, acme.average_cost) == ("ACME", 10, 40)
    assert (acme.market_price, acme.sector) == (50, "Tools")
    assert acme.opened_at == datetime.fromtimestamp(1767366000, UTC)
    assert (new.kind, new.sector) == (AssetKind.STOCK, None)
    assert (voo.kind, voo.opened_at) == (AssetKind.ETF, None)
    assert account.other_holdings == ()


@pytest.mark.parametrize(
    "change",
    [
        {"currency": "CAD", "code": "CA.SHOP"},
        {"position_side": "SHORT", "qty": "-10"},
        {"security_type": "OPTION", "code": "US.ACME270115C50000"},
        {"cost_price_valid": False},
        {"cost_price": ""},
        {"nominal_price": "N/A"},
        {"code": "US.not a symbol"},
    ],
)
def test_what_the_rules_cannot_judge_is_shown_apart(
    reader: MoomooReader, moomoo: FakeMoomoo, change: dict[str, Any]
) -> None:
    moomoo.set("/positions", ok([POSITION | change]))
    account = reader.snapshot(ACCOUNT_NUMBER)
    assert account.holdings == ()
    (other,) = account.other_holdings
    assert (other.name, other.market_value) == ("Acme", 500)
    assert account.total_value == Decimal("1200.50")


def test_an_empty_account_is_not_an_error(reader: MoomooReader, moomoo: FakeMoomoo) -> None:
    moomoo.set("/positions", ok([]))
    assert reader.snapshot(ACCOUNT_NUMBER).holdings == ()


@pytest.mark.parametrize(
    ("ending", "data"),
    [
        ("/funds", FUNDS | {"currency": "CAD"}),
        ("/funds", FUNDS | {"us_cash": "-5"}),
        ("/funds", FUNDS | {"us_cash": "NaN"}),
        ("/funds", {}),
        ("/positions", [POSITION, POSITION]),
        ("/positions", [POSITION | {"qty": "many"}]),
        ("/positions", None),
    ],
)
def test_a_wrong_answer_never_becomes_a_balance(
    reader: MoomooReader, moomoo: FakeMoomoo, ending: str, data: object
) -> None:
    moomoo.set(ending, ok(data))
    with pytest.raises(AccountDataError) as failure:
        reader.snapshot(ACCOUNT_NUMBER)
    assert failure.value.__cause__ is None


def fail(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectTimeout("slow", request=request)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (lambda _: httpx.Response(200, json={"ret_code": -11}), "busy"),
        (lambda _: httpx.Response(200, text="<html>"), "unknown form"),
        (lambda _: httpx.Response(502), "HTTP 502"),
        (fail, "ConnectTimeout"),
    ],
)
def test_explains_a_failure(
    reader: MoomooReader, moomoo: FakeMoomoo, answer: Any, reason: str
) -> None:
    moomoo.set("/funds", answer)
    with pytest.raises(AccountDataError, match=reason):
        reader.snapshot(ACCOUNT_NUMBER)


def test_account_numbers_stay_out_of_errors_and_logs(
    reader: MoomooReader, moomoo: FakeMoomoo, caplog: pytest.LogCaptureFixture
) -> None:
    refusal = {"s": "error", "errcode": 5, "errmsg": f"no access to {ACCOUNT_NUMBER}"}
    moomoo.set("/positions", lambda _: httpx.Response(200, json=refusal))
    with caplog.at_level(logging.INFO), pytest.raises(AccountDataError) as failure:
        reader.snapshot(ACCOUNT_NUMBER)
    assert str(failure.value) == "moomoo refused: no access to [number]"
    assert "accounts/[number]/positions" in caplog.text
    assert ACCOUNT_NUMBER not in caplog.text


def test_a_rejected_token_is_renewed_once(reader: MoomooReader, moomoo: FakeMoomoo) -> None:
    def only_new(request: httpx.Request) -> httpx.Response:
        if request.headers["Authorization"] != "Bearer access-2":
            return httpx.Response(401)
        return ok(FUNDS)(request)

    moomoo.set("/funds", only_new)
    assert reader.snapshot(ACCOUNT_NUMBER).cash == Decimal("1200.50")
    moomoo.set("/funds", lambda _: httpx.Response(401))
    with pytest.raises(NotConnectedError, match="again"):
        reader.snapshot(ACCOUNT_NUMBER)
    assert moomoo.count("/funds") == 4


def test_the_connection_reads_with_the_stored_security_details(
    connection: MoomooConnection, database: sqlite3.Connection
) -> None:
    account = connection.reader(database).snapshot(ACCOUNT_NUMBER)
    assert [holding.symbol for holding in account.holdings] == ["ACME"]
