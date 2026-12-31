"""Finishes approved orders that a crash or a broker outage left pending."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool

from hedgefund.api.dependencies import DependencyProvider

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 15.0


def recover_executions(
    dependencies: DependencyProvider,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Run a recovery pass at startup and then regularly while the server is up."""

    def one_pass() -> None:
        try:
            with dependencies() as needs:
                needs.executions.resume_pending()
        except Exception as error:  # the loop must outlive any single failure
            logger.error("recovery failed and will run again: %s", type(error).__name__)

    async def forever() -> None:
        while True:
            await run_in_threadpool(one_pass)
            await asyncio.sleep(INTERVAL_SECONDS)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        task = asyncio.create_task(forever())
        yield
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    return lifespan
