"""A phone, a clock and an API over a real database file, for tests."""

from collections.abc import Collection, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from hedgefund.agents.selection import ModelDefaults
from hedgefund.api.dependencies import AccountDesk, Dependencies
from hedgefund.api.readers import AgentRecord, Results, TrackRecord
from hedgefund.approvals.closing import SilentPosition
from hedgefund.approvals.encoding import encode_base64url
from hedgefund.approvals.execution import ExecutionReceipt, RiskVerdict
from hedgefund.approvals.selling import PlannedSale
from hedgefund.broker.moomoo_cloud import BrokerAccount
from hedgefund.broker.moomoo_orders import BrokerOrder
from hedgefund.db.connection import connect
from hedgefund.db.orders import PositionClosure
from hedgefund.domain.accounts import PRACTICE_ACCOUNT_ID, Account
from hedgefund.domain.activity import TeamActivity
from hedgefund.domain.checkups import Checkup
from hedgefund.domain.portfolio import OrderSide, OrderTicket, PortfolioSnapshot
from hedgefund.domain.records import RunReport
from hedgefund.domain.research import AgentRole, Pitch, Scorecard, SkepticMemo

PRACTICE = {"account_id": str(PRACTICE_ACCOUNT_ID)}
"""Query parameters that choose the practice account."""

API_DOCS = Path(__file__).parents[3] / "docs" / "API.md"
P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


@dataclass
class FakeClock:
    current: datetime

    def now(self) -> datetime:
        return self.current

    def advance(self, **parts: float) -> None:
        self.current += timedelta(**parts)


@dataclass
class Phone:
    """A device key like the one behind Face ID."""

    key: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )

    @property
    def public_key(self) -> str:
        point = self.key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        return encode_base64url(point)

    def sign(self, challenge: dict[str, Any], *, high_s: bool = False, **changes: str) -> str:
        """Follow docs/API.md from the challenge alone, as the app does.

        `changes` makes the phone sign something other than what it was asked to.
        """
        parts = challenge | changes
        names = ("purpose", "nonce", "subject", "digest", "decision")
        lines = ["agentic-hedge-fund/signed-action/v1", *(parts[name] for name in names)]
        der = self.key.sign("\n".join(lines).encode(), ec.ECDSA(SHA256()))
        r, s = decode_dss_signature(der)
        if (s > P256_ORDER // 2) != high_s:
            s = P256_ORDER - s
        return encode_base64url(r.to_bytes(32) + s.to_bytes(32))

    def answer(self, challenge: dict[str, Any], **changes: str) -> dict[str, str]:
        return {"nonce": challenge["nonce"], "signature": self.sign(challenge, **changes)}


@dataclass
class FakeTickets:
    tickets: dict[UUID, OrderTicket] = field(default_factory=dict)

    def add(self, now: datetime, **changes: Any) -> OrderTicket:
        values: dict[str, Any] = {
            "account_id": PRACTICE_ACCOUNT_ID,
            "symbol": "ACME",
            "side": OrderSide.BUY,
            "quantity": 10,
            "limit_price": Decimal("42.50"),
            "created_at": now,
            "expires_at": now + timedelta(minutes=15),
        }
        ticket = OrderTicket(**(values | changes))
        self.tickets[ticket.id] = ticket
        return ticket

    def get_ticket(self, ticket_id: UUID) -> OrderTicket | None:
        return self.tickets.get(ticket_id)


@dataclass
class FakeRisk:
    verdict: RiskVerdict = field(default_factory=lambda: RiskVerdict(allowed=True))

    def recheck(self, ticket: OrderTicket) -> RiskVerdict:  # noqa: ARG002
        return self.verdict


@dataclass
class FakeBroker:
    """Remembers orders across restarts. `failure` is raised once, before or after placing."""

    orders: dict[UUID, OrderTicket] = field(default_factory=dict)
    submissions: int = 0
    failure: BaseException | None = None
    fail_after_placing: bool = False

    def find(self, ticket_id: UUID) -> ExecutionReceipt | None:
        return self._receipt(ticket_id) if ticket_id in self.orders else None

    def submit(self, ticket: OrderTicket) -> ExecutionReceipt:
        self.submissions += 1
        failure, self.failure = self.failure, None
        if failure is not None and not self.fail_after_placing:
            raise failure
        self.orders.setdefault(ticket.id, ticket)
        if failure is not None:
            raise failure
        return self._receipt(ticket.id)

    def _receipt(self, ticket_id: UUID) -> ExecutionReceipt:
        return ExecutionReceipt(reference=f"paper-{ticket_id}")


@dataclass(frozen=True)
class FakePitchResearch:
    scorecards: tuple[Scorecard, ...]
    skeptic_memo: SkepticMemo | None


@dataclass
class FakeResearch:
    pitches: list[Pitch] = field(default_factory=list)
    findings: dict[UUID, FakePitchResearch] = field(default_factory=dict)
    blocks: dict[UUID, tuple[str, ...]] = field(default_factory=dict)
    checkups: dict[str, Checkup] = field(default_factory=dict)

    def get_pitch(self, pitch_id: UUID) -> Pitch | None:
        return next((pitch for pitch in self.pitches if pitch.id == pitch_id), None)

    def latest_pitches(self, limit: int) -> list[Pitch]:
        return sorted(self.pitches, key=lambda pitch: pitch.created_at, reverse=True)[:limit]

    def research_for_pitch(self, pitch_id: UUID) -> FakePitchResearch | None:
        return self.findings.get(pitch_id)

    def latest_checkup(self, symbol: str) -> Checkup | None:
        return self.checkups.get(symbol)

    def block_reasons(self, account_id: UUID, pitch_id: UUID) -> tuple[str, ...]:  # noqa: ARG002
        return self.blocks.get(pitch_id, ())


@dataclass
class FakeOrders:
    tickets: FakeTickets
    snapshot: PortfolioSnapshot | None = None
    trade_times: list[datetime] = field(default_factory=list)
    review_reasons: dict[str, tuple[str, ...]] = field(default_factory=dict)
    broker_orders: dict[UUID, BrokerOrder] = field(default_factory=dict)

    def portfolio_snapshot(self) -> PortfolioSnapshot | None:
        return self.snapshot

    def tickets_since(self, moment: datetime) -> list[OrderTicket]:
        recent = [t for t in self.tickets.tickets.values() if t.created_at >= moment]
        return sorted(recent, key=lambda ticket: ticket.created_at, reverse=True)

    def reviews(self, account: PortfolioSnapshot) -> dict[str, tuple[str, ...]]:  # noqa: ARG002
        return self.review_reasons

    def trades_since(self, moment: datetime) -> list[datetime]:
        return [time for time in self.trade_times if time >= moment]

    def progress(self, ticket_ids: Collection[UUID]) -> dict[UUID, BrokerOrder]:
        return {key: order for key, order in self.broker_orders.items() if key in ticket_ids}


@dataclass
class FakePositions:
    silent: dict[str, SilentPosition] = field(default_factory=dict)
    closures: list[PositionClosure] = field(default_factory=list)

    def holds(self, symbol: str) -> bool:
        return symbol == "HELD"

    def silent_position(self, symbol: str) -> SilentPosition | None:
        return self.silent.get(symbol)

    def close_position(self, closure: PositionClosure) -> None:
        self.closures.append(closure)


@dataclass
class FakeSales:
    """Sells at 10 dollars. Its orders are open for an hour."""

    tickets: FakeTickets
    clock: FakeClock
    held: dict[str, int] = field(default_factory=lambda: {"HELD": 10})
    has_price: bool = True
    is_allowed: bool = True

    def shares_held(self, symbol: str) -> int:
        return self.held.get(symbol, 0)

    def plan_sale(self, symbol: str, quantity: int) -> PlannedSale | None:
        if not self.has_price:
            return None
        now = self.clock.now()
        ticket = OrderTicket(
            account_id=PRACTICE_ACCOUNT_ID,
            symbol=symbol,
            side=OrderSide.SELL,
            quantity=quantity,
            limit_price=Decimal(10),
            created_at=now,
            expires_at=now + timedelta(hours=1),
        )
        return PlannedSale(ticket=ticket, warnings=("Bought lately.",), is_allowed=self.is_allowed)

    def add_ticket(self, ticket: OrderTicket) -> None:
        self.tickets.tickets[ticket.id] = ticket

    def tickets_since(self, moment: datetime) -> list[OrderTicket]:
        return [t for t in self.tickets.tickets.values() if t.created_at >= moment]


@dataclass
class FakeRuns:
    report: RunReport | None = None

    def latest(self) -> RunReport | None:
        return self.report

    def activity(self) -> TeamActivity:
        return TeamActivity(
            outcome=None,
            started_at=None,
            finished_at=None,
            current_step=None,
            sources=(),
            agents=(),
        )


NO_RESULTS = Results(finished_ideas=0)


@dataclass
class FakePerformance:
    records: tuple[TrackRecord, ...] = ()
    agents: tuple[AgentRole, ...] = ()

    def track_records(self) -> tuple[TrackRecord, ...]:
        return self.records

    def agent_records(self) -> tuple[AgentRecord, ...]:
        return tuple(
            AgentRecord(agent=agent, liked=NO_RESULTS, doubted=NO_RESULTS) for agent in self.agents
        )


class NoBrokerAccounts:
    """`test_live_accounts.py` uses the real connection instead."""

    def accounts(self) -> tuple[BrokerAccount, ...]:
        return ()

    def allows_orders(self) -> bool:
        return False


@dataclass
class Backend:
    """Opens a fresh connection per request, as the real composition must."""

    path: Path
    clock: FakeClock
    tickets: FakeTickets = field(default_factory=FakeTickets)
    risk: FakeRisk = field(default_factory=FakeRisk)
    broker: FakeBroker = field(default_factory=FakeBroker)
    research: FakeResearch = field(default_factory=FakeResearch)
    runs: FakeRuns = field(default_factory=FakeRuns)
    performance: FakePerformance = field(default_factory=FakePerformance)
    positions: FakePositions = field(default_factory=FakePositions)

    def __post_init__(self) -> None:
        self.orders = FakeOrders(self.tickets)
        self.sales = FakeSales(self.tickets, self.clock)

    def open_desk(self, account: Account) -> AccountDesk:
        """The same fakes for every account, because only the pipeline keeps them apart."""
        return AccountDesk(account, self.orders, self.positions, self.sales)

    @contextmanager
    def __call__(self) -> Iterator[Dependencies]:
        with closing(connect(self.path)) as connection:
            yield Dependencies(
                model_defaults=ModelDefaults("research", "decision"),
                connection=connection,
                clock=self.clock,
                tickets=self.tickets,
                risk=self.risk,
                executor=self.broker,
                research=self.research,
                runs=self.runs,
                open_desk=self.open_desk,
                broker=NoBrokerAccounts(),
                performance=self.performance,
            )
