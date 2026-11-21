import pytest
from fastapi.testclient import TestClient

from ratecon.api.deps import get_extractor, get_settings
from ratecon.config import Settings
from ratecon.main import app
from tests.fakes import FakeExtractor
from tests.fixtures.extractions import extracted_example
from tests.fixtures.pdf_factory import text_pdf

PDF = text_pdf(["RATE CONFIRMATION", "Load ABC-123", "Total $1,850.00", "x" * 200])


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    app.dependency_overrides.clear()


def client_for(fake: FakeExtractor, settings: Settings | None = None) -> TestClient:
    app.dependency_overrides[get_extractor] = lambda: fake
    app.dependency_overrides[get_settings] = lambda: settings or Settings(_env_file=None)
    return TestClient(app)


def test_extract_text_pdf_returns_envelope():
    fake = FakeExtractor()
    response = client_for(fake).post(
        "/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")}
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "schema_version",
        "id",
        "status",
        "needs_review",
        "meta",
        "warnings",
        "data",
    }
    assert body["schema_version"] == "1.0"
    assert body["id"].startswith("ext_")
    assert body["status"] == "completed"
    assert body["needs_review"] is False
    assert body["warnings"] == []
    assert body["meta"]["method"] == "text"
    assert body["meta"]["provider"] == "fake"
    assert body["meta"]["model"] == "fake-model"
    assert body["meta"]["page_count"] == 1
    assert isinstance(body["meta"]["processing_ms"], int)
    assert body["data"]["rate"]["total"] == "1850.00"
    assert fake.calls == ["text"]
    assert "RATE CONFIRMATION" in fake.text_inputs[0]


def test_warning_sets_needs_review_but_still_200():
    quiet = extracted_example().model_copy(update={"load_number": None})
    response = client_for(FakeExtractor(text_result=quiet)).post(
        "/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")}
    )
    assert response.status_code == 200
    assert response.json()["needs_review"] is True
    assert "MISSING_LOAD_NUMBER" in [w["code"] for w in response.json()["warnings"]]


def test_info_only_escalation_does_not_set_needs_review():
    broken = extracted_example()
    broken.rate.total_raw = None
    fake = FakeExtractor(text_result=broken, pdf_result=extracted_example())
    body = (
        client_for(fake)
        .post("/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")})
        .json()
    )
    assert body["meta"]["method"] == "vision"
    assert body["needs_review"] is False
    assert [w["code"] for w in body["warnings"]] == ["TEXT_PATH_ESCALATED"]


def test_content_type_is_not_trusted_and_evidence_is_omitted():
    fake = FakeExtractor()
    response = client_for(fake).post(
        "/v1/extract?include=evidence", files={"file": ("rc.pdf", PDF, "text/plain")}
    )
    assert response.status_code == 200
    assert fake.calls == ["text"]
    assert "evidence" not in response.json()
