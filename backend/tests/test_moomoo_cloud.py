import logging
import sqlite3
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest

from hedgefund.broker.base import AccountDataError
from hedgefund.broker.market import SecurityProfile
from hedgefund.broker.moomoo_cloud import (
    MoomooQuotes,
    MoomooReader,
    MoomooTransport,
    moomoo_limiter,
)
from hedgefund.broker.moomoo_orders import MoomooOrderBook, Progress
from hedgefund.broker.moomoo_session import TRADING, NotConnectedError, SessionKeeper, SessionStore
from hedgefund.broker.receipts import other_kind
from hedgefund.config import Settings
from hedgefund.domain.portfolio import AssetKind, OrderSide, OtherKind
from hedgefund.pipeline.moomoo import MoomooConnection
from moomoo_support import (
    ACCOUNT_NUMBER,
    ACCOUNT_ROW,
    FUNDS,
    POSITION,
    FakeMoomoo,
    FakeOrderBook,
    Owner,
    SetClock,
    funds_in,
    no_waiting,
    ok,
)


class Directory:
    def profiles(self, symbols: Collection[str]) -> dict[str, SecurityProfile]:
        known = {
            "ACME": SecurityProfile(
                symbol="ACME", name="Acme Tools Inc.", kind=AssetKind.STOCK, sector="Tools"
            ),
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


CDR = {"currency": "CAD", "code": "CA.ACME", "stock_name": "Acme CDR (CAD Hedged)"}


def test_a_cdr_counts_as_the_us_company_behind_it(reader: MoomooReader, moomoo: FakeMoomoo) -> None:
    other_company = CDR | {"stock_name": "Ace Mining CDR (CAD Hedged)"}
    unlisted = CDR | {"code": "CA.BRK", "stock_name": "Brook CDR"}
    odd = CDR | {"code": "CA.not a symbol"}
    rows = [POSITION | change for change in (CDR, other_company, unlisted, odd)]
    for row, tracks in zip(rows, ("ACME", None, None, None), strict=True):
        moomoo.set("/positions", ok([row]))
        moomoo.set("/funds", funds_in({"USD": "800", "CAD": "1000"}))
        account = reader.snapshot(ACCOUNT_NUMBER)
        (other,) = account.other_holdings
        assert (other.kind, other.tracks) == (OtherKind.CDR, tracks)
        assert other.sector == ("Tools" if tracks else None)
        (stake,) = account.stakes
        assert (stake.symbol, stake.market_value) == (tracks, 400)
        assert account.total_value == Decimal("1200.50"), "it never makes an order larger"
        assert not account.has_unvalued_stake


def test_a_cdr_without_an_exchange_rate_is_marked(reader: MoomooReader, moomoo: FakeMoomoo) -> None:
    moomoo.set("/positions", ok([POSITION | CDR]))
    for totals in ({"USD": "800"}, {"USD": "800", "CAD": "0"}):
        moomoo.set("/funds", funds_in(totals))
        account = reader.snapshot(ACCOUNT_NUMBER)
        assert account.other_holdings[0].us_dollars_per_unit is None
        assert account.stakes == ()
        assert account.has_unvalued_stake


@pytest.mark.parametrize(
    ("code", "name", "security_type", "kind"),
    [
        ("CA.ACME", "Acme CDR (CAD Hedged)", "STOCK", OtherKind.CDR),
        ("CA.ZGLD", "BMO ASSET MANAGEMENT INC GOLD BULLION ETF", "STOCK", OtherKind.FUND),
        ("CA.MMF", "Cash", "FUND", OtherKind.FUND),
        ("CA.DOL", "Dollarama", "STOCK", OtherKind.STOCK),
        ("US.ACME270115C50000", "Acme", "OPTION", OtherKind.OTHER),
    ],
)
def test_names_the_kind_of_each_other_holding(
    code: str, name: str, security_type: str, kind: OtherKind
) -> None:
    assert other_kind(code, name, security_type) is kind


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


def test_reads_what_is_free_to_spend_and_to_sell(reader: MoomooReader, moomoo: FakeMoomoo) -> None:
    before = reader.snapshot(ACCOUNT_NUMBER)
    assert (before.spendable, before.holdings[0].sellable) == (before.cash, 10)
    moomoo.set("/funds", ok(FUNDS | {"us_net_cash_power": "-3"}))
    moomoo.set("/positions", ok([POSITION | {"can_sell_qty": "4"}]))
    after = reader.snapshot(ACCOUNT_NUMBER)
    assert (after.spendable, after.holdings[0].sellable) == (0, 4)


PRICE = {"code": "US.BRK.B", "last_price": 412.35, "update_time": 1767621500000}


def quotes_from(
    connection: MoomooConnection, moomoo: FakeMoomoo, body: object, clock: SetClock
) -> MoomooQuotes:
    moomoo.answers["/api/v1.0/quote/snapshot"] = lambda _: httpx.Response(200, json=body)
    return MoomooQuotes(connection._transport, clock)


def test_reads_current_prices(
    connection: MoomooConnection, moomoo: FakeMoomoo, now: datetime
) -> None:
    rows = [
        PRICE,
        PRICE | {"code": "US.HALT", "suspension": True},
        PRICE | {"code": "US.NONE", "last_price": 0},
        PRICE | {"code": "US.OLD", "update_time": 0},
        PRICE | {"code": "US.ELSE"},
        PRICE | {"code": "US.SOON", "update_time": 9999999999999},
    ]
    body = {"ret_code": 0, "data": {"snapshot_list": rows}}
    quotes = quotes_from(connection, moomoo, body, SetClock(now))
    found = quotes.quotes(["BRK-B", "HALT", "NONE", "OLD", "SOON"])
    assert set(found) == {"BRK-B", "SOON"}
    assert found["BRK-B"].price == Decimal("412.35")
    assert found["BRK-B"].as_of == datetime(2026, 1, 5, 13, 58, 20, tzinfo=UTC)
    assert found["SOON"].as_of == now  # moomoo's clock may run ahead
    assert quotes.quotes([]) == {}


@pytest.mark.parametrize(
    ("body", "reason"), [({"ret_code": -11}, "busy"), ({"s": "error"}, "no prices")]
)
def test_missing_prices_are_an_error(
    connection: MoomooConnection, moomoo: FakeMoomoo, now: datetime, body: object, reason: str
) -> None:
    with pytest.raises(AccountDataError, match=reason):
        quotes_from(connection, moomoo, body, SetClock(now)).quotes(["ACME"])


def test_an_unknown_symbol_has_no_price(
    connection: MoomooConnection, moomoo: FakeMoomoo, now: datetime
) -> None:
    assert quotes_from(connection, moomoo, {"ret_code": 1}, SetClock(now)).quotes(["ACME"]) == {}


def test_knows_whether_orders_are_allowed(
    connection: MoomooConnection, moomoo: FakeMoomoo, tmp_path: Path
) -> None:
    assert not connection.allows_orders()
    moomoo.scope += " trade:write"
    owner = Owner()
    connection.sign_in(owner.show, owner.answer, TRADING)
    assert connection.allows_orders()
    (tmp_path / "moomoo.json").write_text("damaged")
    assert not connection.allows_orders()


def test_reads_every_order_of_a_year(
    connection: MoomooConnection, moomoo: FakeMoomoo, now: datetime
) -> None:
    book = FakeOrderBook(moomoo)
    ticket_id = UUID(int=7)
    base = {"side": "BUY", "updated_time": 1767621600000000, "order_status": "FILLED_ALL"}
    book.rows = [
        base
        | {
            "order_id": "1",
            "code": "US.ACME",
            "remark": f"paper-fund {ticket_id}",
            "dealt_qty": "3",
            "dealt_avg_price": "41.5",
        },
        base | {"order_id": "2", "code": "US.ACME", "side": "SELL", "remark": "paper-fund mine"},
        base | {"order_id": "3", "code": "US.ACME", "order_status": "NEW_STATUS"},
    ]
    found = MoomooOrderBook(connection._transport, ACCOUNT_NUMBER, SetClock(now)).orders(
        now - timedelta(days=366)
    )
    assert [order.number for order in found] == ["1", "2", "3"]
    first, second, third = found
    assert (first.ticket_id, first.filled_quantity, first.average_price) == (
        ticket_id,
        3,
        Decimal("41.5"),
    )
    assert (first.progress, first.filled_at) == (Progress.FILLED, now)
    assert (second.ticket_id, second.side, second.average_price) == (None, OrderSide.SELL, None)
    assert (third.ticket_id, third.progress) == (None, Progress.WORKING)
    spans = [
        (int(request.url.params["end"]) - int(request.url.params["start"])) / 86_400_000_000
        for request in moomoo.requests
        if request.url.path.endswith("/orders_history")
    ]
    assert max(spans) <= 90
    assert sum(spans) == 366 * 3  # one page for each of the three orders
