from ratecon.config import Settings


def test_defaults():
    settings = Settings(_env_file=None)
    assert settings.max_upload_bytes == 10_000_000
    assert settings.max_pages == 20
    assert settings.min_text_chars == 100


def test_env_override(monkeypatch):
    monkeypatch.setenv("RATECON_MAX_PAGES", "3")
    assert Settings(_env_file=None).max_pages == 3
