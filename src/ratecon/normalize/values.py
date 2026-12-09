"""Parse individual extracted strings into typed values.

A missing or unparseable input always yields ``None``. In particular, a unit is
never inferred: weight, temperature, length and duration require an explicit
unit token. The one exception is a trailer length stated in the equipment
wording itself, such as ``Van 53``; ``parse_length_ft_from_label`` reads that
size, while ``parse_length_ft`` stays strict.
"""

import datetime as dt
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
_EQUIPMENT_NOUN = (
    r"(?:dry\s+van|van|reefer|flat\s*bed|step\s+deck|trailer|container|tanker|"
    r"box\s+truck|power\s+only)"
)
# A size never starts after a digit or a minus sign, and a temperature marker
# (``34F``, ``34°F``, ``34 C``) means the number is not a trailer size.
_TEMPERATURE_SUFFIX = r"(?!\s*(?:°|[FC](?![A-Za-z])))"
_TWO_DIGIT_SIZE = r"(?<![\d-])(?P<size>\d{2})(?!\d)" + _TEMPERATURE_SUFFIX
_SIZE_AFTER_NOUN = re.compile(rf"\b{_EQUIPMENT_NOUN}\b\s*[#:]?\s*{_TWO_DIGIT_SIZE}", re.IGNORECASE)
_SIZE_BEFORE_NOUN = re.compile(
    rf"{_TWO_DIGIT_SIZE}\s*(?:'|feet\b|foot\b|ft\b)?\s*{_EQUIPMENT_NOUN}\b",
    re.IGNORECASE,
)
_DURATION = re.compile(rf"(?P<value>{_NUMBER})\s*(?P<unit>[mhd][a-z]*)\b", re.IGNORECASE)
_MINUTES_PER = {"m": 1, "h": 60, "d": 1440}
_IDENTIFIER_SEPARATORS = re.compile(r"[#:.\s-]")
_DIGITS_1_TO_8 = re.compile(r"[0-9]{1,8}")

_WHITESPACE = re.compile(r"\s+")
_TRAILING_FCFS = re.compile(r"\s*FCFS\s*$", re.IGNORECASE)
_YEAR_DIRECTIVE = re.compile(r"%[Yy]")
# strptime defaults year-less dates to 1900, which rejects Feb 29 and warns.
_LEAP_SAFE_YEAR = 2000
_DATE_FORMATS = (
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%Y-%m-%d",
    "%m/%d/%y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%d %b %Y",
    "%m/%d",
    "%b %d",
    "%B %d",
)
_TIME_FORMATS = ("%H:%M", "%H%M", "%I:%M %p", "%I %p", "%I%p")
_DATETIME_FORMATS = (
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y %H%M",
    "%m/%d/%Y %I:%M %p",
    "%m/%d/%y %H:%M",
    "%m/%d %H:%M",
    "%m/%d %H%M",
    "%m/%d %I:%M %p",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d %H:%M",
    "%b %d, %Y %H:%M",
    "%b %d, %Y %I:%M %p",
    "%b %d %H:%M",
)
_TIMEZONES = {
    "EST": "America/New_York",
    "EDT": "America/New_York",
    "CST": "America/Chicago",
    "CDT": "America/Chicago",
    "MST": "America/Denver",
    "MDT": "America/Denver",
    "PST": "America/Los_Angeles",
    "PDT": "America/Los_Angeles",
}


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


def parse_length_ft_from_label(label: str | None) -> float | None:
    """Parse a two-digit trailer size stated next to an equipment noun.

    Equipment wording such as ``Van 53`` or ``53' Reefer`` states the trailer
    length in feet. The number must be exactly two digits and adjacent to the
    noun, so a four-digit year (``2024 Van``) never matches.
    """
    if label is None:
        return None
    match = _SIZE_AFTER_NOUN.search(label) or _SIZE_BEFORE_NOUN.search(label)
    if match is None:
        return None
    return float(match.group("size"))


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


def _clean_date_text(raw: str) -> str:
    """Collapse whitespace and drop a trailing ``FCFS`` appointment marker."""
    return _TRAILING_FCFS.sub("", _WHITESPACE.sub(" ", raw).strip()).strip()


def _inject_year(text: str, fmt: str, year: int) -> tuple[str, str]:
    """Return text and format with a leading year so strptime need not guess 1900."""
    if fmt.startswith("%m/"):
        return f"{year}/{text}", f"%Y/{fmt}"
    return f"{year} {text}", f"%Y {fmt}"


def _strptime(text: str, formats: tuple[str, ...], default_year: int | None) -> dt.datetime | None:
    """Return the first format matching *text*, substituting the year when absent."""
    for fmt in formats:
        substitute_year = (
            default_year
            if default_year is not None and _YEAR_DIRECTIVE.search(fmt) is None
            else None
        )
        parse_text, parse_fmt = (
            _inject_year(text, fmt, _LEAP_SAFE_YEAR) if substitute_year is not None else (text, fmt)
        )
        try:
            parsed = dt.datetime.strptime(parse_text, parse_fmt)
            if substitute_year is not None:
                parsed = parsed.replace(year=substitute_year)
        except ValueError:
            continue
        return parsed
    return None


def parse_date(raw: str | None, *, default_year: int) -> dt.date | None:
    """Parse a date, using *default_year* when the input has no year."""
    if raw is None:
        return None
    text = _clean_date_text(raw)
    if not text:
        return None
    parsed = _strptime(text, _DATE_FORMATS, default_year)
    return None if parsed is None else parsed.date()


def parse_time(raw: str | None) -> dt.time | None:
    """Parse a clock time in 24- or 12-hour notation."""
    if raw is None:
        return None
    text = _WHITESPACE.sub(" ", raw).strip()
    if not text:
        return None
    parsed = _strptime(text, _TIME_FORMATS, None)
    return None if parsed is None else parsed.time()


def parse_datetime(raw: str | None, *, default_year: int) -> dt.datetime | None:
    """Parse a date and time, falling back to a date-only value at midnight."""
    if raw is None:
        return None
    text = _clean_date_text(raw)
    if not text:
        return None
    parsed = _strptime(text, _DATETIME_FORMATS, default_year)
    if parsed is not None:
        return parsed
    date = parse_date(text, default_year=default_year)
    return None if date is None else dt.datetime.combine(date, dt.time.min)


def parse_timezone(raw: str | None) -> str | None:
    """Map a US timezone abbreviation to an IANA name, or None if unknown."""
    if raw is None:
        return None
    return _TIMEZONES.get(_WHITESPACE.sub(" ", raw).strip().upper())
