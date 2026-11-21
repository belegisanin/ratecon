"""HTTP routes for version 1 of the extraction API."""

import time
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile

from ratecon.api.deps import get_extractor, get_settings
from ratecon.config import Settings
from ratecon.extraction.pipeline import extract
from ratecon.extraction.providers.base import Extractor
from ratecon.schemas.public import ExtractionMeta, ExtractionResponse, ExtractionStatus
from ratecon.validation.rules import needs_review

router = APIRouter(prefix="/v1")

SettingsDep = Annotated[Settings, Depends(get_settings)]
ExtractorDep = Annotated[Extractor, Depends(get_extractor)]


@router.post(
    "/extract",
    response_model=ExtractionResponse,
    response_model_exclude={"evidence"},
    responses={
        400: {
            "description": "Not a PDF or invalid multipart request.",
            "content": {"application/problem+json": {}},
        },
        413: {
            "description": "PDF exceeds the configured size cap.",
            "content": {"application/problem+json": {}},
        },
        422: {
            "description": "PDF has too many pages or is encrypted.",
            "content": {"application/problem+json": {}},
        },
        429: {
            "description": "Provider rate limited the request.",
            "content": {"application/problem+json": {}},
        },
        500: {
            "description": "Unexpected internal error.",
            "content": {"application/problem+json": {}},
        },
        502: {
            "description": "Extraction provider failed.",
            "content": {"application/problem+json": {}},
        },
    },
)
async def extract_endpoint(
    file: UploadFile,
    settings: SettingsDep,
    extractor: ExtractorDep,
) -> ExtractionResponse:
    """Extract a rate confirmation from an uploaded PDF."""
    pdf_bytes = await file.read(settings.max_upload_bytes + 1)
    started = time.perf_counter()
    result = await extract(pdf_bytes, extractor=extractor, settings=settings)
    processing_ms = int((time.perf_counter() - started) * 1000)
    return ExtractionResponse(
        status=ExtractionStatus.COMPLETED,
        needs_review=needs_review(result.warnings),
        meta=ExtractionMeta(
            method=result.method,
            provider=extractor.name,
            model=extractor.model,
            page_count=result.page_count,
            processing_ms=processing_ms,
        ),
        warnings=result.warnings,
        data=result.data,
    )
