"""Validate an untrusted upload and extract the text layer when present."""

import io
from dataclasses import dataclass

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect, PDFTextExtractionNotAllowed
from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException

from ratecon.errors import EncryptedPdf, NotAPdf, PdfTooLarge, TooManyPages

_ENCRYPTION_ERRORS = (PDFPasswordIncorrect, PDFTextExtractionNotAllowed)


@dataclass(frozen=True, slots=True)
class PdfInfo:
    """The validated page count, joined text, and whether a text layer exists."""

    page_count: int
    text: str
    has_text: bool


def _is_encryption_error(exc: PdfminerException | MalformedPDFException) -> bool:
    return any(isinstance(arg, _ENCRYPTION_ERRORS) for arg in exc.args)


def inspect_pdf(data: bytes, *, max_bytes: int, max_pages: int, min_text_chars: int) -> PdfInfo:
    """Check magic bytes, size, page count and encryption, then extract text."""
    if not data or not data.startswith(b"%PDF-"):
        raise NotAPdf("Uploaded file is not a PDF.")
    if len(data) > max_bytes:
        raise PdfTooLarge(f"PDF exceeds the {max_bytes} byte limit.")

    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if getattr(pdf.doc, "is_extractable", True) is False:
                raise EncryptedPdf("PDF is encrypted; text cannot be extracted.")
            page_count = len(pdf.pages)
            if page_count > max_pages:
                raise TooManyPages(f"PDF has {page_count} pages; limit is {max_pages}.")
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    except _ENCRYPTION_ERRORS as exc:
        raise EncryptedPdf("PDF is encrypted; text cannot be extracted.") from exc
    except (PdfminerException, MalformedPDFException) as exc:
        if isinstance(exc, PdfminerException) and _is_encryption_error(exc):
            raise EncryptedPdf("PDF is encrypted; text cannot be extracted.") from exc
        raise NotAPdf("Uploaded file could not be read as a PDF.") from exc

    has_text = sum(1 for char in text if not char.isspace()) >= min_text_chars
    return PdfInfo(page_count=page_count, text=text, has_text=has_text)
