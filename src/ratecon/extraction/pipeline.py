"""Route a PDF through text or vision extraction and normalize the result."""

from dataclasses import dataclass
from functools import partial

from anyio import to_thread

from ratecon.config import Settings
from ratecon.extraction.providers.base import Extractor
from ratecon.normalize.mapping import normalize
from ratecon.pdf.document import inspect_pdf
from ratecon.schemas.enums import ExtractionMethod, Severity, WarningCode
from ratecon.schemas.public import ExtractionWarning, RateConfirmationData
from ratecon.validation.rules import validate

_ESCALATION_MESSAGE = "Text-layer extraction failed validation; the vision path was used instead."


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    data: RateConfirmationData
    method: ExtractionMethod
    page_count: int
    warnings: list[ExtractionWarning]


def _escalation_warning() -> ExtractionWarning:
    return ExtractionWarning(
        code=WarningCode.TEXT_PATH_ESCALATED,
        severity=Severity.INFO,
        path=None,
        message=_ESCALATION_MESSAGE,
    )


async def extract(
    pdf_bytes: bytes, *, extractor: Extractor, settings: Settings
) -> ExtractionResult:
    """Validate the upload, then extract via text or vision as appropriate."""
    info = await to_thread.run_sync(
        partial(
            inspect_pdf,
            pdf_bytes,
            max_bytes=settings.max_upload_bytes,
            max_pages=settings.max_pages,
            min_text_chars=settings.min_text_chars,
        )
    )

    # Reaching the vision path with a text layer means the text result was rejected.
    escalated = info.has_text
    if info.has_text:
        extracted = await to_thread.run_sync(partial(extractor.from_text, info.text))
        data, warnings = normalize(extracted)
        warnings.extend(validate(data))
        if not any(warning.severity is Severity.ERROR for warning in warnings):
            return ExtractionResult(data, ExtractionMethod.TEXT, info.page_count, warnings)

    extracted = await to_thread.run_sync(partial(extractor.from_pdf, pdf_bytes))
    data, warnings = normalize(extracted)
    warnings.extend(validate(data))
    if escalated:
        warnings.append(_escalation_warning())
    return ExtractionResult(data, ExtractionMethod.VISION, info.page_count, warnings)
