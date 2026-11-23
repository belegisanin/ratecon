from fastapi.testclient import TestClient

from ratecon.api.deps import get_extractor, get_settings
from ratecon.config import Settings
from ratecon.main import app


def test_health_returns_ok_without_a_provider():
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    try:
        response = TestClient(app).get("/health")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_does_not_resolve_the_extractor():
    def must_not_be_called():
        raise AssertionError("health must not depend on the extractor")

    app.dependency_overrides[get_extractor] = must_not_be_called
    try:
        assert TestClient(app).get("/health").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_openapi_declares_only_unversioned_health():
    schema = TestClient(app).get("/openapi.json").json()
    assert "/health" in schema["paths"]
    assert "/v1/health" not in schema["paths"]
    operation = schema["paths"]["/health"]["get"]
    assert set(operation["responses"]) == {"200"}
