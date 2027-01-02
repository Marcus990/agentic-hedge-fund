"""Builds the HTTP API from its dependencies."""

from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Any, Literal

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from pydantic import BaseModel

from hedgefund.api.dependencies import DependencyProvider, current_device
from hedgefund.api.errors import PRIVATE_HEADERS, ErrorResponse, install_error_handlers
from hedgefund.api.recovery import recover_executions
from hedgefund.api.routes import (
    accounts,
    approvals,
    devices,
    influence,
    kill_switch,
    live_trading,
    models,
    positions,
    preferences,
    sales,
    screens,
)

_ERRORS: dict[int | str, dict[str, Any]] = {
    HTTPStatus.UNPROCESSABLE_ENTITY.value: {"model": ErrorResponse},
    "default": {"model": ErrorResponse, "description": "Any other failure"},
}


class Health(BaseModel):
    status: Literal["ok"] = "ok"


def create_app(dependencies: DependencyProvider) -> FastAPI:
    """Create the app. Every route needs a paired device unless it is listed as public."""
    # The interactive docs would be extra unauthenticated pages, so they are off.
    app = FastAPI(
        title="Agentic hedge fund (paper only)",
        version="1",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=recover_executions(dependencies),
    )
    app.state.dependencies = dependencies
    install_error_handlers(app)

    @app.middleware("http")
    async def keep_private(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.update(PRIVATE_HEADERS)
        return response

    public = APIRouter(prefix="/v1", responses=_ERRORS)
    public.include_router(devices.public)

    @public.get("/health", tags=["health"])
    def health() -> Health:
        """Tells the phone that it can reach the Mac, and nothing more."""
        return Health()

    protected = APIRouter(prefix="/v1", responses=_ERRORS, dependencies=[Depends(current_device)])
    protected.include_router(devices.protected)
    protected.include_router(accounts.router)
    protected.include_router(approvals.router)
    protected.include_router(influence.router)
    protected.include_router(models.router)
    protected.include_router(kill_switch.router)
    protected.include_router(live_trading.router)
    protected.include_router(positions.router)
    protected.include_router(preferences.router)
    protected.include_router(sales.router)
    protected.include_router(screens.router)

    app.include_router(public)
    app.include_router(protected)
    return app
