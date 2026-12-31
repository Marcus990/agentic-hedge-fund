"""`LanguageModel` backed by the Claude API."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import anthropic
from anthropic.types import Message, Usage
from pydantic import BaseModel, ValidationError

from hedgefund.agents.model import (
    InvalidOutputError,
    ModelResult,
    ModelSetupError,
    ModelTimeoutError,
    ModelUnavailableError,
    RateLimitedError,
    RefusedError,
    RejectedRequestError,
    TruncatedOutputError,
    render_data,
    render_system,
)
from hedgefund.agents.spending import SpendingGuard
from hedgefund.config import Settings
from hedgefund.domain.spending import TokenUsage

_MAX_ATTEMPTS = 2
_REQUEST_OVERHEAD_TOKENS = 4_000
"""Allowance for text the API adds itself, such as output format instructions."""


@dataclass(frozen=True)
class ModelProfile:
    model: str
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    max_output_tokens: int = 16_000
    """Includes thinking. Higher values would need a streaming request."""


def create_client(settings: Settings) -> anthropic.Anthropic:
    """Build a client that uses only our own key.

    The SDK would otherwise look for other credentials on the machine. Its
    automatic retries are off because a retried timeout could be billed twice
    while the spending guard saw one call.
    """
    if settings.anthropic_api_key is None:
        raise ModelSetupError("HEDGEFUND_ANTHROPIC_API_KEY is not set")
    return anthropic.Anthropic(
        api_key=settings.anthropic_api_key.get_secret_value(),
        max_retries=0,
        timeout=settings.model_timeout_seconds,
    )


class AnthropicModel:
    def __init__(
        self, client: anthropic.Anthropic, guard: SpendingGuard, profile: ModelProfile
    ) -> None:
        self._client = client.with_options(max_retries=0)
        self._guard = guard
        self._profile = profile

    def generate[Output: BaseModel](
        self,
        *,
        purpose: str,
        system: str,
        data: Mapping[str, object],
        output_type: type[Output],
    ) -> ModelResult[Output]:
        system_text = render_system(system)
        schema = anthropic.transform_schema(output_type)
        content = render_data(data)
        total = TokenUsage()
        problem = ""
        for _ in range(_MAX_ATTEMPTS):
            message = self._send(purpose, system_text, content + problem, schema)
            total += _usage(message.usage)
            text = _complete_text(message)
            try:
                output = output_type.model_validate_json(text)
            except ValidationError as error:
                problem = _correction(error)
            else:
                return ModelResult(output=output, model=self._profile.model, usage=total)
        raise InvalidOutputError(f"no valid {output_type.__name__} in {_MAX_ATTEMPTS} attempts")

    def _send(self, purpose: str, system: str, content: str, schema: dict[str, object]) -> Message:
        """Send one request, reserving its cost first.

        The reservation is settled when we know what was billed. After a timeout
        or a dropped connection we do not, so the full reservation stands.
        """
        # A token is at least one byte, so the byte count is a safe upper bound.
        size = len(f"{system}{content}{json.dumps(schema)}".encode())
        call = self._guard.reserve(
            model=self._profile.model,
            purpose=purpose,
            max_input_tokens=size + _REQUEST_OVERHEAD_TOKENS,
            max_output_tokens=self._profile.max_output_tokens,
        )
        try:
            message = self._client.messages.create(
                model=self._profile.model,
                max_tokens=self._profile.max_output_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": content}],
                output_config={
                    "effort": self._profile.effort,
                    "format": {"type": "json_schema", "schema": schema},
                },
                # Other regions cost more than the price table says.
                inference_geo="global",
            )
        except (
            anthropic.APITimeoutError,
            anthropic.RequestTimeoutError,
            anthropic.GatewayTimeoutError,
        ) as error:
            raise ModelTimeoutError("the model did not answer in time") from error
        except anthropic.InternalServerError as error:
            raise ModelUnavailableError(f"HTTP {error.status_code}") from error
        except anthropic.APIStatusError as error:
            self._guard.settle(call, TokenUsage())
            raise _rejection(error) from error
        except anthropic.APIError as error:
            raise ModelUnavailableError(type(error).__name__) from error
        self._guard.settle(call, _usage(message.usage))
        return message


def _rejection(
    error: anthropic.APIStatusError,
) -> RateLimitedError | ModelSetupError | RejectedRequestError:
    match error:
        case anthropic.RateLimitError():
            return RateLimitedError(error.response.headers.get("retry-after"))
        case (
            anthropic.AuthenticationError()
            | anthropic.PaymentRequiredError()
            | anthropic.PermissionDeniedError()
            | anthropic.NotFoundError()
        ):
            return ModelSetupError(f"HTTP {error.status_code}: check the key, account and model")
        case _:
            return RejectedRequestError(f"HTTP {error.status_code}")


def _usage(usage: Usage) -> TokenUsage:
    return TokenUsage(
        input=usage.input_tokens,
        cache_write=usage.cache_creation_input_tokens or 0,
        cache_read=usage.cache_read_input_tokens or 0,
        output=usage.output_tokens,
    )


def _complete_text(message: Message) -> str:
    """Return the answer, or an empty string if it broke the schema."""
    match message.stop_reason:
        case "end_turn":
            texts = [block.text for block in message.content if block.type == "text"]
            return texts[-1] if texts else ""
        case "schema_enforcement_failed":
            return ""
        case "refusal":
            details = message.stop_details
            raise RefusedError(details.category if details else None)
        case "max_tokens" | "model_context_window_exceeded":
            raise TruncatedOutputError(f"stopped early: {message.stop_reason}")
        case other:
            raise InvalidOutputError(f"unexpected stop reason: {other}")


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
