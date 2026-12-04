"""Runtime settings, read from ``RATECON_``-prefixed environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Upload limits, text-layer detection thresholds, and extraction provider selection."""

    model_config = SettingsConfigDict(env_prefix="RATECON_", env_file=".env", extra="ignore")

    max_upload_bytes: int = Field(default=10_000_000, gt=0)
    max_pages: int = Field(default=20, ge=1)
    min_text_chars: int = Field(default=100, ge=0)

    extraction_provider: str | None = None
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.1-flash-lite"

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "console"] = "json"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance, built once per process."""
    return Settings()
