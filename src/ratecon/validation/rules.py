"""Deterministic checks on normalized rate-confirmation data.

Rules never change the data they inspect: they only describe problems as
warnings so a human can decide what to do with the extracted values.
"""

import datetime as dt
from collections.abc import Sequence
from decimal import Decimal

from ratecon.schemas.enums import AccessorialUnit, Severity, StopType, WarningCode
from ratecon.schemas.public import Appointment, ExtractionWarning, RateConfirmationData

DEFAULT_SEVERITY: dict[WarningCode, Severity] = {code: Severity.WARNING for code in WarningCode} | {
    WarningCode.MISSING_RATE_TOTAL: Severity.ERROR,
    WarningCode.NO_STOPS: Severity.ERROR,
    WarningCode.NON_POSITIVE_AMOUNT: Severity.ERROR,
    WarningCode.TEXT_PATH_ESCALATED: Severity.INFO,
}


def _warning(code: WarningCode, path: str, message: str) -> ExtractionWarning:
    return ExtractionWarning(code=code, severity=DEFAULT_SEVERITY[code], path=path, message=message)


# --- Missing essentials -------------------------------------------------------


def _missing_load_number(data: RateConfirmationData) -> list[ExtractionWarning]:
    if not data.load_number:
        return [
            _warning(
                WarningCode.MISSING_LOAD_NUMBER,
                "data.load_number",
                "No load number found.",
            )
        ]
    return []


def _missing_rate_total(data: RateConfirmationData) -> list[ExtractionWarning]:
    if data.rate is None or data.rate.total is None:
        return [
            _warning(
                WarningCode.MISSING_RATE_TOTAL,
                "data.rate.total",
                "No rate total found.",
            )
        ]
    return []


def _no_stops(data: RateConfirmationData) -> list[ExtractionWarning]:
    if not data.stops:
        return [_warning(WarningCode.NO_STOPS, "data.stops", "No stops found.")]
    return []


def _no_pickup_or_delivery(data: RateConfirmationData) -> list[ExtractionWarning]:
    stop_types = {stop.type for stop in data.stops}
    missing = [
        label
        for label, stop_type in (("pickup", StopType.PICKUP), ("delivery", StopType.DELIVERY))
        if stop_type not in stop_types
    ]
    if not missing:
        return []
    return [
        _warning(
            WarningCode.NO_PICKUP_OR_DELIVERY,
            "data.stops",
            f"No {' or '.join(missing)} stop found.",
        )
    ]


# --- Money --------------------------------------------------------------------


def _rate_total_mismatch(data: RateConfirmationData) -> list[ExtractionWarning]:
    if data.rate is None or data.rate.total is None or not data.rate.line_items:
        return []
    total = sum((item.amount for item in data.rate.line_items), Decimal(0))
    document = data.rate.total
    if total == document:
        return []
    total_text = format(total, "f")
    document_text = format(document, "f")
    return [
        _warning(
            WarningCode.RATE_TOTAL_MISMATCH,
            "data.rate.total",
            f"Line items sum to {total_text} but the document total is {document_text}.",
        )
    ]


def _non_positive_amount(data: RateConfirmationData) -> list[ExtractionWarning]:
    amounts: list[tuple[str, Decimal]] = []
    if data.rate is not None:
        if data.rate.total is not None:
            amounts.append(("data.rate.total", data.rate.total))
        for index, item in enumerate(data.rate.line_items):
            amounts.append((f"data.rate.line_items[{index}].amount", item.amount))
    for index, term in enumerate(data.accessorial_terms):
        if term.amount is not None:
            amounts.append((f"data.accessorial_terms[{index}].amount", term.amount))
        if term.max_amount is not None:
            amounts.append((f"data.accessorial_terms[{index}].max_amount", term.max_amount))
    return [
        _warning(
            WarningCode.NON_POSITIVE_AMOUNT,
            path,
            f"Amount {format(amount, 'f')} is not positive.",
        )
        for path, amount in amounts
        if amount <= 0
    ]


# --- Stops / dates ------------------------------------------------------------


def _stop_sequence_invalid(data: RateConfirmationData) -> list[ExtractionWarning]:
    expected = list(range(1, len(data.stops) + 1))
    if [stop.sequence for stop in data.stops] == expected:
        return []
    return [
        _warning(
            WarningCode.STOP_SEQUENCE_INVALID,
            "data.stops",
            "Stop sequence numbers must be 1..n in order.",
        )
    ]


def _appointment_moment(appointment: Appointment | None) -> dt.datetime | None:
    """Use the start time, or midnight on a date-only appointment."""
    if appointment is None:
        return None
    if appointment.start is not None:
        return appointment.start
    if appointment.date is not None:
        return dt.datetime.combine(appointment.date, dt.time.min)
    return None


def _delivery_before_pickup(data: RateConfirmationData) -> list[ExtractionWarning]:
    warnings: list[ExtractionWarning] = []
    pickups: list[dt.datetime] = []
    for index, stop in enumerate(data.stops):
        moment = _appointment_moment(stop.appointment)
        if stop.type is StopType.PICKUP and moment is not None:
            pickups.append(moment)
        elif (
            stop.type is StopType.DELIVERY
            and moment is not None
            and any(moment < pickup for pickup in pickups)
        ):
            warnings.append(
                _warning(
                    WarningCode.DELIVERY_BEFORE_PICKUP,
                    f"data.stops[{index}].appointment",
                    f"Delivery appointment {moment} is before an earlier pickup.",
                )
            )
    return warnings


# --- Accessorials -------------------------------------------------------------


def _accessorial_amount_missing(data: RateConfirmationData) -> list[ExtractionWarning]:
    return [
        _warning(
            WarningCode.ACCESSORIAL_AMOUNT_MISSING,
            f"data.accessorial_terms[{index}].amount",
            f"Accessorial term {term.type.value} has no amount.",
        )
        for index, term in enumerate(data.accessorial_terms)
        if term.amount is None
    ]


def _accessorial_unit_missing(data: RateConfirmationData) -> list[ExtractionWarning]:
    return [
        _warning(
            WarningCode.ACCESSORIAL_UNIT_MISSING,
            f"data.accessorial_terms[{index}].unit",
            f"Accessorial term {term.type.value} has an amount but no unit.",
        )
        for index, term in enumerate(data.accessorial_terms)
        if term.amount is not None and term.unit is None
    ]


def _accessorial_max_below_amount(data: RateConfirmationData) -> list[ExtractionWarning]:
    return [
        _warning(
            WarningCode.ACCESSORIAL_MAX_BELOW_AMOUNT,
            f"data.accessorial_terms[{index}].max_amount",
            "Max amount is below the flat amount.",
        )
        for index, term in enumerate(data.accessorial_terms)
        if term.unit is AccessorialUnit.FLAT
        and term.amount is not None
        and term.max_amount is not None
        and term.max_amount < term.amount
    ]


# --- Composition --------------------------------------------------------------


def validate(data: RateConfirmationData) -> list[ExtractionWarning]:
    """Collect every warning for ``data`` in a stable order, without mutating it."""
    rules = (
        _missing_load_number,
        _missing_rate_total,
        _no_stops,
        _no_pickup_or_delivery,
        _rate_total_mismatch,
        _non_positive_amount,
        _stop_sequence_invalid,
        _delivery_before_pickup,
        _accessorial_amount_missing,
        _accessorial_unit_missing,
        _accessorial_max_below_amount,
    )
    warnings: list[ExtractionWarning] = []
    for rule in rules:
        warnings.extend(rule(data))
    return warnings


def needs_review(warnings: Sequence[ExtractionWarning]) -> bool:
    """Info-only warnings do not require a human look."""
    return any(warning.severity in (Severity.WARNING, Severity.ERROR) for warning in warnings)
