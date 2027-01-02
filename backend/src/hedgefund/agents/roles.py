"""What each analyst may read and which evidence it may produce.

Roles are data. Every analyst runs through the same code in `analyst`, so a new
role needs a definition and a prompt, not another runner.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from fnmatch import fnmatchcase

from hedgefund.agents.prompts import Prompt
from hedgefund.domain.research import AgentRole, Evidence, EvidenceKind, Fact

_SHOWN = {"id", "source", "metric", "value", "unit", "text", "published_at"}


@dataclass(frozen=True)
class FactRule:
    """Facts an agent may read, and the kind of evidence they can back.

    Names are shell-style patterns that must match what the collectors write, which
    `tests/test_role_contracts.py` checks. Tying the kind to the source stops an agent
    from presenting news as if it came from a filing. A rule without a kind gives
    context, such as a price, that may be cited only beside a fact that has one.
    """

    source: str
    metric: str
    kind: EvidenceKind | None = None

    def allows(self, fact: Fact) -> bool:
        return fnmatchcase(fact.source, self.source) and fnmatchcase(fact.metric, self.metric)


@dataclass(frozen=True)
class RoleDefinition:
    agent: AgentRole
    prompt: Prompt
    rules: tuple[FactRule, ...]
    hidden_metrics: tuple[str, ...] = ()
    """Metrics to withhold even if a rule would allow them."""

    @property
    def evidence_kinds(self) -> frozenset[EvidenceKind]:
        return frozenset(rule.kind for rule in self.rules if rule.kind is not None)

    @property
    def sources(self) -> tuple[str, ...]:
        """Everywhere its facts come from, once each."""
        return tuple(dict.fromkeys(rule.source for rule in self.rules))

    def visible(self, facts: Iterable[Fact], symbol: str, cutoff: datetime) -> dict[str, Fact]:
        """Facts this role may use for one company, by id."""
        return {
            fact.id: fact
            for fact in facts
            if fact.symbol in {None, symbol}
            and max(fact.published_at, fact.retrieved_at) <= cutoff
            and not any(fnmatchcase(fact.metric, hidden) for hidden in self.hidden_metrics)
            and any(rule.allows(fact) for rule in self.rules)
        }

    def can_report(self, facts: Mapping[str, Fact]) -> bool:
        """Whether any fact could back evidence, rather than only add context."""
        return any(self._kinds(fact) for fact in facts.values())

    def describe(self, facts: Mapping[str, Fact]) -> list[dict[str, object]]:
        """What the agent sees of each fact, with the kinds of evidence it can back."""
        return [
            {
                **fact.model_dump(include=_SHOWN, exclude_none=True),
                "can_back": sorted(self._kinds(fact)),
            }
            for fact in facts.values()
        ]

    def check_kinds(
        self, evidence: Iterable[Evidence], facts: Mapping[str, Fact]
    ) -> tuple[str, ...]:
        """Problems with evidence labelled as something its facts cannot back."""
        problems: list[str] = []
        for item in evidence:
            backing = {
                fact_id: self._kinds(facts[fact_id])
                for fact_id in item.fact_ids
                if fact_id in facts
            }
            problems += [
                f"fact {fact_id!r} cannot back {item.kind} evidence"
                for fact_id, kinds in backing.items()
                if kinds and item.kind not in kinds
            ]
            if not any(backing.values()):
                problems.append(f"{item.kind} evidence cites only context")
        return tuple(problems)

    def _kinds(self, fact: Fact) -> frozenset[EvidenceKind]:
        return frozenset(
            rule.kind for rule in self.rules if rule.kind is not None and rule.allows(fact)
        )


def _analyst(
    agent: AgentRole,
    *rules: FactRule,
    hidden_metrics: tuple[str, ...] = (),
    version: int = 1,
    guides: tuple[str, ...] = (),
) -> RoleDefinition:
    """`guides` are prompts that explain a kind of fact which several roles read."""
    prompt = Prompt((f"{agent}.v{version}", "scorecard.v1", *guides, "evidence.v2"))
    return RoleDefinition(agent, prompt, rules, hidden_metrics)


_ANNOUNCEMENTS = "announcements.v1"
"""Every role that reads company announcements needs this, because that text is untrusted."""

_NEWS = "news.v1"
"""Needed by every role that reads news, for the same reason."""

_RECORDS = "public_records.v1"
"""Needed by every role that reads public records, for the same reason."""

_OWNERSHIP = "ownership.v2"
"""Needed by every role that reads who buys and sells the shares."""

_ECONOMY = "economy.v1"
"""Keeps every role that reads about the economy from forecasting it."""

_JOBS = "jobs.v1"
"""Needed by every role that reads job titles, which companies write."""

_OPINION_GUIDE = "opinions.v1"
"""Needed by every role that reads what Wall Street thinks."""

_SIGNALS = "signals.v2"
"""Needed by every role that reads technical signals."""

_ATTENTION = "attention.v1"
"""Needed by every role that reads how much a share is talked about."""

_GUIDES = (_ANNOUNCEMENTS, _NEWS, _RECORDS, _OWNERSHIP, _ECONOMY, _JOBS)
"""For the roles that read about the business from every source."""

_OPINIONS = (
    *(f"{start}rating{end}" for start in ("", "*[._]") for end in ("", "s", "[._]*", "s[._]*")),
    "*price_target*",
    "*recommendation*",
    "*consensus*",
)
"""Models tend to repeat ratings they are shown, so the core case never sees them.

"rating" must be a whole word, because "operating" contains it.
"""

ANALYSTS = (
    _analyst(
        AgentRole.FUNDAMENTALS,
        FactRule("sec", "fundamentals.*", EvidenceKind.FUNDAMENTALS),
        FactRule("valuation", "valuation.*", EvidenceKind.FUNDAMENTALS),
        FactRule("sec", "sec.report"),
        FactRule("massive", "*"),
        FactRule("economy", "economy.*"),
        FactRule("jobs", "jobs.*"),
        hidden_metrics=_OPINIONS,
        version=5,
        guides=(_ECONOMY, _JOBS),
    ),
    _analyst(
        AgentRole.FILINGS,
        FactRule("sec", "insiders.*", EvidenceKind.INSIDER_ACTIVITY),
        FactRule("sec", "sec.13d", EvidenceKind.MARKET_EVENT),
        FactRule("planned_sales", "planned_sales.*", EvidenceKind.MARKET_EVENT),
        FactRule("congress", "congress.*", EvidenceKind.MARKET_EVENT),
        FactRule("big_funds", "big_funds.*"),
        version=2,
        guides=(_OWNERSHIP,),
    ),
    _analyst(
        AgentRole.CATALYST,
        FactRule("sec", "sec.8k.*", EvidenceKind.MARKET_EVENT),
        FactRule("sec", "sec.report"),
        FactRule("alpha_vantage", "earnings.date_changed", EvidenceKind.MARKET_EVENT),
        FactRule("alpha_vantage", "earnings.next_date"),
        FactRule("news", "news.*", EvidenceKind.MARKET_EVENT),
        version=2,
        guides=(_ANNOUNCEMENTS, _NEWS),
    ),
    _analyst(
        AgentRole.REGULATORY,
        FactRule("contracts", "contracts.*", EvidenceKind.MARKET_EVENT),
        FactRule("trials", "trials.*", EvidenceKind.MARKET_EVENT),
        FactRule("recalls", "recalls.*", EvidenceKind.MARKET_EVENT),
        FactRule("sec", "fundamentals.revenue"),
        guides=(_RECORDS,),
    ),
    _analyst(
        AgentRole.TREND_SCOUT,
        FactRule("apple_charts", "*", EvidenceKind.PRODUCT_DEMAND),
        FactRule("steam", "*", EvidenceKind.PRODUCT_DEMAND),
        FactRule("wikipedia", "*", EvidenceKind.PRODUCT_DEMAND),
    ),
    _analyst(
        AgentRole.STREET,
        FactRule("analysts", "analysts.*", EvidenceKind.ANALYST_OPINION),
        FactRule("massive", "close"),
        guides=(_OPINION_GUIDE,),
    ),
    _analyst(
        AgentRole.TECHNICAL,
        FactRule("signals", "signals.*", EvidenceKind.PRICE_ACTION),
        FactRule("flows", "flows.*", EvidenceKind.PRICE_ACTION),
        FactRule("massive", "technicals.*", EvidenceKind.PRICE_ACTION),
        FactRule("massive", "*"),
        guides=(_SIGNALS,),
    ),
    _analyst(
        AgentRole.CREATOR_CROWD,
        FactRule("creator", "*", EvidenceKind.CREATOR_ATTENTION),
        FactRule("reddit", "reddit.*", EvidenceKind.CREATOR_ATTENTION),
        version=2,
        guides=(_ATTENTION,),
    ),
)

SKEPTIC = RoleDefinition(
    AgentRole.SKEPTIC,
    Prompt(("skeptic.v3", *_GUIDES, _OPINION_GUIDE, _SIGNALS, _ATTENTION, "evidence.v2")),
    (
        *(rule for role in ANALYSTS for rule in role.rules),
        FactRule("finra", "*", EvidenceKind.MARKET_EVENT),
    ),
)
"""Sees everything the analysts could, plus short interest."""

_ABOUT_IDEAS_ONLY = frozenset(
    {"creator", "apple_charts", "steam", "wikipedia", "reddit", "analysts", "signals", "flows"}
)
"""Attention, opinions and signals help to judge an idea, but say little about keeping a share
for years."""

MONITOR = RoleDefinition(
    AgentRole.POSITION_MONITOR,
    Prompt(("position_monitor.v1", *_GUIDES, "evidence.v2")),
    tuple(
        dict.fromkeys(
            rule for role in ANALYSTS for rule in role.rules if rule.source not in _ABOUT_IDEAS_ONLY
        )
    ),
    hidden_metrics=_OPINIONS,
)
"""Watches what the owner already holds. It is told names, and never an amount."""
