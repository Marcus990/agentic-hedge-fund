from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest

from hedgefund.collectors.contact import ContactError
from hedgefund.collectors.http import SourceError
from hedgefund.collectors.sec.client import (
    SecFormatError,
    open_sec_client,
    public_at,
)
from hedgefund.collectors.sec.companies import (
    COMPANY_TICKERS_URL,
    CompanyDirectory,
    fetch_company_directory,
)
from hedgefund.config import Settings
from sec_support import FakeEdgar, edgar_client

URL = "https://data.sec.gov/sample"


def test_requests_identify_the_contact() -> None:
    edgar = FakeEdgar({URL: {"ok": True}})
    settings = Settings(_env_file=None, contact_email="ops@example.com")
    with open_sec_client(settings, transport=httpx.MockTransport(edgar)) as client:
        client.get_json(URL)
    assert edgar.requests[0].headers["User-Agent"] == "hedgefund-research/1.0 (ops@example.com)"


@pytest.mark.parametrize(
    ("email", "message"),
    [
        (None, "set HEDGEFUND_CONTACT_EMAIL"),
        ("ops", "not an email"),
        ("ops@example.com\r\nX-Injected: 1", "not an email"),
        ("ops@example.com ", "not an email"),
    ],
)
def test_missing_or_unusable_contact_stops_before_any_request(
    email: str | None, message: str
) -> None:
    edgar = FakeEdgar({})
    settings = Settings(_env_file=None, contact_email=email)
    with (
        pytest.raises(ContactError, match=message),
        open_sec_client(settings, transport=httpx.MockTransport(edgar)),
    ):
        pass
    assert edgar.requests == []


def test_json_fractions_stay_exact() -> None:
    with edgar_client(FakeEdgar({URL: b'{"val": 1.10}'})) as client:
        assert client.get_json(URL) == {"val": Decimal("1.10")}


@pytest.mark.parametrize("body", [b"<html>", b"\xff\xfe{"])
def test_invalid_json_is_a_format_error(body: bytes) -> None:
    with (
        edgar_client(FakeEdgar({URL: body})) as client,
        pytest.raises(SecFormatError, match="not valid JSON"),
    ):
        client.get_json(URL)


@pytest.mark.parametrize("encoding", ["utf-8", "latin-1"])
def test_text_decodes_either_encoding(encoding: str) -> None:
    with edgar_client(FakeEdgar({URL: "Café".encode(encoding)})) as client:
        assert client.get_text(URL) == "Café"


def test_blocked_requests_are_not_retried() -> None:
    edgar = FakeEdgar({URL: httpx.Response(403)})
    with edgar_client(edgar) as client, pytest.raises(SourceError, match="403"):
        client.get_text(URL)
    assert len(edgar.requests) == 1


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 1, 5), datetime(2026, 1, 6, 5, tzinfo=UTC)),
        (date(2026, 7, 1), datetime(2026, 7, 2, 4, tzinfo=UTC)),
    ],
)
def test_filings_become_public_at_the_end_of_the_eastern_day(day: date, expected: datetime) -> None:
    assert public_at(day) == expected


def test_directory_finds_share_classes_in_either_spelling() -> None:
    page = {
        "0": {"cik_str": 1234, "ticker": "ACME", "title": "Acme Corp"},
        "1": {"cik_str": 99, "ticker": "WDG-B", "title": "Widget Inc"},
    }
    with edgar_client(FakeEdgar({COMPANY_TICKERS_URL: page})) as client:
        directory = fetch_company_directory(client)
    acme, widget = directory.find("ACME"), directory.find("WDG.B")
    assert acme is not None
    assert acme.padded_cik == "0000001234"
    assert widget is not None
    assert (widget.symbol, widget.cik) == ("WDG.B", 99)
    assert directory.find("NOPE") is None


def test_ambiguous_symbol_matches_no_company() -> None:
    directory = CompanyDirectory([("ACME", 1, "One"), ("ACME", 2, "Two"), ("ACME", 1, "One")])
    assert directory.find("ACME") is None


@pytest.mark.parametrize(
    "page",
    [
        {},
        [],
        {"0": {"ticker": "ACME", "title": "Acme Corp"}},
        {"0": {"cik_str": 0, "ticker": "ACME", "title": "Acme Corp"}},
    ],
)
def test_unexpected_directory_is_rejected(page: object) -> None:
    with (
        edgar_client(FakeEdgar({COMPANY_TICKERS_URL: page})) as client,
        pytest.raises(SecFormatError),
    ):
        fetch_company_directory(client)
