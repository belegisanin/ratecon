"""Parse individual extracted strings into typed values.

A missing or unparseable input always yields ``None``. In particular, a unit is
never inferred: weight, temperature, length and duration require an explicit
unit token.
"""

import re
from decimal import Decimal

from ratecon.schemas.enums import TemperatureUnit, WeightUnit
from ratecon.schemas.public import Temperature, Weight

_CENTS = Decimal("0.01")
_NUMBER = r"-?\d[\d,]*(?:\.\d+)?"
_MONEY_NOISE = re.compile(r"\$|usd|\s", re.IGNORECASE)
_PERCENT_NOISE = re.compile(r"[%\s]")
_WEIGHT = re.compile(
    rf"(?P<value>{_NUMBER})\s*(?P<unit>lbs?|pounds?|kgs?|kilograms?)\b",
    re.IGNORECASE,
)
_TEMPERATURE = re.compile(
    rf"(?P<value>{_NUMBER})\s*(?:°\s*)?(?P<unit>[fc])\b",
    re.IGNORECASE,
)
_LENGTH = re.compile(rf"(?P<value>{_NUMBER})\s*(?:'|feet\b|foot\b|ft\b)", re.IGNORECASE)
_DURATION = re.compile(rf"(?P<value>{_NUMBER})\s*(?P<unit>[mhd][a-z]*)\b", re.IGNORECASE)
_MINUTES_PER = {"m": 1, "h": 60, "d": 1440}
_IDENTIFIER_SEPARATORS = re.compile(r"[#:.\s-]")
_DIGITS_1_TO_8 = re.compile(r"[0-9]{1,8}")


def _first_decimal(raw: str) -> Decimal | None:
    """Return the first number in *raw* as a Decimal, or None if there is none."""
    match = re.search(_NUMBER, raw)
    if match is None:
        return None
    return Decimal(match.group().replace(",", ""))


def parse_money(raw: str | None) -> Decimal | None:
    """Parse a currency amount, quantized to cents."""
    if raw is None:
        return None
    value = _first_decimal(_MONEY_NOISE.sub("", raw))
    if value is None:
        return None
    return value.quantize(_CENTS)


def parse_percent(raw: str | None) -> Decimal | None:
    """Parse a percentage such as ``"10%"`` or ``"10.00"``."""
    if raw is None:
        return None
    value = _first_decimal(_PERCENT_NOISE.sub("", raw))
    if value is None:
        return None
    return value.quantize(_CENTS)


def parse_float(raw: str | None) -> float | None:
    """Return the first number in *raw* as a float."""
    if raw is None:
        return None
    value = _first_decimal(raw)
    return None if value is None else float(value)


def parse_int(raw: str | None) -> int | None:
    """Return the first number in *raw* as an int (truncated toward zero)."""
    if raw is None:
        return None
    value = _first_decimal(raw)
    return None if value is None else int(value)


def parse_weight(raw: str | None) -> Weight | None:
    """Parse a weight with an explicit pound or kilogram unit."""
    if raw is None:
        return None
    match = _WEIGHT.search(raw)
    if match is None:
        return None
    token = match.group("unit").lower()
    unit = WeightUnit.LB if token.startswith(("lb", "pound")) else WeightUnit.KG
    return Weight(value=float(match.group("value").replace(",", "")), unit=unit)


def parse_temperature(raw: str | None) -> Temperature | None:
    """Parse a temperature with an explicit Fahrenheit or Celsius unit."""
    if raw is None:
        return None
    match = _TEMPERATURE.search(raw)
    if match is None:
        return None
    return Temperature(
        value=float(match.group("value").replace(",", "")),
        unit=TemperatureUnit(match.group("unit").upper()),
    )


def parse_length_ft(raw: str | None) -> float | None:
    """Parse a length in feet, requiring ``'``, ``ft``, ``feet`` or ``foot``."""
    if raw is None:
        return None
    match = _LENGTH.search(raw)
    if match is None:
        return None
    return float(match.group("value").replace(",", ""))


def parse_duration_minutes(raw: str | None) -> int | None:
    """Parse a duration with an explicit minute, hour or day unit, rounded."""
    if raw is None:
        return None
    match = _DURATION.search(raw)
    if match is None:
        return None
    multiplier = _MINUTES_PER[match.group("unit")[0].lower()]
    return round(float(match.group("value").replace(",", "")) * multiplier)


def _parse_identifier(raw: str | None, prefix: str) -> str | None:
    if raw is None:
        return None
    text = re.sub(re.escape(prefix), "", raw, flags=re.IGNORECASE)
    text = _IDENTIFIER_SEPARATORS.sub("", text)
    return text if _DIGITS_1_TO_8.fullmatch(text) else None


def parse_mc_number(raw: str | None) -> str | None:
    """Return the 1-8 digit MC number without its prefix."""
    return _parse_identifier(raw, "MC")


def parse_dot_number(raw: str | None) -> str | None:
    """Return the 1-8 digit DOT number without its prefix."""
    return _parse_identifier(raw, "DOT")
