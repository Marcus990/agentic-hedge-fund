"""Agents must recognise the facts that the real collectors write.

A renamed metric would otherwise leave an analyst silently without data.
"""

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from hedgefund.agents.roles import ANALYSTS, SKEPTIC, RoleDefinition
from hedgefund.collectors.sec.client import SecClient
from hedgefund.collectors.sec.companies import Company
from hedgefund.collectors.sec.events import read_report
from hedgefund.collectors.sec.fundamentals import fundamental_facts, fundamentals_as_of
from hedgefund.collectors.sec.insiders import ClusterRule, cluster_facts, find_clusters
from hedgefund.collectors.sec.xbrl import Observation, Period
from hedgefund.db.filings import Filing, FilingKind, InsiderOwner, InsiderPurchase, InsiderReport
from hedgefund.db.prices import PriceSummary, SplitHistory
from hedgefund.domain.research import HARD_EVIDENCE, AgentRole, EvidenceKind, Fact
from hedgefund.screener.facts import price_facts

ACME = Company(symbol="ACME", cik=1, name="Acme")
DAY = date(2025, 12, 15)
ROLES = {role.agent: role for role in ANALYSTS}


def kinds(role: RoleDefinition, facts: Iterable[Fact], now: datetime) -> set[EvidenceKind | None]:
    """The evidence each visible fact can back. None marks context."""
    facts = tuple(facts)
    assert facts, "the collector produced nothing to check"
    visible = role.visible(facts, ACME.symbol, now)
    assert set(visible) == {fact.id for fact in facts}, f"{role.agent} misses some facts"
    return {rule.kind for fact in facts for rule in role.rules if rule.allows(fact)}


def insider_facts(now: datetime) -> tuple[Fact, ...]:
    reports = [
        InsiderReport(
            accession_number=f"0000000001-25-{number:06}",
            issuer_cik=ACME.cik,
            filed_on=DAY,
            public_on=DAY,
            period_of_report=DAY,
            is_amendment=False,
            owners=(InsiderOwner(cik=number, name=f"Owner {number}", roles=("director",)),),
            purchases=(
                InsiderPurchase(
                    traded_on=DAY, shares=Decimal(number), price=Decimal(10), indirect=False
                ),
            ),
        )
        for number in (10, 11, 12)
    ]
    [cluster] = find_clusters(reports, ClusterRule(), now)
    return cluster_facts(ACME, cluster, now)


def filing(kind: FilingKind, form: str) -> Filing:
    return Filing(
        accession_number="0000000001-25-000001",
        symbol=ACME.symbol,
        cik=ACME.cik,
        kind=kind,
        form=form,
        filed_on=DAY,
        public_on=DAY,
        path="edgar/data/1/0000000001-25-000001.txt",
    )


def test_fundamentals_analyst_reads_company_figures(now: datetime) -> None:
    assets = Observation("Assets", Period(DAY, DAY), Decimal(100), DAY)
    facts = fundamental_facts(ACME, fundamentals_as_of([assets], now), now)
    assert kinds(ROLES[AgentRole.FUNDAMENTALS], facts, now) == {EvidenceKind.FUNDAMENTALS}


def test_filings_analyst_reads_insider_clusters(now: datetime) -> None:
    found = kinds(ROLES[AgentRole.FILINGS], insider_facts(now), now)
    assert found == {EvidenceKind.INSIDER_ACTIVITY}


def test_prices_are_only_context(now: datetime) -> None:
    summary = PriceSummary(
        symbol=ACME.symbol,
        as_of=DAY,
        close=Decimal(20),
        average_dollar_volume=Decimal(50_000_000),
        momentum=Decimal("0.1"),
        splits=SplitHistory(since=DAY, through=DAY),
    )
    facts = price_facts([summary], retrieved_at=now)
    assert kinds(ROLES[AgentRole.FUNDAMENTALS], facts, now) == {None}


@pytest.mark.parametrize("agent", [AgentRole.FUNDAMENTALS, AgentRole.FILINGS, AgentRole.CATALYST])
def test_a_filed_report_is_context_and_never_evidence(now: datetime, agent: AgentRole) -> None:
    client: SecClient = None  # type: ignore[assignment]  # this reader makes no request
    facts = read_report(client, filing(FilingKind.ANNUAL_REPORT, "10-K"), now)
    assert kinds(ROLES[agent], facts, now) == {None}


@pytest.mark.parametrize("source", ["apple_charts", "steam", "wikipedia", "creator"])
def test_only_filings_count_as_hard_evidence(now: datetime, source: str) -> None:
    fact = Fact(
        id="soft",
        source=source,
        metric="anything",
        value=Decimal(1),
        published_at=now - timedelta(days=1),
        retrieved_at=now,
    )
    assert not kinds(SKEPTIC, [fact], now) & HARD_EVIDENCE
