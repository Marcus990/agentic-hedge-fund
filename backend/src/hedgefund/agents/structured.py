"""Holds every model to the same answer format, whoever provides it."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

import anthropic
from pydantic import BaseModel, ValidationError

from hedgefund.agents.model import InvalidOutputError, ModelResult, render_data
from hedgefund.domain.spending import TokenUsage

_MAX_ATTEMPTS = 2


@dataclass(frozen=True)
class RawAnswer:
    text: str
    """Empty if the provider says that the answer broke the format."""
    usage: TokenUsage


def answer_schema(output_type: type[BaseModel]) -> dict[str, object]:
    """A strict JSON schema with only the keywords that providers commonly support.

    The rest become descriptions. The output type still checks every rule afterwards.
    """
    return anthropic.transform_schema(output_type)


def ask_until_valid[Output: BaseModel](
    ask: Callable[[str], RawAnswer],
    *,
    model: str,
    data: Mapping[str, object],
    output_type: type[Output],
) -> ModelResult[Output]:
    """Ask, and once more with the problems if the answer does not fit the type."""
    content = render_data(data)
    total = TokenUsage()
    problem = ""
    for _ in range(_MAX_ATTEMPTS):
        answer = ask(content + problem)
        total += answer.usage
        try:
            output = output_type.model_validate_json(answer.text)
        except ValidationError as error:
            problem = _correction(error)
        else:
            return ModelResult(output=output, model=model, usage=total)
    raise InvalidOutputError(f"no valid {output_type.__name__} in {_MAX_ATTEMPTS} attempts")


def _correction(error: ValidationError) -> str:
    """Describe what was wrong without repeating the rejected values."""
    details = [
        {"field": ".".join(map(str, item["loc"])), "problem": item["msg"]}
        for item in error.errors(include_url=False, include_input=False, include_context=False)
    ]
    return (
        "\n\nAn earlier answer to this request was rejected. Answer again and fix these problems:\n"
        + render_data({"validation_errors": details})
    )
