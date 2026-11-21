# Core Extraction Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the PDF-in → normalized, validated rate-confirmation data pipeline behind a provider-neutral `Extractor` protocol, with no HTTP layer and no live provider yet.

**Architecture:** `inspect_pdf` validates the upload and extracts the text layer. The pipeline sends text to `Extractor.from_text` when a text layer exists, otherwise sends the PDF to `Extractor.from_pdf`. The normalizer maps `ExtractedRateConfirmation` (raw strings) to `RateConfirmationData` (decimals, datetimes, enums), the validation rules attach warnings, and a text result containing any `error`-severity warning is re-run through the vision path with a `TEXT_PATH_ESCALATED` info warning.

**Tech Stack:** Python 3.13, Pydantic v2, pydantic-settings, pdfplumber, anyio, pytest + pytest-asyncio, reportlab (test fixtures only).

**Spec:** `AGENTS.md` (project contract) and `docs/schema.md` (schema, normalizer and validation rules). `docs/example_response.json` is the golden output.

## Global Constraints

- Python 3.13+, full type hints, Pydantic v2 models for all I/O.
- Use `uv` for dependencies: `uv add <pkg>` / `uv add --dev <pkg>`; never edit dependency lists by hand, never use pip.
- Never use PyMuPDF. PDF work uses pdfplumber (pypdfium2 may be added later for rendering).
- Tests never call a live LLM. The fake provider lives in `tests/fakes.py`. Live checks would be behind `pytest -m live`, run manually.
- Test PDFs are synthetic and generated in the test run. No real rate confirmations or customer data, ever.
- Money stays a decimal string through the existing `Money` annotation; never serialize money as a float.
- Do not change the public envelope, public field names, or `schema_version` (`1.0`). This plan only populates the existing models.
- Blocking PDF/provider calls run off the event loop (`anyio.to_thread.run_sync`).
- `extraction/pipeline.py` contains no field names from either schema. All schema knowledge lives in `normalize/` and `validation/`, so a schema change touches only those modules.
- Config comes from environment variables with the `RATECON_` prefix; `.env` is gitignored, `.env.example` is kept current.
- Provider SDKs are only imported inside their provider module. This plan adds no SDK.

## Review Focus

- An image-only (scanned) PDF must take the vision path, never return an empty text-path result.
- An encrypted PDF must raise `EncryptedPdf`, not crash inside pdfplumber or produce partial data.
- A date written without a year (`11/24 0800`) must use the document issue year, not today's year or 1900.
- Duplicate or out-of-order stop sequences must produce `STOP_SEQUENCE_INVALID` while still returning every stop.
- A rate total that disagrees with its line items must produce `RATE_TOTAL_MISMATCH`, never be silently corrected.

## Out of Scope (next plan)

- `POST /v1/extractions`, problem-details errors, envelope assembly (`meta`, `needs_review`, `id`), request limits.
- The Gemini provider, the provider factory and `provider` config selection, the extraction prompt, and the instruction to ignore instructions inside the document.
- `?include=evidence`.

---

### Task 1: Toolchain, config, domain errors

**Files:**
- Modify: `pyproject.toml` (dependency adds happen through `uv`; pytest/ruff tables are added by hand)
- Create: `src/ratecon/config.py`
- Create: `src/ratecon/errors.py`
- Create: `.env.example`
- Create: `tests/__init__.py`
- Create: `tests/test_config.py`

**Interfaces:**
- Produces: `Settings` (pydantic-settings, env prefix `RATECON_`) with `max_upload_bytes: int = 10_000_000`, `max_pages: int = 20`, `min_text_chars: int = 100`; `get_settings() -> Settings` (cached).
- Produces: exceptions `RateconError`, `NotAPdf`, `PdfTooLarge`, `TooManyPages`, `EncryptedPdf`, `ProviderError`, `ProviderRateLimited`. Docstrings record the HTTP status each maps to (`400`, `413`, `422`, `422`, `502`, `429`).

- [ ] **Step 1: Install dependencies**

```bash
uv add pydantic pdfplumber pydantic-settings anyio
uv add --dev pytest pytest-asyncio reportlab ruff
```

- [ ] **Step 2: Add tool config to `pyproject.toml`**

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
addopts = '-m "not live"'
markers = ["live: calls a real provider; run manually with -m live"]

[tool.ruff]
line-length = 100
target-version = "py313"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM"]
```

- [ ] **Step 3: Write the failing config test**

```python
from ratecon.config import Settings


def test_defaults():
    settings = Settings(_env_file=None)
    assert settings.max_upload_bytes == 10_000_000
    assert settings.max_pages == 20
    assert settings.min_text_chars == 100


def test_env_override(monkeypatch):
    monkeypatch.setenv("RATECON_MAX_PAGES", "3")
    assert Settings(_env_file=None).max_pages == 3
```

- [ ] **Step 4: Run it to verify it fails**

Run: `uv run pytest tests/test_config.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'ratecon.config'`.

- [ ] **Step 5: Implement `config.py` and `errors.py`**

`Settings` uses `SettingsConfigDict(env_prefix="RATECON_", env_file=".env", extra="ignore")`; `max_pages` has `ge=1`, `min_text_chars` has `ge=0`. `get_settings` is `@lru_cache`-wrapped.

`.env.example`:

```dotenv
# Maximum accepted upload size in bytes (10 MB).
RATECON_MAX_UPLOAD_BYTES=10000000
# Maximum PDF page count.
RATECON_MAX_PAGES=20
# Non-whitespace characters required to treat a PDF as having a text layer.
RATECON_MIN_TEXT_CHARS=100
```

- [ ] **Step 6: Run the test, the suite and the linter**

Run: `uv run pytest -q`
Expected: PASS.
Run: `uv run ruff check . && uv run ruff format --check .`
Expected: no findings.

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml uv.lock src/ratecon/config.py src/ratecon/errors.py .env.example tests/__init__.py tests/test_config.py
git commit -m "chore: add pipeline toolchain, settings and domain errors"
```

---

### Task 2: PDF validation and text-layer detection

**Files:**
- Create: `src/ratecon/pdf/__init__.py`
- Create: `src/ratecon/pdf/document.py`
- Create: `tests/fixtures/__init__.py`
- Create: `tests/fixtures/pdf_factory.py`
- Create: `tests/test_pdf.py`

**Interfaces:**
- Consumes: `NotAPdf`, `PdfTooLarge`, `TooManyPages`, `EncryptedPdf` from `ratecon.errors`.
- Produces:

```python
@dataclass(frozen=True, slots=True)
class PdfInfo:
    page_count: int
    text: str
    has_text: bool

def inspect_pdf(
    data: bytes, *, max_bytes: int, max_pages: int, min_text_chars: int
) -> PdfInfo
```

- [ ] **Step 1: Create the synthetic PDF factory**

`tests/fixtures/pdf_factory.py`, all functions returning `bytes`:

```python
def text_pdf(lines: list[str]) -> bytes      # reportlab canvas, 40 lines per page
def scanned_pdf(lines: list[str]) -> bytes   # Pillow draws text on a white image, saved as PDF
def encrypted_pdf() -> bytes                 # reportlab StandardEncryption("secret")
```

`scanned_pdf` must contain no text operators, so pdfplumber finds zero characters. `encrypted_pdf` uses `reportlab.lib.pdfencrypt.StandardEncryption`.

- [ ] **Step 2: Write the failing tests**

```python
import pytest

from ratecon.errors import EncryptedPdf, NotAPdf, PdfTooLarge, TooManyPages
from ratecon.pdf.document import inspect_pdf
from tests.fixtures.pdf_factory import encrypted_pdf, scanned_pdf, text_pdf

KW = {"max_bytes": 1_000_000, "max_pages": 5, "min_text_chars": 10}


def test_text_pdf_has_text():
    info = inspect_pdf(text_pdf(["RATE CONFIRMATION", "Load ABC-123", "Total $1,850.00"]), **KW)
    assert info.page_count == 1
    assert info.has_text is True
    assert "ABC-123" in info.text


def test_image_only_pdf_has_no_text():
    info = inspect_pdf(scanned_pdf(["RATE CONFIRMATION"]), **KW)
    assert info.has_text is False
    assert info.text.strip() == ""


def test_encrypted_pdf_is_rejected():
    with pytest.raises(EncryptedPdf):
        inspect_pdf(encrypted_pdf(), **KW)


def test_non_pdf_is_rejected():
    with pytest.raises(NotAPdf):
        inspect_pdf(b"hello", **KW)


def test_size_cap():
    with pytest.raises(PdfTooLarge):
        inspect_pdf(text_pdf(["x" * 50]), max_bytes=10, max_pages=5, min_text_chars=10)


def test_page_cap():
    with pytest.raises(TooManyPages):
        inspect_pdf(text_pdf(["line"] * 60), max_bytes=1_000_000, max_pages=1, min_text_chars=10)
```

- [ ] **Step 3: Run them to verify they fail**

Run: `uv run pytest tests/test_pdf.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'ratecon.pdf'`.

- [ ] **Step 4: Implement `inspect_pdf`**

Check in this order: empty or `not data.startswith(b"%PDF-")` → `NotAPdf`; `len(data) > max_bytes` → `PdfTooLarge`. Open with `pdfplumber.open(io.BytesIO(data))` inside `with`; catch `pdfminer.pdfdocument.PDFPasswordIncorrect` and `PDFTextExtractionNotAllowed`, and also treat `pdf.doc.is_extractable is False` as `EncryptedPdf`. Then `len(pdf.pages) > max_pages` → `TooManyPages`. Join `page.extract_text() or ""` with `"\n"`. `has_text` is `sum(1 for ch in text if not ch.isspace()) >= min_text_chars`.

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/test_pdf.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/ratecon/pdf tests/fixtures tests/test_pdf.py
git commit -m "feat: validate PDFs and detect the text layer"
```

---

### Task 3: Money and quantity parsers

**Files:**
- Create: `src/ratecon/normalize/__init__.py`
- Create: `src/ratecon/normalize/values.py`
- Create: `tests/test_values_money.py`

**Interfaces:**
- Consumes: `Weight`, `Temperature` from `ratecon.schemas.public`; `WeightUnit`, `TemperatureUnit` from `ratecon.schemas.enums`.
- Produces in `ratecon.normalize.values`:

```python
def parse_money(raw: str | None) -> Decimal | None       # quantized to 0.01
def parse_percent(raw: str | None) -> Decimal | None     # "10%" and "10.00" -> Decimal("10.00")
def parse_float(raw: str | None) -> float | None         # first number in the string
def parse_int(raw: str | None) -> int | None
def parse_weight(raw: str | None) -> Weight | None       # unit required
def parse_temperature(raw: str | None) -> Temperature | None  # unit required
def parse_length_ft(raw: str | None) -> float | None
def parse_duration_minutes(raw: str | None) -> int | None
def parse_mc_number(raw: str | None) -> str | None
def parse_dot_number(raw: str | None) -> str | None
```

- [ ] **Step 1: Write the failing tests**

```python
from decimal import Decimal

import pytest

from ratecon.normalize.values import (
    parse_dot_number, parse_duration_minutes, parse_float, parse_int, parse_length_ft,
    parse_mc_number, parse_money, parse_percent, parse_temperature, parse_weight,
)
from ratecon.schemas.enums import TemperatureUnit, WeightUnit
from ratecon.schemas.public import Temperature, Weight


@pytest.mark.parametrize(("raw", "expected"), [
    ("$1,700.00", Decimal("1700.00")),
    ("USD 1850", Decimal("1850.00")),
    ("$0.50", Decimal("0.50")),
    (None, None),
    ("TBD", None),
])
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected


def test_parse_percent():
    assert parse_percent("10%") == Decimal("10.00")
    assert parse_percent("10.00") == Decimal("10.00")
    assert parse_percent("n/a") is None


def test_parse_numbers():
    assert parse_float("1,240 mi") == 1240.0
    assert parse_int("24 pallets") == 24
    assert parse_length_ft("53'") == 53.0
    assert parse_length_ft("53 ft") == 53.0


def test_parse_weight_requires_a_unit():
    assert parse_weight("42,000 lbs") == Weight(value=42000.0, unit=WeightUnit.LB)
    assert parse_weight("19,000 kg") == Weight(value=19000.0, unit=WeightUnit.KG)
    assert parse_weight("42000") is None


def test_parse_temperature_requires_a_unit():
    assert parse_temperature("34F") == Temperature(value=34.0, unit=TemperatureUnit.F)
    assert parse_temperature("-10 C") == Temperature(value=-10.0, unit=TemperatureUnit.C)
    assert parse_temperature("34") is None


def test_parse_duration():
    assert parse_duration_minutes("2 hours") == 120
    assert parse_duration_minutes("120 min") == 120
    assert parse_duration_minutes("1.5 hrs") == 90
    assert parse_duration_minutes("soon") is None


def test_parse_identifiers():
    assert parse_mc_number("MC-123456") == "123456"
    assert parse_mc_number("MC 12A") is None
    assert parse_dot_number("DOT 1234567") == "1234567"
    assert parse_dot_number(None) is None
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_values_money.py -v`
Expected: FAIL, module or names missing.

- [ ] **Step 3: Implement the parsers**

Money: strip `$`, case-insensitive `USD`, commas and spaces; require a number; return `Decimal(number).quantize(Decimal("0.01"))`. Percent: strip `%` and spaces only. Numbers: first `-?\d[\d,]*(?:\.\d+)?` match. Weight and temperature require their unit token (regexes above); no unit means `None` — never guess. Length requires `'`, `ft`, `feet` or `foot`. Duration maps `m*` → 1, `h*` → 60, `d*` → 1440 and rounds. Identifiers: drop the `MC`/`DOT` prefix and `#`, `:`, `.`, `-` and spaces, then accept only ASCII digits of length 1–8.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_values_money.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/ratecon/normalize tests/test_values_money.py
git commit -m "feat: add money and quantity parsers"
```

---

### Task 4: Date, time and timezone parsers

**Files:**
- Modify: `src/ratecon/normalize/values.py`
- Create: `tests/test_values_dates.py`

**Interfaces:**
- Produces:

```python
def parse_date(raw: str | None, *, default_year: int) -> dt.date | None
def parse_time(raw: str | None) -> dt.time | None
def parse_datetime(raw: str | None, *, default_year: int) -> dt.datetime | None
def parse_timezone(raw: str | None) -> str | None
```

- [ ] **Step 1: Write the failing tests**

```python
import datetime as dt

import pytest

from ratecon.normalize.values import parse_date, parse_datetime, parse_time, parse_timezone


def test_date_without_year_uses_default_year():
    assert parse_date("11/24", default_year=2026) == dt.date(2026, 11, 24)


def test_date_with_year_ignores_default_year():
    assert parse_date("11/24/2026", default_year=2020) == dt.date(2026, 11, 24)
    assert parse_date("2026-11-24", default_year=2020) == dt.date(2026, 11, 24)
    assert parse_date("Nov 24, 2026", default_year=2020) == dt.date(2026, 11, 24)


def test_unparseable_date_is_none():
    assert parse_date("ASAP", default_year=2026) is None
    assert parse_date("13/45", default_year=2026) is None


def test_times():
    assert parse_time("0800") == dt.time(8, 0)
    assert parse_time("8:00 AM") == dt.time(8, 0)
    assert parse_time("14:05") == dt.time(14, 5)


def test_datetime_without_year():
    assert parse_datetime("11/24 0800", default_year=2026) == dt.datetime(2026, 11, 24, 8, 0)


def test_datetime_with_year():
    assert parse_datetime("11/20/2026 14:05", default_year=2020) == dt.datetime(
        2026, 11, 20, 14, 5
    )


def test_timezone_abbreviations():
    assert parse_timezone("CST") == "America/Chicago"
    assert parse_timezone("PDT") == "America/Los_Angeles"
    assert parse_timezone("CT") is None
    assert parse_timezone(None) is None
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_values_dates.py -v`
Expected: FAIL, names missing.

- [ ] **Step 3: Implement the parsers**

Normalize whitespace first and strip a trailing `FCFS` token from dates. `parse_date` tries date-only formats: `%m/%d/%Y`, `%m-%d-%Y`, `%Y-%m-%d`, `%m/%d/%y`, `%b %d, %Y`, `%B %d, %Y`, `%b %d %Y`, `%d %b %Y`, then year-less `%m/%d`, `%b %d`, `%B %d`. `parse_time` tries `%H:%M`, `%H%M`, `%I:%M %p`, `%I %p`, `%I%p`. `parse_datetime` tries, in order: `%m/%d/%Y %H:%M`, `%m/%d/%Y %H%M`, `%m/%d/%Y %I:%M %p`, `%m/%d/%y %H:%M`, `%m/%d %H:%M`, `%m/%d %H%M`, `%m/%d %I:%M %p`, `%Y-%m-%dT%H:%M:%S`, `%Y-%m-%dT%H:%M`, `%Y-%m-%d %H:%M`, `%b %d, %Y %H:%M`, `%b %d, %Y %I:%M %p`, `%b %d %H:%M`, then the `parse_date` formats (date-only parses to midnight). Any format without `%Y`/`%y` gets `default_year` substituted. Timezone map: `EST/EDT -> America/New_York`, `CST/CDT -> America/Chicago`, `MST/MDT -> America/Denver`, `PST/PDT -> America/Los_Angeles`; anything else is `None`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_values_dates.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/ratecon/normalize/values.py tests/test_values_dates.py
git commit -m "feat: add date, time and timezone parsers"
```

---

### Task 5: Appointment builder

**Files:**
- Create: `src/ratecon/normalize/mapping.py`
- Create: `tests/test_appointments.py`

**Interfaces:**
- Consumes: `ExtAppointment` from `ratecon.schemas.extraction`; `Appointment`, `ExtractionWarning` from `ratecon.schemas.public`; the Task 3–4 parsers.
- Produces: `build_appointment(ext: ExtAppointment, *, default_year: int, path: str) -> tuple[Appointment | None, list[ExtractionWarning]]`, where `path` is the dotted prefix used in warnings (e.g. `data.stops[0].appointment`).

- [ ] **Step 1: Write the failing tests**

```python
import datetime as dt

from ratecon.normalize.mapping import build_appointment
from ratecon.schemas.enums import AppointmentKind, WarningCode
from ratecon.schemas.extraction import ExtAppointment


def appt(**overrides):
    base = {"kind": None, "date_raw": None, "start_raw": None, "end_raw": None, "timezone_raw": None}
    return ExtAppointment(**{**base, **overrides})


def test_window():
    result, warnings = build_appointment(
        appt(kind=AppointmentKind.WINDOW, date_raw="11/24", start_raw="08:00", end_raw="10:00"),
        default_year=2026, path="data.stops[0].appointment",
    )
    assert warnings == []
    assert result.kind is AppointmentKind.WINDOW
    assert result.start == dt.datetime(2026, 11, 24, 8, 0)
    assert result.end == dt.datetime(2026, 11, 24, 10, 0)
    assert result.date is None


def test_fixed_and_inferred_kind():
    result, _ = build_appointment(
        appt(date_raw="11/24", start_raw="0800"), default_year=2026, path="p"
    )
    assert result.kind is AppointmentKind.FIXED
    assert result.start == dt.datetime(2026, 11, 24, 8, 0)


def test_fcfs_is_date_only():
    result, _ = build_appointment(
        appt(kind=AppointmentKind.FCFS, date_raw="11/26"), default_year=2026, path="p"
    )
    assert result.kind is AppointmentKind.FCFS
    assert result.date == dt.date(2026, 11, 26)
    assert result.start is None and result.end is None


def test_start_without_a_date_warns():
    result, warnings = build_appointment(appt(start_raw="0800"), default_year=2026, path="p")
    assert result is None
    assert [w.code for w in warnings] == [WarningCode.UNPARSEABLE_DATE]
    assert warnings[0].path == "p.start"


def test_timezone_and_empty():
    result, _ = build_appointment(
        appt(kind=AppointmentKind.FIXED, date_raw="11/24", start_raw="0800", timezone_raw="CST"),
        default_year=2026, path="p",
    )
    assert result.timezone == "America/Chicago"
    assert build_appointment(appt(), default_year=2026, path="p") == (None, [])
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_appointments.py -v`
Expected: FAIL, `build_appointment` missing.

- [ ] **Step 3: Implement `build_appointment`**

Resolve the date from `date_raw` with `parse_date`; if that fails, retry `parse_datetime(date_raw)` and use its date (and its time as `start` when `start_raw` is null). Resolve `start`/`end` as full datetimes, or as `parse_time` combined with the resolved date. `kind` is `ext.kind`, else inferred: end → `WINDOW`, start → `FIXED`, date only → `FCFS`. `FCFS` always keeps `date` and nulls `start`/`end`. If no date can be resolved, return `(None, ...)` with one `UNPARSEABLE_DATE` per non-null time raw at `f"{path}.start"` / `".end"`; if a date was resolved but another raw failed, return the best partial appointment plus the matching warning(s) at `f"{path}.date"` / `".start"` / `".end"`. All-null input returns `(None, [])`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_appointments.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/ratecon/normalize/mapping.py tests/test_appointments.py
git commit -m "feat: normalize appointment dates, windows and FCFS"
```

---

### Task 6: Normalizer mapping

**Files:**
- Modify: `src/ratecon/normalize/mapping.py`
- Create: `tests/fixtures/extractions.py`
- Create: `tests/test_mapping.py`
- Modify: `docs/schema.md` ("Normalizer responsibilities" no longer says "not yet written")

**Interfaces:**
- Consumes: all parsers and `build_appointment`.
- Produces: `normalize(extracted: ExtractedRateConfirmation) -> tuple[RateConfirmationData, list[ExtractionWarning]]`; `extracted_example() -> ExtractedRateConfirmation` in `tests.fixtures.extractions` (raw-string mirror of `docs/example_response.json`).

- [ ] **Step 1: Write the golden extraction fixture**

`tests/fixtures/extractions.py` builds the extraction model whose raw values normalize to `docs/example_response.json`: `issued_raw="11/20/2026 14:05"`, `total_raw="$1,850.00"`, line items `"$1,700.00"` / `"$150.00"`, stop 1 `date_raw="11/24"` + `start_raw="08:00"` + `end_raw="10:00"` (window), stop 2 `kind="fcfs"` + `date_raw="11/26"`, detention `"$50"` per hour with `free_time_raw="2 hours"` and `max_amount_raw="$400"`, TONU `"$150"` flat, `payment_terms="Net 30"`, quick pay `"2%"` / `"2"`, deadline `"30 days"`, weight `"42,000 lbs"`, length `"53'"`, temperature `"34F"`, carrier `mc_number="MC-654321"`, `dot_number="DOT 1234567"`. Also export `minimal_extracted() -> ExtractedRateConfirmation` (every nullable field null, every list empty).

- [ ] **Step 2: Write the failing tests**

```python
import json
from pathlib import Path

from ratecon.normalize.mapping import normalize
from ratecon.schemas.enums import WarningCode
from ratecon.schemas.extraction import ExtRate
from tests.fixtures.extractions import extracted_example, minimal_extracted

EXAMPLE = json.loads(
    (Path(__file__).parents[1] / "docs" / "example_response.json").read_text("utf-8")
)


def test_example_round_trip():
    data, warnings = normalize(extracted_example())
    assert warnings == []
    assert data.model_dump(mode="json") == EXAMPLE["data"]


def test_minimal_extraction_stays_null():
    data, warnings = normalize(minimal_extracted())
    assert warnings == []
    assert data.load_number is None
    assert data.broker is None
    assert data.rate is None
    assert data.stops == []


def test_unparseable_money_warns():
    extracted = extracted_example().model_copy(
        update={"rate": ExtRate(currency_raw=None, basis=None, miles_raw=None,
                                total_raw="TBD", line_items=[])}
    )
    data, warnings = normalize(extracted)
    assert data.rate.total is None
    assert warnings[0].code is WarningCode.UNPARSEABLE_VALUE
    assert warnings[0].path == "data.rate.total"


def test_invalid_mc_number_warns():
    extracted = extracted_example()
    extracted.broker.mc_number = "MC 12A"
    data, warnings = normalize(extracted)
    assert data.broker.mc_number is None
    assert [w.code for w in warnings] == [WarningCode.INVALID_MC_NUMBER]
    assert warnings[0].path == "data.broker.mc_number"


def test_currency_defaults_to_usd():
    extracted = minimal_extracted()
    data, _ = normalize(extracted)
    assert data.rate is None  # nothing to report, so no empty rate object
    assert normalize(extracted_example().model_copy(
        update={"rate": ExtRate(currency_raw=None, basis=None, miles_raw=None,
                                total_raw="$10", line_items=[])}
    ))[0].rate.currency == "USD"
```

- [ ] **Step 3: Run them to verify they fail**

Run: `uv run pytest tests/test_mapping.py -v`
Expected: FAIL, `normalize` missing.

- [ ] **Step 4: Implement `normalize`**

Map each section with a private helper; build a public object only when at least one source field is non-null, otherwise `None` (so `minimal_extracted()` yields all-null data). Map `Contact`, `Address`, `Company`, `Equipment`, `Cargo`, `Rate` (currency via `USD`/`$` → `USD`, `EUR`/`€` → `EUR`, `GBP`/`£` → `GBP`, `CAD` → `CAD`, else `USD`), `RateLineItem` (drop an item whose amount fails to parse and warn at `data.rate.line_items[i].amount`), `AccessorialTerm` (`percent_of_linehaul` keeps the percentage), `Invoicing` (`payment_days` from `Net <n>`, quick-pay fee as `float` of `parse_percent`), `DocumentInfo`, references, other terms and special instructions. Emit `UNPARSEABLE_VALUE` at the dotted field path for every non-null raw that parses to `None`, and `INVALID_MC_NUMBER` / `INVALID_DOT_NUMBER` when the raw identifier is present but invalid.

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/test_mapping.py -v`
Expected: PASS.

- [ ] **Step 6: Update `docs/schema.md`**

Replace "The normalizer (not yet written)" with the module path, and add one line each for the decisions this plan pins: dates without a year use `document.issued_at`'s year, weight and temperature require an explicit unit, and unknown currencies fall back to `USD`.

- [ ] **Step 7: Commit**

```bash
git add src/ratecon/normalize/mapping.py tests/fixtures/extractions.py tests/test_mapping.py docs/schema.md
git commit -m "feat: normalize extracted data into the public schema"
```

---

### Task 7: Validation rules

**Files:**
- Create: `src/ratecon/validation/__init__.py`
- Create: `src/ratecon/validation/rules.py`
- Create: `tests/test_validation.py`

**Interfaces:**
- Consumes: `RateConfirmationData`, `ExtractionWarning`, `Appointment`; `WarningCode`, `Severity`, `StopType`, `AccessorialUnit`.
- Produces:

```python
DEFAULT_SEVERITY: dict[WarningCode, Severity]
def validate(data: RateConfirmationData) -> list[ExtractionWarning]
def needs_review(warnings: Sequence[ExtractionWarning]) -> bool
```

- [ ] **Step 1: Write the failing tests**

```python
import datetime as dt
from decimal import Decimal

from ratecon.normalize.mapping import normalize
from ratecon.schemas.enums import Severity, WarningCode
from ratecon.schemas.public import AccessorialTerm, RateLineItem
from ratecon.validation.rules import needs_review, validate
from tests.fixtures.extractions import extracted_example


def clean_data():
    data, _ = normalize(extracted_example())
    return data


def codes(data):
    return [w.code for w in validate(data)]


def test_clean_data_has_no_warnings():
    assert validate(clean_data()) == []


def test_missing_rate_total_is_error():
    data = clean_data()
    data.rate.total = None
    warnings = validate(data)
    assert warnings[0].code is WarningCode.MISSING_RATE_TOTAL
    assert warnings[0].severity is Severity.ERROR


def test_no_stops_is_error():
    data = clean_data()
    data.stops = []
    assert WarningCode.NO_STOPS in codes(data)


def test_rate_total_mismatch():
    data = clean_data()
    data.rate.line_items = [RateLineItem(type="linehaul", amount=Decimal("1700.00"))]
    warnings = validate(data)
    assert warnings[0].code is WarningCode.RATE_TOTAL_MISMATCH
    assert warnings[0].path == "data.rate.total"


def test_stop_sequence_invalid():
    data = clean_data()
    data.stops[1].sequence = 3
    warnings = validate(data)
    assert WarningCode.STOP_SEQUENCE_INVALID in codes(data)
    assert len(data.stops) == 2  # stops are never dropped


def test_delivery_before_pickup():
    data = clean_data()
    data.stops[1].appointment.start = data.stops[0].appointment.start - dt.timedelta(hours=1)
    assert WarningCode.DELIVERY_BEFORE_PICKUP in codes(data)


def test_accessorial_rules():
    data = clean_data()
    data.accessorial_terms = [
        AccessorialTerm(type="detention", amount=None),
        AccessorialTerm(type="layover", amount=Decimal("50.00"), unit=None),
        AccessorialTerm(type="tonu", amount=Decimal("150.00"), unit="flat",
                        max_amount=Decimal("100.00")),
    ]
    found = codes(data)
    assert WarningCode.ACCESSORIAL_AMOUNT_MISSING in found
    assert WarningCode.ACCESSORIAL_UNIT_MISSING in found
    assert WarningCode.ACCESSORIAL_MAX_BELOW_AMOUNT in found


def test_non_positive_amount():
    data = clean_data()
    data.rate.total = Decimal("0.00")
    assert WarningCode.NON_POSITIVE_AMOUNT in codes(data)


def test_needs_review():
    data = clean_data()
    assert needs_review(validate(data)) is False
    data.load_number = None
    assert needs_review(validate(data)) is True
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_validation.py -v`
Expected: FAIL, module missing.

- [ ] **Step 3: Implement the rules**

One function per code, composed by `validate` in a fixed order: missing essentials, money, stops, accessorials. Severities from `DEFAULT_SEVERITY`: `MISSING_RATE_TOTAL`, `NO_STOPS`, `NON_POSITIVE_AMOUNT` are `error`; `TEXT_PATH_ESCALATED` is `info`; every other code is `warning`. `RATE_TOTAL_MISMATCH` compares `sum(item.amount for item in line_items)` to `rate.total` exactly and says `f"Line items sum to {total} but the document total is {document}."` (both `format(value, "f")`). `STOP_SEQUENCE_INVALID` fires when `[s.sequence for s in stops] != list(range(1, len(stops) + 1))`. `DELIVERY_BEFORE_PICKUP` compares each delivery against earlier pickups using `start`, else `date` at midnight. `ACCESSORIAL_MAX_BELOW_AMOUNT` only applies when `unit is AccessorialUnit.FLAT`. `needs_review` is true when any warning has severity `warning` or `error`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_validation.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/ratecon/validation tests/test_validation.py
git commit -m "feat: add validation warnings and review flag"
```

---

### Task 8: Provider protocol and extraction pipeline

**Files:**
- Create: `src/ratecon/extraction/__init__.py`
- Create: `src/ratecon/extraction/providers/__init__.py`
- Create: `src/ratecon/extraction/providers/base.py`
- Create: `src/ratecon/extraction/pipeline.py`
- Create: `tests/fakes.py`
- Create: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `inspect_pdf`, `normalize`, `validate`, `Settings`, `ProviderError`.
- Produces:

```python
class Extractor(Protocol):
    name: str
    model: str
    def from_text(self, text: str) -> ExtractedRateConfirmation: ...
    def from_pdf(self, pdf: bytes) -> ExtractedRateConfirmation: ...

@dataclass(frozen=True, slots=True)
class ExtractionResult:
    data: RateConfirmationData
    method: ExtractionMethod
    page_count: int
    warnings: list[ExtractionWarning]

async def extract(
    pdf_bytes: bytes, *, extractor: Extractor, settings: Settings
) -> ExtractionResult
```

- Produces in `tests/fakes.py`: `FakeExtractor(*, text_result=None, pdf_result=None, text_error=None, pdf_error=None)` recording `calls: list[str]` and `text_inputs` / `pdf_inputs`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest

from ratecon.config import Settings
from ratecon.errors import EncryptedPdf, ProviderError
from ratecon.extraction.pipeline import extract
from ratecon.schemas.enums import ExtractionMethod, WarningCode
from tests.fakes import FakeExtractor
from tests.fixtures.extractions import extracted_example
from tests.fixtures.pdf_factory import encrypted_pdf, scanned_pdf, text_pdf

SETTINGS = Settings(_env_file=None)
TEXT = text_pdf(["RATE CONFIRMATION", "Load ABC-123", "Total $1,850.00", "x" * 200])


async def test_text_pdf_uses_text_path():
    fake = FakeExtractor()
    result = await extract(TEXT, extractor=fake, settings=SETTINGS)
    assert result.method is ExtractionMethod.TEXT
    assert fake.calls == ["text"]
    assert result.page_count == 1


async def test_scanned_pdf_uses_vision_path():
    fake = FakeExtractor()
    result = await extract(scanned_pdf(["RATE CONFIRMATION"]), extractor=fake, settings=SETTINGS)
    assert result.method is ExtractionMethod.VISION
    assert fake.calls == ["pdf"]


async def test_text_errors_escalate_to_vision():
    broken = extracted_example()
    broken.rate.total_raw = None
    fake = FakeExtractor(text_result=broken, pdf_result=extracted_example())
    result = await extract(TEXT, extractor=fake, settings=SETTINGS)
    assert fake.calls == ["text", "pdf"]
    assert result.method is ExtractionMethod.VISION
    assert result.data.rate.total == 1850
    assert [w.code for w in result.warnings] == [WarningCode.TEXT_PATH_ESCALATED]
    assert result.warnings[0].severity.value == "info"


async def test_warnings_do_not_escalate():
    quiet = extracted_example().model_copy(update={"load_number": None})
    fake = FakeExtractor(text_result=quiet)
    result = await extract(TEXT, extractor=fake, settings=SETTINGS)
    assert fake.calls == ["text"]
    assert result.method is ExtractionMethod.TEXT
    assert WarningCode.MISSING_LOAD_NUMBER in [w.code for w in result.warnings]


async def test_provider_error_propagates():
    fake = FakeExtractor(text_error=ProviderError("boom"))
    with pytest.raises(ProviderError):
        await extract(TEXT, extractor=fake, settings=SETTINGS)


async def test_encrypted_pdf_raises():
    with pytest.raises(EncryptedPdf):
        await extract(encrypted_pdf(), extractor=FakeExtractor(), settings=SETTINGS)
```

Note: `result.data.rate.total == 1850` holds because `Decimal("1850.00") == 1850`.

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_pipeline.py -v`
Expected: FAIL, modules missing.

- [ ] **Step 3: Implement the protocol, fake and pipeline**

`Extractor` is a `typing.Protocol`. `FakeExtractor` defaults both results to `extracted_example()` and raises the configured error before recording a result.

`extract` runs `inspect_pdf` via `await to_thread.run_sync(partial(...))` with `settings.max_upload_bytes`, `max_pages` and `min_text_chars`. With text: call `from_text`, `normalize`, `validate`; if any warning has severity `ERROR`, call `from_pdf`, normalize and validate again, replace the result, set `method=VISION`, and append `ExtractionWarning(code=TEXT_PATH_ESCALATED, severity=INFO, path=None, message="Text-layer extraction failed validation; the vision path was used instead.")` after the vision warnings. Without text: vision path only. Warning order is normalizer warnings, then validation warnings, then the escalation info. Do not reference any model field in `pipeline.py`; it only calls `normalize` and `validate`.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_pipeline.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/ratecon/extraction tests/fakes.py tests/test_pipeline.py
git commit -m "feat: add extractor protocol and text/vision pipeline"
```

---

### Task 9: Documentation and final verification

**Files:**
- Modify: `README.md`
- Modify: `docs/schema.md` if Task 6 left anything stale

**Interfaces:**
- Produces: a README that states what works today (pipeline only, no HTTP route), the test command, the `-m live` convention, and the `RATECON_*` variables.

- [ ] **Step 1: Write the README**

Sections: what the service will do, current status (pipeline + normalizer + validation; API and Gemini provider next), commands (`uv sync`, `uv run pytest`, `uv run ruff check .`, `uv run ruff format .`), environment table matching `.env.example`, and the synthetic-fixtures rule.

- [ ] **Step 2: Run the whole suite and the linter**

Run: `uv run pytest -q`
Expected: PASS, no live calls.
Run: `uv run ruff check . && uv run ruff format --check .`
Expected: clean.

- [ ] **Step 3: Verify the golden fixture is still in sync**

Run: `uv run pytest tests/test_mapping.py::test_example_round_trip -v`
Expected: PASS. If it fails, `docs/example_response.json` and the normalizer disagree; fix the code, not the example, unless the schema doc says otherwise.

- [ ] **Step 4: Commit**

```bash
git add README.md docs/schema.md
git commit -m "docs: describe the extraction pipeline"
```
