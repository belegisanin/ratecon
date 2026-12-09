import datetime as dt
import json
from pathlib import Path

import pytest

from ratecon.normalize.mapping import normalize
from ratecon.schemas.enums import EquipmentType, WarningCode
from ratecon.schemas.extraction import ExtEquipment, ExtRate
from ratecon.schemas.public import ExtractionResponse, ExtractionWarning, RateConfirmationData
from tests.fixtures.extractions import extracted_example, minimal_extracted

EXAMPLE = json.loads(
    (Path(__file__).parents[1] / "docs" / "example_response.json").read_text("utf-8")
)


def test_example_round_trip():
    data, warnings = normalize(extracted_example())
    assert warnings == []
    assert data.model_dump(mode="json") == EXAMPLE["data"]


def test_example_envelope_validates():
    response = ExtractionResponse.model_validate(EXAMPLE)
    assert response.schema_version == "1.0"
    assert response.evidence is None


def test_minimal_extraction_stays_null():
    data, warnings = normalize(minimal_extracted())
    assert warnings == []
    assert data.load_number is None
    assert data.broker is None
    assert data.rate is None
    assert data.stops == []


def test_unparseable_money_warns():
    extracted = extracted_example().model_copy(
        update={
            "rate": ExtRate(
                currency_raw=None, basis=None, miles_raw=None, total_raw="TBD", line_items=[]
            )
        }
    )
    data, warnings = normalize(extracted)
    assert data.rate.total is None
    assert warnings[0].code is WarningCode.UNPARSEABLE_VALUE
    assert warnings[0].path == "data.rate.total"


def test_invalid_mc_number_warns():
    extracted = extracted_example()
    extracted.broker.mc_number = "MC 12A"
    data, warnings = normalize(extracted)
    assert data.broker.mc_number is None
    assert [w.code for w in warnings] == [WarningCode.INVALID_MC_NUMBER]
    assert warnings[0].path == "data.broker.mc_number"


def test_currency_defaults_to_usd():
    extracted = minimal_extracted()
    data, _ = normalize(extracted)
    assert data.rate is None  # nothing to report, so no empty rate object
    assert (
        normalize(
            extracted_example().model_copy(
                update={
                    "rate": ExtRate(
                        currency_raw=None,
                        basis=None,
                        miles_raw=None,
                        total_raw="$10",
                        line_items=[],
                    )
                }
            )
        )[0].rate.currency
        == "USD"
    )


def _normalize_currency(
    raw: str | None,
) -> tuple[RateConfirmationData, list[ExtractionWarning]]:
    extracted = extracted_example().model_copy(
        update={
            "rate": ExtRate(
                currency_raw=raw,
                basis=None,
                miles_raw=None,
                total_raw="$10",
                line_items=[],
            )
        }
    )
    return normalize(extracted)


def test_currency_code_is_preserved_without_warning():
    data, warnings = _normalize_currency("MXN")
    assert data.rate.currency == "MXN"
    assert warnings == []


@pytest.mark.parametrize("raw", ["USD", "US$", "US DOLLARS", "$", None])
def test_known_currency_normalizes_without_warning(raw):
    data, warnings = _normalize_currency(raw)
    assert data.rate.currency == "USD"
    assert warnings == []


def test_ambiguous_dollars_defaults_to_usd_with_warning():
    data, warnings = _normalize_currency("DOLLARS")
    assert data.rate.currency == "USD"
    assert [w.code for w in warnings] == [WarningCode.UNPARSEABLE_VALUE]
    assert warnings[0].path == "data.rate.currency"
    assert "DOLLARS" in warnings[0].message


@pytest.mark.parametrize("raw", ["not-a-currency", "TBD"])
def test_unrecognized_currency_defaults_to_usd_with_warning(raw):
    data, warnings = _normalize_currency(raw)
    assert data.rate.currency == "USD"
    assert [w.code for w in warnings] == [WarningCode.UNPARSEABLE_VALUE]
    assert warnings[0].path == "data.rate.currency"
    assert raw in warnings[0].message


def test_yearless_dates_use_document_issue_year():
    extracted = extracted_example()
    extracted.document.issued_raw = "11/20/2025 14:05"
    data, warnings = normalize(extracted)
    assert warnings == []
    assert data.document.issued_at == dt.datetime(2025, 11, 20, 14, 5)
    assert data.stops[0].appointment.start == dt.datetime(2025, 11, 24, 8, 0)
    assert data.stops[1].appointment.date == dt.date(2025, 11, 26)


def _normalize_equipment(
    label: str | None, raw: str | None
) -> tuple[RateConfirmationData, list[ExtractionWarning]]:
    extracted = extracted_example().model_copy(
        update={
            "equipment": ExtEquipment(
                type=EquipmentType.DRY_VAN,
                type_label=label,
                length_raw=raw,
                temperature_raw=None,
            )
        }
    )
    return normalize(extracted)


def test_equipment_label_confirms_bare_length():
    data, warnings = _normalize_equipment("Van 53", "53")
    assert data.equipment.length_ft == 53.0
    assert warnings == []


def test_equipment_label_supplies_missing_length():
    data, warnings = _normalize_equipment("Van 53", None)
    assert data.equipment.length_ft == 53.0
    assert warnings == []


def test_bare_length_without_label_size_warns():
    data, warnings = _normalize_equipment("Dry Van", "53")
    assert data.equipment.length_ft is None
    assert [w.code for w in warnings] == [WarningCode.UNPARSEABLE_VALUE]
    assert warnings[0].path == "data.equipment.length_ft"


def test_equipment_label_size_conflict_warns():
    data, warnings = _normalize_equipment("Van 48", "53")
    assert data.equipment.length_ft is None
    assert [w.code for w in warnings] == [WarningCode.UNPARSEABLE_VALUE]
    assert warnings[0].path == "data.equipment.length_ft"


def test_equipment_label_embedded_in_raw():
    data, warnings = _normalize_equipment(None, "Van 53")
    assert data.equipment.length_ft == 53.0
    assert warnings == []


def test_no_trailer_size_anywhere_stays_null_without_warning():
    data, warnings = _normalize_equipment("Reefer", None)
    assert data.equipment.length_ft is None
    assert warnings == []


def test_explicit_unit_wins_over_label_conflict():
    data, warnings = _normalize_equipment("Van 48", "53'")
    assert data.equipment.length_ft == 53.0
    assert warnings == []


def test_every_empty_section_collapses():
    data, _ = normalize(minimal_extracted())
    assert data.document is None
    assert data.broker is None
    assert data.carrier is None
    assert data.equipment is None
    assert data.cargo is None
    assert data.rate is None
    assert data.invoicing is None
    assert data.references == []
    assert data.stops == []
    assert data.accessorial_terms == []
    assert data.other_terms == []
