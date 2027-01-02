"""What the screens read from the packages that own research, orders and scoring."""

from collections.abc import Collection, Mapping, Sequence, Sized
from datetime import datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from hedgefund.broker.moomoo_cloud import BrokerAccount
from hedgefund.broker.moomoo_orders import BrokerOrder
from hedgefund.domain.activity import TeamActivity
from hedgefund.domain.base import DomainModel, NonEmptyStr
from hedgefund.domain.checkups import Checkup
from hedgefund.domain.portfolio import OrderTicket, PortfolioSnapshot
from hedgefund.domain.records import RunReport
from hedgefund.domain.research import AgentRole, Pitch, Scorecard, SkepticMemo


class PitchResearch(Protocol):
    """What the team found before the portfolio manager wrote a pitch."""

    @property
    def scorecards(self) -> Sequence[Scorecard]: ...

    @property
    def skeptic_memo(self) -> SkepticMemo | None: ...


class ResearchReader(Protocol):
    def get_pitch(self, pitch_id: UUID) -> Pitch | None: ...

    def latest_pitches(self, limit: int) -> Sequence[Pitch]:
        """Newest first."""
        ...

    def research_for_pitch(self, pitch_id: UUID) -> PitchResearch | None: ...

    def block_reasons(self, account_id: UUID, pitch_id: UUID) -> Sequence[str]:
        """Why a pitch got no order in an account. Empty if it got one."""
        ...

    def latest_checkup(self, symbol: str) -> Checkup | None:
        """What the team last said about something the owner holds."""
        ...


class RunReader(Protocol):
    def latest(self) -> RunReport | None:
        """The latest daily run, which may still be going."""
        ...

    def activity(self) -> TeamActivity:
        """Every source and agent, and what each did in that run."""
        ...


class BrokerDirectory(Protocol):
    def allows_orders(self) -> bool:
        """Whether the owner has let this app send orders, when signing in at the broker."""
        ...

    def accounts(self) -> Sequence[BrokerAccount]:
        """The owner's accounts at the broker, or `AccountDataError`."""
        ...


class OrderReader(Protocol):
    def portfolio_snapshot(self) -> PortfolioSnapshot | None: ...

    def reviews(self, account: PortfolioSnapshot) -> Mapping[str, Sequence[str]]:
        """Reasons to look at a holding again, by symbol."""
        ...

    def tickets_since(self, moment: datetime) -> Sequence[OrderTicket]:
        """Tickets created at or after a moment, newest first."""
        ...

    def trades_since(self, moment: datetime) -> Sized: ...

    def progress(self, ticket_ids: Collection[UUID]) -> Mapping[UUID, BrokerOrder]:
        """What the broker shows for real orders that were sent. Empty for paper orders."""
        ...


class Results(DomainModel):
    """Results of finished ideas. Returns stay empty until something has finished."""

    finished_ideas: int
    unscored_ideas: int = 0
    """Finished, but without a price, which can hide a large loss."""
    average_return: Decimal | None = None
    index_return: Decimal | None = None


class TrackRecord(Results):
    """One group of ideas, after fees."""

    name: NonEmptyStr


class AgentRecord(DomainModel):
    """How stocks did after one analyst scored them, whether or not they became an idea.

    Without fees, because an opinion buys nothing. A neutral score predicts nothing.
    """

    agent: AgentRole
    liked: Results
    doubted: Results


class PerformanceReader(Protocol):
    def track_records(self) -> Sequence[TrackRecord]:
        """Every idea, and groups by what happened to it."""
        ...

    def agent_records(self) -> Sequence[AgentRecord]: ...
