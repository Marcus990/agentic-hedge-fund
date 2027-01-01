"""Preparing an order to sell. It is approved like any other order."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter
from pydantic import Field

from hedgefund.api.dependencies import ChosenDesk, CurrentDevice, Needs
from hedgefund.api.routes.approvals import TicketView
from hedgefund.api.schemas import RequestBody, ResponseBody

router = APIRouter(prefix="/positions/{symbol}/sell", tags=["portfolio"])


class SaleRequest(RequestBody):
    quantity: Annotated[int, Field(ge=1)]


class SaleView(ResponseBody):
    ticket: TicketView
    warnings: tuple[str, ...]
    """What to know before deciding, such as a sale soon after the purchase."""


@router.post("", status_code=HTTPStatus.CREATED)
def prepare_sale(
    symbol: str, body: SaleRequest, needs: Needs, desk: ChosenDesk, device: CurrentDevice
) -> SaleView:
    """Write down a sell order. Nothing is sold until the owner approves it."""
    plan = needs.selling(desk).prepare(device.id, symbol, body.quantity)
    status = needs.approvals.status(plan.ticket.id)
    return SaleView(ticket=TicketView.of(status), warnings=plan.warnings)
