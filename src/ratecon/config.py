"""Runtime settings, read from ``RATECON_``-prefixed environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Limits applied to uploads and to text-layer detection."""

    model_config = SettingsConfigDict(env_prefix="RATECON_", env_file=".env", extra="ignore")

    max_upload_bytes: int = 10_000_000
    max_pages: int = Field(default=20, ge=1)
    min_text_chars: int = Field(default=100, ge=0)


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance, built once per process."""
    return Settings()
