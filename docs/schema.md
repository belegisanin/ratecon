# Schema design

How the rate confirmation API describes its results, and why. The code is the
source of truth for field names and types. This file explains the decisions the
code doesn't.

| File | Purpose |
|---|---|
| `src/ratecon/schemas/public.py` | The response integrators receive (envelope + `data`). |
| `src/ratecon/schemas/extraction.py` | The simpler, string-based model the LLM fills in. |
| `src/ratecon/schemas/enums.py` | Enums shared by both. |
| `docs/example_response.json` | One complete, valid response. Keep it in sync with `public.py`. |

Current `schema_version`: **1.0**

## Intended uses

Output feeds a TMS and invoicing systems, and is also shown to people for review.
That is why we separate agreed money from conditional money, keep the original
wording next to parsed values, and attach machine-readable warnings.

Out of scope for now: driver, truck and trailer numbers.

## Two models, not one

The LLM never sees the public schema.

1. The LLM fills `ExtractedRateConfirmation` (`extraction.py`). Amounts, dates and
   durations are returned **as written**: `"$1,700.00"`, `"11/24 0800"`, `"2 hours"`.
2. A normalizer (code, not an LLM) converts that into `RateConfirmationData`
   (`public.py`): decimals, ISO datetimes, minutes, enum cleanup, USD default.
3. Validation rules run on the normalized data and produce warnings.

Why: LLMs are more accurate with simple, string-based schemas. Parsing `"2 hrs"`
in code is testable, and trusting a model to do it is not. Structured-output
features support only a subset of JSON Schema. And the public contract can change
without re-tuning prompts.

Every field in the extraction model is **required but nullable**, so the model
must write `null` explicitly rather than skip a field.

## Principles

1. **Never guess. Use `null`.** A missing MC number, date or amount is `null`.
   The model is instructed not to infer, and the public JSON always contains every
   field, so integrators never need to check for missing keys.
2. **Stable envelope, evolving data.** `schema_version`, `id`, `status`,
   `needs_review`, `meta`, `warnings` and `data` are the live contract;
   `evidence` is part of the model but deferred and omitted from responses.
   Fields inside `data` evolve under `schema_version`.
3. **Agreed money and conditional money are different things.**
   See [Money](#money).
4. **Keep the original wording.** Parsed addresses keep `raw`. Accessorial terms
   keep `source_text`. Enums with `other` keep the document's label. A reviewer
   can always see what the document actually said.
5. **Enums have an escape hatch.** Each type enum has `other`. Adding enum members
   is backwards compatible. Renaming or removing one is breaking.
6. **Extraction failures are warnings, not errors.** A result that ran but looks
   doubtful is HTTP 200 with `needs_review: true`.

## Conventions

| Topic | Rule |
|---|---|
| Missing data | `null`, never omitted, never guessed. Lists are `[]`. |
| Money | Decimal **string** (`"1900.00"`), never a float. Currency is on `rate.currency`: missing defaults to `USD`, recognized symbols and ISO 4217 alpha-3 codes are normalized, and invalid or unknown values default to `USD` with a warning. |
| Date-times | ISO 8601, **naive local time**. We don't invent a timezone: `timezone` is an IANA name, set only when the document states one. |
| Date-only | When only a date is stated (typical for FCFS), `appointment.date` is set and `start` / `end` are `null`. |
| Durations | Integer minutes (`free_time_minutes`). |
| Identifiers | MC and DOT numbers are digits only, no prefix. |
| Quantities | Weight, miles, temperature and percentages are JSON numbers. Money is the only string-encoded number. |
| Stops | Array with explicit 1-based `sequence`. Multi-stop loads are normal. |
| References | `{type, value, label}` list. Brokers use many names for the same thing. `label` holds the original name when `type` is `other`. |

## HTTP API

`POST /v1/extract` accepts a PDF as the multipart form field `file`. Success is
HTTP 200 with the [envelope](#envelope) below (`schema_version`, `id`, `status`,
`needs_review`, `meta`, `warnings`, `data`). Doubtful extractions still return
200 with `needs_review: true`. Evidence is deferred; the key is omitted from
every response.

Errors are RFC 9457 problem documents (`application/problem+json`) with `type`,
`title`, `status` and `detail`. The operation declares these responses in
`/openapi.json`:

| Status | When |
|---|---|
| `400` | Upload is not a PDF, or the multipart request is invalid. |
| `413` | Upload exceeds `RATECON_MAX_UPLOAD_BYTES`. |
| `422` | PDF has too many pages or is encrypted. |
| `429` | Provider rate-limited the request. |
| `500` | Unexpected internal error. |
| `502` | Extraction provider failed. |

## Envelope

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

- `status` is always `completed` while the API is synchronous. Async job states
  can be added later without changing the shape.
- `meta.method` says which path produced the result: `text` (text layer) or
  `vision`. If the text result failed validation and the vision path was used
  instead, a `TEXT_PATH_ESCALATED` info warning is added.
- `needs_review` is `true` when any warning has severity `warning` or `error`.
  `info` warnings don't set it.

### Warnings

```json
{
  "code": "RATE_TOTAL_MISMATCH",
  "severity": "warning",
  "path": "data.rate.total",
  "message": "Line items sum to 1850.00 but the document total is 1900.00."
}
```

`code` is an enum (`WarningCode`) so clients can build review UIs. `path` points
at the affected field. Codes:

| Code | Raised when | Typical severity |
|---|---|---|
| `MISSING_LOAD_NUMBER` | No load number found | warning |
| `MISSING_RATE_TOTAL` | No rate total found | error |
| `NO_STOPS` | `stops` is empty | error |
| `NO_PICKUP_OR_DELIVERY` | No stop of type `pickup`, or none of type `delivery` | warning |
| `RATE_TOTAL_MISMATCH` | `rate.line_items` don't sum to `rate.total` | warning |
| `NON_POSITIVE_AMOUNT` | A rate or term amount is zero or negative | error |
| `STOP_SEQUENCE_INVALID` | Stop `sequence` values aren't 1..n | warning |
| `DELIVERY_BEFORE_PICKUP` | A delivery appointment is before an earlier pickup | warning |
| `UNPARSEABLE_DATE` | A date or time string couldn't be parsed | warning |
| `ACCESSORIAL_AMOUNT_MISSING` | A term is named but has no amount | warning |
| `ACCESSORIAL_UNIT_MISSING` | A term has an amount but no unit | warning |
| `ACCESSORIAL_MAX_BELOW_AMOUNT` | `max_amount` is below a flat `amount` | warning |
| `INVALID_MC_NUMBER` / `INVALID_DOT_NUMBER` | Number isn't in the expected format | warning |
| `TEXT_PATH_ESCALATED` | Text result failed validation, vision path used | info |
| `UNPARSEABLE_VALUE` | Another raw value couldn't be normalized | warning |

Severities are defaults. The validation layer owns the final choice.

### Evidence (deferred)

`evidence` maps a dotted path to the source of a value:
`{ "data.rate.total": { "page": 1, "snippet": "Total Rate: $1,850.00" } }`.
It makes human review much faster but costs tokens and clutter. Evidence is
deferred in this plan: the `evidence` key is omitted from every response, and the
`?include=evidence` query parameter is currently ignored. The `/openapi.json`
`ExtractionResponseWire` component (schema `title`: `ExtractionResponse`) describes
the wire model and therefore has no `evidence` property; runtime JSON is unchanged.

Accessorial terms are the exception: they always carry `source_text`.

### Errors

Rejected input (not a PDF, too large, too many pages, encrypted) is an HTTP error,
not an extraction result. Errors use RFC 9457 problem documents
(`application/problem+json`) with `type`, `title`, `status` and `detail`; see
[HTTP API](#http-api) for the declared responses. Live statuses: `400` (not a
PDF or invalid request), `413` (too large), `422` (too many pages or encrypted),
`429` (rate limited), `500` (unexpected error), `502` (provider failed).

## `data` sections

| Section | Contents |
|---|---|
| `document` | Issue time, revision, amended flag, what it supersedes. Rate cons get revised, and a TMS needs to know which version it holds. |
| `load_number`, `references` | The broker's load number plus typed references (PO, BOL, ...). |
| `broker`, `carrier` | Name, MC / DOT, address, contact. Same `Company` shape for both. |
| `equipment` | Type enum plus the document's wording, length, reefer temperature. |
| `cargo` | Commodity, weight with unit, piece count. |
| `rate` | Currency, basis (`flat` / `per_mile`), miles, total, **agreed** line items. |
| `stops` | Ordered pickups and deliveries with address, appointment, references, instructions. |
| `accessorial_terms` | **Conditional** terms (detention, layover, TONU, ...). |
| `invoicing` | Payment terms, quick pay, where to send invoices, required documents, deadline. |
| `other_terms` | Notable non-financial clauses (check calls, no double brokering). Not legal boilerplate. |
| `special_instructions` | General instructions for the load. |

### Appointments

`kind` is `fixed`, `window` or `fcfs`.

| Document says | Result |
|---|---|
| `11/24 08:00-10:00` | `kind: window`, `start`, `end` set, `date: null` |
| `11/24 08:00` | `kind: fixed`, `start` set |
| `11/26 FCFS` | `kind: fcfs`, `date` set, `start` / `end` null |

### Money

There are two places for money, and the difference matters for invoicing.

**`rate.line_items`** are charges that are already agreed and included in the total:
linehaul, fuel surcharge, a pre-agreed extra stop or lumper fee. Rule: the items sum
to `rate.total`, otherwise `RATE_TOTAL_MISMATCH`.

**`accessorial_terms`** are rules that produce money only if something happens:
detention, layover, TONU, cancellation, late-delivery penalty, and so on. They are
**not** part of `rate.total`.

Details for accessorial terms:

- `type` is an enum with `other`. The original label goes in `type_label`.
- `unit` is `flat`, `per_hour`, `per_day`, `per_mile` or `percent_of_linehaul`.
  For `percent_of_linehaul`, `amount` is the percentage (`"10.00"` = 10%), not money.
- A term named without a number (e.g. "detention per broker policy") has
  `amount: null` and raises `ACCESSORIAL_AMOUNT_MISSING`. It is never guessed.
- `source_text` is a short verbatim snippet. Exceptions and conditions matter when
  invoicing, and a paraphrase can drop one.
- `conditions` is free text for anything the structured fields can't hold. We don't
  try to model every possible condition.

### Invoicing

`required_documents` and `submission_deadline_days` are captured because brokers
often refuse payment when an invoice arrives late or without a signed BOL.
`required_documents` are `{type, description}` objects with a fixed enum plus
`other`.

## Normalizer responsibilities

The normalizer (`src/ratecon/normalize/mapping.py`) turns
`ExtractedRateConfirmation` into `RateConfirmationData`:

- Parse money strings (`"$1,700.00"` to `Decimal("1700.00")`).
- Parse dates and times into naive datetimes, setting `appointment.date` instead
  of `start` / `end` when only a date is present.
- Dates written without a year use `document.issued_at`'s year; today's year is
  only a fallback when the issue date is missing or unparseable.
- Convert free time (`"2 hours"`, `"120 min"`) to minutes.
- Map timezone abbreviations to IANA names only when unambiguous, otherwise `null`.
- Parse weight, temperature, length and percentages into numbers and units.
- Weight and temperature need an explicit unit: a bare number stays `null`.
- A bare trailer length is treated as feet only when the equipment wording
  states the same size (for example `Van 53`). An explicit unit always wins
  (for example `Van 48` with `"53'"` yields `53`); a bare value the wording
  does not confirm, or one that conflicts with it, stays `null` with an
  `UNPARSEABLE_VALUE` warning.
- Strip `MC` / `DOT` prefixes and non-digits.
- Collapse empty objects (all fields `null`) to `null`.
- Apply the `USD` default for `rate.currency` when the document states none;
  normalize recognized symbols and preserve only recognized ISO 4217 alpha-3
  codes. Invalid or unknown values default to `USD` with an `UNPARSEABLE_VALUE`
  warning.
- Emit `UNPARSEABLE_VALUE` / `UNPARSEABLE_DATE` instead of raising when a value
  can't be parsed.

## Changing the schema

- Additive changes (new optional field, new enum member): allowed within a
  version. Update `public.py`, `extraction.py` if the LLM needs it,
  `example_response.json`, and this file.
- Breaking changes (rename, remove, retype, change meaning): bump
  `schema_version`.
- Keep `example_response.json` validating against `ExtractionResponse`.

## Open questions

- Per-page mixing of text and vision for partly scanned documents (currently the
  whole document uses one path).
- Currencies other than USD: the normalizer maps `$` / `USD`, `€` / `EUR`,
  `£` / `GBP` and `CAD`; a missing value defaults to `USD`, and only recognized
  ISO 4217 alpha-3 codes (for example `MXN`) are preserved. Invalid or unknown
  values fall back to `USD` with an `UNPARSEABLE_VALUE` warning at
  `data.rate.currency`. This is covered by the normalizer tests,
  including the golden fixture for the USD path. Still open: whether integrators
  need more currency aliases.
- Driver, truck and trailer details (explicitly out of scope for now).
- Whether detention / layover terms should be broken into more structured
  conditions later. Today they stay as free text in `conditions`.