"""Models the LLM is asked to fill in (passed as the structured-output schema).

Why a second, separate set of models?

* LLMs are more accurate with simple, string-based schemas. Amounts, dates and
  durations are returned *as written* (``amount_raw``, ``start_raw``,
  ``free_time_raw``) and converted to decimals, datetimes and minutes by our own
  normalizer, which is easier to test than trusting the model to do arithmetic
  or date parsing.
* Structured-output features support only a subset of JSON Schema. Keeping this
  model simple avoids provider-specific failures.
* The public schema can change without re-tuning prompts.

Every field is *required but nullable* (``Field(...)`` with ``| None``), so the
model must state ``null`` explicitly instead of silently skipping a field.
The ``description`` strings are sent to the model with the schema and act as
per-field instructions, so keep them short and imperative.

Do not import these models in API routes. The API returns ``public.py`` models.
"""

from pydantic import BaseModel, Field

from ratecon.schemas.enums import (
    AccessorialType,
    AccessorialUnit,
    AppointmentKind,
    ChargeType,
    EquipmentType,
    RateBasis,
    ReferenceType,
    RequiredDocumentType,
    StopType,
    SubmissionKind,
)

_NULL = "null if not stated in the document. Never infer or guess."
_VERBATIM = "Copy exactly as written in the document, including symbols. " + _NULL


class ExtContact(BaseModel):
    name: str | None = Field(..., description=_NULL)
    phone: str | None = Field(..., description=_NULL)
    email: str | None = Field(..., description=_NULL)


class ExtAddress(BaseModel):
    raw: str | None = Field(..., description="The full address exactly as printed. " + _NULL)
    street: str | None = Field(..., description=_NULL)
    city: str | None = Field(..., description=_NULL)
    state: str | None = Field(..., description="State or province code only. " + _NULL)
    postal_code: str | None = Field(..., description=_NULL)
    country: str | None = Field(..., description="ISO alpha-2 code only if stated. " + _NULL)


class ExtReference(BaseModel):
    type: ReferenceType = Field(..., description="Use 'other' if no listed type fits.")
    value: str = Field(..., description="The reference number as written.")
    label: str | None = Field(..., description="The document's own label if type is 'other'.")


class ExtCompany(BaseModel):
    name: str | None = Field(..., description=_NULL)
    mc_number: str | None = Field(..., description="Digits only, no 'MC' prefix. " + _NULL)
    dot_number: str | None = Field(..., description="Digits only, no 'DOT' prefix. " + _NULL)
    address: ExtAddress
    contact: ExtContact


class ExtEquipment(BaseModel):
    type: EquipmentType | None = Field(..., description=_NULL)
    type_label: str | None = Field(..., description="Equipment wording as written. " + _NULL)
    length_raw: str | None = Field(
        ..., description='Trailer length as written, e.g. "53\'". ' + _NULL
    )
    temperature_raw: str | None = Field(
        ..., description="Required temperature as written, e.g. '34F' or '-10 C'. " + _NULL
    )


class ExtCargo(BaseModel):
    commodity: str | None = Field(..., description=_NULL)
    weight_raw: str | None = Field(..., description="Weight with its unit as written. " + _NULL)
    pieces_raw: str | None = Field(..., description="Piece / pallet count as written. " + _NULL)


class ExtLineItem(BaseModel):
    type: ChargeType = Field(..., description="Use 'other' if no listed type fits.")
    amount_raw: str = Field(..., description="Amount as written, e.g. '$1,700.00'.")
    description: str | None = Field(..., description="The document's own label. " + _NULL)


class ExtRate(BaseModel):
    currency_raw: str | None = Field(
        ..., description="Currency code or symbol as written. " + _NULL
    )
    basis: RateBasis | None = Field(..., description="'per_mile' only if the rate is per mile.")
    miles_raw: str | None = Field(..., description="Miles as written. " + _NULL)
    total_raw: str | None = Field(
        ..., description="The total rate / total pay as printed on the document. " + _NULL
    )
    line_items: list[ExtLineItem] = Field(
        ...,
        description="Charges already agreed for THIS load and included in the total "
        "(linehaul, fuel surcharge, ...). Do NOT put conditional terms here "
        "(detention, layover, TONU, ...). Empty list if none.",
    )


class ExtAccessorialTerm(BaseModel):
    type: AccessorialType = Field(..., description="Use 'other' if no listed type fits.")
    type_label: str | None = Field(..., description="The document's own label. " + _NULL)
    amount_raw: str | None = Field(
        ...,
        description="Amount as written, e.g. '$50' or '10%'. null if the term is "
        "named but no number is given.",
    )
    unit: AccessorialUnit | None = Field(..., description=_NULL)
    free_time_raw: str | None = Field(
        ..., description="Free time as written, e.g. '2 hours'. " + _NULL
    )
    applies_to: list[StopType] = Field(
        ..., description="Stop types the term applies to. Empty list if not stated."
    )
    max_amount_raw: str | None = Field(..., description="Cap as written. " + _NULL)
    approval_required: bool | None = Field(
        ..., description="True only if pre-approval is explicitly required. " + _NULL
    )
    conditions: str | None = Field(
        ..., description="Other conditions or exceptions, briefly. " + _NULL
    )
    source_text: str = Field(
        ...,
        description="A short VERBATIM snippet (one or two sentences) of the document text "
        "that states this term. Do not paraphrase.",
    )


class ExtAppointment(BaseModel):
    kind: AppointmentKind | None = Field(
        ..., description="'fcfs' for first-come-first-served. " + _NULL
    )
    date_raw: str | None = Field(..., description="Date as written. " + _NULL)
    start_raw: str | None = Field(..., description="Start time as written. " + _NULL)
    end_raw: str | None = Field(..., description="End of the window as written. " + _NULL)
    timezone_raw: str | None = Field(
        ..., description="Timezone abbreviation only if printed, e.g. 'CST'. " + _NULL
    )


class ExtStop(BaseModel):
    sequence: int = Field(..., description="1-based order of the stop in the document.")
    type: StopType
    facility_name: str | None = Field(..., description=_NULL)
    address: ExtAddress
    appointment: ExtAppointment
    contact: ExtContact
    references: list[ExtReference] = Field(
        ..., description="Reference numbers tied to this stop. Empty list if none."
    )
    instructions: str | None = Field(..., description="Instructions for this stop. " + _NULL)


class ExtSubmissionChannel(BaseModel):
    kind: SubmissionKind
    value: str = Field(..., description="Email address, URL, fax number or address as written.")


class ExtRequiredDocument(BaseModel):
    type: RequiredDocumentType = Field(..., description="Use 'other' if no listed type fits.")
    description: str | None = Field(..., description="The document's own wording. " + _NULL)


class ExtInvoicing(BaseModel):
    payment_terms: str | None = Field(..., description="As written, e.g. 'Net 30'. " + _NULL)
    quick_pay_available: bool | None = Field(..., description=_NULL)
    quick_pay_fee_raw: str | None = Field(..., description="Fee as written. " + _NULL)
    quick_pay_days_raw: str | None = Field(..., description="Days as written. " + _NULL)
    submit_to: list[ExtSubmissionChannel] = Field(
        ..., description="Where to send invoices. Empty list if not stated."
    )
    required_documents: list[ExtRequiredDocument] = Field(
        ..., description="Documents required to get paid. Empty list if not stated."
    )
    submission_deadline_raw: str | None = Field(
        ..., description="Invoice submission deadline as written. " + _NULL
    )


class ExtDocument(BaseModel):
    issued_raw: str | None = Field(..., description="Issue date/time as written. " + _NULL)
    revision: str | None = Field(..., description="Revision label as written. " + _NULL)
    is_amended: bool | None = Field(
        ..., description="True only if the document says it is amended or revised. " + _NULL
    )
    supersedes: str | None = Field(..., description=_NULL)


class ExtOtherTerm(BaseModel):
    title: str | None = Field(..., description=_NULL)
    text: str = Field(..., description="The clause, summarized in one or two sentences.")


class ExtractedRateConfirmation(BaseModel):
    """Top-level model passed to the LLM as the response schema."""

    document: ExtDocument
    load_number: str | None = Field(
        ..., description="The broker's load / shipment number. " + _VERBATIM
    )
    references: list[ExtReference] = Field(
        ..., description="Load-level reference numbers (PO, BOL, ...). Empty list if none."
    )
    broker: ExtCompany = Field(..., description="The party that issued the rate confirmation.")
    carrier: ExtCompany = Field(..., description="The carrier hired to haul the load.")
    equipment: ExtEquipment
    cargo: ExtCargo
    rate: ExtRate
    stops: list[ExtStop] = Field(
        ..., description="All pickup and delivery stops, in order. Multi-stop loads are common."
    )
    accessorial_terms: list[ExtAccessorialTerm] = Field(
        ...,
        description="Conditional terms: detention, layover, TONU, cancellation, lumper, "
        "driver assist, etc. Empty list if none.",
    )
    invoicing: ExtInvoicing
    other_terms: list[ExtOtherTerm] = Field(
        ...,
        description="Notable non-financial clauses (check calls, no double brokering, "
        "tracking requirements). Skip legal boilerplate. Empty list if none.",
    )
    special_instructions: str | None = Field(
        ..., description="General special instructions for the load. " + _NULL
    )
