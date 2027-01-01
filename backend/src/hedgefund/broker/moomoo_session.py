"""Signs in to moomoo's cloud API on the owner's computer, and keeps the sign-in.

The owner signs in on moomoo's own page and chooses there what to allow. This never
sees a password. Tokens live in one file that only the owner's user can read, outside
the repository and the database, and never appear in an error or a log.
"""

import base64
import hashlib
import hmac
import os
import secrets
import threading
from collections.abc import Callable, Collection
from datetime import timedelta
from enum import StrEnum
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import TCPServer
from typing import Annotated
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from pydantic import BaseModel, Field, PlainSerializer, SecretStr, ValidationError

from hedgefund.broker.base import AccountDataError
from hedgefund.clock import Clock
from hedgefund.domain.base import DomainModel, UtcDatetime

HOST = "https://webapi.moomoo.com"
CALLBACK_PORT = 60355
CALLBACK = f"http://localhost:{CALLBACK_PORT}/callback"
CALLBACK_TIMEOUT = 20 * 60
"""Seconds. moomoo may first ask the owner to verify the browser on their phone."""
CLIENT_NAME = "Paper Fund"
_EARLY = timedelta(minutes=5)
"""Refresh a little early, so a token never runs out in the middle of a request."""

_Token = Annotated[
    SecretStr, PlainSerializer(lambda value: value.get_secret_value(), when_used="json")
]


class Scope(StrEnum):
    QUOTES = "quote:read"
    ACCOUNT = "trade:read"
    ORDERS = "trade:write"


READING = (Scope.QUOTES, Scope.ACCOUNT)
TRADING = (*READING, Scope.ORDERS)
"""Only when the owner asks for it. Each order still needs its own signature."""


_CHANGES_THINGS = ":write"
"""Permissions with this ending can change the account or a watchlist."""


class NotConnectedError(AccountDataError):
    """moomoo needs the owner to sign in again."""


class SignInError(RuntimeError):
    """The sign-in did not finish, and nothing was kept."""


class _TokenRefusedError(SignInError):
    """moomoo answered and said no, so trying again cannot help."""


class Session(DomainModel):
    client_id: str
    access_token: _Token
    refresh_token: _Token
    scopes: frozenset[str]
    access_ends_at: UtcDatetime
    registered_for: frozenset[str] = frozenset()
    """What moomoo's page offers to this client. Other permissions need a new one."""


class SessionStore:
    """One private file. Writing replaces it whole, so a crash never leaves half of it."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> Session | None:
        try:
            return Session.model_validate_json(self._path.read_bytes())
        except FileNotFoundError:
            return None
        except ValidationError:
            raise NotConnectedError("the saved moomoo sign-in cannot be read") from None

    def save(self, session: Session) -> None:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        draft = self._path.with_suffix(".new")
        draft.unlink(missing_ok=True)
        descriptor = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(session.model_dump_json())
        draft.replace(self._path)


class _Registration(BaseModel):
    client_id: str = Field(min_length=1)


class _Tokens(BaseModel):
    access_token: SecretStr
    expires_in: Annotated[int, Field(gt=0)]
    refresh_token: SecretStr | None = None
    scope: str = ""


class SignIn:
    """OAuth 2.1 with PKCE: a stolen code is useless without the verifier kept here."""

    def __init__(self, http: httpx.Client, clock: Clock, store: SessionStore) -> None:
        self._http = http
        self._clock = clock
        self._store = store

    def connect(
        self,
        show: Callable[[str], None],
        wait_for_callback: Callable[[], str],
        wanted: Collection[Scope] = READING,
    ) -> Session:
        """Show the sign-in page, wait for its answer, and keep what was allowed.

        The owner ticks the permissions on moomoo's page, so they are checked here. A
        sign-in that allows more changes than were `wanted` is refused.
        """
        client_id = self._client_id(wanted)
        verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(32)
        digest = hashlib.sha256(verifier.encode()).digest()
        query = {
            "client_id": client_id,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
            "redirect_uri": CALLBACK,
            "response_type": "code",
            "state": state,
        }
        show(f"{HOST}/oauth2/authorize/confirm?{urlencode(query)}")
        answer = parse_qs(urlsplit(wait_for_callback()).query)
        if not hmac.compare_digest(answer.get("state", [""])[0], state):
            raise SignInError("the answer does not belong to this sign-in")
        code = answer.get("code", [""])[0]
        if not code:
            raise SignInError("moomoo did not allow the connection")
        tokens = _tokens(
            self._http,
            {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": client_id,
                "redirect_uri": CALLBACK,
                "code_verifier": verifier,
            },
        )
        if tokens.refresh_token is None:
            raise SignInError("moomoo did not return a lasting sign-in")
        session = Session(
            client_id=client_id,
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            scopes=frozenset(tokens.scope.split()),
            access_ends_at=self._clock.now() + timedelta(seconds=tokens.expires_in),
            registered_for=frozenset(wanted),
        )
        _check_scopes(session.scopes, wanted)
        self._store.save(session)
        return session

    def _client_id(self, wanted: Collection[Scope]) -> str:
        """Reuse the registration of an earlier sign-in, if there is one."""
        try:
            earlier = self._store.load()
        except NotConnectedError:
            earlier = None
        if earlier is not None and earlier.registered_for == frozenset(wanted):
            return earlier.client_id
        body = {
            "redirect_uris": [CALLBACK],
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "client_name": CLIENT_NAME,
            # moomoo then offers nothing else on its page, where it ticks some for the owner.
            "scope": " ".join(wanted),
        }
        try:
            response = self._http.post(f"{HOST}/oauth2/register", json=body)
            response.raise_for_status()
            return _Registration.model_validate_json(response.content).client_id
        except (httpx.HTTPError, ValidationError) as error:
            raise SignInError(f"moomoo did not register the app: {_why(error)}") from None


class SessionKeeper:
    """Hands out a token that still works, and refreshes it when needed."""

    def __init__(self, http: httpx.Client, clock: Clock, store: SessionStore) -> None:
        self._http = http
        self._clock = clock
        self._store = store
        self._lock = threading.Lock()

    def token(self, scope: Scope, *, rejected: SecretStr | None = None) -> SecretStr:
        """Pass the token that moomoo just `rejected` to get a different one."""
        with self._lock:
            session = self._store.load()
            if session is None:
                raise NotConnectedError("moomoo is not connected yet")
            if scope.value not in session.scopes:
                raise NotConnectedError(f"moomoo was not allowed to {_MEANING[scope]}")
            is_old = self._clock.now() >= session.access_ends_at - _EARLY
            if is_old or session.access_token == rejected:
                session = self._refresh(session)
            return session.access_token

    def _refresh(self, session: Session) -> Session:
        """moomoo keeps the refresh token the same. It ends about two weeks after sign-in."""
        try:
            tokens = _tokens(
                self._http,
                {
                    "grant_type": "refresh_token",
                    "refresh_token": session.refresh_token.get_secret_value(),
                    "client_id": session.client_id,
                },
            )
        except _TokenRefusedError as error:
            raise NotConnectedError(f"sign in to moomoo again: {error}") from None
        except SignInError as error:
            raise AccountDataError(f"moomoo did not renew the sign-in: {error}") from None
        granted = frozenset(tokens.scope.split()) or session.scopes
        renewed = session.model_copy(
            update={
                "access_token": tokens.access_token,
                "refresh_token": tokens.refresh_token or session.refresh_token,
                "scopes": granted & session.scopes,
                "access_ends_at": self._clock.now() + timedelta(seconds=tokens.expires_in),
            }
        )
        self._store.save(renewed)
        return renewed


_MEANING = {
    Scope.QUOTES: "share prices",
    Scope.ACCOUNT: "show the account",
    Scope.ORDERS: "send orders",
}


def _check_scopes(scopes: frozenset[str], wanted: Collection[Scope]) -> None:
    missing = sorted({scope.value for scope in wanted} - scopes)
    if missing:
        raise SignInError(f"tick {' and '.join(missing)} on moomoo's page, then try again")
    extra = sorted(scope for scope in scopes - set(wanted) if scope.endswith(_CHANGES_THINGS))
    if extra:
        raise SignInError(f"leave {' and '.join(extra)} off, because nothing here needs it")


def _tokens(http: httpx.Client, form: dict[str, str]) -> _Tokens:
    try:
        response = http.post(f"{HOST}/oauth2/token", data=form)
        response.raise_for_status()
        return _Tokens.model_validate_json(response.content)
    except (httpx.HTTPError, ValidationError) as error:
        is_refusal = isinstance(error, httpx.HTTPStatusError) and error.response.is_client_error
        raise (_TokenRefusedError if is_refusal else SignInError)(_why(error)) from None


def _why(error: Exception) -> str:
    """Never the original message, which can repeat a code or a token."""
    if isinstance(error, httpx.HTTPStatusError):
        return f"HTTP {error.response.status_code}"
    return type(error).__name__


def receive_callback(port: int = CALLBACK_PORT, timeout: float = CALLBACK_TIMEOUT) -> str:
    """Wait on this computer alone for the browser to come back from moomoo."""
    received: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        timeout = 5  # browsers open spare connections that never ask for anything

        def do_GET(self) -> None:
            is_answer = urlsplit(self.path).path == "/callback"
            if is_answer:
                received.append(self.path)
            self.send_response(200 if is_answer else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b"You can close this page and go back to the terminal.")

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            """The address holds the sign-in code, so nothing is logged."""

    class Server(TCPServer):
        """Not `HTTPServer`, which first looks up its own name and can take half a minute."""

        allow_reuse_address = True

    with Server(("127.0.0.1", port), Handler) as server:
        server.timeout = timeout
        server.handle_timeout = lambda: received.append("")  # type: ignore[method-assign]
        while not received:
            server.handle_request()
    if not received[0]:
        raise SignInError("nobody finished the sign-in in time")
    return received[0]
