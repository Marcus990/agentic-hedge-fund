"""Waits and tries again when the provider asks us to slow down."""

import time
from collections.abc import Callable, Mapping

from pydantic import BaseModel

from hedgefund.agents.model import LanguageModel, ModelResult, RateLimitedError

_FIRST_WAIT = 20.0
_LONGEST_WAIT = 120.0


class PatientModel:
    """Retries only rate limits, because the provider never bills a refused request."""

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
            except RateLimitedError as error:
                if attempt == self._attempts:
                    raise
                self._sleep(_wait(error.retry_after, attempt))
        raise AssertionError("unreachable")  # pragma: no cover


def _wait(asked_for: str | None, attempt: int) -> float:
    if asked_for is not None and asked_for.isdecimal():
        return min(float(asked_for), _LONGEST_WAIT)
    return min(_FIRST_WAIT * 2 ** (attempt - 1), _LONGEST_WAIT)
