"""Enumerations shared by the public response and the LLM extraction models.

Every "type" enum has an ``other`` member as an escape hatch. When ``other`` is
used, the document's original wording is kept in a sibling ``*_label`` or
``description`` field, so the enum stays stable for integrators without losing
information.

Adding a member is a backwards-compatible change. Renaming or removing one is
a breaking change and requires a ``schema_version`` bump.
"""

from enum import StrEnum

# --- Envelope ---------------------------------------------------------------


class ExtractionMethod(StrEnum):
    """Which path produced the result."""

    TEXT = "text"  # text layer extracted from the PDF, sent to a text LLM
    VISION = "vision"  # PDF / page images sent to a vision-capable LLM


class ExtractionStatus(StrEnum):
    # Only "completed" exists while the API is synchronous. Async job states
    # (queued / processing / failed) can be added later without breaking clients.
    COMPLETED = "completed"


class Severity(StrEnum):
    INFO = "info"  # worth knowing, does not require review
    WARNING = "warning"  # a human should look (sets needs_review)
    ERROR = "error"  # the value is probably wrong or unusable (sets needs_review)


class WarningCode(StrEnum):
    """Machine-readable reasons attached to a warning. See docs/schema.md."""

    # Missing essentials
    MISSING_LOAD_NUMBER = "MISSING_LOAD_NUMBER"
    MISSING_RATE_TOTAL = "MISSING_RATE_TOTAL"
    NO_STOPS = "NO_STOPS"
    NO_PICKUP_OR_DELIVERY = "NO_PICKUP_OR_DELIVERY"

    # Money consistency
    RATE_TOTAL_MISMATCH = "RATE_TOTAL_MISMATCH"
    NON_POSITIVE_AMOUNT = "NON_POSITIVE_AMOUNT"

    # Stops / dates
    STOP_SEQUENCE_INVALID = "STOP_SEQUENCE_INVALID"
    DELIVERY_BEFORE_PICKUP = "DELIVERY_BEFORE_PICKUP"
    UNPARSEABLE_DATE = "UNPARSEABLE_DATE"

    # Accessorial terms
    ACCESSORIAL_AMOUNT_MISSING = "ACCESSORIAL_AMOUNT_MISSING"
    ACCESSORIAL_UNIT_MISSING = "ACCESSORIAL_UNIT_MISSING"
    ACCESSORIAL_MAX_BELOW_AMOUNT = "ACCESSORIAL_MAX_BELOW_AMOUNT"

    # Identifiers
    INVALID_MC_NUMBER = "INVALID_MC_NUMBER"
    INVALID_DOT_NUMBER = "INVALID_DOT_NUMBER"

    # Pipeline
    TEXT_PATH_ESCALATED = "TEXT_PATH_ESCALATED"  # text result failed validation, vision used
    UNPARSEABLE_VALUE = "UNPARSEABLE_VALUE"  # a raw value could not be normalized


# --- Load ---------------------------------------------------------------------


class StopType(StrEnum):
    PICKUP = "pickup"
    DELIVERY = "delivery"
    OTHER = "other"


class AppointmentKind(StrEnum):
    FIXED = "fixed"  # a single appointment time
    WINDOW = "window"  # a start-end window
    FCFS = "fcfs"  # first come, first served (often a date only)


class EquipmentType(StrEnum):
    DRY_VAN = "dry_van"
    REEFER = "reefer"
    FLATBED = "flatbed"
    STEP_DECK = "step_deck"
    POWER_ONLY = "power_only"
    CONTAINER = "container"
    TANKER = "tanker"
    BOX_TRUCK = "box_truck"
    OTHER = "other"


class ReferenceType(StrEnum):
    PO = "po"
    BOL = "bol"
    PICKUP_NUMBER = "pickup_number"
    DELIVERY_NUMBER = "delivery_number"
    SHIPPER_REF = "shipper_ref"
    PRO = "pro"
    OTHER = "other"


class WeightUnit(StrEnum):
    LB = "lb"
    KG = "kg"


class TemperatureUnit(StrEnum):
    F = "F"
    C = "C"


# --- Money --------------------------------------------------------------------


class RateBasis(StrEnum):
    FLAT = "flat"
    PER_MILE = "per_mile"


class ChargeType(StrEnum):
    """Charges already agreed for this load and included in the rate total."""

    LINEHAUL = "linehaul"
    FUEL_SURCHARGE = "fuel_surcharge"
    EXTRA_STOP = "extra_stop"
    LUMPER = "lumper"
    DRIVER_ASSIST = "driver_assist"
    TOLLS = "tolls"
    OTHER = "other"


class AccessorialType(StrEnum):
    """Conditional terms: money that is owed only if something happens."""

    DETENTION = "detention"
    LAYOVER = "layover"
    TONU = "tonu"  # truck order not used
    LUMPER = "lumper"
    DRIVER_ASSIST = "driver_assist"
    EXTRA_STOP = "extra_stop"
    LATE_DELIVERY_PENALTY = "late_delivery_penalty"
    CANCELLATION = "cancellation"
    REDELIVERY = "redelivery"
    RECONSIGNMENT = "reconsignment"
    OTHER = "other"


class AccessorialUnit(StrEnum):
    FLAT = "flat"
    PER_HOUR = "per_hour"
    PER_DAY = "per_day"
    PER_MILE = "per_mile"
    PERCENT_OF_LINEHAUL = "percent_of_linehaul"  # amount is a percentage, not money


# --- Invoicing ----------------------------------------------------------------


class RequiredDocumentType(StrEnum):
    SIGNED_BOL = "signed_bol"
    POD = "pod"
    RATE_CONFIRMATION = "rate_confirmation"
    LUMPER_RECEIPT = "lumper_receipt"
    SCALE_TICKET = "scale_ticket"
    OTHER = "other"


class SubmissionKind(StrEnum):
    EMAIL = "email"
    PORTAL = "portal"
    FAX = "fax"
    MAIL = "mail"
    OTHER = "other"
