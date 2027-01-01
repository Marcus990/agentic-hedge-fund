"""`LanguageModel` for any provider with an OpenAI-style chat API, or a local model."""

import json
from collections.abc import Mapping
from http import HTTPStatus

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

from hedgefund.agents.catalog import ModelEntry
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
    render_system,
)
from hedgefund.agents.spending import SpendingGuard
from hedgefund.agents.structured import RawAnswer, answer_schema, ask_until_valid
from hedgefund.domain.spending import TokenUsage

_REQUEST_OVERHEAD_TOKENS = 4_000
"""Allowance for text the provider adds itself, such as output format instructions."""


class _CachedTokens(BaseModel):
    cached_tokens: int | None = Field(default=None, ge=0)


class _Usage(BaseModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(default=0, ge=0)
    prompt_tokens_details: _CachedTokens | None = None

    def total(self) -> TokenUsage:
        details = self.prompt_tokens_details
        cached = min((details and details.cached_tokens) or 0, self.prompt_tokens)
        # Some providers leave hidden thinking out of the answer's count, yet bill it as output.
        output = max(self.completion_tokens, self.total_tokens - self.prompt_tokens)
        return TokenUsage(input=self.prompt_tokens - cached, cache_read=cached, output=output)


class _Message(BaseModel):
    content: str | None = None
    refusal: str | None = None


class _Choice(BaseModel):
    message: _Message
    finish_reason: str | None = None


class _Completion(BaseModel):
    choices: list[_Choice] = Field(min_length=1)
    usage: _Usage | None = None


class ChatModel:
    def __init__(
        self,
        client: httpx.Client,
        guard: SpendingGuard,
        *,
        name: str,
        entry: ModelEntry,
        api_key: SecretStr | None,
    ) -> None:
        """`name` is the owner's name for the model, used for its price and in the cost log."""
        self._client = client
        self._guard = guard
        self._name = name
        self._entry = entry
        self._api_key = api_key

    def generate[Output: BaseModel](
        self,
        *,
        purpose: str,
        system: str,
        data: Mapping[str, object],
        output_type: type[Output],
    ) -> ModelResult[Output]:
        schema = answer_schema(output_type)
        instructions = render_system(system)
        response_format: dict[str, object] = {"type": self._entry.answer_format}
        if self._entry.answer_format == "json_schema":
            response_format["json_schema"] = {
                "name": output_type.__name__,
                "strict": True,
                "schema": schema,
            }
        else:
            instructions += "\n\nReply with one JSON object that fits this schema:\n"
            instructions += json.dumps(schema)
        return ask_until_valid(
            lambda content: self._send(purpose, instructions, content, response_format),
            model=self._name,
            data=data,
            output_type=output_type,
        )

    def _send(
        self, purpose: str, system: str, content: str, response_format: Mapping[str, object]
    ) -> RawAnswer:
        """Send one request, reserving its cost first.

        As with Claude, the full reservation stands if we never learn what was billed.
        """
        entry = self._entry
        body = {
            **entry.options,
            "model": entry.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "response_format": response_format,
            entry.token_limit_field: entry.max_output_tokens,
        }
        # A token is at least one byte, so the byte count is a safe upper bound.
        size = len(json.dumps(body, ensure_ascii=False).encode())
        call = self._guard.reserve(
            model=self._name,
            purpose=purpose,
            max_input_tokens=size + _REQUEST_OVERHEAD_TOKENS,
            max_output_tokens=entry.max_output_tokens,
        )
        key = self._api_key
        headers = {} if key is None else {"Authorization": f"Bearer {key.get_secret_value()}"}
        try:
            response = self._client.post(
                f"{entry.base_url}/chat/completions", json=body, headers=headers
            )
        except httpx.TimeoutException as error:
            raise ModelTimeoutError("the model did not answer in time") from error
        except httpx.HTTPError as error:
            raise ModelUnavailableError(type(error).__name__) from error
        status = response.status_code
        if status in {HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.GATEWAY_TIMEOUT}:
            raise ModelTimeoutError("the model did not answer in time")
        if response.is_server_error:
            raise ModelUnavailableError(f"HTTP {status}")
        if not response.is_success:
            self._guard.settle(call, TokenUsage())
            raise _rejection(response)
        try:
            completion = _Completion.model_validate_json(response.content)
        except ValidationError as error:
            raise ModelUnavailableError("the provider sent an unreadable reply") from error
        if completion.usage is None:
            return RawAnswer(_complete_text(completion.choices[0]), call.usage)
        usage = completion.usage.total()
        self._guard.settle(call, usage)
        return RawAnswer(_complete_text(completion.choices[0]), usage)


def _rejection(
    response: httpx.Response,
) -> RateLimitedError | ModelSetupError | RejectedRequestError:
    """Never repeat the provider's message, which can quote the request or the key."""
    match response.status_code:
        case HTTPStatus.TOO_MANY_REQUESTS if _is_out_of_credit(response):
            return ModelSetupError("the provider says that the account has no credit left")
        case HTTPStatus.TOO_MANY_REQUESTS:
            return RateLimitedError(response.headers.get("retry-after"))
        case (
            HTTPStatus.UNAUTHORIZED
            | HTTPStatus.PAYMENT_REQUIRED
            | HTTPStatus.FORBIDDEN
            | HTTPStatus.NOT_FOUND
        ) as status:
            return ModelSetupError(f"HTTP {status}: check the key, address and model")
        case status:
            return RejectedRequestError(f"HTTP {status}")


def _is_out_of_credit(response: httpx.Response) -> bool:
    """Some providers use the rate limit status for this, but waiting does not help."""
    return "insufficient_quota" in response.text


def _complete_text(choice: _Choice) -> str:
    if choice.message.refusal:
        raise RefusedError(None)
    match choice.finish_reason:
        case "stop":
            return choice.message.content or ""
        case "content_filter":
            raise RefusedError("content_filter")
        case "length":
            raise TruncatedOutputError("stopped early: length")
        case other:
            raise InvalidOutputError(f"unexpected finish reason: {other}")
