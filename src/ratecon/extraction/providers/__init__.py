"""Swappable extraction provider implementations."""

from ratecon.config import Settings
from ratecon.errors import ProviderError
from ratecon.extraction.providers.base import Extractor

_NO_PROVIDER = "No extraction provider is configured."
_UNSUPPORTED_PROVIDER = "Unsupported extraction provider."
_MISSING_GEMINI_KEY = "Gemini API key is not configured."


def build_extractor(settings: Settings) -> Extractor:
    """Build the extraction provider selected by configuration."""
    provider = settings.extraction_provider
    if provider is None:
        raise ProviderError(_NO_PROVIDER)
    if provider != "gemini":
        raise ProviderError(_UNSUPPORTED_PROVIDER)

    secret = settings.gemini_api_key
    api_key = "" if secret is None else secret.get_secret_value()
    if not api_key.strip():
        raise ProviderError(_MISSING_GEMINI_KEY)

    # Keep the SDK import confined to its provider module.
    from ratecon.extraction.providers.gemini import GeminiExtractor

    return GeminiExtractor(api_key=api_key, model=settings.gemini_model)
