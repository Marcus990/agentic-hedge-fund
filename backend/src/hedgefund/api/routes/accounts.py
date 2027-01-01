"""The accounts side by side."""

from decimal import Decimal
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter
from pydantic import Field

from hedgefund.api.dependencies import CurrentDevice, Needs
from hedgefund.api.schemas import RequestBody
from hedgefund.domain.accounts import Account, AccountName

router = APIRouter(prefix="/accounts", tags=["accounts"])


class PaperAccountRequest(RequestBody):
    name: AccountName
    starting_cash: Annotated[Decimal, Field(ge=100, le=10_000_000, decimal_places=2)]
    """Practice money, in US dollars."""


@router.get("")
def accounts(needs: Needs) -> tuple[Account, ...]:
    """Every account, oldest first."""
    return needs.accounts.all()


@router.post("", status_code=HTTPStatus.CREATED)
def create_paper_account(
    body: PaperAccountRequest,
    needs: Needs,
    device: CurrentDevice,  # noqa: ARG001 - only a paired phone may do this
) -> Account:
    """Open a practice account. No real money can ever be in it."""
    return needs.accounts.create_paper(body.name, body.starting_cash)
