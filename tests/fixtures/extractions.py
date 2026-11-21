"""Synthetic extraction outputs. No real rate confirmations or customer data."""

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
    ExtRequiredDocument,
    ExtStop,
    ExtSubmissionChannel,
)


def _empty_address() -> ExtAddress:
    return ExtAddress(raw=None, street=None, city=None, state=None, postal_code=None, country=None)


def _empty_contact() -> ExtContact:
    return ExtContact(name=None, phone=None, email=None)


def minimal_extracted() -> ExtractedRateConfirmation:
    """Every nullable field null and every list empty."""
    return ExtractedRateConfirmation(
        document=ExtDocument(issued_raw=None, revision=None, is_amended=None, supersedes=None),
        load_number=None,
        references=[],
        broker=ExtCompany(
            name=None,
            mc_number=None,
            dot_number=None,
            address=_empty_address(),
            contact=_empty_contact(),
        ),
        carrier=ExtCompany(
            name=None,
            mc_number=None,
            dot_number=None,
            address=_empty_address(),
            contact=_empty_contact(),
        ),
        equipment=ExtEquipment(type=None, type_label=None, length_raw=None, temperature_raw=None),
        cargo=ExtCargo(commodity=None, weight_raw=None, pieces_raw=None),
        rate=ExtRate(currency_raw=None, basis=None, miles_raw=None, total_raw=None, line_items=[]),
        stops=[],
        accessorial_terms=[],
        invoicing=ExtInvoicing(
            payment_terms=None,
            quick_pay_available=None,
            quick_pay_fee_raw=None,
            quick_pay_days_raw=None,
            submit_to=[],
            required_documents=[],
            submission_deadline_raw=None,
        ),
        other_terms=[],
        special_instructions=None,
    )


def extracted_example() -> ExtractedRateConfirmation:
    """Raw-string mirror of `docs/example_response.json`."""
    return ExtractedRateConfirmation(
        document=ExtDocument(
            issued_raw="11/20/2026 14:05",
            revision=None,
            is_amended=False,
            supersedes=None,
        ),
        load_number="ABC-12345",
        references=[ExtReference(type=ReferenceType.PO, value="998877", label=None)],
        broker=ExtCompany(
            name="Example Logistics LLC",
            mc_number="MC-123456",
            dot_number=None,
            address=_empty_address(),
            contact=ExtContact(name="Jane Doe", phone="+1 555 010 0100", email="jane@example.com"),
        ),
        carrier=ExtCompany(
            name="Sample Carrier Inc",
            mc_number="MC-654321",
            dot_number="DOT 1234567",
            address=_empty_address(),
            contact=_empty_contact(),
        ),
        equipment=ExtEquipment(
            type=EquipmentType.REEFER,
            type_label="53' Reefer",
            length_raw="53'",
            temperature_raw="34F",
        ),
        cargo=ExtCargo(commodity="Frozen produce", weight_raw="42,000 lbs", pieces_raw="24"),
        rate=ExtRate(
            currency_raw="$",
            basis=RateBasis.FLAT,
            miles_raw="1,240 mi",
            total_raw="$1,850.00",
            line_items=[
                ExtLineItem(
                    type=ChargeType.LINEHAUL,
                    amount_raw="$1,700.00",
                    description="Linehaul",
                ),
                ExtLineItem(
                    type=ChargeType.FUEL_SURCHARGE,
                    amount_raw="$150.00",
                    description="FSC",
                ),
            ],
        ),
        stops=[
            ExtStop(
                sequence=1,
                type=StopType.PICKUP,
                facility_name="Cold Storage Co",
                address=ExtAddress(
                    raw="100 Main St, Dallas, TX 75201",
                    street="100 Main St",
                    city="Dallas",
                    state="TX",
                    postal_code="75201",
                    country="US",
                ),
                appointment=ExtAppointment(
                    kind=AppointmentKind.WINDOW,
                    date_raw="11/24",
                    start_raw="08:00",
                    end_raw="10:00",
                    timezone_raw=None,
                ),
                contact=_empty_contact(),
                references=[
                    ExtReference(type=ReferenceType.PICKUP_NUMBER, value="PU-4411", label=None)
                ],
                instructions="Check in at gate 2.",
            ),
            ExtStop(
                sequence=2,
                type=StopType.DELIVERY,
                facility_name="Fresh Market DC",
                address=ExtAddress(
                    raw="2500 Industrial Blvd, Atlanta, GA 30301",
                    street="2500 Industrial Blvd",
                    city="Atlanta",
                    state="GA",
                    postal_code="30301",
                    country="US",
                ),
                appointment=ExtAppointment(
                    kind=AppointmentKind.FCFS,
                    date_raw="11/26",
                    start_raw=None,
                    end_raw=None,
                    timezone_raw=None,
                ),
                contact=_empty_contact(),
                references=[],
                instructions=None,
            ),
        ],
        accessorial_terms=[
            ExtAccessorialTerm(
                type=AccessorialType.DETENTION,
                type_label=None,
                amount_raw="$50",
                unit=AccessorialUnit.PER_HOUR,
                free_time_raw="2 hours",
                applies_to=[StopType.PICKUP, StopType.DELIVERY],
                max_amount_raw="$400",
                approval_required=True,
                conditions="Must be requested before departing the facility.",
                source_text=(
                    "Detention: $50/hr after 2 hrs free time, max $400, pre-approval required."
                ),
            ),
            ExtAccessorialTerm(
                type=AccessorialType.TONU,
                type_label=None,
                amount_raw="$150",
                unit=AccessorialUnit.FLAT,
                free_time_raw=None,
                applies_to=[],
                max_amount_raw=None,
                approval_required=None,
                conditions="If cancelled after dispatch.",
                source_text="TONU of $150 if load is cancelled after dispatch.",
            ),
        ],
        invoicing=ExtInvoicing(
            payment_terms="Net 30",
            quick_pay_available=True,
            quick_pay_fee_raw="2%",
            quick_pay_days_raw="2",
            submit_to=[ExtSubmissionChannel(kind=SubmissionKind.EMAIL, value="ap@example.com")],
            required_documents=[
                ExtRequiredDocument(type=RequiredDocumentType.SIGNED_BOL, description=None),
                ExtRequiredDocument(type=RequiredDocumentType.POD, description=None),
                ExtRequiredDocument(
                    type=RequiredDocumentType.RATE_CONFIRMATION,
                    description="Signed copy of this rate confirmation",
                ),
            ],
            submission_deadline_raw="30 days",
        ),
        other_terms=[
            ExtOtherTerm(
                title="Double brokering",
                text="Double brokering or re-brokering this load is prohibited.",
            ),
            ExtOtherTerm(
                title="Check calls", text="Driver must provide status updates every 4 hours."
            ),
        ],
        special_instructions="Call dispatch one hour before arrival at each stop.",
    )
