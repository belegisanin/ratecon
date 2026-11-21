import datetime as dt

from ratecon.normalize.mapping import build_appointment
from ratecon.schemas.enums import AppointmentKind, WarningCode
from ratecon.schemas.extraction import ExtAppointment


def appt(**overrides):
    base = {
        "kind": None,
        "date_raw": None,
        "start_raw": None,
        "end_raw": None,
        "timezone_raw": None,
    }
    return ExtAppointment(**{**base, **overrides})


def test_window():
    result, warnings = build_appointment(
        appt(kind=AppointmentKind.WINDOW, date_raw="11/24", start_raw="08:00", end_raw="10:00"),
        default_year=2026,
        path="data.stops[0].appointment",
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
        default_year=2026,
        path="p",
    )
    assert result.timezone == "America/Chicago"
    assert build_appointment(appt(), default_year=2026, path="p") == (None, [])


def test_no_date_warns_for_each_time_raw():
    result, warnings = build_appointment(
        appt(start_raw="08:00", end_raw="10:00"), default_year=2026, path="p"
    )
    assert result is None
    assert [(w.code, w.path) for w in warnings] == [
        (WarningCode.UNPARSEABLE_DATE, "p.start"),
        (WarningCode.UNPARSEABLE_DATE, "p.end"),
    ]


def test_date_recovered_from_datetime_raw_warns_at_date():
    result, warnings = build_appointment(
        appt(date_raw="ASAP", start_raw="11/24/2026 08:00"), default_year=2020, path="p"
    )
    assert result is not None
    assert result.start == dt.datetime(2026, 11, 24, 8, 0)
    assert [(w.code, w.path) for w in warnings] == [(WarningCode.UNPARSEABLE_DATE, "p.date")]


def test_failed_times_keep_partial_date_and_warn():
    result, warnings = build_appointment(
        appt(date_raw="11/24", start_raw="TBD", end_raw="?"), default_year=2026, path="p"
    )
    assert result.kind is AppointmentKind.FCFS
    assert result.date == dt.date(2026, 11, 24)
    assert result.start is None and result.end is None
    assert [w.path for w in warnings] == ["p.start", "p.end"]


def test_date_raw_with_embedded_time_is_used_when_start_is_missing():
    result, warnings = build_appointment(appt(date_raw="Nov 24 08:30"), default_year=2026, path="p")
    assert warnings == []
    assert result.kind is AppointmentKind.FIXED
    assert result.start == dt.datetime(2026, 11, 24, 8, 30)
    assert result.date is None


def test_explicit_start_overrides_embedded_time():
    result, _ = build_appointment(
        appt(date_raw="Nov 24 08:30", start_raw="09:45"), default_year=2026, path="p"
    )
    assert result.start == dt.datetime(2026, 11, 24, 9, 45)


def test_fcfs_always_drops_times():
    result, warnings = build_appointment(
        appt(kind=AppointmentKind.FCFS, date_raw="11/24", start_raw="08:00"),
        default_year=2026,
        path="p",
    )
    assert result.date == dt.date(2026, 11, 24)
    assert result.start is None and result.end is None
    assert warnings == []


def test_default_year_is_used_for_yearless_dates():
    result, _ = build_appointment(
        appt(date_raw="2/29", start_raw="08:00"), default_year=2028, path="p"
    )
    assert result.start == dt.datetime(2028, 2, 29, 8, 0)


def test_full_datetime_in_start_raw_supplies_the_date():
    result, warnings = build_appointment(
        appt(start_raw="11/24/2026 08:00", end_raw="10:00"), default_year=2020, path="p"
    )
    assert warnings == []
    assert result.kind is AppointmentKind.WINDOW
    assert result.start == dt.datetime(2026, 11, 24, 8, 0)
    assert result.end == dt.datetime(2026, 11, 24, 10, 0)


def test_date_only_start_value_is_not_a_midnight_start():
    result, warnings = build_appointment(
        appt(date_raw="11/24", start_raw="11/25"), default_year=2026, path="p"
    )
    assert result.start is None
    assert result.date == dt.date(2026, 11, 24)
    assert [(w.code, w.path) for w in warnings] == [(WarningCode.UNPARSEABLE_DATE, "p.start")]


def test_date_only_end_value_is_not_a_midnight_end():
    result, warnings = build_appointment(
        appt(
            kind=AppointmentKind.WINDOW,
            date_raw="11/24",
            start_raw="08:00",
            end_raw="11/25",
        ),
        default_year=2026,
        path="p",
    )
    assert result.start == dt.datetime(2026, 11, 24, 8, 0)
    assert result.end is None
    assert result.date is None
    assert [(w.code, w.path) for w in warnings] == [(WarningCode.UNPARSEABLE_DATE, "p.end")]
