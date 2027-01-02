"""A paired device can choose subscriptions but cannot supply commands or API keys."""

from http import HTTPStatus

from fastapi import APIRouter

from hedgefund.agents.selection import OPTIONS, ROLES
from hedgefund.api.dependencies import CurrentDevice, Needs
from hedgefund.api.errors import ApiError
from hedgefund.api.schemas import RequestBody, ResponseBody
from hedgefund.db.agent_models import AgentModels
from hedgefund.domain.research import AgentRole

router = APIRouter(prefix="/models", tags=["models"])


class ModelChoice(RequestBody):
    agent: AgentRole | None
    model: str | None


class AgentModelView(ResponseBody):
    agent: AgentRole
    model: str
    custom: bool


class ModelsView(ResponseBody):
    options: tuple[str, ...]
    default: str | None
    agents: tuple[AgentModelView, ...]


@router.get("")
def get_models(needs: Needs) -> ModelsView:
    choices = AgentModels(needs.connection).current()
    return ModelsView(
        options=OPTIONS,
        default=choices.get(""),
        agents=tuple(
            AgentModelView(
                agent=role,
                model=needs.model_defaults.resolve(choices, role),
                custom=role in choices,
            )
            for role in ROLES
        ),
    )


@router.put("")
def choose_model(body: ModelChoice, needs: Needs, device: CurrentDevice) -> ModelsView:
    if (body.agent is not None and body.agent not in ROLES) or (
        body.model is not None and body.model not in OPTIONS
    ):
        raise ApiError(
            HTTPStatus.UNPROCESSABLE_ENTITY,
            "invalid_model_choice",
            "Choose an active agent and a listed model.",
        )
    AgentModels(needs.connection).change(body.agent, body.model, needs.clock.now(), device.id)
    return get_models(needs)
