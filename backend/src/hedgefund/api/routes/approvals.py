"""Approving or skipping one exact order."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from hedgefund.api.dependencies import CurrentDevice, Dependencies, Needs
from hedgefund.api.schemas import ChallengeView, OrderView, PlainDecimal, ResponseBody, SignedAnswer
from hedgefund.approvals.service import TicketState, TicketStatus
from hedgefund.broker.moomoo_orders import BrokerOrder, Progress
from hedgefund.domain.accounts import AccountMode

router = APIRouter(prefix="/tickets/{ticket_id}", tags=["approvals"])


class OrderChallengeView(ChallengeView):
    order: OrderView
    notional: PlainDecimal


class OrderProgressView(ResponseBody):
    """What the broker did with an order so far."""

    state: Progress
    filled_quantity: PlainDecimal
    average_price: PlainDecimal | None
    problem: str

    @classmethod
    def of(cls, order: BrokerOrder) -> "OrderProgressView":
        return cls(
            state=order.progress,
            filled_quantity=order.filled_quantity,
            average_price=order.average_price,
            problem=order.problem,
        )


class TicketView(ResponseBody):
    order: OrderView
    notional: PlainDecimal
    state: TicketState
    reasons: tuple[str, ...]
    progress: OrderProgressView | None
    """For a real order that was sent. Empty if moomoo cannot say right now."""

    @classmethod
    def of(cls, status: TicketStatus, progress: BrokerOrder | None = None) -> "TicketView":
        return cls(
            order=OrderView.of(status.ticket),
            notional=status.ticket.notional,
            state=status.state,
            reasons=status.reasons,
            progress=None if progress is None else OrderProgressView.of(progress),
        )


@router.get("")
def get_ticket(ticket_id: UUID, needs: Needs) -> TicketView:
    status = needs.approvals.status(ticket_id)
    return TicketView.of(status, _progress(needs, status))


@router.post("/challenge", status_code=HTTPStatus.CREATED)
def request_approval(ticket_id: UUID, needs: Needs, device: CurrentDevice) -> OrderChallengeView:
    ticket, challenge = needs.approvals.challenge(device.id, ticket_id)
    return OrderChallengeView.of(challenge, order=OrderView.of(ticket), notional=ticket.notional)


@router.post("/approve")
def approve(ticket_id: UUID, body: SignedAnswer, needs: Needs, device: CurrentDevice) -> TicketView:
    """Record a signed approval and try to send the order.

    The state is `approved` while the order waits to be sent. A paper order waits until
    it expires, and a real one for five minutes. It is `check_broker` if a real order
    went out and its outcome is unknown. Such an order is never sent again.
    """
    status = needs.approvals.approve(
        device.id, ticket_id, nonce=body.nonce, signature=body.signature
    )
    return TicketView.of(status)


@router.post("/skip")
def skip(ticket_id: UUID, needs: Needs, device: CurrentDevice) -> TicketView:
    return TicketView.of(needs.approvals.skip(device.id, ticket_id))


def _progress(needs: Dependencies, status: TicketStatus) -> BrokerOrder | None:
    ticket = status.ticket
    if ticket.mode is AccountMode.PAPER or status.state is not TicketState.SUBMITTED:
        return None
    desk = needs.open_desk(needs.accounts.get(ticket.account_id))
    return desk.orders.progress({ticket.id}).get(ticket.id)
