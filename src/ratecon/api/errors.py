"""RFC 9457 problem-details responses for the HTTP layer."""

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


_ERROR_MAP: dict[type[RateconError], tuple[str, str, int]] = {
    NotAPdf: ("urn:ratecon:error:not-a-pdf", "Not a PDF", 400),
    PdfTooLarge: ("urn:ratecon:error:pdf-too-large", "PDF Too Large", 413),
    TooManyPages: ("urn:ratecon:error:too-many-pages", "Too Many Pages", 422),
    EncryptedPdf: ("urn:ratecon:error:encrypted-pdf", "Encrypted PDF", 422),
    ProviderRateLimited: (
        "urn:ratecon:error:provider-rate-limited",
        "Provider Rate Limited",
        429,
    ),
    ProviderError: ("urn:ratecon:error:provider-error", "Provider Error", 502),
}


def register_error_handlers(app: FastAPI) -> None:
    """Map domain, request-validation and unexpected errors to problem details."""

    @app.exception_handler(RateconError)
    async def ratecon_error_handler(request: Request, exc: RateconError) -> JSONResponse:
        type_uri, title, status = _ERROR_MAP[type(exc)]
        return problem_response(status, type_uri, title, str(exc))

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return problem_response(
            400, "urn:ratecon:error:invalid-request", "Invalid Request", "Invalid request."
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        return problem_response(
            500,
            "urn:ratecon:error:internal-error",
            "Internal Server Error",
            "An unexpected error occurred.",
        )
