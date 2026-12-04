<div align="center">

# ratecon

*Turn load rate confirmation PDFs into structured, review-ready JSON*

[![stars](https://img.shields.io/github/stars/belegisanin/ratecon?style=for-the-badge)](https://github.com/belegisanin/ratecon/stargazers)
![Python](https://img.shields.io/badge/python-3.13%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165%2B-009485?style=for-the-badge&logo=fastapi&logoColor=white)
![Schema](https://img.shields.io/badge/schema-1.0-blue?style=for-the-badge)

[Overview](#overview) • [Features](#features) • [How it works](#how-it-works) • [Getting started](#getting-started) • [Docker](#docker) • [API](#api) • [Configuration](#configuration) • [Security](#security-and-deployment) • [Development](#development) • [Limitations](#limitations) • [Resources](#resources)

</div>

## Overview

`ratecon` is a FastAPI service that accepts a rate confirmation PDF and returns structured JSON for TMS, invoicing, and audit workflows. It reads the PDF text layer first, falls back to an LLM vision path for scans or when the text result fails validation, and normalizes the result into a stable, versioned schema (`schema_version` `1.0`).

The API contract is the product: every response carries machine-readable warnings and a `needs_review` flag, so downstream systems can act on confident extractions and route doubtful ones to a human.

> [!IMPORTANT]
> This is the stable 1.0 release. The response envelope, public field names, and route paths are versioned contracts; changes to them require a schema version bump.

## Features

- **Text-first extraction** — uses pdfplumber for the text layer; scans and invalid text results escalate to Gemini vision.
- **Stable, versioned output** — a typed Pydantic schema with money as decimal strings, ISO 8601 dates, and `null` for anything that cannot be read.
- **Machine-readable warnings** — validation rules flag missing totals, bad sequences, impossible dates, unparseable values, and more without failing the request.
- **Human-review signal** — `needs_review` is `true` when any warning has severity `warning` or `error`.
- **Untrusted-document handling** — upload caps, page caps, `%PDF` magic-byte checks, and provider instructions that ignore instructions embedded in the document.
- **Safe errors and logs** — RFC 9457 problem responses and structured JSON logs that never expose document text, provider messages, or API keys.
- **Swappable providers** — the pipeline is provider-agnostic; SDK imports stay inside their provider module. Gemini is currently supported.

## How it works

```mermaid
flowchart LR
    A[PDF upload] --> B{Valid PDF?}
    B -- no --> X[RFC 9457 problem]
    B -- yes --> C{Text layer?}
    C -- yes --> D[Text extraction]
    D --> E{Validation errors?}
    C -- no --> F[Gemini vision]
    E -- yes --> F
    E -- no --> G[Normalization + warnings]
    F --> G
    G --> H[Structured JSON response]
```

Text-to-vision escalation adds a `TEXT_PATH_ESCALATED` info warning; it does not by itself set `needs_review`. Blocking PDF and provider calls run through a thread pool, and all endpoints are async.

## Getting started

Requires Python 3.13+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env
uv run uvicorn ratecon.main:app --reload --no-access-log
```

> [!IMPORTANT]
> Extraction is an explicit opt-in: setting an API key alone is not enough. Add both lines to `.env` before sending PDFs:
>
> ```dotenv
> RATECON_EXTRACTION_PROVIDER=gemini
> RATECON_GEMINI_API_KEY=your-api-key
> ```

Then upload a PDF using the multipart form field `file`:

```bash
curl -F "file=@rate_con.pdf" http://localhost:8000/v1/extract
```

> [!TIP]
> Without a configured provider, `/v1/extract` returns HTTP 502. Interactive docs live at `/docs` and the declared schemas at `/openapi.json`.

## Docker

The image installs the locked runtime dependencies and the app as a wheel, runs as a non-root user, and exposes port `8000` with a `/health` check.

```bash
docker build -t ratecon .
docker run --rm -p 8000:8000 --env-file .env ratecon
```

> [!IMPORTANT]
> No `.env` or secrets are baked into the image. Pass configuration at runtime — `--env-file .env` keeps keys out of shell history locally; in orchestration, inject the `RATECON_*` variables from your secret store. The provider opt-in still applies.

Liveness is available at `http://localhost:8000/health`. To build an image that also runs the offline test suite (no live provider calls), use the optional target:

```bash
docker build --target test -t ratecon-test .
```

> [!NOTE]
> The base images and BuildKit frontend are pinned by digest, so an unchanged Dockerfile and `uv.lock` resolve identical layers on every rebuild. To upgrade, override both the version arg and its matching digest arg — for example `--build-arg PYTHON_VERSION=3.13 --build-arg PYTHON_DIGEST=sha256:...`. Overriding only a version fails the build instead of silently pulling a different image.

## API

### `POST /v1/extract`

Upload a PDF as multipart form data. A successful extraction returns HTTP 200 with this envelope:

```json
{
  "schema_version": "1.0",
  "id": "ext_0b6f2c1d9e4a4f7e8a1c3d5b7e9f1a2b",
  "status": "completed",
  "needs_review": false,
  "meta": {
    "method": "text",
    "provider": "gemini",
    "model": "gemini-3.1-flash-lite",
    "page_count": 2,
    "processing_ms": 4210
  },
  "warnings": [],
  "data": { "load_number": "ABC-12345", "rate": { "total": "1850.00" } }
}
```

- `meta.method` is `text` or `vision`; `meta` also reports the provider, model, page count, and processing time.
- Missing values are always `null` — never guessed. Money is a decimal string, dates are ISO 8601, quantities are JSON numbers.
- Agreed charges live in `data.rate.line_items`; conditional charges such as detention live in `data.accessorial_terms`.
- `status` is currently always `completed`. Extraction doubts are expressed through `warnings` and `needs_review`, not HTTP errors.

### `GET /health`

A liveness probe returning `{"status": "ok"}` while the process is up. It does not check configuration or provider availability.

### Errors

Rejected input and provider failures return an RFC 9457 problem document (`application/problem+json`) with `type`, `title`, `status`, and `detail`.

| Status | When |
|---|---|
| `400` | Upload is not a PDF, or the multipart request is invalid. |
| `413` | Upload exceeds `RATECON_MAX_UPLOAD_BYTES`. |
| `422` | PDF has too many pages, or is encrypted. |
| `429` | Provider rate-limited the request. |
| `500` | Unexpected internal error. |
| `502` | Extraction provider failed, is unsupported, or is not configured. |

## Configuration

All configuration comes from `RATECON_*` environment variables (see `src/ratecon/config.py`). `.env` is gitignored; `.env.example` is the template. Never commit API keys.

| Variable | Default | Meaning |
|---|---|---|
| `RATECON_MAX_UPLOAD_BYTES` | `10000000` | Maximum accepted upload size in bytes. |
| `RATECON_MAX_PAGES` | `20` | Maximum PDF page count. |
| `RATECON_MIN_TEXT_CHARS` | `100` | Non-whitespace characters required to treat a PDF as having a text layer. |
| `RATECON_EXTRACTION_PROVIDER` | none | Set to `gemini` to enable extraction (explicit opt-in). |
| `RATECON_GEMINI_API_KEY` | none | Gemini API key; required when the provider is `gemini`. |
| `RATECON_GEMINI_MODEL` | `gemini-3.1-flash-lite` | Gemini model used for extraction. |
| `RATECON_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. |
| `RATECON_LOG_FORMAT` | `json` | `json` for production, `console` for local debugging. |

## Security and deployment

The service enforces upload-size and page-count limits, checks the `%PDF` magic bytes, and instructs the extraction model to ignore instructions embedded in uploaded documents. These controls do not replace deployment-level access controls.

The app does **not** provide authentication, authorization, or rate limiting. Deploy it behind a gateway or service mesh that terminates TLS and enforces authentication, per-client rate limits, and request-size limits. Do not expose `/v1/extract` directly to the public internet.

## Observability

Logs are JSON lines on stdout with `timestamp`, `level`, `logger`, `message`, and `request_id`, plus per-request fields such as `method`, `path`, `status`, `duration_ms`, and `error_type`. Each HTTP request emits one structured `request.completed` event.

> [!NOTE]
> Exception text, provider messages, document text, and API keys are never logged or returned in error responses; logs record only the exception type. Use `RATECON_LOG_FORMAT=console` for local debugging, and keep the default `json` format in deployments.

## Development

| Command | Purpose |
|---|---|
| `uv sync` | Install dependencies into `.venv`. |
| `uv run uvicorn ratecon.main:app --reload --no-access-log` | Run the dev server. |
| `uv run pytest` | Run tests; live-provider checks are excluded by default. |
| `uv run pytest -m live` | Run manually triggered live-provider checks. |
| `uv run ruff check .` | Lint. |
| `uv run ruff format .` | Format; use `uv run ruff format --check .` to check only. |
| `uv add <pkg>` | Add a dependency (`uv add --dev <pkg>` for dev tools). |

Uvicorn's access log is disabled in the commands above because the app emits its own structured request event. The default test suite never calls a live LLM API; it uses the fake provider in `tests/fakes.py` and synthetic PDFs generated by `tests/fixtures/pdf_factory.py`.

> [!WARNING]
> Never commit real rate confirmations, customer data, or API keys. Test PDFs must be synthetic or fully redacted, and secrets belong in the gitignored `.env`.

### Project structure

```text
ratecon/
├── docs/
│   ├── example_response.json     # Complete, valid example response
│   └── schema.md                 # Response contract and design rationale
├── src/ratecon/
│   ├── api/                      # Routes, dependencies, error handlers, middleware
│   ├── extraction/               # Text/vision pipeline and providers/
│   ├── normalize/                # LLM values -> public schema
│   ├── pdf/                      # Validation and text-layer detection
│   ├── schemas/                  # Public and extraction models
│   ├── validation/               # Warning rules and needs_review
│   ├── config.py
│   └── main.py
├── tests/
│   ├── fixtures/                 # Synthetic PDF factory and extraction fixtures
│   ├── fakes.py                  # Fake provider, no live calls
│   └── test_*.py
├── .env.example
├── CHANGELOG.md
├── LICENSE
├── pyproject.toml
└── uv.lock
```

## Limitations

- Gemini is the only extraction provider currently implemented.
- `rate.currency` defaults to USD when the document is silent. Other stated three-letter codes are preserved; unrecognized non-code values default to USD with an `UNPARSEABLE_VALUE` warning.
- Each document uses one extraction path (text or vision); per-page mixing is not implemented.
- Driver, truck, and trailer details are out of scope for version 1.0.

## Resources

| Resource | Description |
|---|---|
| [docs/schema.md](docs/schema.md) | Field conventions, warning codes, and schema design rationale. |
| [docs/example_response.json](docs/example_response.json) | A complete response kept in sync with the public schema. |
| [.env.example](.env.example) | Configuration template with every `RATECON_*` variable. |
| [AGENTS.md](AGENTS.md) | Architecture, conventions, commands, and privacy rules. |
| `/docs` and `/openapi.json` | Interactive API documentation and OpenAPI schema on a running server. |
