"""Read-only data for the Today, Portfolio, Team and Activity screens."""

from collections.abc import Iterable, Sequence
from datetime import timedelta
from decimal import Decimal
from http import HTTPStatus
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Query

from hedgefund.api.dependencies import AccountDesk, ChosenDesk, Dependencies, Needs
from hedgefund.api.errors import ApiError
from hedgefund.api.readers import AgentRecord, TrackRecord
from hedgefund.api.routes.approvals import TicketView
from hedgefund.api.schemas import OrderView, PlainDecimal, ResponseBody
from hedgefund.db.approvals import ActivityKind
from hedgefund.db.facts import FactRepository
from hedgefund.domain.activity import TeamActivity
from hedgefund.domain.base import UtcDatetime
from hedgefund.domain.checkups import CheckupStatus
from hedgefund.domain.portfolio import AssetKind, Holding, OtherHolding, OtherKind
from hedgefund.domain.records import RunOutcome, RunReport
from hedgefund.domain.research import Evidence, Pitch, Scorecard, SkepticMemo
from hedgefund.market_days import LONGEST_OPEN

router = APIRouter()

TODAY = timedelta(hours=24)
_MAX_PAGE = 50
_REAL_ORDERS_ARE_OFF = "Real orders are off for this account."
_MAX_ROW_ID = 2**63 - 1

PageSize = Annotated[int, Query(ge=1, le=_MAX_PAGE)]


class Idea(ResponseBody):
    """A pitch, an order, or both. A pitch without an order was stopped by the rules."""

    pitch: Pitch | None
    ticket: TicketView | None
    blocked_because: tuple[str, ...]
    """Why the rules stopped it. Empty if there is an order."""


class RunSummary(ResponseBody):
    """How the latest run went. Without it, a run that was cut short looks like a quiet day."""

    started_at: UtcDatetime
    outcome: RunOutcome
    companies: int
    undecided: int
    """Companies whose research did not get as far as the portfolio manager."""

    @classmethod
    def of(cls, report: RunReport) -> Self:
        undecided = sum(not company.reached_a_decision for company in report.companies)
        return cls(
            started_at=report.started_at,
            outcome=report.outcome,
            companies=len(report.companies),
            undecided=undecided,
        )


class TodayView(ResponseBody):
    ideas: tuple[Idea, ...]
    kill_switch_is_on: bool
    latest_run: RunSummary | None
    """Empty until the first run."""


class SourceView(ResponseBody):
    """Where a cited fact came from."""

    fact_id: str
    source: str
    url: str | None
    published_at: UtcDatetime


class CheckupView(ResponseBody):
    """What the team last said about a company or fund that is held."""

    status: CheckupStatus
    headline: str
    summary: str
    evidence: tuple[Evidence, ...]
    sources: tuple[SourceView, ...]
    watch_for: tuple[str, ...]
    created_at: UtcDatetime


class HoldingView(ResponseBody):
    symbol: str
    name: str | None
    """Of the company or fund. Empty if it is no longer on the list of US stocks."""
    kind: AssetKind
    sector: str | None
    quantity: PlainDecimal
    sellable_shares: int
    """Whole shares that no open order has promised away."""
    average_cost: PlainDecimal
    market_price: PlainDecimal
    market_value: PlainDecimal
    unrealized_gain: PlainDecimal
    weight: PlainDecimal
    opened_at: UtcDatetime | None
    review_reasons: tuple[str, ...]
    """Why to look at this holding again. Usually empty, and never an instruction to sell."""
    stopped_trading: bool
    """No order can sell it, but the owner can close it at what the company paid."""
    checkup: CheckupView | None
    """Empty until the team has found something to read about it."""


class OtherHoldingView(ResponseBody):
    """Cannot be traded here. Amounts are in `currency`, unless the name says otherwise."""

    name: str
    code: str
    symbol: str
    """The code without its market. Other markets use the same letters for other companies."""
    kind: OtherKind
    quantity: PlainDecimal
    currency: str
    average_cost: PlainDecimal | None
    market_price: PlainDecimal | None
    market_value: PlainDecimal | None
    unrealized_gain: PlainDecimal | None
    us_dollar_value: PlainDecimal | None
    weight: PlainDecimal | None
    tracks: str | None
    """The US stock behind a CDR. The CDR counts toward the limits for that company."""
    checkup: CheckupView | None
    """Of the company behind a CDR. The team has no data on other Canadian holdings."""


class PortfolioView(ResponseBody):
    as_of: UtcDatetime
    cash: PlainDecimal
    total_value: PlainDecimal
    unrealized_gain: PlainDecimal
    holdings: tuple[HoldingView, ...]
    other_holdings: tuple[OtherHoldingView, ...]
    can_sell: bool
    """Whether an order to sell can be prepared here."""


class PitchView(ResponseBody):
    pitch: Pitch
    scorecards: tuple[Scorecard, ...]
    skeptic_memo: SkepticMemo | None
    sources: tuple[SourceView, ...]
    """One for each fact that the pitch, the skeptic or an analyst cites."""
    blocked_because: tuple[str, ...]


class TeamView(ResponseBody):
    track_records: tuple[TrackRecord, ...]
    agent_records: tuple[AgentRecord, ...]
    research: tuple[PitchView, ...]


class ActivityItem(ResponseBody):
    id: int
    kind: ActivityKind
    occurred_at: UtcDatetime
    order: OrderView | None
    details: tuple[str, ...]


class ActivityPage(ResponseBody):
    items: tuple[ActivityItem, ...]
    next_cursor: int | None


class TradeCounts(ResponseBody):
    last_7_days: int
    last_365_days: int


@router.get("/today", tags=["today"])
def today(needs: Needs, desk: ChosenDesk) -> TodayView:
    """Ideas from the last 24 hours, newest first, with the newest order for each pitch.

    An order that is still open is always shown, such as Friday evening's on a Sunday.
    """
    now = needs.clock.now()
    since = now - TODAY
    ideas: list[tuple[UtcDatetime, Idea]] = []
    seen: set[UUID] = set()
    tickets = desk.orders.tickets_since(now - LONGEST_OPEN)
    progress = desk.orders.progress({ticket.id for ticket in tickets})
    for ticket in tickets:
        if ticket.created_at < since and ticket.is_expired(now):
            continue
        if ticket.pitch_id in seen:
            continue
        pitch = None
        if ticket.pitch_id is not None:
            seen.add(ticket.pitch_id)
            pitch = needs.research.get_pitch(ticket.pitch_id)
        view = TicketView.of(needs.approvals.status_of(ticket), progress.get(ticket.id))
        ideas.append((ticket.created_at, Idea(pitch=pitch, ticket=view, blocked_because=())))
    for pitch in needs.research.latest_pitches(_MAX_PAGE):
        # An idea from before the account existed was never judged for it.
        if pitch.created_at >= max(since, desk.account.created_at) and pitch.id not in seen:
            reasons = _blocked(needs, desk, pitch)
            idea = Idea(pitch=pitch, ticket=None, blocked_because=reasons)
            ideas.append((pitch.created_at, idea))
    ideas.sort(key=lambda dated: dated[0], reverse=True)
    report = needs.runs.latest()
    return TodayView(
        ideas=tuple(idea for _, idea in ideas),
        kill_switch_is_on=needs.kill_switch.state().is_on,
        latest_run=None if report is None else RunSummary.of(report),
    )


@router.get("/runs/latest", tags=["today"])
def latest_run(needs: Needs) -> RunReport:
    """What the team did last, company by company, even if no idea came of it."""
    report = needs.runs.latest()
    if report is None:
        raise ApiError(HTTPStatus.NOT_FOUND, "run_not_found", "The team has not run yet.")
    return report


@router.get("/runs/latest/activity", tags=["today"])
def team_activity(needs: Needs) -> TeamActivity:
    """Where the data comes from, which agent reads it, and who is working right now."""
    return needs.runs.activity()


@router.get("/portfolio", tags=["portfolio"])
def portfolio(needs: Needs, desk: ChosenDesk) -> PortfolioView:
    """The latest account snapshot. Show `as_of`, because it may be old."""
    snapshot = desk.orders.portfolio_snapshot()
    if snapshot is None:
        raise ApiError(
            HTTPStatus.SERVICE_UNAVAILABLE,
            "portfolio_unavailable",
            "The Mac has no account data yet.",
        )
    total = snapshot.total_value
    if snapshot.reported_total is not None:
        total = snapshot.reported_total
    reviews = desk.orders.reviews(snapshot)
    return PortfolioView(
        as_of=snapshot.as_of,
        cash=snapshot.cash,
        total_value=total,
        unrealized_gain=sum(map(_gain, snapshot.holdings), Decimal(0))
        + sum(
            (o.in_us_dollars(o.unrealized_gain) or Decimal(0) for o in snapshot.other_holdings),
            Decimal(0),
        ),
        holdings=tuple(
            _holding_view(
                holding,
                total,
                reviews.get(holding.symbol, ()),
                name=needs.listings.company_name(holding.symbol),
                stopped_trading=desk.positions is not None
                and desk.positions.silent_position(holding.symbol) is not None,
                checkup=_checkup_view(needs, holding.symbol),
            )
            for holding in snapshot.holdings
        ),
        other_holdings=tuple(
            _other_holding_view(
                other,
                total,
                None if other.tracks is None else _checkup_view(needs, other.tracks),
            )
            for other in snapshot.other_holdings
        ),
        can_sell=desk.sales is not None,
    )


def _gain(holding: Holding) -> Decimal:
    return holding.quantity * (holding.market_price - holding.average_cost)


def _checkup_view(needs: Dependencies, symbol: str) -> CheckupView | None:
    checkup = needs.research.latest_checkup(symbol)
    if checkup is None:
        return None
    cited = (fact_id for item in checkup.evidence for fact_id in item.fact_ids)
    return CheckupView(
        **checkup.model_dump(exclude={"id", "symbol", "evidence"}),
        evidence=checkup.evidence,
        sources=_sources(needs.facts, cited),
    )


def _other_holding_view(
    other: OtherHolding, total: Decimal, checkup: CheckupView | None
) -> OtherHoldingView:
    value = other.in_us_dollars(other.market_value)
    return OtherHoldingView(
        **other.model_dump(exclude={"us_dollars_per_unit", "sector"}),
        symbol=other.code.partition(".")[2] or other.code,
        unrealized_gain=other.unrealized_gain,
        us_dollar_value=None if value is None else value.quantize(Decimal("0.01")),
        weight=None if value is None else _weight(value, total),
        checkup=checkup,
    )


def _weight(value: Decimal, total: Decimal) -> Decimal:
    return (value / total if total else Decimal(0)).quantize(Decimal("0.0001"))


def _holding_view(
    holding: Holding,
    total: Decimal,
    reasons: Sequence[str],
    *,
    name: str | None,
    stopped_trading: bool,
    checkup: CheckupView | None,
) -> HoldingView:
    return HoldingView(
        **holding.model_dump(exclude={"free_quantity"}),
        sellable_shares=int(holding.sellable),
        name=name,
        market_value=holding.market_value,
        unrealized_gain=_gain(holding),
        weight=_weight(holding.market_value, total),
        review_reasons=tuple(reasons),
        stopped_trading=stopped_trading,
        checkup=checkup,
    )


def _pitch_view(needs: Dependencies, desk: AccountDesk, pitch: Pitch) -> PitchView:
    research = needs.research.research_for_pitch(pitch.id)
    scorecards = () if research is None else tuple(research.scorecards)
    memo = None if research is None else research.skeptic_memo
    evidence = [*pitch.evidence, *(() if memo is None else memo.evidence)]
    evidence += [item for card in scorecards for item in card.evidence]
    cited = [fact_id for item in evidence for fact_id in item.fact_ids]
    return PitchView(
        pitch=pitch,
        scorecards=scorecards,
        skeptic_memo=memo,
        sources=_sources(needs.facts, cited),
        blocked_because=_blocked(needs, desk, pitch),
    )


def _blocked(needs: Dependencies, desk: AccountDesk, pitch: Pitch) -> tuple[str, ...]:
    if desk.sales is None:
        return (_REAL_ORDERS_ARE_OFF,)
    return tuple(needs.research.block_reasons(desk.account.id, pitch.id))


def _sources(facts: FactRepository, fact_ids: Iterable[str]) -> tuple[SourceView, ...]:
    found = (facts.get(fact_id) for fact_id in dict.fromkeys(fact_ids))
    return tuple(
        SourceView(
            fact_id=fact.id,
            source=fact.source,
            url=fact.source_url,
            published_at=fact.published_at,
        )
        for fact in found
        if fact is not None
    )


@router.get("/pitches/{pitch_id}", tags=["team"])
def get_pitch(pitch_id: UUID, needs: Needs, desk: ChosenDesk) -> PitchView:
    pitch = needs.research.get_pitch(pitch_id)
    if pitch is None:
        raise ApiError(HTTPStatus.NOT_FOUND, "pitch_not_found", "This idea does not exist.")
    return _pitch_view(needs, desk, pitch)


@router.get("/team", tags=["team"])
def team(needs: Needs, desk: ChosenDesk, limit: PageSize = 10) -> TeamView:
    """Results so far, and what each agent found for the latest pitches."""
    return TeamView(
        track_records=tuple(needs.performance.track_records()),
        agent_records=tuple(needs.performance.agent_records()),
        research=tuple(
            _pitch_view(needs, desk, pitch) for pitch in needs.research.latest_pitches(limit)
        ),
    )


@router.get("/activity", tags=["activity"])
def activity(
    needs: Needs,
    cursor: Annotated[int | None, Query(ge=1, le=_MAX_ROW_ID)] = None,
    limit: PageSize = 20,
) -> ActivityPage:
    """What happened, newest first. Pass `next_cursor` back to read older entries."""
    entries = needs.activity.page(before=cursor, limit=limit + 1)
    items = []
    for entry in entries[:limit]:
        ticket = None if entry.ticket_id is None else needs.tickets.get_ticket(entry.ticket_id)
        items.append(
            ActivityItem(
                id=entry.id,
                kind=entry.kind,
                occurred_at=entry.occurred_at,
                order=None if ticket is None else OrderView.of(ticket),
                details=entry.details,
            )
        )
    return ActivityPage(
        items=tuple(items), next_cursor=items[-1].id if len(entries) > limit else None
    )


@router.get("/trade-counts", tags=["activity"])
def trade_counts(needs: Needs, desk: ChosenDesk) -> TradeCounts:
    now = needs.clock.now()
    return TradeCounts(
        last_7_days=len(desk.orders.trades_since(now - timedelta(days=7))),
        last_365_days=len(desk.orders.trades_since(now - timedelta(days=365))),
    )
