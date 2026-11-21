"""Map LLM-facing extraction models onto the public response models."""

import datetime as dt

from ratecon.normalize.values import parse_date, parse_datetime, parse_time, parse_timezone
from ratecon.schemas.enums import AppointmentKind, Severity, WarningCode
from ratecon.schemas.extraction import ExtAppointment
from ratecon.schemas.public import Appointment, ExtractionWarning


def _date_warning(path: str, message: str) -> ExtractionWarning:
    return ExtractionWarning(
        code=WarningCode.UNPARSEABLE_DATE,
        severity=Severity.WARNING,
        path=path,
        message=message,
    )


def _resolve_time(raw: str, date: dt.date, default_year: int) -> dt.datetime | None:
    """Resolve a raw time, using a date embedded in the raw value when present."""
    parsed = parse_datetime(raw, default_year=default_year)
    # parse_datetime falls back to midnight for date-only text; that is not a time.
    if parsed is not None and parse_date(raw, default_year=default_year) is None:
        return parsed
    clock = parse_time(raw)
    return None if clock is None else dt.datetime.combine(date, clock)


def build_appointment(
    ext: ExtAppointment, *, default_year: int, path: str
) -> tuple[Appointment | None, list[ExtractionWarning]]:
    """Turn the raw appointment strings into a public appointment and warnings."""
    if ext.date_raw is None and ext.start_raw is None and ext.end_raw is None:
        return None, []

    warnings: list[ExtractionWarning] = []
    date: dt.date | None = None
    embedded_start: dt.time | None = None
    date_raw_failed = False

    if ext.date_raw is not None:
        date = parse_date(ext.date_raw, default_year=default_year)
        if date is None:
            parsed = parse_datetime(ext.date_raw, default_year=default_year)
            if parsed is not None:
                date, embedded_start = parsed.date(), parsed.time()
            else:
                date_raw_failed = True

    # A full date-time in a time raw can also anchor a missing date.
    if date is None:
        for raw in (ext.start_raw, ext.end_raw):
            parsed = parse_datetime(raw, default_year=default_year)
            if parsed is not None:
                date = parsed.date()
                break

    if date is None:
        for raw, field in ((ext.start_raw, "start"), (ext.end_raw, "end")):
            if raw is not None:
                warnings.append(
                    _date_warning(
                        f"{path}.{field}",
                        f"Appointment {field} {raw!r} cannot be placed without a date.",
                    )
                )
        return None, warnings

    if date_raw_failed:
        warnings.append(
            _date_warning(f"{path}.date", f"Could not parse appointment date {ext.date_raw!r}.")
        )

    start: dt.datetime | None = None
    if ext.start_raw is not None:
        start = _resolve_time(ext.start_raw, date, default_year)
        if start is None:
            warnings.append(
                _date_warning(
                    f"{path}.start", f"Could not parse appointment start time {ext.start_raw!r}."
                )
            )
    elif embedded_start is not None:
        start = dt.datetime.combine(date, embedded_start)

    end: dt.datetime | None = None
    if ext.end_raw is not None:
        end = _resolve_time(ext.end_raw, date, default_year)
        if end is None:
            warnings.append(
                _date_warning(
                    f"{path}.end", f"Could not parse appointment end time {ext.end_raw!r}."
                )
            )

    kind = ext.kind
    if kind is None:
        if end is not None:
            kind = AppointmentKind.WINDOW
        elif start is not None:
            kind = AppointmentKind.FIXED
        else:
            kind = AppointmentKind.FCFS

    if kind is AppointmentKind.FCFS:
        start = end = None

    return (
        Appointment(
            kind=kind,
            date=date if start is None and end is None else None,
            start=start,
            end=end,
            timezone=parse_timezone(ext.timezone_raw),
        ),
        warnings,
    )
