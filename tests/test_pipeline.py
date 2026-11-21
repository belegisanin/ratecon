import pytest

from ratecon.config import Settings
from ratecon.errors import EncryptedPdf, ProviderError
from ratecon.extraction.pipeline import extract
from ratecon.schemas.enums import ExtractionMethod, WarningCode
from tests.fakes import FakeExtractor
from tests.fixtures.extractions import extracted_example
from tests.fixtures.pdf_factory import encrypted_pdf, scanned_pdf, text_pdf

SETTINGS = Settings(_env_file=None)
TEXT = text_pdf(["RATE CONFIRMATION", "Load ABC-123", "Total $1,850.00", "x" * 200])


async def test_text_pdf_uses_text_path():
    fake = FakeExtractor()
    result = await extract(TEXT, extractor=fake, settings=SETTINGS)
    assert result.method is ExtractionMethod.TEXT
    assert fake.calls == ["text"]
    assert result.page_count == 1


async def test_scanned_pdf_uses_vision_path():
    fake = FakeExtractor()
    result = await extract(scanned_pdf(["RATE CONFIRMATION"]), extractor=fake, settings=SETTINGS)
    assert result.method is ExtractionMethod.VISION
    assert fake.calls == ["pdf"]


async def test_text_errors_escalate_to_vision():
    broken = extracted_example()
    broken.rate.total_raw = None
    fake = FakeExtractor(text_result=broken, pdf_result=extracted_example())
    result = await extract(TEXT, extractor=fake, settings=SETTINGS)
    assert fake.calls == ["text", "pdf"]
    assert result.method is ExtractionMethod.VISION
    assert result.data.rate.total == 1850
    assert [w.code for w in result.warnings] == [WarningCode.TEXT_PATH_ESCALATED]
    assert result.warnings[0].severity.value == "info"


async def test_warnings_do_not_escalate():
    quiet = extracted_example().model_copy(update={"load_number": None})
    fake = FakeExtractor(text_result=quiet)
    result = await extract(TEXT, extractor=fake, settings=SETTINGS)
    assert fake.calls == ["text"]
    assert result.method is ExtractionMethod.TEXT
    assert WarningCode.MISSING_LOAD_NUMBER in [w.code for w in result.warnings]


async def test_provider_error_propagates():
    fake = FakeExtractor(text_error=ProviderError("boom"))
    with pytest.raises(ProviderError):
        await extract(TEXT, extractor=fake, settings=SETTINGS)


async def test_encrypted_pdf_raises():
    with pytest.raises(EncryptedPdf):
        await extract(encrypted_pdf(), extractor=FakeExtractor(), settings=SETTINGS)
