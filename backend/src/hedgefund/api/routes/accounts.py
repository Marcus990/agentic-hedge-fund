"""The accounts side by side."""

from decimal import Decimal
from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field

from hedgefund.api.dependencies import CurrentDevice, Needs
from hedgefund.api.schemas import RequestBody, ResponseBody
from hedgefund.domain.accounts import Account, AccountName

router = APIRouter(prefix="/accounts", tags=["accounts"])


class PaperAccountRequest(RequestBody):
    name: AccountName
    starting_cash: Annotated[Decimal, Field(ge=100, le=10_000_000, decimal_places=2)]
    """Practice money, in US dollars."""


class LiveAccountRequest(RequestBody):
    name: AccountName
    ending: Annotated[str, Field(pattern=r"^\d{1,4}$")]
    """The last digits of the moomoo account, from the list of them."""


class AccountNameRequest(RequestBody):
    name: AccountName


class BrokerAccountView(ResponseBody):
    """A real account at moomoo. Its whole number never leaves the Mac."""

    name: str
    ending: str
    is_cash: bool
    """A cash account cannot borrow."""
    connected_as: str | None
    """The name of the account that already shows it."""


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


@router.get("/moomoo")
def moomoo_accounts(needs: Needs) -> tuple[BrokerAccountView, ...]:
    """Real accounts that can be connected, after a sign-in on the Mac."""
    views = []
    for found in needs.broker.accounts():
        shown_by = needs.accounts.connected_to(found)
        views.append(
            BrokerAccountView(
                name=found.name,
                ending=found.ending,
                is_cash=found.is_cash,
                connected_as=None if shown_by is None else shown_by.name,
            )
        )
    return tuple(views)


@router.post("/moomoo", status_code=HTTPStatus.CREATED)
def connect_moomoo_account(
    body: LiveAccountRequest,
    needs: Needs,
    device: CurrentDevice,  # noqa: ARG001 - only a paired phone may do this
) -> Account:
    """Show a real account. Orders stay off until the owner turns them on with a signature."""
    return needs.accounts.connect_live(body.name, body.ending, needs.broker.accounts())


@router.patch("/{account_id}")
def rename_account(
    account_id: UUID,
    body: AccountNameRequest,
    needs: Needs,
    device: CurrentDevice,  # noqa: ARG001 - only a paired phone may do this
) -> Account:
    """Change the name that the app shows."""
    return needs.accounts.rename(account_id, body.name)
