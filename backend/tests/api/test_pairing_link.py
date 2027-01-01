import json
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from hedgefund.api import private_address
from hedgefund.api.pairing_link import APP_SCHEME, draw_qr, pairing_link
from hedgefund.api.private_address import find_private_address, read_private_address

SITE = "mac.example.ts.net:443"


def serve_status(
    site: str = SITE, *, path: str = "/", proxy: str = "http://127.0.0.1:8787", **more: Any
) -> bytes:
    return json.dumps({"Web": {site: {"Handlers": {path: {"Proxy": proxy}}}}, **more}).encode()


def test_the_link_carries_the_address_and_the_code() -> None:
    link = urlsplit(pairing_link("https://mac.example.ts.net", "ABCDE-FGHJK"))
    assert (link.scheme, link.netloc) == (APP_SCHEME, "pair")
    assert parse_qs(link.query) == {
        "address": ["https://mac.example.ts.net"],
        "code": ["ABCDE-FGHJK"],
    }


def test_the_app_opens_links_with_this_scheme() -> None:
    app = Path(__file__).parents[3] / "mobile" / "app.json"
    assert json.loads(app.read_text(encoding="utf-8"))["expo"]["scheme"] == APP_SCHEME


def test_the_drawing_has_a_quiet_border_and_fixed_colours() -> None:
    *rows, last = draw_qr("paperfund://pair").splitlines()
    assert all(row.startswith("\033[97;40m█") and row.endswith("█\033[0m") for row in rows)
    assert set(last.removeprefix("\033[97;40m").removesuffix("\033[0m")) <= {"█", "▀"}


@pytest.mark.parametrize("proxy", ["http://127.0.0.1:8787", "http://localhost:8787/"])
def test_finds_the_site_that_serves_the_api(proxy: str) -> None:
    assert read_private_address(serve_status(proxy=proxy)) == "https://mac.example.ts.net"


def test_keeps_an_unusual_port() -> None:
    status = serve_status("mac.example.ts.net:8443")
    assert read_private_address(status) == "https://mac.example.ts.net:8443"


@pytest.mark.parametrize(
    "status",
    [
        b"{}",
        b"not json",
        serve_status(proxy="http://127.0.0.1:3000"),
        serve_status(path="/fund"),
        serve_status(AllowFunnel={SITE: True}),
    ],
    ids=["nothing served", "unreadable", "another program", "under a path", "public"],
)
def test_offers_no_address_when_none_is_private_and_right(status: bytes) -> None:
    assert read_private_address(status) is None


def test_asks_tailscale(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        assert command == ["/bin/tailscale", "serve", "status", "--json"]
        return subprocess.CompletedProcess(command, 0, stdout=serve_status())

    monkeypatch.setattr(private_address.shutil, "which", lambda _: "/bin/tailscale")
    monkeypatch.setattr(private_address.subprocess, "run", run)
    assert find_private_address() == "https://mac.example.ts.net"


def test_manages_without_tailscale(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(private_address.shutil, "which", lambda _: None)
    assert find_private_address() is None


def test_manages_when_tailscale_does_not_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        raise subprocess.TimeoutExpired(command, 5)

    monkeypatch.setattr(private_address.shutil, "which", lambda _: "/bin/tailscale")
    monkeypatch.setattr(private_address.subprocess, "run", run)
    assert find_private_address() is None
