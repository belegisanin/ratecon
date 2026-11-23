<div align="center">

# ratecon

FastAPI service that turns load rate confirmation PDFs into structured JSON.

[![stars](https://img.shields.io/github/stars/belegisanin/ratecon?style=for-the-badge)](https://github.com/belegisanin/ratecon/stargazers)
![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)

</div>

## What is this?

`ratecon` accepts a rate confirmation PDF over a versioned HTTP API (`POST /v1/extract`) and returns load and rate details, stops, accessorial terms, and warnings as JSON. It extracts from the PDF text layer first and falls back to an LLM vision path for scans or when the text result fails validation. The result is normalized into a stable, versioned schema (`schema_version` `1.0`) designed for TMS and invoicing systems, with machine-readable warnings and a `needs_review` flag for human review.

## Quick Start

Requires Python 3.13+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env
uv run uvicorn ratecon.main:app --reload --no-access-log
```

Extraction uses the Gemini provider, which is an explicit opt-in: an API key alone is not enough. Add these two lines to your `.env` before sending PDFs:

```dotenv
RATECON_EXTRACTION_PROVIDER=gemini
RATECON_GEMINI_API_KEY=your-api-key
```

Then extract a PDF (multipart form field `file`):

```bash
curl -F "file=@rate_con.pdf" http://localhost:8000/v1/extract
```

Without a configured provider, `/v1/extract` returns HTTP 502. Interactive docs are at `/docs`, and the declared request/response schemas are at `/openapi.json`.

## API

`POST /v1/extract` — upload a PDF as the multipart form field `file`. Success is HTTP 200 with this envelope:

```json
{
  "schema_version": "1.0",
  "id": "ext_...",
  "status": "completed",
  "needs_review": false,
  "meta": { "method": "text", "provider": "gemini", "model": "...", "page_count": 2, "processing_ms": 4210 },
  "warnings": [],
  "data": { "...": "..." }
}
```

- `meta.method` is `text` or `vision`; a text-to-vision escalation adds a `TEXT_PATH_ESCALATED` info warning.
- `needs_review` is `true` when any warning has severity `warning` or `error`. Doubtful extractions still return 200.
- Missing values are always `null`, never guessed. Money is a decimal **string** (`"1900.00"`), dates are ISO 8601, and quantities are JSON numbers.
- Agreed charges live in `rate.line_items` (they sum to `rate.total`); conditional charges such as detention live in `accessorial_terms`.

Rejected input is an RFC 9457 problem document (`application/problem+json`), not an extraction result:

| Status | When |
|---|---|
| `400` | Upload is not a PDF, or the multipart request is invalid. |
| `413` | Upload exceeds `RATECON_MAX_UPLOAD_BYTES`. |
| `422` | PDF has too many pages or is encrypted. |
| `429` | Provider rate-limited the request. |
| `500` | Unexpected internal error. |
| `502` | Extraction provider failed or is not configured. |

## Configuration

All configuration comes from `RATECON_*` environment variables (see `src/ratecon/config.py`). `.env` is gitignored; `.env.example` is the template. Never commit API keys.

| Variable | Default | Meaning |
|---|---|---|
| `RATECON_MAX_UPLOAD_BYTES` | `10000000` | Maximum accepted upload size in bytes. |
| `RATECON_MAX_PAGES` | `20` | Maximum PDF page count. |
| `RATECON_MIN_TEXT_CHARS` | `100` | Non-whitespace characters required to treat a PDF as having a text layer. |
| `RATECON_EXTRACTION_PROVIDER` | none | Set to `gemini` to enable the Gemini provider (explicit opt-in). |
| `RATECON_GEMINI_API_KEY` | none | Gemini API key; required when the provider is `gemini`. |
| `RATECON_GEMINI_MODEL` | `gemini-3.1-flash-lite` | Gemini model used for extraction. |
| `RATECON_LOG_LEVEL` | `INFO` | Log level: `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. |
| `RATECON_LOG_FORMAT` | `json` | Log output: `json` (default) or `console`. |

The provider is swappable by config; SDK imports stay confined to their provider module. Mistral may be added later.

## Logging

- Logs are JSON lines on stdout with `timestamp`, `level`, `logger`, `message`, and `request_id`, plus event fields such as `method`, `path`, `status`, `duration_ms`, `error_type`, and the provider's sanitized `status`.
- `RATECON_LOG_LEVEL` and `RATECON_LOG_FORMAT=console` are for local debugging; keep the default `json` format in deployments.
- In the default JSON format, exception text is deliberately omitted: logs carry only the exception type, never messages, provider text, document text, or API keys.
- `GET /health` is a liveness probe returning `{"status": "ok"}` while the process is up; it checks no providers or config.

## Commands

From the repository root:

| Command | Purpose |
|---|---|
| `uv sync` | Install dependencies into `.venv`. |
| `uv run uvicorn ratecon.main:app --reload --no-access-log` | Run the dev server. |
| `uv run pytest` | Run tests; live-provider tests are excluded by default. |
| `uv run pytest -m live` | Run the manually-triggered live-provider checks. |
| `uv run ruff check .` | Lint. |
| `uv run ruff format .` | Format; use `uv run ruff format --check .` to check without writing. |

Uvicorn's access log is disabled in these commands because the app emits one structured `request.completed` event per HTTP request instead.

The default test suite never calls a live LLM API — it uses the fake provider in `tests/fakes.py`.

## Project Structure

```
ratecon/
├── docs/
│   ├── plans/
│   ├── example_response.json
│   └── schema.md
├── src/
│   └── ratecon/
│       ├── api/             # HTTP routes, dependencies, error handlers
│       ├── extraction/      # text/vision pipeline and providers/
│       ├── normalize/       # LLM values -> public schema
│       ├── pdf/             # validation and text-layer detection
│       ├── schemas/         # public and extraction models
│       ├── validation/      # warnings and needs_review
│       ├── config.py
│       └── main.py
├── tests/
│   ├── fixtures/            # synthetic PDF factory
│   ├── fakes.py             # fake provider, no live calls
│   └── test_*.py
├── .env.example
├── .gitignore
├── .python-version
├── AGENTS.md
├── pyproject.toml
└── uv.lock
```

## Documentation

| Resource | Description |
|---|---|
| [docs/schema.md](docs/schema.md) | Response contract, field conventions, warning codes, and design rationale. |
| [docs/example_response.json](docs/example_response.json) | One complete, valid response; kept in sync with the public schema. |
| [.env.example](.env.example) | Configuration template with all `RATECON_*` variables. |
| [AGENTS.md](AGENTS.md) | Architecture, commands, conventions, and privacy rules for contributors. |

## Test data and privacy

Test PDFs live in `tests/fixtures/` and are generated in-test from a synthetic factory, not captured documents. Never commit real rate confirmations or customer data.

## Contributing

Follow the conventions in [AGENTS.md](AGENTS.md). Add regression tests using the fake provider, keep fixtures synthetic, and never commit API keys. Run `uv run ruff check . && uv run ruff format .` and `uv run pytest` before opening a PR.

<a href="https://github.com/belegisanin/ratecon/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=belegisanin/ratecon" />
</a>

## License

No license has been published for this repository yet.

---

<div align="center">

[![Star History Chart](https://api.star-history.com/svg?repos=belegisanin/ratecon&type=Date)](https://star-history.com/#belegisanin/ratecon&Date)

</div>
