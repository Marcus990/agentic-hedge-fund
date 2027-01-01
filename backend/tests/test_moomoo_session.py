import base64
import hashlib
import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from hedgefund.broker.base import AccountDataError
from hedgefund.broker.moomoo_session import (
    TRADING,
    NotConnectedError,
    Scope,
    SessionKeeper,
    SessionStore,
    SignIn,
    SignInError,
    receive_callback,
)
from moomoo_support import READ_SCOPES, FakeMoomoo, Owner, SetClock


@pytest.fixture
def clock(now: datetime) -> SetClock:
    return SetClock(now)


@pytest.fixture
def store(tmp_path: Path) -> SessionStore:
    return SessionStore(tmp_path / "private" / "moomoo.json")


@pytest.fixture
def moomoo() -> FakeMoomoo:
    return FakeMoomoo()


@pytest.fixture
def http(moomoo: FakeMoomoo) -> httpx.Client:
    return httpx.Client(transport=moomoo.transport)


def sign_in(http: httpx.Client, clock: SetClock, store: SessionStore, owner: Owner) -> None:
    SignIn(http, clock, store).connect(owner.show, owner.answer)


def test_signing_in_proves_that_this_computer_asked(
    http: httpx.Client, clock: SetClock, store: SessionStore, moomoo: FakeMoomoo
) -> None:
    owner = Owner()
    sign_in(http, clock, store, owner)
    (form,) = moomoo.forms
    digest = hashlib.sha256(form["code_verifier"].encode()).digest()
    assert owner.page["code_challenge"] == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    assert owner.page["code_challenge_method"] == "S256"
    assert form["redirect_uri"] == owner.page["redirect_uri"]
    assert SessionKeeper(http, clock, store).token(Scope.ACCOUNT).get_secret_value() == "access-1"


def test_asks_only_for_permission_to_read(
    http: httpx.Client, clock: SetClock, store: SessionStore, moomoo: FakeMoomoo
) -> None:
    sign_in(http, clock, store, Owner())
    (request,) = [one for one in moomoo.requests if one.url.path.endswith("/register")]
    assert json.loads(request.content)["scope"] == "quote:read trade:read"


def test_only_the_owner_can_read_the_file(
    http: httpx.Client, clock: SetClock, store: SessionStore, tmp_path: Path
) -> None:
    sign_in(http, clock, store, Owner())
    folder = tmp_path / "private"
    assert folder.stat().st_mode & 0o777 == 0o700
    (file,) = folder.iterdir()
    assert file.stat().st_mode & 0o777 == 0o600
    assert "access-1" not in repr(store.load())


def test_signing_in_again_does_not_register_again(
    http: httpx.Client, clock: SetClock, store: SessionStore, moomoo: FakeMoomoo
) -> None:
    sign_in(http, clock, store, Owner())
    sign_in(http, clock, store, Owner())
    assert moomoo.count("/register") == 1


def test_orders_are_allowed_only_when_the_owner_asks_for_it(
    http: httpx.Client, clock: SetClock, store: SessionStore, moomoo: FakeMoomoo
) -> None:
    sign_in(http, clock, store, Owner())
    owner = Owner()
    with pytest.raises(SignInError, match="tick trade:write"):
        SignIn(http, clock, store).connect(owner.show, owner.answer, TRADING)
    moomoo.scope = f"{READ_SCOPES} trade:write"
    SignIn(http, clock, store).connect(owner.show, owner.answer, TRADING)
    registered = [r for r in moomoo.requests if r.url.path.endswith("/register")]
    scopes = [json.loads(request.content)["scope"] for request in registered]
    assert scopes[0] == "quote:read trade:read"
    assert set(scopes[1:]) == {"quote:read trade:read trade:write"}
    assert SessionKeeper(http, clock, store).token(Scope.ORDERS)


@pytest.mark.parametrize(
    ("scope", "advice"),
    [
        (f"{READ_SCOPES} trade:write", "leave trade:write off"),
        (f"{READ_SCOPES} quote:write", "leave quote:write off"),
        ("quote:read", "tick trade:read"),
    ],
)
def test_keeps_nothing_unless_it_may_only_read(
    clock: SetClock, store: SessionStore, moomoo: FakeMoomoo, scope: str, advice: str
) -> None:
    moomoo.scope = scope
    http = httpx.Client(transport=moomoo.transport)
    with pytest.raises(SignInError, match=advice):
        sign_in(http, clock, store, Owner())
    assert store.load() is None


@pytest.mark.parametrize("changes", [{"state": "someone else"}, {"code": ""}])
def test_an_answer_that_was_not_asked_for_is_ignored(
    http: httpx.Client,
    clock: SetClock,
    store: SessionStore,
    moomoo: FakeMoomoo,
    changes: dict[str, str],
) -> None:
    with pytest.raises(SignInError):
        sign_in(http, clock, store, Owner(**changes))
    assert moomoo.forms == []


def test_failures_never_repeat_what_moomoo_said(
    http: httpx.Client, clock: SetClock, store: SessionStore, moomoo: FakeMoomoo
) -> None:
    moomoo.set("/token", lambda _: httpx.Response(200, json={"refresh_token": "secret"}))
    with pytest.raises(SignInError) as bad_tokens:
        sign_in(http, clock, store, Owner())
    moomoo.set("/register", lambda _: httpx.Response(500, text="secret"))
    with pytest.raises(SignInError, match="HTTP 500") as no_registration:
        sign_in(http, clock, store, Owner())
    assert "secret" not in f"{bad_tokens.value}{no_registration.value}"


def test_a_sign_in_that_would_not_last_is_refused(
    http: httpx.Client, clock: SetClock, store: SessionStore, moomoo: FakeMoomoo
) -> None:
    brief = {"access_token": "a", "expires_in": 7200, "scope": READ_SCOPES}
    moomoo.set("/token", lambda _: httpx.Response(200, json=brief))
    with pytest.raises(SignInError, match="lasting"):
        sign_in(http, clock, store, Owner())


def test_renews_shortly_before_the_end(
    http: httpx.Client, clock: SetClock, store: SessionStore, moomoo: FakeMoomoo
) -> None:
    sign_in(http, clock, store, Owner())
    keeper = SessionKeeper(http, clock, store)
    clock.current += timedelta(minutes=114)
    assert keeper.token(Scope.ACCOUNT).get_secret_value() == "access-1"
    clock.current += timedelta(minutes=2)
    assert keeper.token(Scope.ACCOUNT).get_secret_value() == "access-2"
    assert keeper.token(Scope.ACCOUNT).get_secret_value() == "access-2"
    assert moomoo.forms[-1].get("refresh_token", "") == "refresh"


def test_a_rejected_token_is_replaced_only_once(
    http: httpx.Client, clock: SetClock, store: SessionStore, moomoo: FakeMoomoo
) -> None:
    sign_in(http, clock, store, Owner())
    keeper = SessionKeeper(http, clock, store)
    old = keeper.token(Scope.ACCOUNT)
    threads = [
        threading.Thread(target=keeper.token, args=(Scope.ACCOUNT,), kwargs={"rejected": old})
        for _ in range(5)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert moomoo.tokens == 2


def test_says_when_only_signing_in_again_helps(
    http: httpx.Client, clock: SetClock, store: SessionStore, moomoo: FakeMoomoo, tmp_path: Path
) -> None:
    keeper = SessionKeeper(http, clock, store)
    with pytest.raises(NotConnectedError, match="not connected yet"):
        keeper.token(Scope.ACCOUNT)
    sign_in(http, clock, store, Owner())
    clock.current += timedelta(hours=3)
    moomoo.set("/token", lambda _: httpx.Response(503))
    with pytest.raises(AccountDataError) as passing:
        keeper.token(Scope.ACCOUNT)
    assert not isinstance(passing.value, NotConnectedError)
    moomoo.set("/token", lambda _: httpx.Response(400))
    with pytest.raises(NotConnectedError, match="again"):
        keeper.token(Scope.ACCOUNT)
    (tmp_path / "private" / "moomoo.json").write_text("{}")
    with pytest.raises(NotConnectedError, match="cannot be read"):
        keeper.token(Scope.ACCOUNT)


def test_a_damaged_file_does_not_stop_a_new_sign_in(
    http: httpx.Client, clock: SetClock, store: SessionStore, tmp_path: Path
) -> None:
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "moomoo.json").write_text("half of it")
    sign_in(http, clock, store, Owner())
    assert store.load() is not None


def test_a_permission_that_was_not_given_is_named(
    http: httpx.Client, clock: SetClock, store: SessionStore
) -> None:
    sign_in(http, clock, store, Owner())
    session = store.load()
    assert session is not None
    store.save(session.model_copy(update={"scopes": frozenset({"trade:read"})}))
    with pytest.raises(NotConnectedError, match="share prices"):
        SessionKeeper(http, clock, store).token(Scope.QUOTES)


def test_waits_for_the_browser_to_come_back() -> None:
    port = 60356
    received: list[str] = []
    waiting = threading.Thread(target=lambda: received.append(receive_callback(port, timeout=10)))
    waiting.start()
    statuses = []
    with httpx.Client(transport=httpx.HTTPTransport(retries=5), trust_env=False) as browser:
        for path in ("/favicon.ico", "/callback?code=1&state=2"):
            statuses.append(browser.get(f"http://127.0.0.1:{port}{path}").status_code)
    waiting.join(timeout=10)
    assert statuses == [404, 200]
    assert received == ["/callback?code=1&state=2"]


def test_gives_up_when_nobody_signs_in() -> None:
    started = time.monotonic()
    with pytest.raises(SignInError, match="in time"):
        receive_callback(60357, timeout=0.05)
    assert time.monotonic() - started < 5
