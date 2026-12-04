"""RFC 9457 problem-details responses for the HTTP layer."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ratecon.errors import (
    EncryptedPdf,
    NotAPdf,
    PdfTooLarge,
    ProviderError,
    ProviderRateLimited,
    RateconError,
    TooManyPages,
)

logger = logging.getLogger(__name__)


class ProblemDetail(BaseModel):
    """The problem document returned for every API error."""

    type: str
    title: str
    status: int
    detail: str


def problem_response(status: int, type_uri: str, title: str, detail: str) -> JSONResponse:
    """Build a problem+json response from a fully specified problem."""
    problem = ProblemDetail(type=type_uri, title=title, status=status, detail=detail)
    return JSONResponse(
        content=problem.model_dump(),
        status_code=status,
        media_type="application/problem+json",
    )


_ERROR_MAP: dict[type[RateconError], tuple[str, str, int, str]] = {
    NotAPdf: (
        "urn:ratecon:error:not-a-pdf",
        "Not a PDF",
        400,
        "Uploaded file is not a PDF.",
    ),
    PdfTooLarge: (
        "urn:ratecon:error:pdf-too-large",
        "PDF Too Large",
        413,
        "Uploaded PDF is too large.",
    ),
    TooManyPages: (
        "urn:ratecon:error:too-many-pages",
        "Too Many Pages",
        422,
        "Uploaded PDF has too many pages.",
    ),
    EncryptedPdf: (
        "urn:ratecon:error:encrypted-pdf",
        "Encrypted PDF",
        422,
        "Uploaded PDF is encrypted.",
    ),
    ProviderRateLimited: (
        "urn:ratecon:error:provider-rate-limited",
        "Provider Rate Limited",
        429,
        "Extraction provider rate limited the request.",
    ),
    ProviderError: (
        "urn:ratecon:error:provider-error",
        "Provider Error",
        502,
        "Extraction provider failed.",
    ),
}


def _request_id(request: Request) -> str:
    """Return the request ID stored by the request-context middleware."""
    return getattr(request.state, "request_id", "-")


def register_error_handlers(app: FastAPI) -> None:
    """Map domain, request-validation and unexpected errors to problem details."""

    @app.exception_handler(RateconError)
    async def ratecon_error_handler(request: Request, exc: RateconError) -> JSONResponse:
        mapped_error = _ERROR_MAP.get(type(exc))
        if mapped_error is None:
            logger.error(
                "unexpected_error",
                extra={
                    "error_type": type(exc).__name__,
                    "exception_type": type(exc).__name__,
                    "request_id": _request_id(request),
                },
            )
            return problem_response(
                500,
                "urn:ratecon:error:internal-error",
                "Internal Server Error",
                "An unexpected error occurred.",
            )

        type_uri, title, status, detail = mapped_error
        logger.warning(
            "ratecon_error",
            extra={
                "error_type": type(exc).__name__,
                "exception_type": type(exc).__name__,
                "request_id": _request_id(request),
            },
        )
        return problem_response(status, type_uri, title, detail)

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return problem_response(
            400, "urn:ratecon:error:invalid-request", "Invalid Request", "Invalid request."
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "unexpected_error",
            extra={
                "error_type": type(exc).__name__,
                "exception_type": type(exc).__name__,
                "request_id": _request_id(request),
            },
        )
        return problem_response(
            500,
            "urn:ratecon:error:internal-error",
            "Internal Server Error",
            "An unexpected error occurred.",
        )
