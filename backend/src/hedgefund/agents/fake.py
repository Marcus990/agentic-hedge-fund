"""A `LanguageModel` with scripted answers, for tests and offline runs."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from hedgefund.agents.model import InvalidOutputError, ModelError, ModelResult, render_data
from hedgefund.domain.spending import TokenUsage


@dataclass(frozen=True)
class RecordedRequest:
    purpose: str
    system: str
    data: Mapping[str, object]
    output_type: type[BaseModel]

    @property
    def rendered(self) -> str:
        """The data exactly as a real model would receive it."""
        return render_data(self.data)


Reply = Mapping[str, object] | ModelError | Callable[[RecordedRequest], Mapping[str, object]]


class FakeLanguageModel:
    """Gives each reply once, in order, and records every request.

    Replies are validated like real output, so a test cannot pass with an answer
    that the output type would reject.
    """

    def __init__(self, replies: Iterable[Reply] = ()) -> None:
        self._replies = iter(replies)
        self.requests: list[RecordedRequest] = []

    def generate[Output: BaseModel](
        self,
        *,
        purpose: str,
        system: str,
        data: Mapping[str, object],
        output_type: type[Output],
    ) -> ModelResult[Output]:
        request = RecordedRequest(purpose, system, data, output_type)
        self.requests.append(request)
        reply = next(self._replies, None)
        if reply is None:
            raise AssertionError(f"no scripted reply for {purpose}")
        if isinstance(reply, ModelError):
            raise reply
        answer = reply(request) if callable(reply) else reply
        try:
            output = output_type.model_validate(answer)
        except ValidationError as error:
            raise InvalidOutputError(str(error)) from error
        return ModelResult(output=output, model="fake", usage=TokenUsage())
