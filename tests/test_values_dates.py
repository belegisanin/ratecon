import datetime as dt

from ratecon.normalize.values import parse_date, parse_datetime, parse_time, parse_timezone


def test_date_without_year_uses_default_year():
    assert parse_date("11/24", default_year=2026) == dt.date(2026, 11, 24)


def test_date_with_year_ignores_default_year():
    assert parse_date("11/24/2026", default_year=2020) == dt.date(2026, 11, 24)
    assert parse_date("2026-11-24", default_year=2020) == dt.date(2026, 11, 24)
    assert parse_date("Nov 24, 2026", default_year=2020) == dt.date(2026, 11, 24)


def test_unparseable_date_is_none():
    assert parse_date("ASAP", default_year=2026) is None
    assert parse_date("13/45", default_year=2026) is None


def test_times():
    assert parse_time("0800") == dt.time(8, 0)
    assert parse_time("8:00 AM") == dt.time(8, 0)
    assert parse_time("14:05") == dt.time(14, 5)


def test_datetime_without_year():
    assert parse_datetime("11/24 0800", default_year=2026) == dt.datetime(2026, 11, 24, 8, 0)


def test_datetime_with_year():
    assert parse_datetime("11/20/2026 14:05", default_year=2020) == dt.datetime(2026, 11, 20, 14, 5)


def test_timezone_abbreviations():
    assert parse_timezone("CST") == "America/Chicago"
    assert parse_timezone("PDT") == "America/Los_Angeles"
    assert parse_timezone("CT") is None
    assert parse_timezone(None) is None
