# ratecon

Extract structured data from load rate confirmation PDFs.

## What this will do

Accept a rate confirmation PDF through a versioned HTTP API (`/v1/`) and return
structured JSON: load and rate details, stops, accessorial terms, and warnings,
plus which extraction method was used and whether a human should review the
result. The response contract is described in [docs/schema.md](docs/schema.md),
with one complete example in `docs/example_response.json`.

## Current status

`POST /v1/extract` is live: upload a PDF as the multipart form field `file` and
receive the JSON envelope described in [docs/schema.md](docs/schema.md).

```bash
uv run uvicorn ratecon.main:app --reload
# in another terminal:
curl -F "file=@rate_con.pdf" http://localhost:8000/v1/extract
```

What works now:

- **PDF validation and text-layer detection** (`ratecon.pdf`): checks the `%PDF`
  magic bytes, size and page limits, and encryption, then extracts text when a
  text layer is present. Uploads are treated as untrusted.
- **Extraction pipeline** (`ratecon.extraction.pipeline`): routes a PDF through
  a text or vision path and escalates to vision if the text result fails
  validation. The pipeline is generic over the `Extractor` protocol and stays
  independent of any specific provider SDK.
- **Normalizer and validation** (`ratecon.normalize`, `ratecon.validation`):
  convert the string-based LLM extraction model into the public Pydantic schema
  and produce warnings. The public response's `needs_review` flag reports
  whether a warning has severity `warning` or `error`. Missing values stay
  `null`, money is a decimal string, and `schema_version` is `1.0`.

The provider hook is wired: setting `RATECON_EXTRACTION_PROVIDER=gemini`
together with `RATECON_GEMINI_API_KEY` enables the Gemini provider for live
extraction. Provider selection is an explicit opt-in — an API key alone does
not enable it. Provider rate limits (429s) surface as HTTP 429 and other
provider failures as HTTP 502; default tests use the fake provider.

## Commands

From the repository root (Python 3.13+ and [uv](https://docs.astral.sh/uv/)):

| Command | Purpose |
|---|---|
| `uv sync` | Install dependencies into `.venv`. |
| `uv run pytest` | Run the test suite. Live-provider tests are excluded by default. |
| `uv run ruff check .` | Lint. |
| `uv run ruff format .` | Format. Use `uv run ruff format --check .` to check without writing. |

Live-provider checks are marked `live` and excluded from the default run
(`addopts = '-m "not live"'` in `pyproject.toml`). Run them manually with
`uv run pytest -m live`. The normal test suite must never call a live LLM API;
tests use the fake provider in `tests/fakes.py` instead.

## Configuration

Configuration comes only from `RATECON_*` environment variables (see
`src/ratecon/config.py`). `.env` is gitignored; copy `.env.example` to `.env`
for local overrides. Never commit API keys.

| Variable | Default | Meaning |
|---|---|---|
| `RATECON_MAX_UPLOAD_BYTES` | `10000000` | Maximum accepted upload size in bytes. |
| `RATECON_MAX_PAGES` | `20` | Maximum PDF page count. |
| `RATECON_MIN_TEXT_CHARS` | `100` | Non-whitespace characters required to treat a PDF as having a text layer. |
| `RATECON_EXTRACTION_PROVIDER` | none | Set to `gemini` to enable the Gemini extraction provider (explicit opt-in). |
| `RATECON_GEMINI_API_KEY` | none | Gemini API key; required when the provider is `gemini`. |
| `RATECON_GEMINI_MODEL` | `gemini-3.1-flash-lite` | Gemini model used for extraction. |

## Test data and privacy

Test PDFs live in `tests/fixtures/` and must be synthetic or fully redacted.
Never commit real rate confirmations or customer data. The test PDFs are
generated in-test from a synthetic factory, not captured documents.
