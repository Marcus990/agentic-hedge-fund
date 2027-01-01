"""One error shape for every failure, with nothing sensitive in it."""

import logging
from collections.abc import Sequence
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from hedgefund.approvals.refusals import Refusal, RefusedError
from hedgefund.broker.base import AccountDataError
from hedgefund.broker.moomoo_session import NotConnectedError

logger = logging.getLogger(__name__)

PRIVATE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
"""Sent with every response, because any of them may hold personal data."""


class FieldProblem(BaseModel):
    field: str
    problem: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    fields: tuple[FieldProblem, ...] = ()


class ErrorResponse(BaseModel):
    error: ErrorDetail


class ApiError(Exception):
    def __init__(self, status: HTTPStatus, code: str, message: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


REFUSALS: dict[Refusal, tuple[HTTPStatus, str]] = {
    Refusal.PAIRING_CODE_INVALID: (
        HTTPStatus.FORBIDDEN,
        "This pairing code is wrong, used or expired. Create a new one on your Mac.",
    ),
    Refusal.PAIRING_LOCKED: (
        HTTPStatus.TOO_MANY_REQUESTS,
        "Too many wrong codes. Create a new one on your Mac.",
    ),
    Refusal.DEVICE_NOT_FOUND: (HTTPStatus.NOT_FOUND, "This device does not exist."),
    Refusal.DEVICE_REVOKED: (HTTPStatus.FORBIDDEN, "This device was revoked."),
    Refusal.CHALLENGE_NOT_FOUND: (
        HTTPStatus.FORBIDDEN,
        "This confirmation is unknown or was replaced by a newer one. Try again.",
    ),
    Refusal.CHALLENGE_USED: (HTTPStatus.CONFLICT, "This confirmation was already used."),
    Refusal.CHALLENGE_EXPIRED: (HTTPStatus.FORBIDDEN, "This took too long. Try again."),
    Refusal.CHALLENGE_MISMATCH: (
        HTTPStatus.CONFLICT,
        "The details changed since you saw them. Review them again.",
    ),
    Refusal.SIGNATURE_REQUIRED: (
        HTTPStatus.FORBIDDEN,
        "This change allows more risk, so confirm it with Face ID.",
    ),
    Refusal.SIGNATURE_INVALID: (HTTPStatus.FORBIDDEN, "The signature does not match."),
    Refusal.TICKET_NOT_FOUND: (HTTPStatus.NOT_FOUND, "This order does not exist."),
    Refusal.TICKET_ALREADY_DECIDED: (
        HTTPStatus.CONFLICT,
        "This order was already approved or skipped.",
    ),
    Refusal.TICKET_EXPIRED: (HTTPStatus.CONFLICT, "This order has expired."),
    Refusal.POSITION_NOT_FOUND: (HTTPStatus.NOT_FOUND, "You do not hold this stock."),
    Refusal.NOT_ENOUGH_SHARES: (HTTPStatus.CONFLICT, "You hold fewer shares than that."),
    Refusal.PRICE_UNAVAILABLE: (
        HTTPStatus.CONFLICT,
        "There is no current price, so no order can be made now. Try again after the next update.",
    ),
    Refusal.SALE_IN_PROGRESS: (
        HTTPStatus.CONFLICT,
        "You already approved a sale of this stock, and it is not finished yet.",
    ),
    Refusal.ORDER_ABOVE_LIMIT: (
        HTTPStatus.CONFLICT,
        "This is worth more than your limit for one real order. Sell fewer shares at once.",
    ),
    Refusal.SALE_NOT_ALLOWED: (
        HTTPStatus.CONFLICT,
        "The rules stop this sale, usually because it would not even pay for its own fees.",
    ),
    Refusal.POSITION_STILL_TRADES: (
        HTTPStatus.CONFLICT,
        "This stock had a price in the last few days, so it cannot be closed this way.",
    ),
    Refusal.ACCOUNT_NOT_FOUND: (HTTPStatus.NOT_FOUND, "This account does not exist."),
    Refusal.ACCOUNT_NAME_TAKEN: (
        HTTPStatus.CONFLICT,
        "Another account already has this name. Choose a different one.",
    ),
    Refusal.BROKER_ACCOUNT_NOT_FOUND: (
        HTTPStatus.NOT_FOUND,
        "moomoo no longer shows this account. Look at the list again.",
    ),
    Refusal.BROKER_ACCOUNT_TAKEN: (
        HTTPStatus.CONFLICT,
        "This moomoo account is already connected.",
    ),
    Refusal.ACCOUNT_IS_PAPER: (
        HTTPStatus.CONFLICT,
        "This is a practice account, so it has no real orders.",
    ),
    Refusal.ACCOUNT_IS_READ_ONLY: (
        HTTPStatus.CONFLICT,
        "Real orders are off for this account.",
    ),
    Refusal.TOO_MANY_ACCOUNTS: (HTTPStatus.CONFLICT, "You already have the most accounts allowed."),
    Refusal.KILL_SWITCH_ON: (
        HTTPStatus.CONFLICT,
        "The kill switch is on, so nothing can be approved.",
    ),
    Refusal.KILL_SWITCH_ALREADY_OFF: (HTTPStatus.CONFLICT, "The kill switch is already off."),
}


def _respond(
    status: int, code: str, message: str, fields: Sequence[FieldProblem] = ()
) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message, fields=tuple(fields)))
    headers = dict(PRIVATE_HEADERS)
    if status == HTTPStatus.UNAUTHORIZED:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(body.model_dump(mode="json"), status, headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def api_error(_: Request, error: ApiError) -> JSONResponse:
        return _respond(error.status, error.code, error.message)

    @app.exception_handler(RefusedError)
    def refused(_: Request, error: RefusedError) -> JSONResponse:
        status, message = REFUSALS[error.refusal]
        return _respond(status, error.refusal.value, message)

    @app.exception_handler(NotConnectedError)
    def not_connected(_: Request, error: NotConnectedError) -> JSONResponse:
        logger.warning("moomoo needs a sign-in: %s", error)
        return _respond(
            HTTPStatus.SERVICE_UNAVAILABLE,
            "broker_not_connected",
            "moomoo is not connected. Run connect-moomoo on your Mac and sign in.",
        )

    @app.exception_handler(AccountDataError)
    def no_account_data(_: Request, error: AccountDataError) -> JSONResponse:
        logger.warning("the broker's account cannot be read: %s", error)
        return _respond(
            HTTPStatus.SERVICE_UNAVAILABLE,
            "broker_unavailable",
            "moomoo did not give your account figures. Try again in a minute.",
        )

    @app.exception_handler(RequestValidationError)
    def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        # Only the place and the rule: pydantic also reports the input, which may be a secret.
        fields = [
            FieldProblem(field=".".join(str(part) for part in item["loc"]), problem=item["msg"])
            for item in error.errors()
        ]
        return _respond(
            HTTPStatus.UNPROCESSABLE_ENTITY, "invalid_request", "The request is not valid.", fields
        )

    @app.exception_handler(HTTPException)
    def http_error(_: Request, error: HTTPException) -> JSONResponse:
        status = HTTPStatus(error.status_code)
        return _respond(status, status.name.lower(), status.phrase)

    @app.exception_handler(Exception)
    def unexpected(_: Request, error: Exception) -> JSONResponse:
        logger.error("unhandled %s", type(error).__name__)
        return _respond(
            HTTPStatus.INTERNAL_SERVER_ERROR, "internal_error", "Something went wrong on the Mac."
        )
