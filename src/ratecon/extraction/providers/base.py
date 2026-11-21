"""The interface every extraction provider implements."""

from typing import Protocol

from ratecon.schemas.extraction import ExtractedRateConfirmation


class Extractor(Protocol):
    """Turn PDF text or raw PDF bytes into the LLM-facing extraction model."""

    name: str
    model: str

    def from_text(self, text: str) -> ExtractedRateConfirmation: ...
    def from_pdf(self, pdf: bytes) -> ExtractedRateConfirmation: ...
