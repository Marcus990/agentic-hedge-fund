"""How much each analyst and each source counts toward the team's view of a company.

The owner sets the levels. The defaults follow published studies, which
`docs/INFLUENCE.md` lists. Nothing here can loosen a risk limit, replace evidence or
approve an order: those checks run afterwards and never read these levels.
"""

from collections.abc import Iterable, Mapping
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import NamedTuple, Self

from pydantic import Field, model_validator

from hedgefund.domain.base import DomainModel
from hedgefund.domain.research import AgentRole, Fact, Scorecard


class Level(StrEnum):
    OFF = "off"
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"

    @property
    def weight(self) -> int:
        return list(Level).index(self)


class Dial(NamedTuple):
    default: Level
    why: str
    """One plain sentence for the owner."""
    study: str | None
    """Where to read about it. Empty if the default is only our own judgement."""


_NBER = "https://www.nber.org/papers/"
_ATTENTION = "https://rady.ucsd.edu/faculty/directory/engelberg/pub/portfolios/GOOGLE.pdf"
_INFLUENCERS = "https://ideas.repec.org/p/cpr/ceprdp/20204.html"
_NEWS = (
    "https://www.federalreserve.gov/econres/feds/"
    "news-versus-sentiment-predicting-stock-returns-from-news-stories.htm"
)
_REDDIT = "https://ideas.repec.org/a/oup/rfinst/v37y2024i5p1409-1459..html"
_PROPHETS = "https://ideas.repec.org/a/bla/jfinan/v56y2001i2p531-563.html"
_RULES = "https://ideas.repec.org/p/chf/rpseri/rp0805.html"

AGENT_DIALS: Mapping[AgentRole, Dial] = MappingProxyType(
    {
        AgentRole.FUNDAMENTALS: Dial(
            Level.HIGH,
            "Over decades, profitable companies did better than unprofitable ones.",
            _NBER + "w15940",
        ),
        AgentRole.FILINGS: Dial(
            Level.HIGH,
            "In one study, following unusual trades by insiders earned about 0.8% extra a month.",
            _NBER + "w16454",
        ),
        AgentRole.CATALYST: Dial(
            Level.NORMAL,
            "News mattered for up to three months, and bad news the longest.",
            _NEWS,
        ),
        AgentRole.REGULATORY: Dial(
            Level.NORMAL,
            "Bad results of drug trials moved shares more than good ones, and for longer.",
            "https://pmc.ncbi.nlm.nih.gov/articles/PMC3737210/",
        ),
        AgentRole.STREET: Dial(
            Level.LOW,
            "Shares that analysts liked best did better, but the cost of trading ate up the gain.",
            _PROPHETS,
        ),
        AgentRole.TECHNICAL: Dial(
            Level.LOW,
            "Nobody could tell beforehand which trading rules would work, and costs ate the gain.",
            _RULES,
        ),
        AgentRole.TREND_SCOUT: Dial(
            Level.LOW,
            "Sudden interest lifted prices for about two weeks, and then they fell back.",
            _ATTENTION,
        ),
        AgentRole.CREATOR_CROWD: Dial(
            Level.LOW,
            "More than half of the online influencers in one study did worse than the market.",
            _INFLUENCERS,
        ),
    }
)

SOURCE_DIALS: Mapping[str, Dial] = MappingProxyType(
    {
        "sec": Dial(
            Level.HIGH,
            "Changes in yearly reports pointed to later returns for up to 18 months.",
            _NBER + "w25084",
        ),
        "valuation": Dial(
            Level.NORMAL,
            "A low price worked much better when the company was also profitable.",
            _NBER + "w15940",
        ),
        "massive": Dial(
            Level.NORMAL,
            "Past winners kept winning for 3 to 12 months, and then gave part of it back.",
            "https://econpapers.repec.org/RePEc:bla:jfinan:v:48:y:1993:i:1:p:65-91",
        ),
        "alpha_vantage": Dial(
            Level.NORMAL,
            "Companies that moved their results earlier did better over the next month.",
            "https://wallstreethorizon.com/news/So",
        ),
        "news": Dial(
            Level.LOW,
            "News fades within about three months, and you keep shares for years.",
            _NEWS,
        ),
        "planned_sales": Dial(
            Level.LOW,
            "Insiders' sales said much less about later returns than their purchases.",
            _NBER + "w6656",
        ),
        "congress": Dial(
            Level.LOW,
            "On average, members of Congress did no better than the market.",
            _NBER + "w35041",
        ),
        "big_funds": Dial(
            Level.LOW,
            "Shares that fewer funds held did worse in the next year, but the reports come late.",
            _NBER + "w8151",
        ),
        "contracts": Dial(
            Level.LOW,
            "Winners of large government contracts beat the market in one study.",
            "https://ideas.repec.org/a/eee/ecolet/v252y2025ics0165176525001727.html",
        ),
        "trials": Dial(
            Level.NORMAL,
            "Bad results moved shares more than good ones, and for longer, in one small study.",
            "https://pmc.ncbi.nlm.nih.gov/articles/PMC3737210/",
        ),
        "recalls": Dial(
            Level.LOW,
            "Shares fell when a recall was announced, most of all for dangerous products.",
            "https://epublications.marquette.edu/mgmt_fac/332",
        ),
        "jobs": Dial(
            Level.LOW,
            "More job postings came before more sales, but most of the studies are not final.",
            "https://test2.ivey.uwo.ca/media/h01llll0/"
            "identifying-overvalued-stocks-with-corporate-job-postings.pdf",
        ),
        "economy": Dial(
            Level.LOW,
            "Most attempts to predict the market from rates and inflation failed.",
            _NBER + "w10483",
        ),
        "apple_charts": Dial(
            Level.LOW, "We found no good study about shares that are kept for years.", None
        ),
        "steam": Dial(
            Level.LOW, "We found no good study about shares that are kept for years.", None
        ),
        "wikipedia": Dial(
            Level.LOW,
            "Sudden interest lifted prices for about two weeks, and then they fell back.",
            _ATTENTION,
        ),
        "analysts": Dial(
            Level.LOW,
            "Shares that analysts liked best did better, but the cost of trading ate up the gain.",
            _PROPHETS,
        ),
        "signals": Dial(
            Level.LOW,
            "Nobody could tell beforehand which trading rules would work, and costs ate the gain.",
            _RULES,
        ),
        "flows": Dial(
            Level.LOW,
            "Like other trading signals, it is too weak to beat the cost of trading on it.",
            _RULES,
        ),
        "reddit": Dial(
            Level.LOW,
            "Research on Reddit was useful before the GameStop craze of 2021, but not after.",
            "https://ideas.repec.org/a/oup/rfinst/v37y2024i5p1409-1459..html",
        ),
        "creator": Dial(
            Level.LOW,
            "More than half of the online influencers in one study did worse than the market.",
            _INFLUENCERS,
        ),
    }
)

ESSENTIAL_SOURCES = frozenset({"sec"})
"""Without company filings no idea could ever have the evidence it needs."""
_BACKS_IDEAS = (AgentRole.FUNDAMENTALS, AgentRole.FILINGS)

NEUTRAL_SCORE = Decimal(3)
_SCORE_PLACES = Decimal("0.01")


class Influence(DomainModel):
    """The owner's own levels. Whatever is missing keeps its default."""

    agents: dict[AgentRole, Level] = Field(default_factory=dict)
    sources: dict[str, Level] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _leaves_a_working_team(self) -> Self:
        unknown = [
            *(name for name in self.agents if name not in AGENT_DIALS),
            *(name for name in self.sources if name not in SOURCE_DIALS),
        ]
        if unknown:
            raise ValueError(f"no such analyst or source: {', '.join(unknown)}")
        if any(self.of_source(name) is Level.OFF for name in ESSENTIAL_SOURCES):
            raise ValueError("company filings cannot be turned off, because every idea needs them")
        if all(self.of_agent(role) is Level.OFF for role in _BACKS_IDEAS):
            raise ValueError("either the fundamental or the ownership desk must stay on")
        return self

    def of_agent(self, role: AgentRole) -> Level:
        return self.agents.get(role, AGENT_DIALS[role].default)

    def of_source(self, name: str) -> Level:
        """A source without a dial counts as normal."""
        dial = SOURCE_DIALS.get(name)
        return self.sources.get(name, Level.NORMAL if dial is None else dial.default)

    def usable(self, facts: Iterable[Fact]) -> tuple[Fact, ...]:
        """What the analysts may read. The skeptic always gets everything."""
        return tuple(fact for fact in facts if self.of_source(fact.source) is not Level.OFF)

    def weigh(
        self, cards: Iterable[Scorecard], facts: Mapping[str, Fact]
    ) -> dict[AgentRole, Decimal]:
        """Each analyst's share of the team's score for one company. They add up to one.

        An analyst counts by its own level times the average level of the sources it
        cites. A score without any evidence counts like one from a weak source.
        """
        weights: dict[AgentRole, Decimal] = {}
        for card in cards:
            cited = {fact_id for item in card.evidence for fact_id in item.fact_ids}
            levels = [self.of_source(facts[key].source).weight for key in cited if key in facts]
            quality = Decimal(sum(levels)) / len(levels) if levels else Decimal(Level.LOW.weight)
            weights[card.agent] = self.of_agent(card.agent).weight * quality
        total = sum(weights.values())
        return {role: weight / total for role, weight in weights.items()} if total else {}

    def team_score(self, cards: Iterable[Scorecard], facts: Mapping[str, Fact]) -> Decimal | None:
        """The weighted average of the analysts' scores, or None if nobody counts."""
        cards = tuple(cards)
        scores = {card.agent: card.score for card in cards}
        shares = self.weigh(cards, facts)
        if not shares:
            return None
        score = sum((share * scores[role] for role, share in shares.items()), Decimal(0))
        return score.quantize(_SCORE_PLACES)
