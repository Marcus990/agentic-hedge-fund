"""Describes the latest daily run, so that a day without ideas explains itself."""

import sqlite3

from hedgefund.clock import Clock
from hedgefund.collectors.sec.yearly import yearly_profits
from hedgefund.db.daily_runs import DailyRun, DailyRunRepository, RunStatus, StepStatus, is_going
from hedgefund.db.facts import FactRepository
from hedgefund.db.listings import ListingRepository
from hedgefund.db.research import ResearchRepository
from hedgefund.domain.activity import TeamActivity
from hedgefund.domain.records import CompanyStudy, Gap, RunOutcome, RunReport
from hedgefund.pipeline.activity import StoredActivity
from hedgefund.pipeline.run_log import ABANDONED_AFTER


class StoredRuns:
    def __init__(
        self, connection: sqlite3.Connection, research: ResearchRepository, clock: Clock
    ) -> None:
        self._runs = DailyRunRepository(connection)
        self._listings = ListingRepository(connection)
        self._facts = FactRepository(connection)
        self._research = research
        self._clock = clock
        self._activity = StoredActivity(connection, research, clock)

    def activity(self) -> TeamActivity:
        return self._activity.describe(self.latest())

    def latest(self) -> RunReport | None:
        run = self._runs.latest()
        if run is None:
            return None
        companies = self._companies(run)
        failed = next(
            (step for step in run.steps if step.required and step.status is StepStatus.FAILED),
            None,
        )
        return RunReport(
            started_at=run.started_at,
            finished_at=run.finished_at,
            outcome=self._outcome(run, companies),
            stopped_at=None if failed is None else failed.name,
            stopped_because=None if failed is None else failed.detail,
            companies=companies,
        )

    def _outcome(self, run: DailyRun, companies: tuple[CompanyStudy, ...]) -> RunOutcome:
        if run.status is RunStatus.FAILED:
            return RunOutcome.STOPPED
        if run.finished_at is None:
            going = is_going(run, self._clock.now(), abandoned_after=ABANDONED_AFTER)
            return RunOutcome.RUNNING if going else RunOutcome.STOPPED
        if all(company.reached_a_decision for company in companies):
            return RunOutcome.FINISHED
        return RunOutcome.CUT_SHORT

    def _companies(self, run: DailyRun) -> tuple[CompanyStudy, ...]:
        """Empty until the run begins its research."""
        research = self._research.latest_run()
        if research is None or research.started_at < run.started_at:
            return ()
        rejections = self._research.rejections(research.id)
        return tuple(
            CompanyStudy(
                symbol=symbol,
                company_name=self._listings.company_name(symbol),
                scorecards=self._research.scorecards(research.id, symbol),
                skeptic_memo=self._research.memo(research.id, symbol),
                gaps=tuple(
                    Gap(agent=attempt.agent, reason=attempt.reason)
                    for attempt in rejections
                    if attempt.symbol == symbol
                ),
                yearly_profits=yearly_profits(
                    self._facts.for_symbol(symbol, known_by=research.cutoff)
                ),
            )
            for symbol in self._research.symbols_in(research.id)
        )
