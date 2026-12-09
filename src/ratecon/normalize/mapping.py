"""Map LLM-facing extraction models onto the public response models."""

import datetime as dt
import re
from collections.abc import Callable
from decimal import Decimal
from functools import partial

from iso4217 import Currency

from ratecon.normalize.values import (
    parse_date,
    parse_datetime,
    parse_dot_number,
    parse_duration_minutes,
    parse_float,
    parse_int,
    parse_length_ft,
    parse_length_ft_from_label,
    parse_mc_number,
    parse_money,
    parse_percent,
    parse_temperature,
    parse_time,
    parse_timezone,
    parse_weight,
)
from ratecon.schemas.enums import AccessorialUnit, AppointmentKind, Severity, WarningCode
from ratecon.schemas.extraction import (
    ExtAccessorialTerm,
    ExtAddress,
    ExtAppointment,
    ExtCargo,
    ExtCompany,
    ExtContact,
    ExtDocument,
    ExtEquipment,
    ExtInvoicing,
    ExtLineItem,
    ExtOtherTerm,
    ExtractedRateConfirmation,
    ExtRate,
    ExtReference,
    ExtStop,
)
from ratecon.schemas.public import (
    AccessorialTerm,
    Address,
    Appointment,
    Cargo,
    Company,
    Contact,
    DocumentInfo,
    Equipment,
    ExtractionWarning,
    Invoicing,
    OtherTerm,
    QuickPay,
    Rate,
    RateConfirmationData,
    RateLineItem,
    Reference,
    RequiredDocument,
    Stop,
    SubmissionChannel,
)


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


# --- Normalizer ---------------------------------------------------------------

_CURRENCIES = {
    "USD": "USD",
    "$": "USD",
    "US$": "USD",
    "US DOLLARS": "USD",
    "EUR": "EUR",
    "€": "EUR",
    "GBP": "GBP",
    "£": "GBP",
    "CAD": "CAD",
}
_NET_DAYS = re.compile(r"\bnet\s*(\d+)\b", re.IGNORECASE)


def _warning(code: WarningCode, path: str, message: str) -> ExtractionWarning:
    return ExtractionWarning(code=code, severity=Severity.WARNING, path=path, message=message)


def _unparseable(path: str, raw: str) -> ExtractionWarning:
    return _warning(WarningCode.UNPARSEABLE_VALUE, path, f"Could not parse {raw!r}.")


def _parse_value[T](
    raw: str | None,
    parser: Callable[[str], T | None],
    path: str,
    warnings: list[ExtractionWarning],
) -> T | None:
    """Parse a present raw value, warning (once) when it cannot be parsed."""
    if raw is None:
        return None
    value = parser(raw)
    if value is None:
        warnings.append(_unparseable(path, raw))
    return value


def _parse_identifier(
    raw: str | None,
    parser: Callable[[str], str | None],
    code: WarningCode,
    path: str,
    warnings: list[ExtractionWarning],
) -> str | None:
    if raw is None:
        return None
    value = parser(raw)
    if value is None:
        warnings.append(_warning(code, path, f"Invalid identifier {raw!r}."))
    return value


def _map_address(ext: ExtAddress) -> Address | None:
    if all(
        value is None
        for value in (ext.raw, ext.street, ext.city, ext.state, ext.postal_code, ext.country)
    ):
        return None
    return Address(
        raw=ext.raw,
        street=ext.street,
        city=ext.city,
        state=ext.state,
        postal_code=ext.postal_code,
        country=ext.country,
    )


def _map_contact(ext: ExtContact) -> Contact | None:
    if ext.name is None and ext.phone is None and ext.email is None:
        return None
    return Contact(name=ext.name, phone=ext.phone, email=ext.email)


def _map_company(
    ext: ExtCompany, *, path: str, warnings: list[ExtractionWarning]
) -> Company | None:
    address = _map_address(ext.address)
    contact = _map_contact(ext.contact)
    if (
        ext.name is None
        and ext.mc_number is None
        and ext.dot_number is None
        and address is None
        and contact is None
    ):
        return None
    return Company(
        name=ext.name,
        mc_number=_parse_identifier(
            ext.mc_number,
            parse_mc_number,
            WarningCode.INVALID_MC_NUMBER,
            f"{path}.mc_number",
            warnings,
        ),
        dot_number=_parse_identifier(
            ext.dot_number,
            parse_dot_number,
            WarningCode.INVALID_DOT_NUMBER,
            f"{path}.dot_number",
            warnings,
        ),
        address=address,
        contact=contact,
    )


def _map_document(ext: ExtDocument, *, issued_at: dt.datetime | None) -> DocumentInfo | None:
    if (
        issued_at is None
        and ext.revision is None
        and ext.is_amended is None
        and ext.supersedes is None
    ):
        return None
    return DocumentInfo(
        issued_at=issued_at,
        revision=ext.revision,
        is_amended=ext.is_amended,
        supersedes=ext.supersedes,
    )


def _equipment_length_ft(
    ext: ExtEquipment, *, path: str, warnings: list[ExtractionWarning]
) -> float | None:
    """Resolve trailer length, accepting a size stated in the equipment wording."""
    explicit = parse_length_ft(ext.length_raw)
    if explicit is not None:
        return explicit
    size = parse_length_ft_from_label(ext.type_label)
    if size is None:
        size = parse_length_ft_from_label(ext.length_raw)
    if size is not None and (ext.length_raw is None or parse_float(ext.length_raw) == size):
        return size
    if ext.length_raw is not None:
        warnings.append(_unparseable(path, ext.length_raw))
    return None


def _map_equipment(ext: ExtEquipment, *, warnings: list[ExtractionWarning]) -> Equipment | None:
    if all(
        value is None for value in (ext.type, ext.type_label, ext.length_raw, ext.temperature_raw)
    ):
        return None
    return Equipment(
        type=ext.type,
        type_label=ext.type_label,
        length_ft=_equipment_length_ft(ext, path="data.equipment.length_ft", warnings=warnings),
        temperature=_parse_value(
            ext.temperature_raw, parse_temperature, "data.equipment.temperature", warnings
        ),
    )


def _map_cargo(ext: ExtCargo, *, warnings: list[ExtractionWarning]) -> Cargo | None:
    if ext.commodity is None and ext.weight_raw is None and ext.pieces_raw is None:
        return None
    return Cargo(
        commodity=ext.commodity,
        weight=_parse_value(ext.weight_raw, parse_weight, "data.cargo.weight", warnings),
        pieces=_parse_value(ext.pieces_raw, parse_int, "data.cargo.pieces", warnings),
    )


def _map_currency(raw: str | None, *, path: str, warnings: list[ExtractionWarning]) -> str:
    """Normalize a stated currency without guessing; missing defaults to USD."""
    if raw is None:
        return "USD"
    normalized = raw.strip().upper()
    known = _CURRENCIES.get(normalized)
    if known is not None:
        return known
    try:
        Currency(normalized)
    except ValueError:
        pass
    else:
        return normalized
    warnings.append(
        _warning(
            WarningCode.UNPARSEABLE_VALUE,
            path,
            f"Unrecognized currency {raw!r}; defaulted to USD.",
        )
    )
    return "USD"


def _map_line_items(
    items: list[ExtLineItem], *, warnings: list[ExtractionWarning]
) -> list[RateLineItem]:
    mapped: list[RateLineItem] = []
    for index, item in enumerate(items):
        amount = parse_money(item.amount_raw)
        if amount is None:
            warnings.append(_unparseable(f"data.rate.line_items[{index}].amount", item.amount_raw))
            continue
        mapped.append(RateLineItem(type=item.type, amount=amount, description=item.description))
    return mapped


def _map_rate(ext: ExtRate, *, warnings: list[ExtractionWarning]) -> Rate | None:
    if (
        ext.currency_raw is None
        and ext.basis is None
        and ext.miles_raw is None
        and ext.total_raw is None
        and not ext.line_items
    ):
        return None
    return Rate(
        currency=_map_currency(ext.currency_raw, path="data.rate.currency", warnings=warnings),
        basis=ext.basis,
        miles=_parse_value(ext.miles_raw, parse_float, "data.rate.miles", warnings),
        total=_parse_value(ext.total_raw, parse_money, "data.rate.total", warnings),
        line_items=_map_line_items(ext.line_items, warnings=warnings),
    )


def _map_accessorial_terms(
    terms: list[ExtAccessorialTerm], *, warnings: list[ExtractionWarning]
) -> list[AccessorialTerm]:
    mapped: list[AccessorialTerm] = []
    for index, term in enumerate(terms):
        path = f"data.accessorial_terms[{index}]"
        amount_parser: Callable[[str], Decimal | None] = (
            parse_percent if term.unit is AccessorialUnit.PERCENT_OF_LINEHAUL else parse_money
        )
        mapped.append(
            AccessorialTerm(
                type=term.type,
                type_label=term.type_label,
                amount=_parse_value(term.amount_raw, amount_parser, f"{path}.amount", warnings),
                unit=term.unit,
                free_time_minutes=_parse_value(
                    term.free_time_raw,
                    parse_duration_minutes,
                    f"{path}.free_time_minutes",
                    warnings,
                ),
                applies_to=list(term.applies_to),
                max_amount=_parse_value(
                    term.max_amount_raw, parse_money, f"{path}.max_amount", warnings
                ),
                approval_required=term.approval_required,
                conditions=term.conditions,
                source_text=term.source_text,
            )
        )
    return mapped


def _parse_net_days(raw: str) -> int | None:
    match = _NET_DAYS.search(raw)
    return None if match is None else int(match.group(1))


def _map_invoicing(ext: ExtInvoicing, *, warnings: list[ExtractionWarning]) -> Invoicing | None:
    if (
        ext.payment_terms is None
        and ext.quick_pay_available is None
        and ext.quick_pay_fee_raw is None
        and ext.quick_pay_days_raw is None
        and not ext.submit_to
        and not ext.required_documents
        and ext.submission_deadline_raw is None
    ):
        return None
    quick_pay: QuickPay | None = None
    if (
        ext.quick_pay_available is not None
        or ext.quick_pay_fee_raw is not None
        or ext.quick_pay_days_raw is not None
    ):
        fee = _parse_value(
            ext.quick_pay_fee_raw,
            parse_percent,
            "data.invoicing.quick_pay.fee_percent",
            warnings,
        )
        quick_pay = QuickPay(
            available=ext.quick_pay_available,
            fee_percent=None if fee is None else float(fee),
            days=_parse_value(
                ext.quick_pay_days_raw, parse_int, "data.invoicing.quick_pay.days", warnings
            ),
        )
    return Invoicing(
        payment_terms=ext.payment_terms,
        payment_days=None if ext.payment_terms is None else _parse_net_days(ext.payment_terms),
        quick_pay=quick_pay,
        submit_to=[
            SubmissionChannel(kind=channel.kind, value=channel.value) for channel in ext.submit_to
        ],
        required_documents=[
            RequiredDocument(type=doc.type, description=doc.description)
            for doc in ext.required_documents
        ],
        submission_deadline_days=_parse_value(
            ext.submission_deadline_raw,
            parse_int,
            "data.invoicing.submission_deadline_days",
            warnings,
        ),
    )


def _map_references(refs: list[ExtReference]) -> list[Reference]:
    return [Reference(type=ref.type, value=ref.value, label=ref.label) for ref in refs]


def _map_other_terms(terms: list[ExtOtherTerm]) -> list[OtherTerm]:
    return [OtherTerm(title=term.title, text=term.text) for term in terms]


def _map_stop(
    ext: ExtStop, *, index: int, default_year: int, warnings: list[ExtractionWarning]
) -> Stop:
    appointment, appointment_warnings = build_appointment(
        ext.appointment,
        default_year=default_year,
        path=f"data.stops[{index}].appointment",
    )
    warnings.extend(appointment_warnings)
    return Stop(
        sequence=ext.sequence,
        type=ext.type,
        facility_name=ext.facility_name,
        address=_map_address(ext.address),
        appointment=appointment,
        contact=_map_contact(ext.contact),
        references=_map_references(ext.references),
        instructions=ext.instructions,
    )


def normalize(
    extracted: ExtractedRateConfirmation,
) -> tuple[RateConfirmationData, list[ExtractionWarning]]:
    """Map the LLM-facing extraction onto the public data and collect warnings."""
    warnings: list[ExtractionWarning] = []
    today_year = dt.date.today().year
    issued_at = _parse_value(
        extracted.document.issued_raw,
        partial(parse_datetime, default_year=today_year),
        "data.document.issued_at",
        warnings,
    )
    default_year = issued_at.year if issued_at is not None else today_year

    data = RateConfirmationData(
        document=_map_document(extracted.document, issued_at=issued_at),
        load_number=extracted.load_number,
        references=_map_references(extracted.references),
        broker=_map_company(extracted.broker, path="data.broker", warnings=warnings),
        carrier=_map_company(extracted.carrier, path="data.carrier", warnings=warnings),
        equipment=_map_equipment(extracted.equipment, warnings=warnings),
        cargo=_map_cargo(extracted.cargo, warnings=warnings),
        rate=_map_rate(extracted.rate, warnings=warnings),
        stops=[
            _map_stop(stop, index=index, default_year=default_year, warnings=warnings)
            for index, stop in enumerate(extracted.stops)
        ],
        accessorial_terms=_map_accessorial_terms(extracted.accessorial_terms, warnings=warnings),
        invoicing=_map_invoicing(extracted.invoicing, warnings=warnings),
        other_terms=_map_other_terms(extracted.other_terms),
        special_instructions=extracted.special_instructions,
    )
    return data, warnings
