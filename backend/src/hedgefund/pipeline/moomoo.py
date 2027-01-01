"""Connects to the owner's moomoo accounts, from the settings. It can only read."""

import sqlite3
import webbrowser
from collections.abc import Callable

import httpx

from hedgefund.broker.market import SecurityProfile
from hedgefund.broker.moomoo_cloud import (
    BrokerAccount,
    MoomooReader,
    MoomooTransport,
    moomoo_limiter,
)
from hedgefund.broker.moomoo_session import (
    SessionKeeper,
    SessionStore,
    SignIn,
    receive_callback,
)
from hedgefund.clock import Clock
from hedgefund.collectors.http import RateLimiter
from hedgefund.config import Settings
from hedgefund.pipeline.desk import MarketView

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

    def sign_in(self, show: Callable[[str], None], wait_for_callback: Callable[[], str]) -> None:
        SignIn(self._http, self._clock, self._store).connect(show, wait_for_callback)

    def accounts(self) -> Connected:
        return MoomooReader(self._transport, _NoDirectory(), self._clock).accounts()

    def reader(self, database: sqlite3.Connection) -> MoomooReader:
        directory = MarketView.stored(database, self._clock).directory
        return MoomooReader(self._transport, directory, self._clock)


class _NoDirectory:
    """Listing accounts needs no security details."""

    def profiles(self, symbols: object) -> dict[str, SecurityProfile]:  # noqa: ARG002
        return {}  # pragma: no cover


def sign_in(settings: Settings, clock: Clock) -> Connected:  # pragma: no cover - needs a person
    connection = MoomooConnection(settings, clock)
    connection.sign_in(_open_page, receive_callback)
    return connection.accounts()


def _open_page(address: str) -> None:  # pragma: no cover - opens a browser
    print(f"Sign in on moomoo's own page. If it does not open, use this link:\n\n{address}\n")
    print("Tick quote:read and trade:read only. Leave both :write permissions off.")
    webbrowser.open(address)
