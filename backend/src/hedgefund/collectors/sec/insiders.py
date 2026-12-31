"""Finds several insiders buying the same stock at about the same time."""

import hashlib
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from hedgefund.collectors.sec.client import SOURCE, WWW, public_at
from hedgefund.collectors.sec.companies import Company
from hedgefund.db.filings import InsiderPurchase, InsiderReport
from hedgefund.domain.research import Fact


@dataclass(frozen=True)
class ClusterRule:
    """How many separate insiders must buy within how many days. Starting defaults."""

    min_insiders: int = 3
    window_days: int = 30

    def __post_init__(self) -> None:
        if self.min_insiders < 2 or self.window_days < 1:  # noqa: PLR2004
            raise ValueError("a cluster needs at least two insiders and one day")


@dataclass(frozen=True)
class Insider:
    """One independent buyer: a person, or related owners who report together."""

    names: tuple[str, ...]
    roles: tuple[str, ...]
    value: Decimal
    first_public_on: date


@dataclass(frozen=True)
class InsiderCluster:
    issuer_cik: int
    first_trade_on: date
    last_trade_on: date
    insiders: tuple[Insider, ...]
    total_shares: Decimal
    total_value: Decimal
    knowable_at: datetime
    """When enough insiders had been published for anyone to see a cluster."""
    updated_at: datetime
    """When the last purchase counted here was published. The totals are not older."""
    accession_numbers: tuple[str, ...]


@dataclass(frozen=True)
class _Lot:
    buyer: int
    purchase: InsiderPurchase
    report: InsiderReport


_Trade = tuple[date, Decimal, Decimal]


def find_clusters(
    reports: Iterable[InsiderReport], rule: ClusterRule, known_by: datetime
) -> tuple[InsiderCluster, ...]:
    """Clusters in one company's reports as visible at `known_by`, oldest first.

    Windows never overlap, so no purchase is counted in two clusters. Where relatedness or
    an amendment is unclear, the count errs low: a missed cluster costs less than a false one.
    """
    visible = [report for report in reports if public_at(report.public_on) <= known_by]
    if len({report.issuer_cik for report in visible}) > 1:
        raise ValueError("clusters are found for one company at a time")
    lots = sorted(_lots(_in_force(visible)), key=lambda lot: lot.purchase.traded_on)
    clusters = []
    position = 0
    while position < len(lots):
        end = lots[position].purchase.traded_on + timedelta(days=rule.window_days)
        window = [lot for lot in lots[position:] if lot.purchase.traded_on < end]
        if len({lot.buyer for lot in window}) >= rule.min_insiders:
            clusters.append(_cluster(window, rule))
            position += len(window)
        else:
            position += 1
    return tuple(clusters)


def _in_force(reports: Collection[InsiderReport]) -> list[InsiderReport]:
    """Drop every report that a later amendment replaces.

    An amendment names only the date of the original, not its number. It replaces the
    whole original, since adding the two together could count a purchase twice.
    """
    ordered = sorted(reports, key=lambda r: (r.public_on, r.is_amendment, r.accession_number))
    return [
        report
        for index, report in enumerate(ordered)
        if not any(_replaces(later, report) for later in ordered[index + 1 :])
    ]


def _replaces(later: InsiderReport, earlier: InsiderReport) -> bool:
    if not later.is_amendment or not _owner_ciks(later) & _owner_ciks(earlier):
        return False
    if later.period_of_report == earlier.period_of_report:
        return True
    original = later.amends_filed_on
    return original is not None and original in (earlier.filed_on, earlier.amends_filed_on)


def _owner_ciks(report: InsiderReport) -> set[int]:
    return {owner.cik for owner in report.owners}


def _lots(reports: list[InsiderReport]) -> list[_Lot]:
    """Purchases with their independent buyer, each real purchase once.

    A buyer who reports the same purchase in two filings made it once. Equal lines inside
    one filing are separate trades, so the filing listing the most of them sets the count.
    """
    buyers = _buyers(reports)
    copies: defaultdict[tuple[int, _Trade], list[list[_Lot]]] = defaultdict(list)
    for report in reports:
        buyer = buyers[report.owners[0].cik]
        lines: defaultdict[_Trade, list[_Lot]] = defaultdict(list)
        for purchase in report.purchases:
            lines[_trade(purchase)].append(_Lot(buyer, purchase, report))
        for trade, lots in lines.items():
            copies[buyer, trade].append(lots)
    return [lot for filings in copies.values() for lot in max(filings, key=len)]


def _trade(purchase: InsiderPurchase) -> _Trade:
    return purchase.traded_on, purchase.shares, purchase.price


def _buyers(reports: list[InsiderReport]) -> dict[int, int]:
    """Map every owner to one representative of the group it buys with.

    Owners are related if they sign one filing. They are also related if separate filings
    show an identical trade and at least one holds it indirectly, which is how a fund and
    its manager each report the fund's purchase. Two directors who each bought the same
    amount directly, as in a share offering, stay separate.
    """
    parent = {owner.cik: owner.cik for report in reports for owner in report.owners}

    def root(cik: int) -> int:
        while parent[cik] != cik:
            cik = parent[cik]
        return cik

    signers: defaultdict[_Trade, list[int]] = defaultdict(list)
    indirect = set()
    for report in reports:
        first = report.owners[0].cik
        for owner in report.owners[1:]:
            parent[root(owner.cik)] = root(first)
        for purchase in report.purchases:
            signers[_trade(purchase)].append(first)
            if purchase.indirect:
                indirect.add(_trade(purchase))
    for trade in indirect:
        for signer in signers[trade]:
            parent[root(signer)] = root(signers[trade][0])
    return {cik: root(cik) for cik in parent}


def _cluster(lots: list[_Lot], rule: ClusterRule) -> InsiderCluster:
    by_buyer: defaultdict[int, list[_Lot]] = defaultdict(list)
    for lot in lots:
        by_buyer[lot.buyer].append(lot)
    insiders = sorted(
        (_insider(bought) for bought in by_buyer.values()),
        key=lambda insider: (insider.first_public_on, insider.names),
    )
    return InsiderCluster(
        issuer_cik=lots[0].report.issuer_cik,
        first_trade_on=lots[0].purchase.traded_on,
        last_trade_on=lots[-1].purchase.traded_on,
        insiders=tuple(insiders),
        total_shares=sum((lot.purchase.shares for lot in lots), Decimal(0)),
        total_value=_value(lots),
        knowable_at=public_at(insiders[rule.min_insiders - 1].first_public_on),
        updated_at=public_at(max(lot.report.public_on for lot in lots)),
        accession_numbers=tuple(sorted({lot.report.accession_number for lot in lots})),
    )


def _insider(lots: list[_Lot]) -> Insider:
    owners = [owner for lot in lots for owner in lot.report.owners]
    return Insider(
        names=tuple(sorted({owner.name for owner in owners})),
        roles=tuple(sorted({role for owner in owners for role in owner.roles})),
        value=_value(lots),
        first_public_on=min(lot.report.public_on for lot in lots),
    )


def _value(lots: Iterable[_Lot]) -> Decimal:
    return sum((lot.purchase.shares * lot.purchase.price for lot in lots), Decimal(0))


def cluster_facts(
    company: Company, cluster: InsiderCluster, retrieved_at: datetime
) -> tuple[Fact, ...]:
    """The number of buyers and their total, with who bought and which filings show it.

    The id covers the content, so a cluster that grows becomes a new pair of facts.
    """
    buyers = "; ".join(
        f"{' and '.join(insider.names)} ({', '.join(insider.roles) or 'role not given'})"
        for insider in cluster.insiders
    )
    text = (
        f"{len(cluster.insiders)} insiders bought on the open market from "
        f"{cluster.first_trade_on} to {cluster.last_trade_on}, publicly knowable from "
        f"{cluster.knowable_at:%Y-%m-%d %H:%M} UTC: {buyers}. "
        f"Filings: {', '.join(cluster.accession_numbers)}"
    )
    digest = hashlib.sha256(f"{text}|{cluster.total_value}".encode()).hexdigest()[:16]
    url = f"{WWW}/cgi-bin/browse-edgar?action=getcompany&CIK={company.padded_cik}&type=4"
    measured = (
        ("insiders.cluster_buyers", Decimal(len(cluster.insiders)), "insiders"),
        ("insiders.cluster_value", cluster.total_value, "USD"),
    )
    return tuple(
        Fact(
            id=f"sec:{metric}:{company.symbol}:{cluster.first_trade_on}:{digest}",
            symbol=company.symbol,
            source=SOURCE,
            source_url=url,
            metric=metric,
            value=value,
            text=text,
            unit=unit,
            published_at=cluster.updated_at,
            retrieved_at=retrieved_at,
        )
        for metric, value, unit in measured
    )
