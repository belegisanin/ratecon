"""Dependency-injection hooks for the HTTP layer."""

from ratecon.config import get_settings as get_settings
from ratecon.errors import ProviderError as ProviderError
from ratecon.extraction.providers import build_extractor
from ratecon.extraction.providers.base import Extractor as Extractor


def get_extractor() -> Extractor:
    """Return the extraction provider selected by configuration."""
    return build_extractor(get_settings())
