"""Shared HTTP access for collectors: pacing, retries and safe errors."""

import threading
import time
from collections.abc import Callable, Mapping
from http import HTTPStatus

import httpx

_RETRYABLE = frozenset(
    {
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.INTERNAL_SERVER_ERROR,
        HTTPStatus.BAD_GATEWAY,
        HTTPStatus.SERVICE_UNAVAILABLE,
        HTTPStatus.GATEWAY_TIMEOUT,
    }
)


_CONNECT_SECONDS = 5.0


def patience(seconds: float) -> httpx.Timeout:
    """How long to wait for a slow answer, while giving up quickly on a dead route.

    A host can have several addresses, and each of them is tried in turn.
    """
    return httpx.Timeout(seconds, connect=min(seconds, _CONNECT_SECONDS))


class SourceError(RuntimeError):
    """An outside source failed.

    The message names only the host and path, because query strings can hold keys.
    """

    def __init__(self, url: httpx.URL, reason: str, status: int | None = None) -> None:
        super().__init__(f"{url.host}{url.path}: {reason}")
        self.status = status


class RateLimiter:
    """Spaces calls evenly. Safe to share between threads."""

    def __init__(
        self,
        calls: int,
        per_seconds: float,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if calls <= 0 or per_seconds <= 0:
            raise ValueError("calls and per_seconds must be positive")
        self._interval = per_seconds / calls
        self._monotonic = monotonic
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_at = 0.0

    def wait(self) -> None:
        with self._lock:
            now = self._monotonic()
            start = max(now, self._next_at)
            self._next_at = start + self._interval
        if start > now:
            self._sleep(start - now)


class SourceClient:
    """Read-only requests to one source, retrying only failures that may pass."""

    def __init__(
        self,
        client: httpx.Client,
        limiter: RateLimiter,
        *,
        max_attempts: int = 4,
        max_delay: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._client = client
        self._limiter = limiter
        self._max_attempts = max_attempts
        self._max_delay = max_delay
        self._sleep = sleep

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        """Return a successful response or raise `SourceError`."""
        return self._send(self._client.build_request("GET", url, params=params, headers=headers))

    def post(self, url: str, query: Mapping[str, object]) -> httpx.Response:
        """Ask a source that takes its question as JSON. It must change nothing there."""
        return self._send(self._client.build_request("POST", url, json=query))

    def _send(self, request: httpx.Request) -> httpx.Response:
        for attempt in range(1, self._max_attempts + 1):
            self._limiter.wait()
            delay = min(2.0 ** (attempt - 1), self._max_delay)
            try:
                response = self._client.send(request)
            except httpx.TransportError as error:
                failure = SourceError(request.url, type(error).__name__)
            else:
                if response.is_success:
                    return response
                failure = SourceError(
                    request.url, f"HTTP {response.status_code}", response.status_code
                )
                if response.status_code not in _RETRYABLE:
                    raise failure
                delay = self._retry_after(response) or delay
            if attempt == self._max_attempts:
                raise failure
            self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover

    def _retry_after(self, response: httpx.Response) -> float | None:
        value = response.headers.get("Retry-After", "")
        return min(float(value), self._max_delay) if value.isdigit() else None
