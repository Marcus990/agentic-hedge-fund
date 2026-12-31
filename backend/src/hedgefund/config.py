"""Application settings, read from the environment or a local `.env` file."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    sec_contact_email: str | None = None
    massive_api_key: SecretStr | None = None
    alpha_vantage_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
