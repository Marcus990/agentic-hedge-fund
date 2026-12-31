"""Shared helpers for trend tests. All products and values are synthetic."""

from collections.abc import Callable
from datetime import datetime

import httpx

from hedgefund.collectors.http import RateLimiter, SourceClient


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> SourceClient:
    return SourceClient(
        httpx.Client(transport=httpx.MockTransport(handler)),
        RateLimiter(1000, 1, sleep=lambda _: None),
        max_attempts=1,
    )
