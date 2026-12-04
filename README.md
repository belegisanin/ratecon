<div align="center">

# ratecon

**Extract structured, review-ready data from freight rate confirmation PDFs.**

[![CI](https://img.shields.io/github/actions/workflow/status/belegisanin/ratecon/ci.yml?branch=master&style=flat-square&label=CI)](https://github.com/belegisanin/ratecon/actions/workflows/ci.yml)
![Python 3.13+](https://img.shields.io/badge/Python-3.13%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![API schema 1.0](https://img.shields.io/badge/API%20schema-1.0-blue?style=flat-square)
[![MIT](https://img.shields.io/github/license/belegisanin/ratecon?style=flat-square)](LICENSE)

[Quick start](#quick-start) · [API](#api) · [Configuration](#configuration) · [Docker](#docker) · [Security](#security-and-deployment) · [Development](#development)

</div>

`ratecon` is a FastAPI service that turns a load rate confirmation PDF into a stable JSON response for TMS, invoicing, and audit workflows. It reads a PDF's text layer first and uses Gemini vision for scanned documents or when the text result fails validation.

> [!IMPORTANT]
> **Extraction is not verification.** Review `warnings` and `needs_review` and confirm extracted values against the source document before using them in financial or operational workflows.

## Highlights

- Versioned `POST /v1/extract` API with a stable response envelope (`schema_version: "1.0"`).
- Normalized, typed fields for parties, stops, rates, accessorial terms, and invoicing.
- Machine-readable warnings and a `needs_review` signal; uncertain values are not guessed.
- PDF size and page limits, PDF magic-byte validation, and safe problem-detail errors.
- Containerized runtime that runs as a non-root user, with a liveness check.

## Quick start

**Requirements:** Python 3.13+ and [uv](https://docs.astral.sh/uv/). Extraction requires a Gemini API key.

```bash
git clone https://github.com/belegisanin/ratecon.git
cd ratecon
uv sync
cp .env.example .env
```

Set these values in `.env` to enable extraction:

```dotenv
RATECON_EXTRACTION_PROVIDER=gemini
RATECON_GEMINI_API_KEY=your-api-key
```

Start the API:

```bash
uv run uvicorn ratecon.main:app --reload --no-access-log
```

Upload a PDF using the multipart field `file`:

```bash
curl -X POST http://localhost:8000/v1/extract \
  -F "file=@rate_confirmation.pdf"
```

Without a configured provider, the service starts normally, but extraction requests return `502`. The liveness endpoint is `/health`.

## How extraction works

1. Validate the upload, PDF signature, size, encryption, and page count.
2. Extract text when the PDF has a usable text layer; otherwise use the vision path.
3. Escalate from text to vision if validation reports errors.
4. Normalize values and return the result with warnings.

The supported provider is Gemini. Provider calls and PDF parsing run outside the async event loop. Each document uses one path at a time; per-page mixing is not implemented.

## API

### `POST /v1/extract`

Accepts a PDF as `multipart/form-data` in the required `file` field. A successful response is HTTP `200` and contains:

| Field | Description |
|---|---|
| `schema_version` | Public schema version, currently `1.0`. |
| `id` | Unique extraction identifier. |
| `status` | `completed` for this synchronous API. |
| `needs_review` | `true` when any warning has `warning` or `error` severity. |
| `meta` | Extraction method, provider, model, page count, and processing time. |
| `warnings` | Validation and extraction warnings; may be empty. |
| `data` | Normalized rate confirmation fields. |

Important data conventions:

- Missing values are `null`; lists with no values are `[]`. Values are not inferred.
- Money is serialized as a decimal string, for example `"1850.00"`, not a JSON number.
- Dates use ISO 8601. A timezone is not invented when the document does not state one.
- Agreed charges are in `data.rate.line_items`; conditional charges such as detention are in `data.accessorial_terms` and are not included in `rate.total`.
- See the [complete example response](docs/example_response.json) and [schema rationale](docs/schema.md) for the full contract, fields, and warning codes.

### Errors

Errors use `application/problem+json` with `type`, `title`, `status`, and `detail`.

| Status | Meaning |
|---|---|
| `400` | Invalid multipart request or uploaded file is not a PDF. |
| `413` | Upload exceeds the configured size limit. |
| `422` | PDF is encrypted or exceeds the page limit. |
| `429` | Extraction provider rate-limited the request. |
| `500` | Unexpected internal error. |
| `502` | Provider is not configured or extraction failed. |

### `GET /health`

Returns `{"status":"ok"}` while the process is running. This is a liveness check; it does not verify provider configuration or availability.

Interactive API documentation and the generated OpenAPI schema are available at `/docs` and `/openapi.json` when the service is running.

## Configuration

Settings use the `RATECON_` prefix. Defaults are shown below; `.env.example` contains a copyable template.

| Variable | Default | Description |
|---|---:|---|
| `RATECON_MAX_UPLOAD_BYTES` | `10000000` | Maximum upload size in bytes (10 MB). Must be positive. |
| `RATECON_MAX_PAGES` | `20` | Maximum PDF page count. |
| `RATECON_MIN_TEXT_CHARS` | `100` | Non-whitespace text required to select the text path. |
| `RATECON_EXTRACTION_PROVIDER` | unset | Set to `gemini` to enable extraction. |
| `RATECON_GEMINI_API_KEY` | unset | API key required when Gemini is enabled. |
| `RATECON_GEMINI_MODEL` | `gemini-3.1-flash-lite` | Gemini model used for extraction. |
| `RATECON_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. |
| `RATECON_LOG_FORMAT` | `json` | `json` for structured logs or `console` for local development. |

## Docker

Build and run the production image:

```bash
docker build -t ratecon:1.0.0 .
docker run --rm -p 8000:8000 --env-file .env ratecon:1.0.0
```

The image installs locked runtime dependencies and the application as a wheel, runs as a non-root user, and includes a `/health` Docker health check. Configuration and secrets are supplied at runtime, not baked into the image.

Build the optional test target to run the offline suite inside Docker:

```bash
docker build --target test -t ratecon:test .
```

The Dockerfile pins its base images and BuildKit frontend by digest. To update a pinned image, change both its version and corresponding digest arguments.

## Security and deployment

Uploaded PDFs are untrusted input. The service enforces upload and page caps, checks the `%PDF` signature, and tells the extraction model to ignore instructions embedded in the document. These controls do not guarantee extraction accuracy or replace deployment-level protections.

> [!WARNING]
> The API does not provide authentication, authorization, or rate limiting. Do not expose `/v1/extract` directly to the public internet. Deploy behind a gateway or service mesh that terminates TLS and enforces authentication, per-client rate limits, and request-size limits.

Extraction content is sent to the configured provider (Gemini in this release). Check your provider's data-handling terms and your organization's requirements before submitting sensitive documents. Never commit API keys, real rate confirmations, or customer data. Test PDFs must be synthetic or fully redacted.

## Development

```bash
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Tests use a fake provider and synthetic PDFs; the default suite does not call live LLM APIs. Live checks are marked `live` and should be run manually with `uv run pytest -m live` when configured.

The service is organized by responsibility:

```text
src/ratecon/
├── api/          # Versioned routes, errors, request middleware
├── extraction/  # Text/vision pipeline and provider adapters
├── normalize/   # Extracted values to the public schema
├── pdf/         # PDF validation and text-layer detection
├── schemas/     # Public response and extraction models
└── validation/  # Warnings and review signal
```

## Project resources

- [Schema design and warning codes](docs/schema.md)
- [Complete example response](docs/example_response.json)
- [Environment template](.env.example)
- [CI workflow](.github/workflows/ci.yml)
