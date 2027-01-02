"""Local Codex CLI with ChatGPT sign-in, isolated from project files and API keys."""

import json
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import BaseModel, ValidationError

from hedgefund.agents.model import (
    ModelResult,
    ModelSetupError,
    ModelTimeoutError,
    ModelUnavailableError,
    PlanLimitError,
    render_system,
)
from hedgefund.agents.plan_model import Reply, Runner, run_command
from hedgefund.agents.spending import SpendingGuard
from hedgefund.agents.structured import RawAnswer, answer_schema, ask_until_valid
from hedgefund.domain.spending import TokenUsage

NAME = "codex:gpt-6.3-astra"


class CodexModel:
    def __init__(
        self, guard: SpendingGuard, *, command: str, timeout: float, run: Runner = run_command
    ) -> None:
        self._guard = guard
        self._command = command
        self._timeout = timeout
        self._run = run

    def generate[Output: BaseModel](
        self,
        *,
        purpose: str,
        system: str,
        data: Mapping[str, object],
        output_type: type[Output],
    ) -> ModelResult[Output]:
        with TemporaryDirectory() as folder:
            schema = Path(folder) / "answer.json"
            schema.write_text(json.dumps(answer_schema(output_type)))
            command = [
                self._command,
                "exec",
                "--model",
                NAME.removeprefix("codex:"),
                "--ignore-user-config",
                "--ephemeral",
                "--skip-git-repo-check",
                "--no-subagents",
                "--no-read-memories",
                "--sandbox",
                "read-only",
                "--web-search",
                "disabled",
                "--disable",
                "apps",
                "--disable",
                "plugins",
                "--disable",
                "shell_tool",
                "--disable",
                "unified_exec",
                "-c",
                'approval_policy="never"',
                "-c",
                'forced_login_method="chatgpt"',
                "-c",
                "developer_instructions=" + json.dumps(render_system(system), ensure_ascii=False),
                "--effort",
                "medium",
                "--output-schema",
                str(schema),
                "--json",
                "-",
            ]
            return ask_until_valid(
                lambda content: self._send(purpose, command, content),
                model=NAME,
                data=data,
                output_type=output_type,
            )

    def _send(self, purpose: str, command: list[str], content: str) -> RawAnswer:
        call = self._guard.reserve(
            model=NAME,
            purpose=purpose,
            max_input_tokens=sum(len(part.encode()) for part in (*command, content)),
            max_output_tokens=64000,
        )
        try:
            reply = self._run(command, content, self._timeout)
        except TimeoutError as error:
            raise ModelTimeoutError("Codex did not answer in time") from error
        except OSError as error:
            raise ModelSetupError("Cannot start Codex. Check HEDGEFUND_CODEX_COMMAND") from error
        answer = _parse(reply)
        self._guard.settle(call, answer.usage)
        return answer


def _parse(reply: Reply) -> RawAnswer:
    """Only accept a final response from a completed turn. Keep CLI diagnostics private."""
    if reply.code:
        message = reply.output.lower()
        if "usage limit" in message or "usage_limit_reached" in message:
            raise PlanLimitError("Codex plan limit reached")
        raise ModelSetupError("Codex failed. Check ChatGPT sign-in and model access")
    try:
        events = [json.loads(line) for line in reply.output.splitlines() if line.strip()]
        messages = [e["item"] for e in events if e["type"] == "item.completed"]
        final = [
            m["text"]
            for m in messages
            if m["type"] == "agent_message" and m.get("phase") == "final_answer"
        ]
        if (
            len(final) != 1
            or not isinstance(final[0], str)
            or events[-1]["type"] != "turn.completed"
        ):
            raise ValueError
        usage = events[-1]["usage"]
        cached = usage.get("cached_input_tokens", 0)
        tokens = TokenUsage(
            input=usage["input_tokens"] - cached, cache_read=cached, output=usage["output_tokens"]
        )
        return RawAnswer(final[0], tokens)
    except (KeyError, TypeError, ValueError, AttributeError, ValidationError):
        raise ModelUnavailableError("Incomplete Codex response") from None
