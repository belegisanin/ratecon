"""Structured logging and per-request correlation IDs."""

import json
import logging
import sys
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any, Literal, override

_REQUEST_ID: ContextVar[str | None] = ContextVar("ratecon_request_id", default=None)

EXTRA_FIELDS = ("method", "path", "status", "duration_ms", "error_type", "exception_type")


def current_request_id() -> str | None:
    """Return the request ID bound to the current context, if any."""
    return _REQUEST_ID.get()


def bind_request_id(value: str) -> Token[str | None]:
    """Bind a request ID to the current context and return a token for reset."""
    return _REQUEST_ID.set(value)


def reset_request_id(token: Token[str | None]) -> None:
    """Restore the context state captured by :func:`bind_request_id`."""
    _REQUEST_ID.reset(token)


class RequestContextFilter(logging.Filter):
    """Attach the current request ID to every log record."""

    @override
    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = current_request_id() or "-"
        if record.exc_info:
            record.exception_type = type(record.exc_info[1]).__name__
            record.exc_info = None
            record.exc_text = None
        return True


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per record using a fixed, safe set of fields."""

    @override
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        for field in EXTRA_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception_type"] = type(record.exc_info[1]).__name__
        return json.dumps(payload, sort_keys=True)


def configure_logging(level: str, format: Literal["json", "console"]) -> None:
    """Install a single stdout handler on the root logger.

    Repeated calls replace the previously installed ratecon handler, leaving
    any other root handlers untouched.
    """
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_ratecon_handler", False):
            root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler._ratecon_handler = True
    handler.addFilter(RequestContextFilter())
    handler.setFormatter(
        JsonFormatter()
        if format == "json"
        else logging.Formatter("%(asctime)s %(levelname)s %(name)s [ %(request_id)s ] %(message)s")
    )
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper()))
