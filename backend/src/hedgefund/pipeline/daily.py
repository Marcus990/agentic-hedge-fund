"""One day's work: collect, choose, study, argue, decide and size.

Nothing here can place an order. The result is at most a few tickets that wait
for the owner's approval in the app.
"""

import sqlite3
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass

from hedgefund.agents.analyst import run_analyst
from hedgefund.agents.anthropic_model import AnthropicModel, ModelProfile, create_client
from hedgefund.agents.manager import Candidate, Decision, run_manager
from hedgefund.agents.model import LanguageModel
from hedgefund.agents.patience import PatientModel
from hedgefund.agents.roles import ANALYSTS
from hedgefund.agents.session import Accepted, AgentSession, Outcome, Rejected
from hedgefund.agents.skeptic import run_skeptic
from hedgefund.agents.spending import SpendingGuard
from hedgefund.broker.base import AccountDataError
from hedgefund.clock import Clock
from hedgefund.collectors.sec.companies import Company
from hedgefund.config import Settings
from hedgefund.db.daily_runs import DailyRun, DailyRunRepository
from hedgefund.db.model_calls import ModelCallRepository
from hedgefund.domain.portfolio import PortfolioSnapshot
from hedgefund.domain.records import RejectionReason, ResearchRun
from hedgefund.domain.research import Fact, Pitch
from hedgefund.pipeline.collection import CollectionPlan, Collector, Trends
from hedgefund.pipeline.desk import PaperDesk
from hedgefund.pipeline.run_log import Finished, RunLog, RunStoppedError
from hedgefund.pipeline.sources import Sources
from hedgefund.risk.results import Outcome as RiskOutcome

_NO_FACTS: tuple[Fact, ...] = ()


class NoAnswerError(RuntimeError):
    """The model did not give a usable answer, so the work has to be done again."""


class EmptyAccountError(RuntimeError):
    """Without money there is nothing to size, so research would be wasted."""


@dataclass(frozen=True)
class Team:
    """The models behind the agents."""

    analysts: LanguageModel
    deciders: LanguageModel
    """For the skeptic and the portfolio manager."""


def open_team(connection: sqlite3.Connection, settings: Settings, clock: Clock) -> Team:
    client = create_client(settings)
    guard = SpendingGuard(
        ModelCallRepository(connection),
        clock,
        daily_limit_usd=settings.model_daily_budget_usd,
        monthly_limit_usd=settings.model_monthly_budget_usd,
    )

    def model(name: str) -> LanguageModel:
        return PatientModel(AnthropicModel(client, guard, ModelProfile(name)))

    return Team(model(settings.research_model), model(settings.decision_model))


class DailyWork:
    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        *,
        desk: PaperDesk,
        sources: Sources,
        team: Team,
        plan: CollectionPlan,
    ) -> None:
        self._connection = connection
        self._clock = clock
        self._desk = desk
        self._collector = Collector(connection, clock, sources, plan)
        self._team = team

    def run(self) -> DailyRun:
        """Do every step that can be done, and record how it went."""
        log = RunLog(DailyRunRepository(self._connection), self._clock)
        with suppress(RunStoppedError):  # the log already says which step failed and why
            self._work(log)
        return log.finish()

    def _work(self, log: RunLog) -> None:
        collect = self._collector
        log.require("prices", collect.prices)
        log.attempt("listings", collect.listings, None)
        account = log.require("account", self._account)
        log.attempt("position reviews", lambda: self._review(account), None)
        companies = log.require("companies", collect.companies)
        held = {holding.symbol for holding in account.holdings}
        log.attempt("holdings", lambda: collect.sectors(sorted(held), companies), None)
        stocks = log.require("stocks", collect.stocks)
        log.attempt("company figures", lambda: collect.figures(stocks, companies), None)
        trends = log.attempt("trends", collect.trends, Trends())
        log.attempt("earnings calendar", collect.calendar, None)

        chosen = log.require(
            "shortlist", lambda: collect.shortlist(stocks, companies, trends.leads, held)
        )
        if not chosen:
            return
        log.require("filings", lambda: collect.filings(chosen))
        todays = [
            *log.require("fundamentals", lambda: collect.fundamentals(chosen)),
            *log.require("context", lambda: collect.attention(chosen, stocks)),
            *log.attempt("short interest", lambda: collect.short_interest(chosen), _NO_FACTS),
            *log.attempt("earnings dates", lambda: collect.earnings_dates(chosen), _NO_FACTS),
            *trends.facts,
        ]
        facts = log.require("facts", lambda: collect.file_away(chosen, todays))

        now = self._clock.now()
        run = ResearchRun(started_at=now, cutoff=now)
        self._desk.research.add_run(run)
        log.require("analysts", lambda: self._study(run, chosen, facts))
        log.require("skeptic", lambda: self._challenge(run, chosen, facts))
        decision = log.require("portfolio manager", lambda: self._decide(run, chosen, facts))
        unsized: frozenset[str] = frozenset()
        if decision.pitches:
            unsized = log.require("tickets", lambda: self._propose(decision.pitches))
        self._finish_studies(run, {company.symbol for company in chosen} - unsized)

    def _finish_studies(self, run: ResearchRun, symbols: Collection[str]) -> None:
        """Remember what need not be studied again soon. Unanswered questions still do."""
        unanswered = {
            attempt.symbol
            for attempt in self._desk.research.rejections(run.id)
            if attempt.reason is RejectionReason.MODEL_UNAVAILABLE
        }
        finished = sorted(set(symbols) - unanswered)
        self._desk.research.finish_studies(run.id, finished, self._clock.now())

    def _account(self) -> Finished[PortfolioSnapshot]:
        account = self._desk.snapshot()
        if account.total_value <= 0:
            raise EmptyAccountError("the paper account is empty; add practice money first")
        return Finished(account, f"{len(account.holdings)} holdings")

    def _review(self, account: PortfolioSnapshot) -> Finished[None]:
        reviews = self._desk.reviews(account)
        notes = [f"{symbol}: {' '.join(reasons)}" for symbol, reasons in reviews.items()]
        return Finished(None, "; ".join(notes) or "nothing to review")

    def _study(
        self, run: ResearchRun, chosen: Sequence[Company], facts: Mapping[str, tuple[Fact, ...]]
    ) -> Finished[None]:
        session = self._session(self._team.analysts)
        outcomes = [
            run_analyst(session, role, run, company.symbol, facts[company.symbol])
            for company in chosen
            for role in ANALYSTS
        ]
        return Finished(None, _tally(outcomes))

    def _challenge(
        self, run: ResearchRun, chosen: Sequence[Company], facts: Mapping[str, tuple[Fact, ...]]
    ) -> Finished[None]:
        session = self._session(self._team.deciders)
        outcomes = [
            run_skeptic(session, run, company.symbol, facts[company.symbol]) for company in chosen
        ]
        return Finished(None, _tally(outcomes))

    def _decide(
        self, run: ResearchRun, chosen: Sequence[Company], facts: Mapping[str, tuple[Fact, ...]]
    ) -> Finished[Decision]:
        decision = run_manager(
            self._session(self._team.deciders),
            run,
            [Candidate(company.symbol, company.name) for company in chosen],
            [fact for found in facts.values() for fact in found],
            portfolio=self._desk.snapshot(),
            limits=self._desk.preferences.limits,
        )
        lost = [attempt for attempt in decision.rejected if attempt.symbol is None]
        if lost:
            raise NoAnswerError(f"no usable answer: {' '.join(lost[0].problems)}")
        ideas = ", ".join(pitch.symbol for pitch in decision.pitches) or "no ideas"
        return Finished(decision, f"{ideas}, {len(decision.rejected)} rejected by checks")

    def _propose(self, pitches: Sequence[Pitch]) -> Finished[frozenset[str]]:
        """Size each pitch by itself. Returns the ones that could not be sized today."""
        notes, unsized = [], set()
        for pitch in pitches:
            try:
                sized = self._desk.propose(pitch)
            except AccountDataError as error:
                unsized.add(pitch.symbol)
                self._desk.research.set_block(pitch.id, [f"It could not be sized: {error}."])
                notes.append(f"{pitch.symbol}: not sized, {error}")
                continue
            if sized.ticket is not None:
                notes.append(f"{pitch.symbol}: {sized.ticket.quantity} shares await approval")
            else:
                blocks = sized.report.with_outcome(RiskOutcome.BLOCK)
                notes.append(f"{pitch.symbol}: {' '.join(block.reason for block in blocks)}")
        return Finished(frozenset(unsized), "; ".join(notes))

    def _session(self, model: LanguageModel) -> AgentSession:
        return AgentSession(model, self._desk.research, self._clock)


def _tally[Record](outcomes: Sequence[Outcome[Record]]) -> str:
    """Counts in words, or an error if the model never answered anything."""
    unanswered = [outcome for outcome in outcomes if _is_unanswered(outcome)]
    if unanswered and not any(isinstance(outcome, Accepted) for outcome in outcomes):
        raise NoAnswerError(f"{len(unanswered)} questions got no answer from the model")
    counts = Counter(
        "accepted"
        if isinstance(outcome, Accepted)
        else "unanswered"
        if _is_unanswered(outcome)
        else "rejected by checks"
        if isinstance(outcome, Rejected)
        else "without data"
        for outcome in outcomes
    )
    return ", ".join(f"{count} {name}" for name, count in counts.items())


def _is_unanswered(outcome: object) -> bool:
    return (
        isinstance(outcome, Rejected)
        and outcome.attempt.reason is RejectionReason.MODEL_UNAVAILABLE
    )
