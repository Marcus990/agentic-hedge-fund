"""Closing a position that no longer trades."""

from http import HTTPStatus

from fastapi import APIRouter

from hedgefund.api.dependencies import ChosenDesk, CurrentDevice, Needs
from hedgefund.api.schemas import ChallengeView, PlainDecimal, RequestBody, SignedAnswer
from hedgefund.approvals.closing import PaidPerShare, PositionChange

router = APIRouter(prefix="/positions/{symbol}/close", tags=["portfolio"])


class PositionProposal(RequestBody):
    price_per_share: PaidPerShare


class PositionClose(PositionProposal):
    answer: SignedAnswer


class PositionChallengeView(ChallengeView):
    change: PositionChange
    proceeds: PlainDecimal


@router.post("/challenge", status_code=HTTPStatus.CREATED)
def request_close(
    symbol: str, body: PositionProposal, needs: Needs, desk: ChosenDesk, device: CurrentDevice
) -> PositionChallengeView:
    change, challenge = needs.closing(desk).challenge(device.id, symbol, body.price_per_share)
    proceeds = change.quantity * change.price_per_share
    return PositionChallengeView.of(challenge, change=change, proceeds=proceeds)


@router.post("")
def close(
    symbol: str, body: PositionClose, needs: Needs, desk: ChosenDesk, device: CurrentDevice
) -> PositionChange:
    """Take the shares out of the paper account and add what was paid for them."""
    return needs.closing(desk).close(
        device.id,
        symbol,
        body.price_per_share,
        nonce=body.answer.nonce,
        signature=body.answer.signature,
    )
