from collections.abc import Callable

import httpx
import pytest

from hedgefund.collectors.http import RateLimiter, SourceClient, SourceError, patience

URL = "https://data.example.com/v1/prices"


class FakeTime:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_client(
    handler: Callable[[httpx.Request], httpx.Response], time: FakeTime, max_attempts: int = 3
) -> SourceClient:
    return SourceClient(
        httpx.Client(transport=httpx.MockTransport(handler)),
        RateLimiter(1000, 1, monotonic=time.monotonic, sleep=lambda _: None),
        max_attempts=max_attempts,
        max_delay=30,
        sleep=time.sleep,
    )


def test_limiter_spaces_calls_and_forgives_idle_time() -> None:
    time = FakeTime()
    limiter = RateLimiter(5, 60, monotonic=time.monotonic, sleep=time.sleep)
    limiter.wait()
    limiter.wait()
    time.now += 100
    limiter.wait()
    assert time.sleeps == [12.0]


@pytest.mark.parametrize(("calls", "seconds"), [(0, 1), (1, 0)])
def test_limiter_rejects_nonsense(calls: int, seconds: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        RateLimiter(calls, seconds)


def test_retries_then_succeeds_using_retry_after() -> None:
    replies = iter(
        [
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(503),
            httpx.Response(200, json={"ok": True}),
        ]
    )
    time = FakeTime()
    response = make_client(lambda _: next(replies), time).get(URL, params={"day": "2026-01-05"})
    assert response.json() == {"ok": True}
    assert time.sleeps == [7.0, 2.0]


def test_retry_after_is_capped() -> None:
    replies = iter([httpx.Response(429, headers={"Retry-After": "9999"}), httpx.Response(200)])
    time = FakeTime()
    make_client(lambda _: next(replies), time).get(URL)
    assert time.sleeps == [30]


def test_permanent_errors_fail_at_once_without_leaking_keys() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(403)

    with pytest.raises(SourceError) as caught:
        make_client(handler, FakeTime()).get(URL, params={"apikey": "top-secret"})
    assert calls == 1
    assert caught.value.status == 403
    assert "top-secret" not in str(caught.value)


def test_connection_failures_stop_after_the_last_attempt() -> None:
    time = FakeTime()

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("https://data.example.com?apikey=top-secret", request=request)

    with pytest.raises(SourceError, match="ConnectError") as caught:
        make_client(handler, time).get(URL)
    assert "top-secret" not in str(caught.value)
    assert time.sleeps == [1.0, 2.0]


def test_client_needs_at_least_one_attempt() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        make_client(lambda _: httpx.Response(200), FakeTime(), max_attempts=0)


def test_waits_for_slow_answers_but_not_for_dead_routes() -> None:
    assert (patience(60).read, patience(60).connect) == (60, 5)
    assert patience(2).connect == 2
