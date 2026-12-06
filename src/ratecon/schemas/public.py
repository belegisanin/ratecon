"""Public API response models: the contract that integrators see.

Conventions (details and rationale in docs/schema.md):

* Every field is always present in the JSON. Missing information is ``null``,
  never omitted and never guessed.
* Money is serialized as a decimal string (``"1900.00"``), never a float.
* Date-times are ISO 8601 and *naive local time* unless the document states a
  timezone. We never invent a timezone.
* The envelope (``ExtractionResponse``) is stable. ``data`` evolves with
  ``schema_version``.

These models are produced by the normalizer from the simpler, string-based
models in ``extraction.py``. They are not sent to the LLM.
"""

import datetime as dt
from decimal import Decimal
from typing import Annotated
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

from ratecon.schemas.enums import (
    AccessorialType,
    AccessorialUnit,
    AppointmentKind,
    ChargeType,
    EquipmentType,
    ExtractionMethod,
    ExtractionStatus,
    RateBasis,
    ReferenceType,
    RequiredDocumentType,
    Severity,
    StopType,
    SubmissionKind,
    TemperatureUnit,
    WarningCode,
    WeightUnit,
)

SCHEMA_VERSION = "1.0"


def _decimal_to_str(value: Decimal) -> str:
    # format(..., "f") avoids scientific notation such as "1E+3".
    return format(value, "f")


Money = Annotated[
    Decimal,
    PlainSerializer(_decimal_to_str, return_type=str, when_used="json"),
]

# --- Building blocks ----------------------------------------------------------


class Contact(BaseModel):
    name: str | None = None
    phone: str | None = None
    email: str | None = None


class Address(BaseModel):
    raw: str | None = Field(
        None, description="The address exactly as printed. Always keep it next to the parsed parts."
    )
    street: str | None = None
    city: str | None = None
    state: str | None = Field(None, description="State or province code, e.g. 'TX'.")
    postal_code: str | None = None
    country: str | None = Field(None, description="ISO 3166-1 alpha-2 code, e.g. 'US'.")


class Reference(BaseModel):
    type: ReferenceType
    value: str
    label: str | None = Field(
        None, description="The document's own label when type is 'other' (e.g. 'Appt #')."
    )


class Company(BaseModel):
    name: str | None = None
    mc_number: str | None = Field(None, description="Digits only, without the 'MC' prefix.")
    dot_number: str | None = Field(None, description="Digits only, without the 'DOT' prefix.")
    address: Address | None = None
    contact: Contact | None = None


# --- Load ---------------------------------------------------------------------


class Temperature(BaseModel):
    value: float
    unit: TemperatureUnit


class Weight(BaseModel):
    value: float
    unit: WeightUnit


class Equipment(BaseModel):
    type: EquipmentType | None = None
    type_label: str | None = Field(
        None, description="The document's own wording for the equipment (e.g. '53' Reefer')."
    )
    length_ft: float | None = None
    temperature: Temperature | None = Field(
        None, description="Required temperature setting for reefers."
    )


class Cargo(BaseModel):
    commodity: str | None = None
    weight: Weight | None = None
    pieces: int | None = None


class Appointment(BaseModel):
    kind: AppointmentKind | None = None
    date: dt.date | None = Field(
        None,
        description="Calendar date when only a date (no time) is stated. "
        "start and end are then null.",
    )
    start: dt.datetime | None = Field(
        None, description="Naive local date-time unless the document states a timezone."
    )
    end: dt.datetime | None = Field(None, description="End of the window, when kind is 'window'.")
    timezone: str | None = Field(
        None,
        description="IANA timezone name, only when the document states one "
        "(e.g. 'America/Chicago'). Usually null.",
    )


class Stop(BaseModel):
    sequence: int = Field(..., ge=1, description="1-based order in which stops are made.")
    type: StopType
    facility_name: str | None = None
    address: Address | None = None
    appointment: Appointment | None = None
    contact: Contact | None = None
    references: list[Reference] = Field(default_factory=list)
    instructions: str | None = None


# --- Money --------------------------------------------------------------------


class RateLineItem(BaseModel):
    """A charge that is already agreed and included in ``Rate.total``."""

    type: ChargeType
    amount: Money
    description: str | None = Field(
        None, description="The document's own label for the charge, when useful."
    )


class Rate(BaseModel):
    currency: str = Field(
        "USD",
        description=(
            "ISO 4217 alpha-3 code. Defaults to USD when the document does not state one; "
            "a stated code is preserved only when it is recognized as ISO 4217."
        ),
    )
    basis: RateBasis | None = None
    miles: float | None = Field(None, description="Miles, only when the document states them.")
    total: Money | None = Field(None, description="Total agreed pay as stated on the document.")
    line_items: list[RateLineItem] = Field(default_factory=list)


class AccessorialTerm(BaseModel):
    """A conditional term: money owed only if something happens (detention, TONU, ...).

    Not included in ``Rate.total``.
    """

    type: AccessorialType
    type_label: str | None = Field(
        None, description="The document's own label, mainly when type is 'other'."
    )
    amount: Money | None = Field(
        None,
        description="Amount per unit. When unit is 'percent_of_linehaul' this is the "
        "percentage (e.g. '10.00' means 10%), not money. Null if the document names "
        "the term but gives no number.",
    )
    unit: AccessorialUnit | None = None
    free_time_minutes: int | None = Field(
        None, description="Free time before the charge starts, in minutes."
    )
    applies_to: list[StopType] = Field(
        default_factory=list,
        description="Stop types the term applies to. Empty means unspecified or all.",
    )
    max_amount: Money | None = Field(None, description="Cap on the total payable for this term.")
    approval_required: bool | None = None
    conditions: str | None = Field(
        None, description="Free-text conditions the structured fields do not capture."
    )
    source_text: str | None = Field(
        None,
        description="Short verbatim snippet from the document. Conditions and exceptions "
        "matter when invoicing, so the original wording is kept.",
    )


# --- Invoicing ----------------------------------------------------------------


class QuickPay(BaseModel):
    available: bool | None = None
    fee_percent: float | None = None
    days: int | None = Field(None, description="Days until payment when quick pay is used.")


class SubmissionChannel(BaseModel):
    kind: SubmissionKind
    value: str


class RequiredDocument(BaseModel):
    type: RequiredDocumentType
    description: str | None = Field(
        None, description="The document's own wording, mainly when type is 'other'."
    )


class Invoicing(BaseModel):
    payment_terms: str | None = Field(None, description="As written, e.g. 'Net 30'.")
    payment_days: int | None = None
    quick_pay: QuickPay | None = None
    submit_to: list[SubmissionChannel] = Field(default_factory=list)
    required_documents: list[RequiredDocument] = Field(default_factory=list)
    submission_deadline_days: int | None = Field(
        None, description="Days after delivery by which the invoice and documents must arrive."
    )


# --- Document -----------------------------------------------------------------


class DocumentInfo(BaseModel):
    issued_at: dt.datetime | None = None
    revision: str | None = Field(None, description="Revision label or number, e.g. 'Rev 2'.")
    is_amended: bool | None = None
    supersedes: str | None = Field(
        None, description="Identifier of the earlier version this one replaces, if stated."
    )


class OtherTerm(BaseModel):
    """A notable non-financial clause (check calls, no double brokering, ...)."""

    title: str | None = None
    text: str


class RateConfirmationData(BaseModel):
    document: DocumentInfo | None = None
    load_number: str | None = None
    references: list[Reference] = Field(default_factory=list)
    broker: Company | None = None
    carrier: Company | None = None
    equipment: Equipment | None = None
    cargo: Cargo | None = None
    rate: Rate | None = None
    stops: list[Stop] = Field(default_factory=list)
    accessorial_terms: list[AccessorialTerm] = Field(default_factory=list)
    invoicing: Invoicing | None = None
    other_terms: list[OtherTerm] = Field(default_factory=list)
    special_instructions: str | None = None


# --- Envelope -----------------------------------------------------------------


class ExtractionMeta(BaseModel):
    method: ExtractionMethod
    provider: str
    model: str
    page_count: int
    processing_ms: int


class ExtractionWarning(BaseModel):
    code: WarningCode
    severity: Severity
    path: str | None = Field(
        None, description="Dotted path into the response, e.g. 'data.rate.total'."
    )
    message: str


class Evidence(BaseModel):
    page: int | None = Field(None, description="1-based page number.")
    snippet: str


class ExtractionResponseWire(BaseModel):
    """The live wire envelope: exactly the fields serialized in every response.

    Advertised in OpenAPI under the title ``ExtractionResponse``.
    """

    model_config = ConfigDict(title="ExtractionResponse")

    schema_version: str = SCHEMA_VERSION
    id: str = Field(default_factory=lambda: f"ext_{uuid4().hex}")
    status: ExtractionStatus
    needs_review: bool = Field(
        ...,
        description="True when any warning has severity 'warning' or 'error'.",
    )
    meta: ExtractionMeta
    warnings: list[ExtractionWarning] = Field(default_factory=list)
    data: RateConfirmationData | None


class ExtractionResponse(ExtractionResponseWire):
    """Internal superset that also carries the deferred ``evidence`` field."""

    model_config = ConfigDict(title="ExtractionResponseWithEvidence")

    evidence: dict[str, Evidence] | None = Field(
        None,
        description="Per-field source snippets keyed by dotted path. Evidence is deferred: "
        "the evidence key is omitted from every response.",
    )
