"""Approving or skipping one exact order."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from hedgefund.api.dependencies import CurrentDevice, Needs
from hedgefund.api.schemas import ChallengeView, OrderView, PlainDecimal, ResponseBody, SignedAnswer
from hedgefund.approvals.service import TicketState, TicketStatus

router = APIRouter(prefix="/tickets/{ticket_id}", tags=["approvals"])


class OrderChallengeView(ChallengeView):
    order: OrderView
    notional: PlainDecimal


class TicketView(ResponseBody):
    order: OrderView
    notional: PlainDecimal
    state: TicketState
    reasons: tuple[str, ...]

    @classmethod
    def of(cls, status: TicketStatus) -> "TicketView":
        return cls(
            order=OrderView.of(status.ticket),
            notional=status.ticket.notional,
            state=status.state,
            reasons=status.reasons,
        )


@router.get("")
def get_ticket(ticket_id: UUID, needs: Needs) -> TicketView:
    return TicketView.of(needs.approvals.status(ticket_id))


@router.post("/challenge", status_code=HTTPStatus.CREATED)
def request_approval(ticket_id: UUID, needs: Needs, device: CurrentDevice) -> OrderChallengeView:
    ticket, challenge = needs.approvals.challenge(device.id, ticket_id)
    return OrderChallengeView.of(challenge, order=OrderView.of(ticket), notional=ticket.notional)


@router.post("/approve")
def approve(ticket_id: UUID, body: SignedAnswer, needs: Needs, device: CurrentDevice) -> TicketView:
    """Record a signed approval and try to send the paper order.

    The state is `approved` while the outcome is unknown. The Mac keeps trying
    until the order expires.
    """
    status = needs.approvals.approve(
        device.id, ticket_id, nonce=body.nonce, signature=body.signature
    )
    return TicketView.of(status)


@router.post("/skip")
def skip(ticket_id: UUID, needs: Needs, device: CurrentDevice) -> TicketView:
    return TicketView.of(needs.approvals.skip(device.id, ticket_id))
