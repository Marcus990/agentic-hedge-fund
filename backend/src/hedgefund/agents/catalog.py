"""Models from other providers, described in a file that the owner keeps."""

import tomllib
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from hedgefund.agents.model import ModelSetupError
from hedgefund.agents.spending import ModelPrice
from hedgefund.domain.base import Money, NonEmptyStr

_SET_BY_CODE = frozenset(
    {
        "functions",
        "max_completion_tokens",
        "max_tokens",
        "messages",
        "model",
        "n",
        "response_format",
        "stream",
        "tools",
    }
)


class ModelEntry(BaseModel):
    """One model behind an OpenAI-style chat API. Prices are US dollars per million tokens."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: str
    model: NonEmptyStr
    """The provider's own name for it."""
    key: str | None = None
    """Which entry of `HEDGEFUND_MODEL_API_KEYS` to send. Local models often need none."""
    input_usd: Money
    output_usd: Money
    cached_input_usd: Money | None = None
    """The full input price is used if this is left out."""
    answer_format: Literal["json_schema", "json_object"] = "json_schema"
    """Use `json_object` for providers that cannot enforce a schema."""
    token_limit_field: Literal["max_completion_tokens", "max_tokens"] = "max_completion_tokens"  # noqa: S105
    max_output_tokens: Annotated[int, Field(gt=0)] = 16_000
    options: dict[str, object] = {}
    """Anything else to send, such as a reasoning effort."""

    @field_validator("base_url")
    @classmethod
    def _is_private(cls, value: str) -> str:
        """Keys and research travel over this connection."""
        parts = urlsplit(value)
        is_local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
        if parts.scheme != "https" and not (parts.scheme == "http" and is_local):
            raise ValueError("use https, or http for a model on this Mac")
        if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("give a plain address, without a key in it")
        return value.rstrip("/")

    @model_validator(mode="after")
    def _options_are_free(self) -> Self:
        taken = sorted(_SET_BY_CODE & self.options.keys())
        if taken:
            raise ValueError(f"these options are set by the app: {', '.join(taken)}")
        return self

    @property
    def price(self) -> ModelPrice:
        cached = self.input_usd if self.cached_input_usd is None else self.cached_input_usd
        return ModelPrice(
            input=self.input_usd,
            cache_write=self.input_usd,
            cache_read=cached,
            output=self.output_usd,
        )


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")

    models: dict[NonEmptyStr, ModelEntry]


def load_catalog(path: Path | None) -> Mapping[str, ModelEntry]:
    """Read the owner's models by the names they chose."""
    if path is None:
        return {}
    try:
        content = tomllib.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
        return _File.model_validate(content).models
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ModelSetupError(f"cannot read the model file {path}: {error}") from error
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(map(str, item['loc']))}: {item['msg']}"
            for item in error.errors(include_input=False)
        )
        raise ModelSetupError(f"the model file {path} has problems: {problems}") from error
