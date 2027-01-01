"""Waits and tries again when the provider is busy or briefly down."""

import time
from collections.abc import Callable, Mapping

from pydantic import BaseModel

from hedgefund.agents.model import (
    LanguageModel,
    ModelResult,
    ModelUnavailableError,
    RateLimitedError,
)

_FIRST_WAIT = 20.0
_LONGEST_WAIT = 120.0


class PatientModel:
    """Retries rate limits and outages, but not timeouts, which have already taken long.

    An outage may have been billed, so the budget keeps the full reservation of each try.
    """

    def __init__(
        self,
        model: LanguageModel,
        *,
        attempts: int = 4,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self._model = model
        self._attempts = attempts
        self._sleep = sleep

    def generate[Output: BaseModel](
        self,
        *,
        purpose: str,
        system: str,
        data: Mapping[str, object],
        output_type: type[Output],
    ) -> ModelResult[Output]:
        for attempt in range(1, self._attempts + 1):
            try:
                return self._model.generate(
                    purpose=purpose, system=system, data=data, output_type=output_type
                )
            except (RateLimitedError, ModelUnavailableError) as error:
                if attempt == self._attempts:
                    raise
                asked_for = error.retry_after if isinstance(error, RateLimitedError) else None
                self._sleep(_wait(asked_for, attempt))
        raise AssertionError("unreachable")  # pragma: no cover


def _wait(asked_for: str | None, attempt: int) -> float:
    if asked_for is not None and asked_for.isdecimal():
        return min(float(asked_for), _LONGEST_WAIT)
    return min(_FIRST_WAIT * 2 ** (attempt - 1), _LONGEST_WAIT)
