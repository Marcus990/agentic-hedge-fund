"""Whether real orders are allowed in an account, and up to what size."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from hedgefund.api.dependencies import CurrentDevice, Dependencies, Needs
from hedgefund.api.schemas import ChallengeView, RequestBody, ResponseBody, SignedAnswer
from hedgefund.approvals.live_trading import LiveTrading, LiveTradingProposal
from hedgefund.domain.accounts import LiveLimits
from hedgefund.domain.base import UtcDatetime

router = APIRouter(prefix="/accounts/{account_id}/live-trading", tags=["accounts"])


class LiveTradingView(ResponseBody):
    limits: LiveLimits | None
    """Empty while real orders are off, which is how every account starts."""
    changed_at: UtcDatetime | None
    allowed_by_broker: bool
    """Whether moomoo lets this app send orders. Without it, limits alone do nothing."""

    @classmethod
    def of(cls, live: LiveTrading, needs: Dependencies) -> "LiveTradingView":
        latest = live.latest()
        return cls(
            limits=None if latest is None else latest.limits,
            changed_at=None if latest is None else latest.changed_at,
            allowed_by_broker=needs.broker.allows_orders(),
        )


class LiveTradingRequest(RequestBody):
    limits: LiveLimits


class LiveTradingStart(LiveTradingRequest):
    answer: SignedAnswer


class LiveTradingChallengeView(ChallengeView):
    change: LiveTradingProposal


@router.get("")
def get_live_trading(account_id: UUID, needs: Needs) -> LiveTradingView:
    return LiveTradingView.of(needs.live_trading(account_id), needs)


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
    return LiveTradingView.of(live, needs)


@router.post("/off")
def turn_off_live_trading(account_id: UUID, needs: Needs, device: CurrentDevice) -> LiveTradingView:
    live = needs.live_trading(account_id)
    live.turn_off(device.id)
    return LiveTradingView.of(live, needs)
