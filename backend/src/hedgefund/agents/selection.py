"""Only local subscription models can be selected from the phone."""

from collections.abc import Mapping
from dataclasses import dataclass

from hedgefund.agents.codex_model import NAME
from hedgefund.agents.plan_model import PREFIX
from hedgefund.agents.roles import ANALYSTS
from hedgefund.agents.spending import ANTHROPIC_PRICES
from hedgefund.domain.research import AgentRole

DECIDERS = (AgentRole.SKEPTIC, AgentRole.PORTFOLIO_MANAGER)
ROLES = (*(role.agent for role in ANALYSTS), AgentRole.POSITION_MONITOR, *DECIDERS)
OPTIONS = (NAME, *(PREFIX + name for name in ANTHROPIC_PRICES.prices))


@dataclass(frozen=True)
class ModelDefaults:
    research: str
    decision: str

    def resolve(self, choices: Mapping[str, str], role: AgentRole) -> str:
        fallback = self.decision if role in DECIDERS else self.research
        return choices.get(role, choices.get("", fallback))
