import datetime as dt
from decimal import Decimal

from ratecon.normalize.mapping import normalize
from ratecon.schemas.enums import AppointmentKind, Severity, WarningCode
from ratecon.schemas.public import (
    AccessorialTerm,
    Appointment,
    ExtractionWarning,
    RateLineItem,
)
from ratecon.validation.rules import DEFAULT_SEVERITY, needs_review, validate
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
    assert WarningCode.STOP_SEQUENCE_INVALID in [w.code for w in warnings]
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
        AccessorialTerm(
            type="tonu",
            amount=Decimal("150.00"),
            unit="flat",
            max_amount=Decimal("100.00"),
        ),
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


def test_duplicate_stop_sequence_keeps_every_stop():
    data = clean_data()
    data.stops[1].sequence = 1
    assert WarningCode.STOP_SEQUENCE_INVALID in codes(data)
    assert [stop.sequence for stop in data.stops] == [1, 1]


def test_rate_total_mismatch_message_never_corrects_total():
    data = clean_data()
    data.rate.line_items = [RateLineItem(type="linehaul", amount=Decimal("1700.00"))]
    warning = next(w for w in validate(data) if w.code is WarningCode.RATE_TOTAL_MISMATCH)
    assert warning.message == "Line items sum to 1700.00 but the document total is 1850.00."
    assert data.rate.total == Decimal("1850.00")


def test_accessorial_max_below_amount_only_for_flat_unit():
    data = clean_data()
    data.accessorial_terms = [
        AccessorialTerm(
            type="detention",
            amount=Decimal("150.00"),
            unit="per_hour",
            max_amount=Decimal("100.00"),
        )
    ]
    assert WarningCode.ACCESSORIAL_MAX_BELOW_AMOUNT not in codes(data)


def test_delivery_before_pickup_uses_date_at_midnight():
    data = clean_data()
    data.stops[0].appointment = Appointment(kind=AppointmentKind.FCFS, date=dt.date(2026, 11, 24))
    data.stops[1].appointment = Appointment(kind=AppointmentKind.FCFS, date=dt.date(2026, 11, 23))
    assert WarningCode.DELIVERY_BEFORE_PICKUP in codes(data)


def test_info_warning_does_not_require_review():
    warning = ExtractionWarning(
        code=WarningCode.TEXT_PATH_ESCALATED,
        severity=Severity.INFO,
        message="Text result failed validation; vision path used.",
    )
    assert needs_review([warning]) is False


def test_default_severities():
    assert DEFAULT_SEVERITY[WarningCode.MISSING_RATE_TOTAL] is Severity.ERROR
    assert DEFAULT_SEVERITY[WarningCode.NO_STOPS] is Severity.ERROR
    assert DEFAULT_SEVERITY[WarningCode.NON_POSITIVE_AMOUNT] is Severity.ERROR
    assert DEFAULT_SEVERITY[WarningCode.TEXT_PATH_ESCALATED] is Severity.INFO
    assert DEFAULT_SEVERITY[WarningCode.MISSING_LOAD_NUMBER] is Severity.WARNING
