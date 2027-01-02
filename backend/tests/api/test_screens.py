from datetime import date, datetime, timedelta
from decimal import Decimal
from http import HTTPStatus
from typing import Any

import pytest
from api_support import API_DOCS, Backend, FakeClock, FakePitchResearch
from fastapi.testclient import TestClient

from agent_factories import make_evidence, make_fact
from hedgefund.api.openapi import render_schema
from hedgefund.api.readers import TrackRecord
from hedgefund.db.listings import Listing, ListingRepository
from hedgefund.domain.checkups import Checkup, CheckupStatus
from hedgefund.domain.portfolio import AssetKind, Holding, OtherHolding, PortfolioSnapshot
from hedgefund.domain.records import (
    CompanyStudy,
    Gap,
    RejectionReason,
    RunOutcome,
    RunReport,
)
from hedgefund.domain.research import (
    AgentRole,
    Direction,
    Evidence,
    EvidenceKind,
    Fact,
    Pitch,
    Scorecard,
    SkepticMemo,
)

EVIDENCE = Evidence(
    kind=EvidenceKind.FUNDAMENTALS,
    direction=Direction.SUPPORTS,
    statement="Margins rose",
    fact_ids=("f1",),
)


def add_pitch(backend: Backend, created_at: datetime) -> Pitch:
    pitch = Pitch(
        symbol="ACME",
        company_name="Acme",
        created_at=created_at,
        business="Makes anvils",
        variant_view="Demand is underestimated",
        evidence=(EVIDENCE,),
        bear_case="Customers may leave",
        response_to_skeptic="Contracts run two years",
        kill_criteria=("Margins fall below 10%",),
        review_on=date(2026, 7, 1),
        suggested_weight=Decimal("0.04"),
    )
    backend.research.pitches.append(pitch)
    return pitch


def test_today_joins_each_pitch_with_its_newest_order(
    client: TestClient, backend: Backend, clock: FakeClock
) -> None:
    now = clock.now()
    ordered = add_pitch(backend, now - timedelta(hours=3))
    blocked = add_pitch(backend, now - timedelta(hours=1))
    add_pitch(backend, now - timedelta(hours=24, microseconds=1))
    backend.tickets.add(now - timedelta(hours=2), pitch_id=ordered.id)
    newest = backend.tickets.add(now, pitch_id=ordered.id)
    sale = backend.tickets.add(now - timedelta(minutes=30))  # expired, without a pitch

    body = client.get("/v1/today").json()
    ideas = [
        (idea["pitch"] and idea["pitch"]["id"], idea["ticket"] and idea["ticket"]["order"]["id"])
        for idea in body["ideas"]
    ]
    assert ideas == [
        (str(ordered.id), str(newest.id)),
        (None, str(sale.id)),
        (str(blocked.id), None),
    ]
    states = [idea["ticket"]["state"] for idea in body["ideas"][:2]]
    assert states == ["awaiting_decision", "expired"]
    assert body["kill_switch_is_on"] is False


def test_nothing_new_today(client: TestClient) -> None:
    body = client.get("/v1/today").json()
    assert (body["ideas"], body["latest_run"]) == ([], None)


def test_a_run_that_was_cut_short_does_not_look_like_a_quiet_day(
    client: TestClient, backend: Backend, clock: FakeClock
) -> None:
    card = Scorecard(
        agent=AgentRole.FUNDAMENTALS,
        symbol="ACME",
        created_at=clock.now(),
        score=4,
        confidence=Decimal("0.6"),
        summary="Solid accounts",
        evidence=(),
    )
    gap = Gap(agent=AgentRole.SKEPTIC, reason=RejectionReason.MODEL_UNAVAILABLE)
    backend.runs.report = RunReport(
        started_at=clock.now(),
        finished_at=clock.now(),
        outcome=RunOutcome.CUT_SHORT,
        stopped_at=None,
        stopped_because=None,
        companies=(
            CompanyStudy(symbol="ACME", scorecards=(card,), skeptic_memo=None, gaps=(gap,)),
        ),
    )
    assert client.get("/v1/today").json()["latest_run"] == {
        "started_at": "2026-01-05T14:00:00Z",
        "outcome": "cut_short",
        "companies": 1,
        "undecided": 1,
    }
    [company] = client.get("/v1/runs/latest").json()["companies"]
    assert company["scorecards"][0]["summary"] == "Solid accounts"
    assert company["gaps"] == [{"agent": "skeptic", "reason": "model_unavailable"}]


def test_no_run_yet_is_not_found(client: TestClient) -> None:
    response = client.get("/v1/runs/latest")
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json()["error"]["code"] == "run_not_found"


def test_portfolio_writes_exact_decimals_and_utc_times(
    client: TestClient, backend: Backend, clock: FakeClock
) -> None:
    holding = Holding(
        symbol="ACME",
        kind=AssetKind.STOCK,
        quantity=Decimal("1.50"),
        average_cost=Decimal(30),
        market_price=Decimal(20),
        sector="industrials",
    )
    backend.orders.snapshot = PortfolioSnapshot(
        as_of=clock.now(), cash=Decimal("60.10"), holdings=(holding,)
    )
    backend.orders.review_reasons = {"ACME": ("Down 33%.",)}
    with backend() as needs:
        listing = Listing(symbol="ACME", name="Acme, Inc. Common Stock")
        ListingRepository(needs.connection, min_size=1).replace([listing], clock.now())
    body = client.get("/v1/portfolio").json()
    assert body["holdings"][0]["review_reasons"] == ["Down 33%."]
    assert body["as_of"] == "2026-01-05T14:00:00Z"
    assert (body["cash"], body["total_value"], body["unrealized_gain"]) == ("60.1", "90.1", "-15")
    assert body["holdings"][0]["name"] == "Acme, Inc."
    assert body["holdings"][0]["weight"] == "0.333"
    assert body["holdings"][0]["market_value"] == "30"


def test_a_holding_carries_the_latest_check_up_with_its_sources(
    client: TestClient, backend: Backend, clock: FakeClock
) -> None:
    share = {"quantity": Decimal(1), "average_cost": Decimal(1), "market_price": Decimal(1)}
    holding = Holding(symbol="ACME", kind=AssetKind.STOCK, **share)
    cdr = OtherHolding(
        name="Acme CDR", code="CA.ACME", quantity=Decimal(1), currency="CAD", tracks="ACME"
    )
    backend.orders.snapshot = PortfolioSnapshot(
        as_of=clock.now(), cash=Decimal(0), holdings=(holding,), other_holdings=(cdr,)
    )
    assert client.get("/v1/portfolio").json()["holdings"][0]["checkup"] is None
    fact = make_fact(clock.now(), id="n", source="news", source_url="https://example.com/a")
    with backend() as needs:
        needs.facts.add_many([fact])
    backend.research.checkups["ACME"] = Checkup(
        symbol="ACME",
        created_at=clock.now(),
        status=CheckupStatus.LOOK,
        headline="A large customer left",
        summary="Sales may fall",
        evidence=(make_evidence(fact_ids=("n",), numbers=()),),
        watch_for=("Another customer leaves",),
    )
    body = client.get("/v1/portfolio").json()
    shown = body["holdings"][0]["checkup"]
    assert (shown["status"], shown["headline"]) == ("look", "A large customer left")
    assert shown["sources"][0]["url"] == "https://example.com/a"
    assert body["other_holdings"][0]["checkup"] == shown


def test_empty_and_missing_portfolios_are_different(
    client: TestClient, backend: Backend, clock: FakeClock
) -> None:
    response = client.get("/v1/portfolio")
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert response.json()["error"]["code"] == "portfolio_unavailable"
    worthless = Holding(
        symbol="ACME",
        kind=AssetKind.ETF,
        quantity=Decimal(1),
        average_cost=Decimal(1),
        market_price=Decimal(0),
    )
    backend.orders.snapshot = PortfolioSnapshot(
        as_of=clock.now(), cash=Decimal(0), holdings=(worthless,)
    )
    [only] = client.get("/v1/portfolio").json()["holdings"]
    assert (only["weight"], only["name"]) == ("0", None)


def test_team_shows_findings_and_results(
    client: TestClient, backend: Backend, clock: FakeClock
) -> None:
    older, newer = (add_pitch(backend, clock.now() - timedelta(days=age)) for age in (2, 1))
    scorecard = Scorecard(
        agent=AgentRole.FUNDAMENTALS,
        symbol="ACME",
        created_at=clock.now(),
        score=4,
        confidence=Decimal("0.7"),
        summary="Solid",
        evidence=(EVIDENCE,),
    )
    memo = SkepticMemo(
        symbol="ACME",
        created_at=clock.now(),
        strongest_case="Growth is slowing",
        evidence=(EVIDENCE,),
        kill_criteria=("Sales fall",),
    )
    backend.research.findings[newer.id] = FakePitchResearch((scorecard,), memo)
    backend.performance.records = (TrackRecord(name="team", finished_ideas=0),)

    backend.performance.agents = (AgentRole.FILINGS,)

    body = client.get("/v1/team").json()
    [record] = body["agent_records"]
    assert (record["agent"], record["liked"]["finished_ideas"]) == ("filings", 0)
    assert body["track_records"][0]["average_return"] is None
    assert [item["pitch"]["id"] for item in body["research"]] == [str(newer.id), str(older.id)]
    assert body["research"][0]["scorecards"][0]["confidence"] == "0.7"
    assert body["research"][1]["skeptic_memo"] is None
    assert len(client.get("/v1/team", params={"limit": 1}).json()["research"]) == 1
    assert client.get(f"/v1/pitches/{newer.id}").json() == body["research"][0]


def test_unknown_pitch_is_not_found(client: TestClient) -> None:
    response = client.get("/v1/pitches/00000000-0000-0000-0000-000000000000")
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json()["error"]["code"] == "pitch_not_found"


def test_activity_pages_do_not_shift_when_something_happens(
    client: TestClient, backend: Backend, clock: FakeClock
) -> None:
    tickets = [backend.tickets.add(clock.now()) for _ in range(6)]
    for ticket in tickets[:5]:
        client.post(f"/v1/tickets/{ticket.id}/skip")
    seen: list[str] = []
    params: dict[str, Any] = {"limit": 2}
    while True:
        page = client.get("/v1/activity", params=params).json()
        seen += [item["order"]["id"] for item in page["items"]]
        if len(seen) == 2:
            client.post(f"/v1/tickets/{tickets[5].id}/skip")
        if page["next_cursor"] is None:
            break
        params["cursor"] = page["next_cursor"]
    assert seen == [str(ticket.id) for ticket in reversed(tickets[:5])]


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=51", "cursor=0", "cursor=x", "cursor=9223372036854775808"]
)
def test_bad_paging_is_rejected(client: TestClient, query: str) -> None:
    response = client.get("/v1/activity", params=dict([query.split("=")]))
    assert response.json()["error"]["code"] == "invalid_request"


def test_trade_counts(client: TestClient, backend: Backend, clock: FakeClock) -> None:
    days = (0, 7, 8, 365, 366)
    backend.orders.trade_times = [clock.now() - timedelta(days=age) for age in days]
    counts = client.get("/v1/trade-counts").json()
    assert counts == {"last_7_days": 2, "last_365_days": 4}


def test_committed_schema_is_current() -> None:
    committed = API_DOCS.with_name("openapi.json").read_text(encoding="utf-8")
    assert committed == render_schema(), (
        "Run: uv run python -m hedgefund.api.openapi > ../docs/openapi.json"
    )


def test_an_order_stays_on_the_screen_while_it_is_open(
    client: TestClient, backend: Backend, clock: FakeClock
) -> None:
    now = clock.now()
    friday = backend.tickets.add(now - timedelta(days=3), expires_at=now + timedelta(hours=1))
    backend.tickets.add(now - timedelta(days=3))
    [idea] = client.get("/v1/today").json()["ideas"]
    assert idea["ticket"]["order"]["id"] == str(friday.id)


def test_an_idea_names_its_sources_and_why_it_was_stopped(
    client: TestClient, backend: Backend, clock: FakeClock
) -> None:
    now = clock.now()
    pitch = add_pitch(backend, now)
    [cited] = pitch.evidence[0].fact_ids
    fact = Fact(
        id=cited,
        symbol="ACME",
        source="sec",
        source_url="https://www.sec.gov/filing",
        metric="revenue",
        value=Decimal(5),
        published_at=now,
        retrieved_at=now,
    )
    with backend() as needs:
        needs.facts.add_many([fact])
    backend.research.blocks[pitch.id] = ("The sector limit is reached.",)

    body = client.get(f"/v1/pitches/{pitch.id}").json()
    assert body["blocked_because"] == ["The sector limit is reached."]
    [source] = body["sources"]
    assert (source["fact_id"], source["source"], source["url"]) == (cited, "sec", fact.source_url)
    [idea] = client.get("/v1/today").json()["ideas"]
    assert idea["blocked_because"] == ["The sector limit is reached."]


def test_the_team_can_be_seen_before_its_first_run(client: TestClient) -> None:
    response = client.get("/v1/runs/latest/activity")
    assert response.is_success
    assert response.json()["outcome"] is None
