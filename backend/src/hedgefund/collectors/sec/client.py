"""Polite access to EDGAR, plus the parsing helpers every SEC reader shares."""

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx

from hedgefund.collectors.http import RateLimiter, SourceClient, patience
from hedgefund.config import Settings

SOURCE = "sec"
WWW = "https://www.sec.gov"
DATA = "https://data.sec.gov"

_REQUESTS_PER_SECOND = 5  # The SEC allows 10. Half leaves room for other tools on this network.
_TIMEOUT_SECONDS = 30.0
_EMAIL = re.compile(r"[!-?A-~]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
_EASTERN = ZoneInfo("America/New_York")


class SecConfigurationError(RuntimeError):
    """The SEC collector cannot run with the current settings."""


class SecFormatError(ValueError):
    """An SEC document does not have the documented structure."""


def public_at(day: date) -> datetime:
    """The moment everything dated `day` is certain to be public.

    EDGAR dates filings by Eastern day and accepts them into the evening, but the
    data files give no reliable time. The end of that day is the earliest moment
    that can never reveal a filing before it existed.
    """
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=_EASTERN).astimezone(UTC)


class SecClient:
    """Fetches EDGAR documents and turns undecodable ones into `SecFormatError`."""

    def __init__(self, source: SourceClient) -> None:
        self._source = source

    def get_json(self, url: str) -> object:
        """Parse JSON, keeping fractional numbers exact."""
        try:
            parsed: object = json.loads(self._source.get(url).content, parse_float=Decimal)
        except ValueError as error:
            raise SecFormatError(f"{url} is not valid JSON") from error
        return parsed

    def get_bytes(self, url: str) -> bytes:
        return self._source.get(url).content

    def get_text(self, url: str) -> str:
        """Decode text as UTF-8, or as Latin-1, which older EDGAR files use."""
        content = self.get_bytes(url)
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError:
            return content.decode("latin-1")


@contextmanager
def open_sec_client(
    settings: Settings, *, transport: httpx.BaseTransport | None = None
) -> Iterator[SecClient]:
    """Open a client that identifies itself, as the SEC requires of automated tools.

    Share one client per process, because the rate limit belongs to the client.
    """
    email = settings.sec_contact_email
    if email is None:
        raise SecConfigurationError(
            "set HEDGEFUND_SEC_CONTACT_EMAIL: the SEC requires automated clients to give a contact"
        )
    if not _EMAIL.fullmatch(email):
        raise SecConfigurationError("HEDGEFUND_SEC_CONTACT_EMAIL is not an email address")
    with httpx.Client(
        headers={"User-Agent": f"hedgefund-research {email}"},
        timeout=patience(_TIMEOUT_SECONDS),
        transport=transport,
    ) as client:
        yield SecClient(SourceClient(client, RateLimiter(_REQUESTS_PER_SECOND, 1)))
