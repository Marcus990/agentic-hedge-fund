"""Synthetic EDGAR responses. Nothing here is copied from a real filing."""

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

import httpx

from hedgefund.collectors.http import RateLimiter, SourceClient
from hedgefund.collectors.sec.client import SecClient
from hedgefund.collectors.sec.companies import Company

ACME = Company(symbol="ACME", cik=1234, name="Acme Corp")


class FakeEdgar:
    """Serves fixed bodies by URL, answers 404 otherwise, and records requests."""

    def __init__(self, pages: Mapping[str, object]) -> None:
        self.pages = dict(pages)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        page = self.pages.get(str(request.url))
        if page is None:
            return httpx.Response(404)
        if isinstance(page, httpx.Response):
            return page
        if isinstance(page, bytes | str):
            return httpx.Response(200, content=page)
        return httpx.Response(200, content=json.dumps(page))

    @property
    def urls(self) -> list[str]:
        return [str(request.url) for request in self.requests]


@contextmanager
def edgar_client(edgar: FakeEdgar) -> Iterator[SecClient]:
    """A client that never waits."""
    limiter = RateLimiter(1, 1, monotonic=lambda: 0.0, sleep=lambda _: None)
    with httpx.Client(transport=httpx.MockTransport(edgar)) as client:
        yield SecClient(SourceClient(client, limiter, sleep=lambda _: None))


def index_page(*rows: str) -> str:
    """A daily master index: free-text preamble, column names, a rule, then the rows."""
    preamble = "Description:           Daily Index\nComments:              none\n \n \n"
    return f"{preamble}CIK|Company Name|Form Type|Date Filed|File Name\n{'-' * 80}\n" + "".join(
        f"{row}\n" for row in rows
    )


def index_row(form: str, number: int, *, cik: int = ACME.cik, filed: str = "20260105") -> str:
    path = f"edgar/data/{cik}/{accession(number)}.txt"
    return f"{cik}|ACME CORP|{form}|{filed}|{path}"


def accession(number: int) -> str:
    return f"0000001234-26-{number:06d}"


def listing_page(*names: str) -> dict[str, object]:
    items = [{"name": name, "type": "file", "size": "1 KB"} for name in names]
    return {"directory": {"item": items, "name": "daily-index/2026/QTR1/", "parent-dir": "../"}}


def submission_url(number: int) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{ACME.cik}/{accession(number)}.txt"


def submission(*documents: str) -> str:
    """The full text file of one filing."""
    header = "<SEC-DOCUMENT>sample.txt : 20260105\n<SEC-HEADER>sample\n</SEC-HEADER>\n"
    return header + "\n".join(documents) + "\n</SEC-DOCUMENT>\n"


def document(kind: str, body: str, *, name: str = "sample.htm") -> str:
    return (
        f"<DOCUMENT>\n<TYPE>{kind}\n<SEQUENCE>1\n<FILENAME>{name}\n<DESCRIPTION>Sample\n"
        f"<TEXT>\n{body}\n</TEXT>\n</DOCUMENT>"
    )
