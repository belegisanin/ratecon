import pytest
from pydantic import ValidationError

from ratecon.config import Settings, get_settings


@pytest.fixture(autouse=True)
def isolate_settings_env(monkeypatch):
    for name in (
        "RATECON_EXTRACTION_PROVIDER",
        "RATECON_GEMINI_API_KEY",
        "RATECON_GEMINI_MODEL",
        "RATECON_LOG_LEVEL",
        "RATECON_LOG_FORMAT",
    ):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_defaults():
    settings = Settings(_env_file=None)
    assert settings.max_upload_bytes == 10_000_000
    assert settings.max_pages == 20
    assert settings.min_text_chars == 100
    assert settings.extraction_provider is None
    assert settings.gemini_api_key is None
    assert settings.gemini_model == "gemini-3.1-flash-lite"


def test_max_upload_bytes_must_be_positive():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_upload_bytes=0)


def test_env_override(monkeypatch):
    monkeypatch.setenv("RATECON_MAX_PAGES", "3")
    assert Settings(_env_file=None).max_pages == 3


def test_provider_env_overrides(monkeypatch):
    monkeypatch.setenv("RATECON_EXTRACTION_PROVIDER", "gemini")
    monkeypatch.setenv("RATECON_GEMINI_API_KEY", "fake-key-not-real")
    monkeypatch.setenv("RATECON_GEMINI_MODEL", "custom-gemini-model")
    settings = Settings(_env_file=None)
    assert settings.extraction_provider == "gemini"
    assert settings.gemini_api_key is not None
    assert settings.gemini_api_key.get_secret_value() == "fake-key-not-real"
    assert settings.gemini_model == "custom-gemini-model"


def test_logging_defaults():
    settings = Settings(_env_file=None)
    assert settings.log_level == "INFO"
    assert settings.log_format == "json"


def test_logging_env_overrides(monkeypatch):
    monkeypatch.setenv("RATECON_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("RATECON_LOG_FORMAT", "console")
    settings = Settings(_env_file=None)
    assert settings.log_level == "DEBUG"
    assert settings.log_format == "console"


def test_invalid_log_settings_are_rejected(monkeypatch):
    monkeypatch.setenv("RATECON_LOG_LEVEL", "verbose")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
