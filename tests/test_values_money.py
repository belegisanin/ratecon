from decimal import Decimal

import pytest

from ratecon.normalize.values import (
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
    parse_weight,
)
from ratecon.schemas.enums import TemperatureUnit, WeightUnit
from ratecon.schemas.public import Temperature, Weight


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("$1,700.00", Decimal("1700.00")),
        ("USD 1850", Decimal("1850.00")),
        ("$0.50", Decimal("0.50")),
        (None, None),
        ("TBD", None),
    ],
)
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected


def test_parse_percent():
    assert parse_percent("10%") == Decimal("10.00")
    assert parse_percent("10.00") == Decimal("10.00")
    assert parse_percent("n/a") is None


def test_parse_numbers():
    assert parse_float("1,240 mi") == 1240.0
    assert parse_int("24 pallets") == 24
    assert parse_length_ft("53'") == 53.0
    assert parse_length_ft("53 ft") == 53.0
    assert parse_length_ft("53") is None


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Van 53", 53.0),
        ("Dry Van 53", 53.0),
        ("Van #53", 53.0),
        ("Van 53ft", 53.0),
        ("53' Reefer", 53.0),
        ("53 ft Flatbed", 53.0),
        ("Reefer", None),
        ("2024 Van", None),
        ("Van 2024", None),
        ("Reefer 34F", None),
        ("Reefer -10", None),
        ("Reefer 34°F", None),
        (None, None),
    ],
)
def test_parse_length_from_equipment_label(label, expected):
    assert parse_length_ft_from_label(label) == expected


def test_parse_weight_requires_a_unit():
    assert parse_weight("42,000 lbs") == Weight(value=42000.0, unit=WeightUnit.LB)
    assert parse_weight("19,000 kg") == Weight(value=19000.0, unit=WeightUnit.KG)
    assert parse_weight("42000") is None


def test_parse_temperature_requires_a_unit():
    assert parse_temperature("34F") == Temperature(value=34.0, unit=TemperatureUnit.F)
    assert parse_temperature("-10 C") == Temperature(value=-10.0, unit=TemperatureUnit.C)
    assert parse_temperature("34") is None


def test_parse_duration():
    assert parse_duration_minutes("2 hours") == 120
    assert parse_duration_minutes("120 min") == 120
    assert parse_duration_minutes("1.5 hrs") == 90
    assert parse_duration_minutes("soon") is None


def test_parse_identifiers():
    assert parse_mc_number("MC-123456") == "123456"
    assert parse_mc_number("MC 12A") is None
    assert parse_dot_number("DOT 1234567") == "1234567"
    assert parse_dot_number(None) is None
