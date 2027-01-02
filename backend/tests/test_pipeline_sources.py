from datetime import datetime

import httpx
from pydantic import SecretStr

from agent_desk import FixedClock
from hedgefund.config import Settings
from hedgefund.pipeline.sources import open_sources

REQUIRED = {"massive_api_key": SecretStr("m"), "sec_contact_email": "someone@example.com"}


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
