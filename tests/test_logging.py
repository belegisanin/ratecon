import io
import json
import logging
import sys

import pytest

from ratecon.errors import ProviderError
from ratecon.logging import (
    bind_request_id,
    configure_logging,
    current_request_id,
    reset_request_id,
)


@pytest.fixture
def root_logger_state():
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    yield
    for handler in list(root.handlers):
        if getattr(handler, "_ratecon_handler", False):
            root.removeHandler(handler)
    for handler in handlers:
        if handler not in root.handlers:
            root.addHandler(handler)
    root.setLevel(level)


def test_json_formatter_emits_fixed_fields_and_extras(monkeypatch, root_logger_state):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    configure_logging("INFO", "json")
    logging.getLogger("ratecon.test").info("hello", extra={"status": 200})

    payload = json.loads(stream.getvalue().strip())
    assert set(payload) == {"timestamp", "level", "logger", "message", "request_id", "status"}
    assert payload["timestamp"].endswith("Z")
    assert payload["level"] == "INFO"
    assert payload["logger"] == "ratecon.test"
    assert payload["message"] == "hello"
    assert payload["request_id"] == "-"
    assert payload["status"] == 200


def test_bound_request_id_appears_in_json_log(monkeypatch, root_logger_state):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    configure_logging("INFO", "json")
    token = bind_request_id("abc-123")
    try:
        logging.getLogger("ratecon.test").info("inside")
    finally:
        reset_request_id(token)
    assert json.loads(stream.getvalue())["request_id"] == "abc-123"
    assert current_request_id() is None


def test_exception_text_is_not_emitted(monkeypatch, root_logger_state):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    configure_logging("INFO", "json")
    logging.getLogger("ratecon.test").warning(
        "ratecon_error",
        extra={"error_type": "ProviderError"},
        exc_info=ProviderError("sk-SECRET raw provider text"),
    )
    payload = json.loads(stream.getvalue())
    assert payload["exception_type"] == "ProviderError"
    assert payload["error_type"] == "ProviderError"
    assert "sk-SECRET" not in stream.getvalue()
    assert "raw provider text" not in stream.getvalue()


def test_console_exception_text_is_not_emitted(monkeypatch, root_logger_state):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    configure_logging("INFO", "console")
    logging.getLogger("ratecon.test").warning(
        "ratecon_error",
        extra={"error_type": "ProviderError"},
        exc_info=ProviderError("SECRET-INTERNAL-DETAIL"),
    )
    output = stream.getvalue()
    assert "SECRET-INTERNAL-DETAIL" not in output
    assert "Traceback" not in output
    assert "ratecon_error" in output


def test_console_format_is_human_readable(monkeypatch, root_logger_state):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    configure_logging("INFO", "console")
    logging.getLogger("ratecon.test").info("hello")
    line = stream.getvalue().strip()
    assert "INFO" in line and "ratecon.test" in line and "[ - ]" in line and "hello" in line
    with pytest.raises(json.JSONDecodeError):
        json.loads(line)


def test_configure_logging_is_idempotent(monkeypatch, root_logger_state):
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    configure_logging("INFO", "json")
    configure_logging("DEBUG", "json")
    root = logging.getLogger()
    marked = [h for h in root.handlers if getattr(h, "_ratecon_handler", False)]
    assert len(marked) == 1
    assert root.level == logging.DEBUG
