"""Dependency-injection hooks for the HTTP layer."""

from ratecon.config import get_settings as get_settings
from ratecon.errors import ProviderError
from ratecon.extraction.providers.base import Extractor


def get_extractor() -> Extractor:
    """Provider hook; the concrete Gemini provider lands in a separate plan."""
    raise ProviderError("No extraction provider is configured.")
