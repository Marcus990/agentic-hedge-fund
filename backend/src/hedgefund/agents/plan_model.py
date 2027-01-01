"""`LanguageModel` that runs the Claude Code program, signed in with the owner's Claude plan.

This is only for the owner's own use on their own Mac. Anthropic does not allow requests
of other people to run on a plan, so a hosted version needs an API key instead.
"""

import json
import os
import subprocess
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from http import HTTPStatus
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from hedgefund.agents.model import (
    InvalidOutputError,
    ModelResult,
    ModelSetupError,
    ModelTimeoutError,
    ModelUnavailableError,
    PlanLimitError,
    RefusedError,
    RejectedRequestError,
    TruncatedOutputError,
    render_system,
)
from hedgefund.agents.spending import SpendingGuard
from hedgefund.agents.structured import RawAnswer, answer_schema, ask_until_valid
from hedgefund.domain.spending import TokenUsage

PREFIX = "plan:"
"""Marks a model name, so nobody confuses a plan with the API, which costs money."""

_KEPT_VARIABLES = ("HOME", "LANG", "PATH", "TMPDIR", "USER")
"""Everything else stays out. With an API key in sight, the program would bill that key."""

_MOST_TOKENS = 64_000


@dataclass(frozen=True)
class Reply:
    code: int
    output: str


type Runner = Callable[[Sequence[str], str, float], Reply]
"""Runs a command with text as its input, and raises `TimeoutError` after some seconds."""


def run_command(command: Sequence[str], text: str, timeout: float) -> Reply:
    """Run in an empty folder, so that no project's instructions reach the model."""
    environment = {name: os.environ[name] for name in _KEPT_VARIABLES if name in os.environ}
    with tempfile.TemporaryDirectory() as folder:
        try:
            done = subprocess.run(  # noqa: S603  # the command is ours, and no shell reads it
                command,
                input=text,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=environment,
                cwd=folder,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise TimeoutError from error
    return Reply(done.returncode, done.stdout)


class _Usage(BaseModel):
    input_tokens: int = Field(default=0, ge=0)
    cache_creation_input_tokens: int = Field(default=0, ge=0)
    cache_read_input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)

    def total(self) -> TokenUsage:
        return TokenUsage(
            input=self.input_tokens,
            cache_write=self.cache_creation_input_tokens,
            cache_read=self.cache_read_input_tokens,
            output=self.output_tokens,
        )


class _Report(BaseModel):
    """What the program prints with `--output-format json`."""

    is_error: bool
    subtype: str
    stop_reason: str | None = None
    api_error_status: int | None = None
    structured_output: object = None
    usage: _Usage = _Usage()


class PlanModel:
    def __init__(
        self,
        guard: SpendingGuard,
        *,
        name: str,
        command: str,
        timeout: float,
        effort: Literal["low", "medium", "high"] = "medium",
        run: Runner = run_command,
    ) -> None:
        """`name` is the model's own name after `PREFIX`."""
        self._guard = guard
        self._name = name
        self._command = command
        self._timeout = timeout
        self._effort = effort
        self._run = run

    def generate[Output: BaseModel](
        self,
        *,
        purpose: str,
        system: str,
        data: Mapping[str, object],
        output_type: type[Output],
    ) -> ModelResult[Output]:
        command = self._arguments(render_system(system), answer_schema(output_type))
        return ask_until_valid(
            lambda content: self._send(purpose, command, content),
            model=self._name,
            data=data,
            output_type=output_type,
        )

    def _arguments(self, system: str, schema: Mapping[str, object]) -> list[str]:
        """Only a question and an answer: no tools, settings, connectors or saved history."""
        return [
            self._command,
            "--print",
            f"--model={self._name.removeprefix(PREFIX)}",
            f"--effort={self._effort}",
            f"--system-prompt={system}",
            f"--json-schema={json.dumps(schema)}",
            "--output-format=json",
            "--tools=",
            "--setting-sources=",
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--no-session-persistence",
        ]

    def _send(self, purpose: str, command: Sequence[str], content: str) -> RawAnswer:
        """A plan has no price for each answer. The log still shows how much was used."""
        call = self._guard.reserve(
            model=self._name,
            purpose=purpose,
            max_input_tokens=sum(len(part.encode()) for part in (*command, content)),
            max_output_tokens=_MOST_TOKENS,
        )
        try:
            reply = self._run(command, content, self._timeout)
        except TimeoutError as error:
            raise ModelTimeoutError("the model did not answer in time") from error
        except OSError as error:
            raise ModelSetupError(
                f"cannot run Claude Code at {self._command!r}. Check HEDGEFUND_CLAUDE_COMMAND"
            ) from error
        try:
            report = _Report.model_validate_json(reply.output)
        except ValidationError as error:
            raise ModelUnavailableError(f"Claude Code stopped with code {reply.code}") from error
        usage = report.usage.total()
        self._guard.settle(call, usage)
        return RawAnswer(_answer(report), usage)


def _answer(report: _Report) -> str:
    """The answer as JSON. Never repeat the program's own message, which can name the account."""
    match report.api_error_status:
        case None:
            pass
        case HTTPStatus.TOO_MANY_REQUESTS:
            raise PlanLimitError("the Claude plan has reached its limit for now")
        case (
            HTTPStatus.BAD_REQUEST
            | HTTPStatus.UNAUTHORIZED
            | HTTPStatus.PAYMENT_REQUIRED
            | HTTPStatus.FORBIDDEN
            | HTTPStatus.NOT_FOUND
        ) as status:
            raise ModelSetupError(
                f"HTTP {status}: check the model, and sign in with `claude auth login --claudeai`"
            )
        case status if status >= HTTPStatus.INTERNAL_SERVER_ERROR:
            raise ModelUnavailableError(f"HTTP {status}")
        case status:
            raise RejectedRequestError(f"HTTP {status}")
    match report.stop_reason:
        case "refusal":
            raise RefusedError(None)
        case "max_tokens" | "model_context_window_exceeded" as reason:
            raise TruncatedOutputError(f"stopped early: {reason}")
    if report.subtype == "error_max_structured_output_retries":
        raise InvalidOutputError("the answer never fitted the format")
    if report.is_error:
        raise ModelUnavailableError(f"Claude Code reported {report.subtype}")
    return "" if report.structured_output is None else json.dumps(report.structured_output)
