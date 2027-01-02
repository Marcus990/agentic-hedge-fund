"""Application settings, read from the environment or a local `.env` file."""

from decimal import Decimal
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from hedgefund.domain.base import Money, Symbol


class Settings(BaseSettings):
    """Every value may be missing; each feature checks for what it needs."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="HEDGEFUND_",
        env_ignore_empty=True,
        extra="ignore",
        frozen=True,
    )

    database_path: Path = Path("data/hedgefund.db")
    contact_email: str | None = None
    """Sent to the sources that ask automated clients for a contact."""
    massive_api_key: SecretStr | None = None
    alpha_vantage_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    core_symbols: frozenset[Symbol] = frozenset({"IVV", "SPY", "VOO", "VT", "VTI"})
    """Broad index ETFs that form the core. Every other holding counts as a pick."""

    index_symbol: Symbol = "VOO"
    """The broad index ETF that picks are measured against."""

    moomoo_session_path: Path = Path.home() / ".hedgefund" / "moomoo.json"
    """The sign-in to moomoo. Outside the repository, and readable only by its owner."""

    models_file: Path | None = None
    """Describes models from other providers. See `models.example.toml`."""

    model_api_keys: dict[str, SecretStr] = {}
    """Keys for those models, by the name that the file uses."""

    research_model: str = "claude-sonnet-5-6"
    decision_model: str = "claude-opus-5-6"
    codex_command: str = "codex"
    claude_command: str = "claude"
    """Runs models on the owner's Claude plan, whose names begin with `plan:`."""
    model_timeout_seconds: float = Field(default=300, gt=0)
    model_daily_budget_usd: Money = Decimal(3)
    model_monthly_budget_usd: Money = Decimal(30)
