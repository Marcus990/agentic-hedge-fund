"""Trades of US House members, read from synthetic reports laid out like the real ones."""

import io
import sqlite3
import zipfile
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta

import httpx
import pytest

from hedgefund.collectors.congress import LOOKBACK, CongressTrades, report_url
from hedgefund.collectors.house import HouseReports
from hedgefund.collectors.http import RateLimiter, SourceClient, SourceError
from hedgefund.collectors.records.base import RecordFormatError, record_facts
from hedgefund.db.congress import CongressReport, CongressRepository, CongressTrade
from hedgefund.db.daily_runs import StepStatus
from hedgefund.domain.checkups import Subject
from pipeline_support import DailyHarness

ACME = Subject(symbol="ACME", name="Acme Corp", is_fund=False)
REPORT = CongressReport(id="20000001", member="Ann Example", published_on=date(2025, 12, 20))
LINES = (
    "SP Acme Corp Common",
    "Stock (ACME) [ST]",
    "P 12/01/202512/02/2025 $1,001 - $15,000",
    "F S: New",
    "Beta Inc. Class B (BET/B) [ST]",
    "S (partial) 12/03/202512/04/2025$100,001 -",
    "$250,000",
    "F S: New",
    "Acme Corp (ACME) [ST]",
    "P 12/01/202512/02/2025 $1,001 - $15,000",
    "F S: New",
    "Gamma (GAM) [ST]",
    "S 12/05/202512/06/2025 $1,001 - $15,000",
    "F S: Deleted",
    "Acme option (ACME) [OP]",
    "P 12/05/202512/06/2025 $1,001 - $15,000",
    "Delta (DEL) [ST]",
    "S 13/45/202512/06/2025 $1,001 - $15,000",
    "Echo (ECHO) [ST]",
    "P 12/05/202512/06/2025 Over $50,000,000",
)


def pdf(lines: tuple[str, ...]) -> bytes:
    """The smallest document that shows these lines."""
    shown = ["({}) Tj T*".format(line.replace("(", r"\(").replace(")", r"\)")) for line in lines]
    content = "\n".join(["BT /F1 9 Tf 12 TL 40 800 Td", *shown, "ET"])
    parts = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 850] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    document, offsets = "%PDF-1.4\n", []
    for number, part in enumerate(parts, start=1):
        offsets.append(len(document))
        document += f"{number} 0 obj\n{part}\nendobj\n"
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    size = len(parts) + 1
    end = f"xref\n0 {size}\n0000000000 65535 f \n{table}trailer\n<< /Size {size} /Root 1 0 R >>\n"
    return f"{document}{end}startxref\n{len(document)}\n%%EOF".encode()


def index(*rows: Mapping[str, str], year: int = 2025) -> bytes:
    def member(row: Mapping[str, str]) -> str:
        return "".join(f"<{key}>{value}</{key}>" for key, value in row.items())

    body = "".join(f"<Member>{member(row)}</Member>" for row in rows)
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr(f"{year}FD.xml", f"<FinancialDisclosure>{body}</FinancialDisclosure>")
    return file.getvalue()


def listed(**changes: str) -> dict[str, str]:
    return {
        "Last": "Example",
        "First": "Ann",
        "FilingType": "P",
        "FilingDate": "12/20/2025",
        "DocID": "20000001",
    } | changes


def house(pages: Mapping[str, bytes]) -> HouseReports:
    def answer(request: httpx.Request) -> httpx.Response:
        found = pages.get(request.url.path.rpartition("/")[2])
        return httpx.Response(404) if found is None else httpx.Response(200, content=found)

    return HouseReports(client(answer))


def client(answer: Callable[[httpx.Request], httpx.Response]) -> SourceClient:
    limiter = RateLimiter(1, 1, monotonic=lambda: 0.0, sleep=lambda _: None)
    return SourceClient(httpx.Client(transport=httpx.MockTransport(answer)), limiter)


class TestHouseReports:
    def test_lists_recent_typed_reports_of_trades(self) -> None:
        rows = [
            listed(DocID="20000002", FilingDate="12/21/2025"),
            listed(),
            listed(FilingType="A"),
            listed(DocID="8220001"),
            listed(DocID="20000003", FilingDate="1/5/2025"),
        ]
        found = house({"2025FD.zip": index(*rows)}).published(date(2025, 7, 1), date(2026, 1, 2))
        assert [report.id for report in found] == ["20000001", "20000002"]
        assert found[0] == REPORT

    def test_an_outage_is_not_an_empty_year(self) -> None:
        down = HouseReports(client(lambda _: httpx.Response(403)))
        with pytest.raises(SourceError):
            down.published(date(2025, 7, 1), date(2025, 12, 31))

    @pytest.mark.parametrize("content", [b"no archive", index(listed(FilingDate="soon"))])
    def test_refuses_a_list_in_an_unknown_format(self, content: bytes) -> None:
        with pytest.raises(RecordFormatError):
            house({"2025FD.zip": content}).published(date(2025, 7, 1), date(2025, 12, 31))

    def test_reads_every_trade_in_shares_once(self) -> None:
        found = house({"20000001.pdf": pdf(LINES)}).trades(REPORT)
        assert [(trade.symbol, trade.side, trade.amount) for trade in found] == [
            ("ACME", "bought", "$1,001 - $15,000"),
            ("BET.B", "sold", "$100,001 - $250,000"),
            ("ECHO", "bought", "Over $50,000,000"),
        ]
        assert found[0].traded_on == date(2025, 12, 1)

    def test_refuses_what_is_not_a_document(self) -> None:
        with pytest.raises(RecordFormatError):
            house({"20000001.pdf": b"<html>"}).trades(REPORT)


def trade(side: str, days_ago: int, now: datetime, symbol: str = "ACME") -> CongressTrade:
    return CongressTrade.model_validate(
        {
            "symbol": symbol,
            "side": side,
            "traded_on": now.date() - timedelta(days=days_ago),
            "amount": "$1,001 - $15,000",
        }
    )


def test_sums_up_what_members_did(database: sqlite3.Connection, now: datetime) -> None:
    reports = CongressRepository(database)
    other = CongressReport(id="20000002", member="Bo Sample", published_on=date(2025, 12, 28))
    old = trade("sold", LOOKBACK.days + 1, now)
    reports.add(REPORT, [trade("bought", 30, now), trade("sold", 20, now, "BETA"), old])
    reports.add(other, [trade("bought", 10, now), trade("sold", 9, now)])

    source = CongressTrades(reports)
    [record] = source.records(ACME, now)
    assert "reported buying ACME in the last 180 days: 2. Selling: 1." in record.text
    assert record.text.index("Bo Sample") < record.text.index("Ann Example")
    assert record.url == report_url(other)
    assert record_facts(source.name, ACME, [record], now)[0].metric == "congress.trades"
    assert source.records(ACME.model_copy(update={"symbol": "NONE"}), now) == ()


class TestDailyRun:
    @pytest.fixture
    def harness(self, database: sqlite3.Connection, now: datetime) -> DailyHarness:
        harness = DailyHarness(database, now)
        harness.deposit()
        return harness

    def test_reads_each_report_once_and_tells_the_agents(self, harness: DailyHarness) -> None:
        rows = [listed(), listed(DocID="20000002"), listed(DocID="20000003")]
        harness.house = {
            "2025FD.zip": index(*rows),
            "20000001.pdf": pdf(LINES),
            "20000002.pdf": b"<html>",
        }
        first = {step.name: step.detail for step in harness.run().steps}
        assert first["congress trades"] == (
            "house: 2 of 3 new reports read, 1 unreadable; no answer about the senate"
        )
        assert any("Ann Example bought" in str(request) for request in harness.analysts.requests)
        again = {step.name: step for step in harness.run(after=timedelta(days=1)).steps}
        assert again["congress trades"].status is StepStatus.DONE
        assert again["congress trades"].detail.startswith(
            "house: 0 of 1 new reports read, 0 unreadable"
        )
