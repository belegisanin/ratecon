import io
import json
import logging
import re
import sys
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from ratecon.api.deps import get_extractor, get_settings
from ratecon.config import Settings
from ratecon.errors import ProviderError, ProviderRateLimited, RateconError
from ratecon.logging import configure_logging
from ratecon.main import app
from tests.fakes import FakeExtractor
from tests.fixtures.extractions import extracted_example
from tests.fixtures.pdf_factory import encrypted_pdf, malformed_pdf, text_pdf

PDF = text_pdf(["RATE CONFIRMATION", "Load ABC-123", "Total $1,850.00", "x" * 200])


@pytest.fixture(autouse=True)
def clear_overrides() -> Iterator[None]:
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for handler in list(root.handlers):
        if getattr(handler, "_ratecon_handler", False):
            root.removeHandler(handler)
    for handler in handlers:
        if handler not in root.handlers:
            root.addHandler(handler)
    root.setLevel(level)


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


def test_not_a_pdf_returns_400_problem():
    response = client_for(FakeExtractor()).post(
        "/v1/extract", files={"file": ("bad.pdf", b"not a pdf", "application/pdf")}
    )
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "urn:ratecon:error:not-a-pdf",
        "title": "Not a PDF",
        "status": 400,
        "detail": "Uploaded file is not a PDF.",
    }


def test_malformed_pdf_upload_returns_400_problem():
    response = client_for(FakeExtractor()).post(
        "/v1/extract",
        files={"file": ("bad.pdf", b"%PDF-1.4 not really a pdf", "application/pdf")},
    )
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["type"] == "urn:ratecon:error:not-a-pdf"


def test_malformed_pdf_structure_returns_400_problem():
    response = client_for(FakeExtractor()).post(
        "/v1/extract", files={"file": ("bad.pdf", malformed_pdf(), "application/pdf")}
    )
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["type"] == "urn:ratecon:error:not-a-pdf"


def test_empty_file_part_returns_400_problem():
    response = client_for(FakeExtractor()).post(
        "/v1/extract", files={"file": ("empty.pdf", b"", "application/pdf")}
    )
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "urn:ratecon:error:not-a-pdf",
        "title": "Not a PDF",
        "status": 400,
        "detail": "Uploaded file is not a PDF.",
    }


def test_oversize_upload_rejected_before_provider():
    fake = FakeExtractor()
    settings = Settings(_env_file=None, max_upload_bytes=10)
    response = client_for(fake, settings).post(
        "/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")}
    )
    assert response.status_code == 413
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["type"] == "urn:ratecon:error:pdf-too-large"
    assert fake.calls == []


def test_page_cap_returns_422():
    two_pages = text_pdf(["x" * 200] * 41)
    settings = Settings(_env_file=None, max_pages=1)
    response = client_for(FakeExtractor(), settings).post(
        "/v1/extract", files={"file": ("rc.pdf", two_pages, "application/pdf")}
    )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["type"] == "urn:ratecon:error:too-many-pages"


def test_encrypted_pdf_returns_422():
    response = client_for(FakeExtractor()).post(
        "/v1/extract", files={"file": ("rc.pdf", encrypted_pdf(), "application/pdf")}
    )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["type"] == "urn:ratecon:error:encrypted-pdf"


def test_missing_file_part_returns_400_problem():
    response = client_for(FakeExtractor()).post("/v1/extract", data={"other": "x"})
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "urn:ratecon:error:invalid-request",
        "title": "Invalid Request",
        "status": 400,
        "detail": "Invalid request.",
    }


def test_provider_failures_map_to_problem():
    for error, status, type_uri in (
        (ProviderError("boom"), 502, "urn:ratecon:error:provider-error"),
        (ProviderRateLimited("slow down"), 429, "urn:ratecon:error:provider-rate-limited"),
    ):
        fake = FakeExtractor(text_error=error)
        response = client_for(fake).post(
            "/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")}
        )
        assert response.status_code == status
        assert response.headers["content-type"].startswith("application/problem+json")
        problem = response.json()
        assert set(problem) == {"type", "title", "status", "detail"}
        assert problem["type"] == type_uri
        assert problem["status"] == status


@pytest.mark.parametrize(
    ("error", "expected_detail"),
    [
        (ProviderError("sk-SECRET raw provider text"), "Extraction provider failed."),
        (
            ProviderRateLimited("sk-SECRET quota body"),
            "Extraction provider rate limited the request.",
        ),
    ],
)
def test_provider_error_details_are_fixed(error, expected_detail):
    fake = FakeExtractor(text_error=error)
    response = client_for(fake).post(
        "/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")}
    )
    assert response.json()["detail"] == expected_detail
    assert "sk-SECRET" not in response.text
    assert "raw provider text" not in response.text
    assert "quota body" not in response.text


def test_error_logs_are_structured_without_leaking_secret(monkeypatch, restore_root_logger):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    configure_logging("INFO", "json")
    fake = FakeExtractor(text_error=ProviderError("sk-SECRET raw provider text"))
    response = client_for(fake).post(
        "/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")}
    )

    assert response.status_code == 502
    entries = [json.loads(line) for line in stream.getvalue().splitlines()]
    error_logs = [entry for entry in entries if entry["message"] == "ratecon_error"]
    assert len(error_logs) == 1
    assert error_logs[0]["error_type"] == "ProviderError"
    assert error_logs[0]["exception_type"] == "ProviderError"
    assert re.fullmatch(r"[0-9a-f]{32}", error_logs[0]["request_id"])
    assert "sk-SECRET" not in stream.getvalue()
    assert "raw provider text" not in stream.getvalue()


def test_extract_contract_is_unchanged_by_logging():
    response = client_for(FakeExtractor()).post(
        "/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")}
    )
    body = response.json()
    assert response.status_code == 200
    assert body["schema_version"] == "1.0"
    assert set(body) == {
        "schema_version",
        "id",
        "status",
        "needs_review",
        "meta",
        "warnings",
        "data",
    }


def test_unexpected_error_returns_generic_500(monkeypatch, restore_root_logger):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    configure_logging("INFO", "json")
    fake = FakeExtractor(text_error=ValueError("secret internal detail"))
    app.dependency_overrides[get_extractor] = lambda: fake
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")})
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "urn:ratecon:error:internal-error",
        "title": "Internal Server Error",
        "status": 500,
        "detail": "An unexpected error occurred.",
    }
    assert "secret internal detail" not in response.text
    entries = [json.loads(line) for line in stream.getvalue().splitlines()]
    error_logs = [entry for entry in entries if entry["message"] == "unexpected_error"]
    completed = [entry for entry in entries if entry["message"] == "request.completed"]
    assert len(error_logs) == 1
    assert len(completed) == 1
    assert error_logs[0]["error_type"] == "ValueError"
    assert error_logs[0]["exception_type"] == "ValueError"
    assert error_logs[0]["request_id"] != "-"
    assert error_logs[0]["request_id"] == completed[0]["request_id"]
    assert "secret internal detail" not in stream.getvalue()


def test_console_logs_do_not_include_exception_text(monkeypatch, restore_root_logger):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    configure_logging("INFO", "console")
    fake = FakeExtractor(text_error=ValueError("SECRET-INTERNAL-DETAIL"))
    app.dependency_overrides[get_extractor] = lambda: fake
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")})
    assert response.status_code == 500
    assert "SECRET-INTERNAL-DETAIL" not in stream.getvalue()


def test_unmapped_ratecon_error_returns_generic_500():
    class UnmappedRateconError(RateconError):
        pass

    fake = FakeExtractor(text_error=UnmappedRateconError("private detail"))
    response = client_for(fake).post(
        "/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")}
    )
    assert response.status_code == 500
    assert response.json() == {
        "type": "urn:ratecon:error:internal-error",
        "title": "Internal Server Error",
        "status": 500,
        "detail": "An unexpected error occurred.",
    }
    assert "private detail" not in response.text


def test_openapi_declares_extract_contract():
    schema = client_for(FakeExtractor()).get("/openapi.json").json()
    operation = schema["paths"]["/v1/extract"]["post"]
    content = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
    if "$ref" in content:
        name = content["$ref"].rsplit("/", 1)[-1]
        content = schema["components"]["schemas"][name]
    assert content["required"] == ["file"]
    assert "file" in content["properties"]
    error_codes = ("400", "413", "422", "429", "500", "502")
    assert set(operation["responses"]) >= {"200", *error_codes}
    for code in error_codes:
        assert "application/problem+json" in operation["responses"][code]["content"]


def test_openapi_does_not_advertise_deferred_evidence():
    schema = client_for(FakeExtractor()).get("/openapi.json").json()
    component = schema["components"]["schemas"]["ExtractionResponseWire"]

    assert "evidence" not in component["properties"]
    assert "ExtractionResponseWithEvidence" not in schema["components"]["schemas"]
    assert set(component["properties"]) == {
        "schema_version",
        "id",
        "status",
        "needs_review",
        "meta",
        "warnings",
        "data",
    }


def test_live_response_fields_are_unchanged():
    response = client_for(FakeExtractor()).post(
        "/v1/extract", files={"file": ("rc.pdf", PDF, "application/pdf")}
    )
    assert set(response.json()) == {
        "schema_version",
        "id",
        "status",
        "needs_review",
        "meta",
        "warnings",
        "data",
    }
    assert "evidence" not in response.json()
