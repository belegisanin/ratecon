"""Synthetic PDFs for tests. No real rate confirmations or customer data."""

import io

from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import letter
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas

_LINES_PER_PAGE = 40


def text_pdf(lines: list[str]) -> bytes:
    """Build a PDF with a real text layer, 40 lines per page."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    _, height = letter
    for index, line in enumerate(lines):
        if index and index % _LINES_PER_PAGE == 0:
            pdf.showPage()
        pdf.drawString(50, height - 50 - (index % _LINES_PER_PAGE) * 18, line)
    pdf.save()
    return buffer.getvalue()


def scanned_pdf(lines: list[str]) -> bytes:
    """Build an image-only PDF: text is drawn as pixels, so no text operators exist."""
    buffer = io.BytesIO()
    line_height = 24
    width = 612
    height = max(200, 50 + len(lines) * line_height)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        draw.text((50, 25 + index * line_height), line, fill="black")
    image.save(buffer, format="PDF", resolution=72.0)
    return buffer.getvalue()


def encrypted_pdf() -> bytes:
    """Build a password-protected PDF whose text layer cannot be extracted."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter, encrypt=StandardEncryption("secret"))
    pdf.drawString(50, 750, "Synthetic encrypted document")
    pdf.save()
    return buffer.getvalue()


def malformed_pdf() -> bytes:
    """Build a header-valid PDF whose ``/TrimBox`` has non-numeric coordinates."""
    source = text_pdf(["Synthetic malformed document"])
    marker = b"/MediaBox [ 0 0 612 792 ]"
    if marker not in source:
        raise AssertionError("reportlab MediaBox layout changed; update the pdf_factory mutation")
    return source.replace(marker, marker + b" /TrimBox [ 0 0 /AB /CD ]")
