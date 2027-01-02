"""One day's work: collect, choose, study, argue, decide and size.

Nothing here can place an order. The result is at most a few tickets that wait
for the owner's approval in the app.
"""

import sqlite3
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta

from hedgefund.agents.analyst import run_analyst
from hedgefund.agents.manager import Candidate, Decision, run_manager
from hedgefund.agents.model import LanguageModel
from hedgefund.agents.monitor import run_monitor
from hedgefund.agents.roles import ANALYSTS, MONITOR
from hedgefund.agents.selection import ROLES, ModelDefaults
from hedgefund.agents.session import Accepted, AgentSession, Outcome, Rejected
from hedgefund.agents.skeptic import run_skeptic
from hedgefund.broker.base import AccountDataError
from hedgefund.broker.moomoo_session import NotConnectedError
from hedgefund.clock import Clock
from hedgefund.collectors.sec.companies import Company, CompanyDirectory
from hedgefund.config import Settings
from hedgefund.db.agent_models import AgentModels
from hedgefund.db.daily_runs import DailyRun, DailyRunRepository
from hedgefund.db.prices import PriceSummary
from hedgefund.domain.accounts import AccountMode
from hedgefund.domain.checkups import Subject
from hedgefund.domain.influence import Influence, Level
from hedgefund.domain.portfolio import PortfolioSnapshot
from hedgefund.domain.records import RejectionReason, ResearchRun, RunPurpose
from hedgefund.domain.research import AgentRole, Fact, Pitch
from hedgefund.pipeline.collection import CollectionPlan, Collector, Trends
from hedgefund.pipeline.desks import Desks
from hedgefund.pipeline.models import ModelShelf
from hedgefund.pipeline.order_desk import OrderDesk
from hedgefund.pipeline.run_log import Finished, RunLog, RunStoppedError
from hedgefund.pipeline.sources import Sources
from hedgefund.risk.results import Outcome as RiskOutcome

_CHECK_AGAIN_AFTER = timedelta(days=7)
_NEWSWORTHY = frozenset({"sec", "news", "contracts", "trials", "recalls"})
"""Sources that bring events. Prices and ratios change every day, which is not news."""

_NO_FACTS: tuple[Fact, ...] = ()
_NOTHING: tuple[Subject, ...] = ()

type Accounts = dict[OrderDesk, PortfolioSnapshot]
"""The accounts that have money in them, and what each held when the run began."""

_REAL_ORDERS_WERE_OFF = "Real orders were off for this account when the team decided."


class NoAnswerError(RuntimeError):
    """The model did not give a usable answer, so the work has to be done again."""


class EmptyAccountError(RuntimeError):
    """Without money there is nothing to size, so research would be wasted."""


@dataclass(frozen=True)
class Team:
    """The models behind the agents."""

    models: Mapping[AgentRole, LanguageModel]


def open_team(connection: sqlite3.Connection, settings: Settings, clock: Clock) -> Team:
    shelf = ModelShelf(connection, settings, clock)
    defaults = ModelDefaults(settings.research_model, settings.decision_model)
    choices = AgentModels(connection).current()
    names = {role: defaults.resolve(choices, role) for role in ROLES}
    opened = {name: shelf.open(name) for name in set(names.values())}
    return Team({role: opened[name] for role, name in names.items()})


class DailyWork:
    def __init__(
        self,
        connection: sqlite3.Connection,
        clock: Clock,
        *,
        desks: Desks,
        sources: Sources,
        team: Team,
        plan: CollectionPlan,
    ) -> None:
        self._connection = connection
        self._clock = clock
        self._desks = desks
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
        log.attempt("dividends", lambda: collect.dividends(self._desks.measured_symbols()), None)
        log.attempt("dividend payments", self._pay_dividends, None)
        accounts = log.require("account", self._value_accounts)
        log.attempt("position reviews", lambda: self._review(accounts), None)
        companies = log.require("companies", collect.companies)
        held = {symbol for account in accounts.values() for symbol in account.symbols}
        log.attempt("holdings", lambda: collect.sectors(sorted(held), companies), None)
        stocks = log.require("stocks", collect.stocks)
        log.attempt("company figures", lambda: collect.figures(stocks, companies), None)
        trends = log.attempt("trends", collect.trends, Trends())
        log.attempt("earnings calendar", collect.calendar, None)
        log.attempt("congress trades", collect.congress, None)
        log.attempt("big funds", collect.big_funds, None)
        economy = log.attempt("economy", collect.economy, _NO_FACTS)
        self._check_holdings(log, accounts, stocks, companies, economy)

        chosen = log.require(
            "shortlist", lambda: collect.shortlist(stocks, companies, trends.leads, held)
        )
        if not chosen:
            return
        symbols = [company.symbol for company in chosen]
        log.require("filings", lambda: collect.filings(chosen))
        todays = [
            *log.require("fundamentals", lambda: collect.fundamentals(chosen, stocks)),
            *log.require("context", lambda: collect.attention(chosen, stocks)),
            *log.attempt("short interest", lambda: collect.short_interest(chosen), _NO_FACTS),
            *log.attempt("earnings dates", lambda: collect.earnings_dates(symbols), _NO_FACTS),
            *log.attempt("news", lambda: collect.news(symbols), _NO_FACTS),
            *log.attempt(
                "public records", lambda: collect.records(list(map(_subject, chosen))), _NO_FACTS
            ),
            *trends.facts,
            *economy,
        ]
        facts = log.require("facts", lambda: collect.file_away(symbols, todays))

        influence = self._desks.influence.current()
        now = self._clock.now()
        run = ResearchRun(started_at=now, cutoff=now)
        self._desks.research.add_run(run)
        log.require("analysts", lambda: self._study(run, chosen, facts, influence))
        log.require("skeptic", lambda: self._challenge(run, chosen, facts))
        decision = log.require(
            "portfolio manager", lambda: self._decide(run, chosen, facts, accounts, influence)
        )
        unsized: frozenset[str] = frozenset()
        if decision.pitches:
            unsized = log.require("tickets", lambda: self._propose(decision.pitches, accounts))
        self._finish_studies(run, {company.symbol for company in chosen} - unsized)

    def _check_holdings(
        self,
        log: RunLog,
        accounts: Accounts,
        stocks: Sequence[PriceSummary],
        companies: CompanyDirectory,
        economy: Sequence[Fact],
    ) -> None:
        """Look for news about what is already held. The search for ideas never waits on it."""
        collect = self._collector
        held = log.attempt("your holdings", lambda: self._held(accounts), _NOTHING)
        if not held:
            return
        symbols = [subject.symbol for subject in held]
        priced = {stock.symbol for stock in stocks}
        found = (companies.find(symbol) for symbol in symbols if symbol in priced)
        owned = [company for company in found if company is not None]
        if owned:
            log.attempt("filings of holdings", lambda: collect.filings(owned), None)
        todays = [
            *log.attempt(
                "figures of holdings", lambda: collect.fundamentals(owned, stocks), _NO_FACTS
            ),
            *log.attempt("news of holdings", lambda: collect.news(symbols), _NO_FACTS),
            *log.attempt("records of holdings", lambda: collect.records(held, MONITOR), _NO_FACTS),
            *log.attempt(
                "earnings of holdings", lambda: collect.earnings_dates(symbols), _NO_FACTS
            ),
            *log.attempt("prices of holdings", lambda: collect.movements(symbols), _NO_FACTS),
            *economy,
        ]
        log.attempt("check-ups", lambda: self._check_up(held, todays), None)

    def _held(self, accounts: Accounts) -> Finished[tuple[Subject, ...]]:
        """What any account holds, real ones included, without saying how much or where."""
        symbols = {symbol for account in accounts.values() for symbol in account.symbols}
        known = {desk.account.id for desk in accounts}
        problems = []
        for account in self._desks.real_accounts():
            if account.id in known:
                continue
            try:
                symbols |= self._desks.live(account).snapshot().symbols
            except (AccountDataError, NotConnectedError) as error:
                problems.append(f"{account.name}: {error}")
        held = self._collector.subjects(symbols)
        return Finished(held, "; ".join([f"{len(held)} companies and funds", *problems]))

    def _check_up(self, held: Sequence[Subject], todays: Sequence[Fact]) -> Finished[None]:
        facts = self._collector.file_away([item.symbol for item in held], todays).value
        now = self._clock.now()
        run = ResearchRun(started_at=now, cutoff=now, purpose=RunPurpose.CHECKUP)
        self._desks.research.add_run(run)
        session = self._session(self._team.models[AgentRole.POSITION_MONITOR])
        due = [item for item in held if self._is_due(item.symbol, facts[item.symbol], now)]
        outcomes = [run_monitor(session, run, item, facts[item.symbol]) for item in due]
        quiet = len(held) - len(due)
        return Finished(None, f"{_tally(outcomes)}; {quiet} without anything new")

    def _is_due(self, symbol: str, facts: Sequence[Fact], now: datetime) -> bool:
        """Whether there is news since the last check-up, or that was long ago."""
        last = self._desks.research.checkups.latest(symbol)
        if last is None or now - last.created_at >= _CHECK_AGAIN_AFTER:
            return True
        known = self._collector.known_before(symbol, last.created_at)
        return any(fact.source in _NEWSWORTHY and fact.id not in known for fact in facts)

    def _finish_studies(self, run: ResearchRun, symbols: Collection[str]) -> None:
        """Remember what need not be studied again soon. Unanswered questions still do."""
        unanswered = {
            attempt.symbol
            for attempt in self._desks.research.rejections(run.id)
            if attempt.reason is RejectionReason.MODEL_UNAVAILABLE
        }
        finished = sorted(set(symbols) - unanswered)
        self._desks.research.finish_studies(run.id, finished, self._clock.now())

    def _value_accounts(self) -> Finished[Accounts]:
        """Every account with money in it. One that cannot be valued must not stop the rest.

        Real accounts come last and count only if they take orders. The practice ones
        decide whether there is work to do.
        """
        valued: Accounts = {}
        notes, problems = [], []
        takes_orders = [a for a in self._desks.real_accounts() if self._desks.takes_orders(a)]
        for desk in (*self._desks.all(), *map(self._desks.live, takes_orders)):
            try:
                account = desk.snapshot()
            except (AccountDataError, NotConnectedError) as error:
                problems.append(f"{desk.account.name}: {error}")
                continue
            if account.total_value > 0:
                valued[desk] = account
                notes.append(f"{desk.account.name}: {len(account.holdings)} holdings")
        if not any(_is_practice(desk) for desk in valued):
            if problems:
                raise AccountDataError("; ".join(problems))
            raise EmptyAccountError("every account is empty; add practice money first")
        return Finished(valued, "; ".join([*notes, *problems]))

    def _pay_dividends(self) -> Finished[None]:
        notes = [
            f"{desk.account.name}: US${payment.amount} from {payment.dividend.symbol}"
            for desk in self._desks.all()
            for payment in desk.pay_dividends()
        ]
        return Finished(None, "; ".join(notes) or "none due")

    def _review(self, accounts: Accounts) -> Finished[None]:
        notes = [
            f"{desk.account.name}, {symbol}: {' '.join(reasons)}"
            for desk, account in accounts.items()
            for symbol, reasons in desk.reviews(account).items()
        ]
        return Finished(None, "; ".join(notes) or "nothing to review")

    def _study(
        self,
        run: ResearchRun,
        chosen: Sequence[Company],
        facts: Mapping[str, tuple[Fact, ...]],
        influence: Influence,
    ) -> Finished[None]:
        outcomes = [
            run_analyst(
                self._session(self._team.models[role.agent]),
                role,
                run,
                company.symbol,
                influence.usable(facts[company.symbol]),
            )
            for company in chosen
            for role in ANALYSTS
            if influence.of_agent(role.agent) is not Level.OFF
        ]
        return Finished(None, _tally(outcomes))

    def _challenge(
        self, run: ResearchRun, chosen: Sequence[Company], facts: Mapping[str, tuple[Fact, ...]]
    ) -> Finished[None]:
        session = self._session(self._team.models[AgentRole.SKEPTIC])
        outcomes = [
            run_skeptic(session, run, company.symbol, facts[company.symbol]) for company in chosen
        ]
        return Finished(None, _tally(outcomes))

    def _decide(
        self,
        run: ResearchRun,
        chosen: Sequence[Company],
        facts: Mapping[str, tuple[Fact, ...]],
        accounts: Accounts,
        influence: Influence,
    ) -> Finished[Decision]:
        """Choose once, with the first practice account in mind. The rules then judge each.

        What a real account holds is never shown to the manager. Only the monitor learns
        the names, as ADR 0005 explains.
        """
        desk, portfolio = next(item for item in accounts.items() if _is_practice(item[0]))
        decision = run_manager(
            self._session(self._team.models[AgentRole.PORTFOLIO_MANAGER]),
            run,
            [Candidate(company.symbol, company.name) for company in chosen],
            [fact for found in facts.values() for fact in found],
            portfolio=portfolio,
            limits=desk.preferences.limits,
            influence=influence,
        )
        lost = [attempt for attempt in decision.rejected if attempt.symbol is None]
        if lost:
            raise NoAnswerError(f"no usable answer: {' '.join(lost[0].problems)}")
        ideas = ", ".join(pitch.symbol for pitch in decision.pitches) or "no ideas"
        return Finished(decision, f"{ideas}, {len(decision.rejected)} rejected by checks")

    def _propose(self, pitches: Sequence[Pitch], accounts: Accounts) -> Finished[frozenset[str]]:
        """Size each pitch for each account. Returns the ones that could not be sized today."""
        notes, unsized = [], set()
        for desk in accounts:
            for pitch in pitches:
                name = f"{desk.account.name}, {pitch.symbol}"
                try:
                    sized = desk.propose(pitch)
                except (AccountDataError, NotConnectedError) as error:
                    if _is_practice(desk):  # moomoo alone is no reason to research it again
                        unsized.add(pitch.symbol)
                    reasons = [f"It could not be sized: {error}."]
                    self._desks.research.set_block(desk.account.id, pitch.id, reasons)
                    notes.append(f"{name}: not sized, {error}")
                    continue
                if sized.ticket is not None:
                    notes.append(f"{name}: {sized.ticket.quantity} shares await approval")
                else:
                    blocks = sized.report.with_outcome(RiskOutcome.BLOCK)
                    notes.append(f"{name}: {' '.join(block.reason for block in blocks)}")
        for account in self._desks.real_accounts():
            if not self._desks.takes_orders(account):
                for pitch in pitches:
                    self._desks.research.set_block(account.id, pitch.id, [_REAL_ORDERS_WERE_OFF])
        return Finished(frozenset(unsized), "; ".join(notes))

    def _session(self, model: LanguageModel) -> AgentSession:
        return AgentSession(model, self._desks.research, self._clock)


def _subject(company: Company) -> Subject:
    return Subject(symbol=company.symbol, name=company.name, is_fund=False)


def _is_practice(desk: OrderDesk) -> bool:
    return desk.account.mode is AccountMode.PAPER


def _tally[Record](outcomes: Sequence[Outcome[Record]]) -> str:
    """Counts in words, or an error if the model never answered anything."""
    asked = [outcome for outcome in outcomes if isinstance(outcome, Accepted | Rejected)]
    unanswered = [outcome for outcome in asked if _is_unanswered(outcome)]
    if unanswered and len(unanswered) == len(asked):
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
