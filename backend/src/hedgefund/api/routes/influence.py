"""How much each analyst and source counts."""

from http import HTTPStatus

from fastapi import APIRouter
from pydantic import ValidationError

from hedgefund.api.dependencies import CurrentDevice, Needs
from hedgefund.api.errors import ApiError
from hedgefund.api.schemas import RequestBody, ResponseBody
from hedgefund.domain.influence import (
    AGENT_DIALS,
    ESSENTIAL_SOURCES,
    SOURCE_DIALS,
    Dial,
    Influence,
    Level,
)

router = APIRouter(prefix="/influence", tags=["influence"])


class LevelChoice(RequestBody):
    name: str
    level: Level


class InfluenceChange(RequestBody):
    """Every level that differs from its default. Empty lists bring all defaults back."""

    agents: tuple[LevelChoice, ...]
    sources: tuple[LevelChoice, ...]

    def to_influence(self) -> Influence:
        try:
            return Influence.model_validate(
                {
                    "agents": {item.name: item.level for item in self.agents},
                    "sources": {item.name: item.level for item in self.sources},
                }
            )
        except ValidationError as error:
            raise ApiError(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                "influence_not_possible",
                "The team needs company filings, and its financials or filings analyst.",
            ) from error


class DialView(ResponseBody):
    name: str
    level: Level
    default: Level
    why: str
    study: str | None
    can_turn_off: bool


class InfluenceView(ResponseBody):
    agents: tuple[DialView, ...]
    sources: tuple[DialView, ...]


@router.get("")
def get_influence(needs: Needs) -> InfluenceView:
    return _view(needs.influence.current())


@router.put("")
def change_influence(body: InfluenceChange, needs: Needs, device: CurrentDevice) -> InfluenceView:
    """Needs no signature, because no level can loosen a limit or approve an order."""
    needs.influence.add(body.to_influence(), changed_at=needs.clock.now(), device_id=device.id)
    return _view(needs.influence.current())


def _view(influence: Influence) -> InfluenceView:
    return InfluenceView(
        agents=tuple(
            _dial(role, dial, influence.of_agent(role)) for role, dial in AGENT_DIALS.items()
        ),
        sources=tuple(
            _dial(name, dial, influence.of_source(name)) for name, dial in SOURCE_DIALS.items()
        ),
    )


def _dial(name: str, dial: Dial, level: Level) -> DialView:
    can_turn_off = name not in ESSENTIAL_SOURCES
    return DialView(name=name, level=level, can_turn_off=can_turn_off, **dial._asdict())
