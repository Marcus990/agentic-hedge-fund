"""Connects to the owner's moomoo accounts, from the settings."""

import sqlite3
import time
import webbrowser
from collections.abc import Callable, Collection
from functools import partial

import httpx

from hedgefund.broker.market import SecurityProfile
from hedgefund.broker.moomoo_cloud import (
    BrokerAccount,
    MoomooQuotes,
    MoomooReader,
    MoomooTransport,
    moomoo_limiter,
)
from hedgefund.broker.moomoo_orders import MoomooOrderBook, MoomooOrders
from hedgefund.broker.moomoo_research import MoomooResearch
from hedgefund.broker.moomoo_session import (
    READING,
    TRADING,
    NotConnectedError,
    Scope,
    SessionKeeper,
    SessionStore,
    SignIn,
    receive_callback,
)
from hedgefund.clock import Clock
from hedgefund.collectors.http import RateLimiter
from hedgefund.config import Settings
from hedgefund.pipeline.order_desk import MarketView

type Connected = tuple[BrokerAccount, ...]

_TIMEOUT_SECONDS = 20


class MoomooConnection:
    """One for the whole program, so that every request shares one rate limit."""

    def __init__(
        self,
        settings: Settings,
        clock: Clock,
        *,
        transport: httpx.BaseTransport | None = None,
        limiter: RateLimiter | None = None,
    ) -> None:
        self._clock = clock
        self._store = SessionStore(settings.moomoo_session_path)
        self._http = httpx.Client(transport=transport, timeout=_TIMEOUT_SECONDS)
        keeper = SessionKeeper(self._http, clock, self._store)
        self._transport = MoomooTransport(self._http, keeper, limiter or moomoo_limiter())

    def sign_in(
        self,
        show: Callable[[str], None],
        wait_for_callback: Callable[[], str],
        wanted: Collection[Scope] = READING,
    ) -> None:
        SignIn(self._http, self._clock, self._store).connect(show, wait_for_callback, wanted)

    def allows_orders(self) -> bool:
        """Whether the owner has allowed orders at moomoo. Reads only the saved sign-in."""
        try:
            session = self._store.load()
        except NotConnectedError:
            return False
        return session is not None and session.scopes.issuperset(TRADING)

    def accounts(self) -> Connected:
        return MoomooReader(self._transport, _NoDirectory(), self._clock).accounts()

    def reader(self, database: sqlite3.Connection) -> MoomooReader:
        directory = MarketView.stored(database, self._clock).directory
        return MoomooReader(self._transport, directory, self._clock)

    def quotes(self) -> MoomooQuotes:
        return MoomooQuotes(self._transport, self._clock)

    def research(self, sleep: Callable[[float], None] = time.sleep) -> MoomooResearch:
        return MoomooResearch(self._transport, sleep)

    def order_book(self, account_id: str) -> MoomooOrderBook:
        return MoomooOrderBook(self._transport, account_id, self._clock)

    def sender(self, account_id: str) -> MoomooOrders:
        """Sends what `LiveExecutor` gives it, and nothing else may use it."""
        return MoomooOrders(self._transport, account_id, self._clock)


class _NoDirectory:
    """Listing accounts needs no security details."""

    def profiles(self, symbols: object) -> dict[str, SecurityProfile]:  # noqa: ARG002
        return {}  # pragma: no cover


def sign_in(  # pragma: no cover - needs a person
    settings: Settings, clock: Clock, wanted: Collection[Scope]
) -> Connected:
    connection = MoomooConnection(settings, clock)
    connection.sign_in(partial(_open_page, wanted), receive_callback, wanted)
    return connection.accounts()


def _open_page(wanted: Collection[Scope], address: str) -> None:  # pragma: no cover
    print(f"Sign in on moomoo's own page. If it does not open, use this link:\n\n{address}\n")
    extra = (
        ", Trade Query and Trade Execution" if set(wanted) == set(TRADING) else " and Trade Query"
    )
    print(f"Choose your accounts, and tick Market Quote{extra}.")
    webbrowser.open(address)
