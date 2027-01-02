"""Interest rates and inflation, from synthetic answers in each office's own format."""

import sqlite3
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal

import httpx
import pytest

from hedgefund.agents.roles import ANALYSTS, MONITOR, SKEPTIC, RoleDefinition
from hedgefund.collectors.economy import EconomySource
from hedgefund.collectors.http import RateLimiter, SourceClient, SourceError
from hedgefund.collectors.records.base import RecordFormatError
from hedgefund.domain.research import AgentRole
from pipeline_support import DailyHarness

BONDS = 'Date,"2 Yr","10 Yr"\n12/31/2025,3.47,4.18\n12/30/2025,,4.12\n'
OLD_BONDS = 'Date,"2 Yr","10 Yr"\n12/31/2024,4.25,4.58\n'


def labor(**values: str) -> dict[str, object]:
    """Values by month, such as `m2025_11`."""
    rows = [
        {"year": name[1:5], "period": f"M{name[6:]}", "value": value}
        for name, value in values.items()
    ]
    return {"status": "REQUEST_SUCCEEDED", "Results": {"series": [{"data": rows}]}}


def canada(series: str, **values: str) -> dict[str, object]:
    days = {name[1:].replace("_", "-"): value for name, value in values.items()}
    return {"observations": [{"d": day, series: {"v": value}} for day, value in days.items()]}


PAGES: dict[str, object] = {
    "CUUR0000SA0": labor(m2025_13="1", m2025_11="103.0", m2025_10="-", m2024_11="100.0"),
    "LNS14000000": labor(m2025_11="4.6", m2024_11="4.2"),
    "V39079": canada("V39079", d2025_12_31="2.25", d2024_12_30="3.25"),
    "V41690973": canada("V41690973", d2025_11_01="165.4", d2024_11_01="161.8"),
}


def answer(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if "/2025/" in path or "/2024/" in path:
        return httpx.Response(200, text=BONDS if "/2025/" in path else OLD_BONDS)
    page = next((page for name, page in PAGES.items() if name in path), None)
    return httpx.Response(404) if page is None else httpx.Response(200, json=page)


def economy(handler: Callable[[httpx.Request], httpx.Response]) -> EconomySource:
    limiter = RateLimiter(1, 1, monotonic=lambda: 0.0, sleep=lambda _: None)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return EconomySource(SourceClient(client, limiter))


def test_says_what_each_number_is_now_and_was_a_year_earlier(now: datetime) -> None:
    facts = {fact.metric: fact for fact in economy(answer).facts(now)}
    assert {metric: fact.text for metric, fact in facts.items()} == {
        "economy.us.bonds": (
            "US government bonds of 10 years paid 4.18% on 2025-12-31, and 4.58% a year "
            "earlier. Bonds of 2 years paid 3.47%."
        ),
        "economy.us.inflation": "US consumer prices changed by 3.0% in the year to November 2025.",
        "economy.us.unemployment": (
            "US unemployment was 4.6% in November 2025, and 4.2% a year earlier."
        ),
        "economy.canada.policy_rate": (
            "The Bank of Canada's interest rate was 2.25% on 2025-12-31, and 3.25% a year earlier."
        ),
        "economy.canada.inflation": (
            "Canadian consumer prices changed by 2.2% in the year to November 2025."
        ),
    }
    bonds = facts["economy.us.bonds"]
    assert (bonds.symbol, bonds.value, bonds.unit) == (None, Decimal("4.18"), "percent")
    assert bonds.published_at.date() == date(2025, 12, 31)


def test_one_office_that_is_down_does_not_hide_the_others(now: datetime) -> None:
    def partly(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403) if "bls.gov" in request.url.host else answer(request)

    found = {fact.metric for fact in economy(partly).facts(now)}
    assert found == {
        "economy.us.bonds",
        "economy.canada.policy_rate",
        "economy.canada.inflation",
    }


def test_says_so_if_nothing_can_be_read(now: datetime) -> None:
    with pytest.raises(SourceError):
        economy(lambda _: httpx.Response(403)).facts(now)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="Day,Rate\n1,2\n"),
        httpx.Response(200, text='Date,"2 Yr","10 Yr"\nsoon,1,1\n'),
        httpx.Response(200, text='Date,"2 Yr","10 Yr"\n12/31/2025,1,1\n'),
        httpx.Response(200, json=labor(m2025_11="103.0")),
        httpx.Response(200, json={"observations": []}),
    ],
)
def test_refuses_answers_that_it_does_not_understand(
    response: httpx.Response, now: datetime
) -> None:
    with pytest.raises(RecordFormatError):
        economy(lambda _: httpx.Response(200, content=response.content)).facts(now)


@pytest.mark.parametrize(
    "role",
    [next(role for role in ANALYSTS if role.agent is AgentRole.FUNDAMENTALS), SKEPTIC, MONITOR],
    ids=lambda role: role.agent,
)
def test_is_context_and_never_evidence(role: RoleDefinition, now: datetime) -> None:
    facts = economy(answer).facts(now)
    visible = role.visible(facts, "ACME", now)
    assert len(visible) == len(facts)
    assert not role.can_report(visible)
    assert "economy.v1" in role.prompt.parts


def test_reaches_the_agents_in_a_run(database: sqlite3.Connection, now: datetime) -> None:
    harness = DailyHarness(database, now)
    harness.deposit()
    harness.economy = httpx.MockTransport(answer)
    details = {step.name: step.detail for step in harness.run().steps}
    assert details["economy"] == "5 readings"
    assert any("US unemployment was 4.6%" in str(asked) for asked in harness.analysts.requests)
