"""Shows the latest run as a team at work: its sources, its agents and what flows between."""

import sqlite3
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from hedgefund.agents.roles import ANALYSTS, MONITOR, SKEPTIC
from hedgefund.clock import Clock
from hedgefund.db.daily_runs import DailyRun, DailyRunRepository, StepStatus, is_going
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.activity import (
    ActivityState,
    AgentActivity,
    AgentTask,
    Inflow,
    SourceActivity,
    SourceStep,
    TeamActivity,
)
from hedgefund.domain.records import ResearchRun, RunPurpose, RunReport
from hedgefund.domain.research import AgentRole
from hedgefund.pipeline.run_log import ABANDONED_AFTER

_RECORDS = ("contracts", "trials", "recalls", "planned_sales", "jobs")
_VIEWS = ("valuation", "analysts", "signals", "flows", "reddit")

STEP_SOURCES: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "prices": ("massive",),
        "listings": ("massive",),
        "dividends": ("massive",),
        "account": ("moomoo",),
        "companies": ("sec",),
        "holdings": ("sec",),
        "company figures": ("sec",),
        "trends": ("apple_charts", "steam", "wikipedia"),
        "earnings calendar": ("alpha_vantage",),
        "congress trades": ("congress",),
        "economy": ("economy",),
        "big funds": ("big_funds",),
        "filings": ("sec",),
        "fundamentals": ("sec", "valuation"),
        "context": ("creator",),
        "short interest": ("finra",),
        "earnings dates": ("alpha_vantage",),
        "news": ("news",),
        "public records": (*_RECORDS, *_VIEWS),
        "your holdings": ("moomoo",),
        "filings of holdings": ("sec",),
        "figures of holdings": ("sec", "valuation"),
        "news of holdings": ("news",),
        "records of holdings": (*_RECORDS, "valuation"),
        "earnings of holdings": ("alpha_vantage",),
    }
)
"""Where each step gets its data. A step that only works with stored data is not listed."""

_ANALYST_ROLES = tuple(role.agent for role in ANALYSTS)


@dataclass(frozen=True)
class _Member:
    """An agent's fixed place in the team."""

    agent: AgentRole
    step: str
    reads: tuple[str, ...] = ()
    hears: tuple[AgentRole, ...] = ()


TEAM = (
    *(_Member(role.agent, "analysts", role.sources) for role in ANALYSTS),
    _Member(MONITOR.agent, "check-ups", MONITOR.sources),
    _Member(SKEPTIC.agent, "skeptic", SKEPTIC.sources, _ANALYST_ROLES),
    _Member(
        AgentRole.PORTFOLIO_MANAGER,
        "portfolio manager",
        hears=(*_ANALYST_ROLES, AgentRole.SKEPTIC),
    ),
)


class StoredActivity:
    def __init__(
        self, connection: sqlite3.Connection, research: ResearchRepository, clock: Clock
    ) -> None:
        self._runs = DailyRunRepository(connection)
        self._research = research
        self._clock = clock

    def describe(self, report: RunReport | None) -> TeamActivity:
        """The team in the run that `report` is about."""
        run = self._runs.latest()
        going = run is not None and is_going(
            run, self._clock.now(), abandoned_after=ABANDONED_AFTER
        )
        return TeamActivity(
            outcome=None if report is None else report.outcome,
            started_at=None if run is None else run.started_at,
            finished_at=None if run is None else run.finished_at,
            current_step=run.current_step if run is not None and going else None,
            sources=_sources(run, going=going),
            agents=self._agents(run, going=going),
        )

    def _agents(self, run: DailyRun | None, *, going: bool) -> tuple[AgentActivity, ...]:
        tasks: list[AgentTask] = []
        accepted: Counter[AgentRole] = Counter()
        rejected: Counter[AgentRole] = Counter()
        for research in self._research_of(run):
            tasks += self._research.tasks.in_run(research.id)
            accepted.update(self._research.count_accepted(research.id))
            accepted[AgentRole.POSITION_MONITOR] += self._research.checkups.count(research.id)
            rejected.update(item.agent for item in self._research.rejections(research.id))
        return tuple(
            _agent(
                member,
                run,
                [task for task in tasks if task.agent is member.agent],
                accepted=accepted.get(member.agent, 0),
                rejected=rejected.get(member.agent, 0),
                going=going,
            )
            for member in TEAM
        )

    def _research_of(self, run: DailyRun | None) -> tuple[ResearchRun, ...]:
        """Both for the holdings and for ideas. Empty until the run begins either."""
        if run is None:
            return ()
        latest = (self._research.latest_run(purpose) for purpose in RunPurpose)
        return tuple(
            item for item in latest if item is not None and item.started_at >= run.started_at
        )


def _agent(
    member: _Member,
    run: DailyRun | None,
    tasks: Sequence[AgentTask],
    *,
    accepted: int,
    rejected: int,
    going: bool,
) -> AgentActivity:
    current = next((task for task in tasks if going and task.finished_at is None), None)
    step = None
    if run is not None:
        step = next((step for step in run.steps if step.name == member.step), None)
    if current is not None:
        state = ActivityState.WORKING
    elif going and step is None:
        state = ActivityState.WAITING
    elif accepted:
        state = ActivityState.DONE
    elif rejected or (step is not None and step.status is StepStatus.FAILED and tasks):
        state = ActivityState.FAILED
    elif tasks:  # the portfolio manager may answer that nothing is good enough
        state = ActivityState.DONE
    else:
        state = ActivityState.IDLE
    given: Counter[str] = Counter()
    for task in tasks:
        given.update(task.sources)
    return AgentActivity(
        agent=member.agent,
        state=state,
        symbol=None if current is None else current.symbol,
        accepted=accepted,
        rejected=rejected,
        reads=tuple(
            Inflow(source=source, facts=given[source] if tasks else None) for source in member.reads
        ),
        hears=member.hears,
    )


def _sources(run: DailyRun | None, *, going: bool) -> tuple[SourceActivity, ...]:
    names = dict.fromkeys(name for sources in STEP_SOURCES.values() for name in sources)
    return tuple(_source(name, run, going=going) for name in names)


def _source(name: str, run: DailyRun | None, *, going: bool) -> SourceActivity:
    mine = {step for step, sources in STEP_SOURCES.items() if name in sources}
    done = [step for step in run.steps if step.name in mine] if run is not None else []
    if run is not None and going and run.current_step in mine:
        state = ActivityState.WORKING
    elif any(step.status is StepStatus.FAILED for step in done):
        state = ActivityState.FAILED
    elif done:
        state = ActivityState.DONE
    else:
        state = ActivityState.WAITING if going else ActivityState.IDLE
    return SourceActivity(
        source=name,
        state=state,
        steps=tuple(
            SourceStep(
                name=step.name,
                detail=step.detail,
                failed=step.status is StepStatus.FAILED,
                finished_at=step.finished_at,
            )
            for step in done
        ),
    )
