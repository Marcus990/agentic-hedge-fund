from datetime import datetime

import httpx
import pytest
from pydantic import SecretStr

from agent_desk import FixedClock
from hedgefund.collectors.http import SourceError
from hedgefund.config import Settings
from hedgefund.pipeline.sources import open_sources

REQUIRED = {"massive_api_key": SecretStr("m"), "contact_email": "someone@example.com"}


def refuse() -> httpx.BaseTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected request to {request.url.host}")

    return httpx.MockTransport(handler)


class Unasked:
    def read(self, symbol: str, path: str, shape: object, **_: str) -> None:
        raise AssertionError(f"unexpected question about {symbol}: {path}, {shape}")


def test_opening_sources_makes_no_request_and_the_calendar_is_optional(now: datetime) -> None:
    settings = Settings(_env_file=None, **REQUIRED)
    with open_sources(settings, FixedClock(now), Unasked(), transport=refuse) as sources:
        assert sources.calendar is None
        assert [source.name for source in sources.trends] == ["apple_charts", "steam", "wikipedia"]
    settings = settings.model_copy(update={"alpha_vantage_api_key": SecretStr("a")})
    with open_sources(settings, FixedClock(now), Unasked(), transport=refuse) as sources:
        assert sources.calendar is not None


def test_wikimedia_learns_whom_to_contact(now: datetime) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(404)

    settings = Settings(_env_file=None, **REQUIRED)
    with open_sources(
        settings, FixedClock(now), Unasked(), transport=lambda: httpx.MockTransport(answer)
    ) as sources:
        [wikipedia] = [source for source in sources.trends if source.name == "wikipedia"]
        with pytest.raises(SourceError):
            wikipedia.fetch("Bicycle")
    assert "someone@example.com" in seen[0].headers["User-Agent"]
