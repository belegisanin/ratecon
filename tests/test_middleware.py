import io
import json
import logging
import re
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ratecon.api.deps import get_extractor, get_settings
from ratecon.api.middleware import RequestContextMiddleware
from ratecon.config import Settings
from ratecon.logging import configure_logging
from ratecon.main import app
from tests.fakes import FakeExtractor


@pytest.fixture(autouse=True)
def quiet_http_client_logs():
    # httpx/httpx2 emit INFO "HTTP Request" lines via the root handler installed below;
    # silence that third-party noise so these tests see only application log records.
    loggers = [logging.getLogger(name) for name in ("httpx", "httpx2")]
    old_levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.setLevel(logging.WARNING)
    try:
        yield
    finally:
        for logger, level in zip(loggers, old_levels, strict=True):
            logger.setLevel(level)


@pytest.fixture
def client_and_stream(monkeypatch):
    root = logging.getLogger()
    old_handlers, old_level = list(root.handlers), root.level
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    configure_logging("INFO", "json")

    app = FastAPI()

    @app.get("/probe")
    async def probe():
        logging.getLogger("probe").info("inside handler")
        return {"ok": "yes"}

    @app.get("/boom")
    async def boom():
        raise RuntimeError("unexpected")

    app.add_middleware(RequestContextMiddleware)
    try:
        yield TestClient(app, raise_server_exceptions=False), stream
    finally:
        for handler in list(root.handlers):
            if getattr(handler, "_ratecon_handler", False):
                root.removeHandler(handler)
        for handler in old_handlers:
            if handler not in root.handlers:
                root.addHandler(handler)
        root.setLevel(old_level)


def parse_logs(stream: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def test_generated_request_id_and_one_completion_event(client_and_stream):
    client, stream = client_and_stream
    response = client.get("/probe")
    assert response.status_code == 200
    assert "x-request-id" not in response.headers
    entries = parse_logs(stream)
    completed = [e for e in entries if e["message"] == "request.completed"]
    assert len(completed) == 1
    entry = completed[0]
    assert set(entry) == {
        "timestamp",
        "level",
        "logger",
        "message",
        "request_id",
        "method",
        "path",
        "status",
        "duration_ms",
    }
    assert (entry["method"], entry["path"], entry["status"]) == ("GET", "/probe", 200)
    assert re.fullmatch(r"[0-9a-f]{32}", entry["request_id"])
    assert isinstance(entry["duration_ms"], int) and entry["duration_ms"] >= 0
    assert [e["request_id"] for e in entries if e["message"] == "inside handler"] == [
        entry["request_id"]
    ]


def test_inbound_request_id_is_reused(client_and_stream):
    client, stream = client_and_stream
    client.get("/probe", headers={"X-Request-ID": "abc-123"})
    entries = parse_logs(stream)
    assert {e["request_id"] for e in entries} == {"abc-123"}


def test_invalid_request_id_is_replaced(client_and_stream):
    client, stream = client_and_stream
    client.get("/probe", headers={"X-Request-ID": "bad id\nwith newline"})
    entries = parse_logs(stream)
    for entry in entries:
        assert re.fullmatch(r"[0-9a-f]{32}", entry["request_id"])
    assert len(entries) == 2


def test_failed_request_still_logs_one_completion(client_and_stream):
    client, stream = client_and_stream
    client.get("/boom")
    completed = [e for e in parse_logs(stream) if e["message"] == "request.completed"]
    assert len(completed) == 1
    assert completed[0]["status"] == 500


def test_extract_error_response_is_logged_once(client_and_stream):
    _, stream = client_and_stream
    app.dependency_overrides[get_extractor] = lambda: FakeExtractor()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    try:
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/v1/extract", files={"file": ("rc.pdf", b"not a pdf", "application/pdf")}
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 400
    assert response.json() == {
        "type": "urn:ratecon:error:not-a-pdf",
        "title": "Not a PDF",
        "status": 400,
        "detail": "Uploaded file is not a PDF.",
    }
    completed = [e for e in parse_logs(stream) if e["message"] == "request.completed"]
    assert len(completed) == 1
    assert completed[0]["status"] == 400
