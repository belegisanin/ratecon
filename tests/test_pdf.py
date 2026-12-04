import pytest

from ratecon.errors import EncryptedPdf, NotAPdf, PdfTooLarge, TooManyPages
from ratecon.pdf.document import inspect_pdf
from tests.fixtures.pdf_factory import encrypted_pdf, malformed_pdf, scanned_pdf, text_pdf

KW = {"max_bytes": 1_000_000, "max_pages": 5, "min_text_chars": 10}


def test_text_pdf_has_text():
    info = inspect_pdf(text_pdf(["RATE CONFIRMATION", "Load ABC-123", "Total $1,850.00"]), **KW)
    assert info.page_count == 1
    assert info.has_text is True
    assert "ABC-123" in info.text


def test_image_only_pdf_has_no_text():
    info = inspect_pdf(scanned_pdf(["RATE CONFIRMATION"]), **KW)
    assert info.has_text is False
    assert info.text.strip() == ""


def test_encrypted_pdf_is_rejected():
    with pytest.raises(EncryptedPdf):
        inspect_pdf(encrypted_pdf(), **KW)


def test_non_pdf_is_rejected():
    with pytest.raises(NotAPdf):
        inspect_pdf(b"hello", **KW)


@pytest.mark.parametrize(
    "data",
    [
        b"%PDF-1.4 not really a pdf",
        b"%PDF-1.4\n",
    ],
)
def test_malformed_pdf_is_not_a_pdf(data):
    with pytest.raises(NotAPdf):
        inspect_pdf(data, **KW)


def test_malformed_pdf_structure_is_not_a_pdf():
    with pytest.raises(NotAPdf):
        inspect_pdf(malformed_pdf(), **KW)


def test_size_cap():
    with pytest.raises(PdfTooLarge):
        inspect_pdf(text_pdf(["x" * 50]), max_bytes=10, max_pages=5, min_text_chars=10)


def test_page_cap():
    with pytest.raises(TooManyPages):
        inspect_pdf(text_pdf(["line"] * 60), max_bytes=1_000_000, max_pages=1, min_text_chars=10)
