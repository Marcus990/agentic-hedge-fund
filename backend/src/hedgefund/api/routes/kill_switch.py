"""The kill switch, which stops all approvals."""

from http import HTTPStatus
from typing import Literal

from fastapi import APIRouter

from hedgefund.api.dependencies import CurrentDevice, Needs
from hedgefund.api.schemas import ChallengeView, ResponseBody, SignedAnswer
from hedgefund.approvals.kill_switch import KillSwitchState
from hedgefund.domain.base import UtcDatetime

router = APIRouter(prefix="/kill-switch", tags=["kill switch"])


class KillSwitchView(ResponseBody):
    is_on: bool
    changed_at: UtcDatetime | None

    @classmethod
    def of(cls, state: KillSwitchState) -> "KillSwitchView":
        return cls(is_on=state.is_on, changed_at=state.changed_at)


class KillSwitchChange(ResponseBody):
    change_id: int
    is_on: Literal[False] = False


class KillSwitchChallengeView(ChallengeView):
    change: KillSwitchChange


@router.get("")
def get_kill_switch(needs: Needs) -> KillSwitchView:
    return KillSwitchView.of(needs.kill_switch.state())


@router.post("/on")
def turn_on(needs: Needs, device: CurrentDevice) -> KillSwitchView:
    needs.kill_switch.turn_on(device.id)
    return KillSwitchView.of(needs.kill_switch.state())


@router.post("/off/challenge", status_code=HTTPStatus.CREATED)
def request_turn_off(needs: Needs, device: CurrentDevice) -> KillSwitchChallengeView:
    challenge = needs.kill_switch.challenge(device.id)
    change = KillSwitchChange(change_id=int(challenge.action.subject))
    return KillSwitchChallengeView.of(challenge, change=change)


@router.post("/off")
def turn_off(body: SignedAnswer, needs: Needs, device: CurrentDevice) -> KillSwitchView:
    needs.kill_switch.turn_off(device.id, body.nonce, body.signature)
    return KillSwitchView.of(needs.kill_switch.state())
