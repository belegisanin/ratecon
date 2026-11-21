"""In-memory Extractor stand-in for tests; never calls a live provider."""

from ratecon.schemas.extraction import ExtractedRateConfirmation
from tests.fixtures.extractions import extracted_example


class FakeExtractor:
    """Deterministic Extractor that records each call and its arguments."""

    def __init__(
        self,
        *,
        text_result: ExtractedRateConfirmation | None = None,
        pdf_result: ExtractedRateConfirmation | None = None,
        text_error: Exception | None = None,
        pdf_error: Exception | None = None,
    ) -> None:
        self.name = "fake"
        self.model = "fake-model"
        self.text_result = extracted_example() if text_result is None else text_result
        self.pdf_result = extracted_example() if pdf_result is None else pdf_result
        self.text_error = text_error
        self.pdf_error = pdf_error
        self.calls: list[str] = []
        self.text_inputs: list[str] = []
        self.pdf_inputs: list[bytes] = []

    def from_text(self, text: str) -> ExtractedRateConfirmation:
        self.calls.append("text")
        self.text_inputs.append(text)
        if self.text_error is not None:
            raise self.text_error
        return self.text_result

    def from_pdf(self, pdf: bytes) -> ExtractedRateConfirmation:
        self.calls.append("pdf")
        self.pdf_inputs.append(pdf)
        if self.pdf_error is not None:
            raise self.pdf_error
        return self.pdf_result
