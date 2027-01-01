"""Whether real orders are allowed in an account, and up to what size."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from hedgefund.api.dependencies import CurrentDevice, Needs
from hedgefund.api.schemas import ChallengeView, RequestBody, ResponseBody, SignedAnswer
from hedgefund.approvals.live_trading import LiveTrading, LiveTradingProposal
from hedgefund.domain.accounts import LiveLimits
from hedgefund.domain.base import UtcDatetime

router = APIRouter(prefix="/accounts/{account_id}/live-trading", tags=["accounts"])


class LiveTradingView(ResponseBody):
    limits: LiveLimits | None
    """Empty while real orders are off, which is how every account starts."""
    changed_at: UtcDatetime | None

    @classmethod
    def of(cls, live: LiveTrading) -> "LiveTradingView":
        latest = live.latest()
        if latest is None:
            return cls(limits=None, changed_at=None)
        return cls(limits=latest.limits, changed_at=latest.changed_at)


class LiveTradingRequest(RequestBody):
    limits: LiveLimits


class LiveTradingStart(LiveTradingRequest):
    answer: SignedAnswer


class LiveTradingChallengeView(ChallengeView):
    change: LiveTradingProposal


@router.get("")
def get_live_trading(account_id: UUID, needs: Needs) -> LiveTradingView:
    return LiveTradingView.of(needs.live_trading(account_id))


@router.post("/on/challenge", status_code=HTTPStatus.CREATED)
def request_live_trading(
    account_id: UUID, body: LiveTradingRequest, needs: Needs, device: CurrentDevice
) -> LiveTradingChallengeView:
    proposal, challenge = needs.live_trading(account_id).challenge(device.id, body.limits)
    return LiveTradingChallengeView.of(challenge, change=proposal)


@router.post("/on")
def turn_on_live_trading(
    account_id: UUID, body: LiveTradingStart, needs: Needs, device: CurrentDevice
) -> LiveTradingView:
    """Allow real orders up to these limits. Each order still needs its own signature."""
    live = needs.live_trading(account_id)
    live.turn_on(device.id, body.limits, nonce=body.answer.nonce, signature=body.answer.signature)
    return LiveTradingView.of(live)


@router.post("/off")
def turn_off_live_trading(account_id: UUID, needs: Needs, device: CurrentDevice) -> LiveTradingView:
    live = needs.live_trading(account_id)
    live.turn_off(device.id)
    return LiveTradingView.of(live)
