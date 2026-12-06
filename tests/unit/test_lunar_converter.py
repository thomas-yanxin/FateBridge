"""Unit tests for deterministic Lunar-to-Solar conversion across 1900-2100."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from fatebridge.core.almanac import (
    LUNAR_SUPPORTED_SOLAR_END,
    LUNAR_SUPPORTED_SOLAR_START,
    LUNAR_YEAR_INFO_CORRECTIONS,
    fast_lunar_dict,
)
from fatebridge.core.contracts.calendar import LunarToSolarOutput
from fatebridge.core.lunar_converter import leap_month_for_lunar_year, lunar_to_solar
from fatebridge.core.requests.calendar import LunarToSolarRequest
from fatebridge.services.calendar_tools import calculate_lunar_to_solar
from fatebridge.utils.errors import ParameterError


def test_full_1900_to_2100_solar_lunar_solar_round_trip() -> None:
    """Every single civil day from 1900-01-01 to 2100-12-31 round-trips identically."""
    cur = LUNAR_SUPPORTED_SOLAR_START
    count = 0
    while cur <= LUNAR_SUPPORTED_SOLAR_END:
        lunar = fast_lunar_dict(cur)
        resolved = lunar_to_solar(
            lunar["year"],
            lunar["month"],
            lunar["day"],
            is_leap_month=lunar["is_leap_month"],
        )
        assert resolved["status"] == "complete"
        assert resolved["leap_month_ambiguous"] is False
        assert resolved["solar_date"] == cur.isoformat()
        assert resolved["solar_year"] == cur.year
        assert resolved["solar_month"] == cur.month
        assert resolved["solar_day"] == cur.day
        assert len(resolved["candidates"]) == 1
        count += 1
        cur += timedelta(days=1)
    assert count == 73414


def test_leap_month_ambiguity_and_explicit_disambiguation() -> None:
    """When is_leap_month=None and a matching leap month exists, return status='partial' with both candidates."""
    # 2023 has leap month 2 (闰二月)
    partial = calculate_lunar_to_solar(lunar_year=2023, lunar_month=2, lunar_day=15)
    assert partial["status"] == "partial"
    assert partial["leap_month_ambiguous"] is True
    assert partial["solar_date"] is None
    assert partial["solar_year"] is None
    assert partial["solar_month"] is None
    assert partial["solar_day"] is None
    assert len(partial["candidates"]) == 2
    reg, leap = partial["candidates"]
    assert reg["is_leap_month"] is False
    assert leap["is_leap_month"] is True
    assert reg["solar_date"] == "2023-03-06"
    assert leap["solar_date"] == "2023-04-05"
    assert reg["lunar_display"] == "二月十五"
    assert leap["lunar_display"] == "闰二月十五"

    LunarToSolarOutput.model_validate(partial, context={"full_result": True})

    res_reg = calculate_lunar_to_solar(
        lunar_year=2023, lunar_month=2, lunar_day=15, is_leap_month=False
    )
    assert res_reg["status"] == "complete"
    assert res_reg["leap_month_ambiguous"] is False
    assert res_reg["solar_date"] == "2023-03-06"
    assert len(res_reg["candidates"]) == 1

    res_leap = calculate_lunar_to_solar(
        lunar_year=2023, lunar_month=2, lunar_day=15, is_leap_month=True
    )
    assert res_leap["status"] == "complete"
    assert res_leap["leap_month_ambiguous"] is False
    assert res_leap["solar_date"] == "2023-04-05"
    assert len(res_leap["candidates"]) == 1
    LunarToSolarOutput.model_validate(res_leap, context={"full_result": True})


def test_leap_month_day_30_unique_when_only_one_month_has_30_days() -> None:
    """If regular month has 30 days and leap month has 29 (or vice versa), day=30 resolves uniquely."""
    # Find a year where regular and leap month lengths differ
    found = False
    for year in range(1900, 2100):
        lm = leap_month_for_lunar_year(year)
        if lm is None:
            continue
        reg_30 = True
        try:
            lunar_to_solar(year, lm, 30, is_leap_month=False)
        except ParameterError:
            reg_30 = False
        leap_30 = True
        try:
            lunar_to_solar(year, lm, 30, is_leap_month=True)
        except ParameterError:
            leap_30 = False
        if reg_30 != leap_30:
            res = lunar_to_solar(year, lm, 30, is_leap_month=None)
            assert res["status"] == "complete"
            assert res["leap_month_ambiguous"] is False
            assert len(res["candidates"]) == 1
            assert res["candidates"][0]["is_leap_month"] is leap_30
            found = True
            break
    assert found


def test_corrected_years_1933_1954_1978() -> None:
    """Explicitly check corrected lunar years 1933, 1954, 1978."""
    assert set(LUNAR_YEAR_INFO_CORRECTIONS) == {1933, 1954, 1978}
    # 1933 has leap month 5
    res_1933 = lunar_to_solar(1933, 5, 10, is_leap_month=None)
    assert res_1933["status"] == "partial"
    assert res_1933["leap_month_ambiguous"] is True
    assert [c["solar_date"] for c in res_1933["candidates"]] == [
        "1933-06-02",
        "1933-07-02",
    ]
    for c in res_1933["candidates"]:
        back = fast_lunar_dict(date.fromisoformat(c["solar_date"]))
        assert (back["year"], back["month"], back["day"], back["is_leap_month"]) == (
            1933,
            5,
            10,
            c["is_leap_month"],
        )

    # 1954 and 1978 have no leap month (corrections adjust 29/30 month lengths)
    for year in (1954, 1978):
        assert leap_month_for_lunar_year(year) is None
        res_ny = lunar_to_solar(year, 1, 1)
        assert res_ny["status"] == "complete"
        back = fast_lunar_dict(date.fromisoformat(res_ny["solar_date"] or ""))
        assert (back["year"], back["month"], back["day"], back["is_leap_month"]) == (
            year,
            1,
            1,
            False,
        )


def test_boundary_segments_pmo_1900_hko_2100_and_timezone_advisory() -> None:
    """Verify PMO 1900 prefix, HKO 2100 supplement, and 1900-1949 Shanghai timezone advisory."""
    r1899_start = lunar_to_solar(1899, 12, 1, is_leap_month=False)
    assert r1899_start["solar_date"] == "1900-01-01"
    assert (
        r1899_start["candidates"][0]["conversion_source"]["method_id"]
        == "pmo_1900_january_prefix_v1"
    )
    r1899_end = lunar_to_solar(1899, 12, 30)
    assert r1899_end["solar_date"] == "1900-01-30"

    r2100_start = lunar_to_solar(2100, 1, 1)
    assert r2100_start["solar_date"] == "2100-02-09"
    assert (
        r2100_start["candidates"][0]["conversion_source"]["method_id"]
        == "hko_2100_month_starts_v1"
    )
    r2100_end = lunar_to_solar(2100, 12, 1)
    assert r2100_end["solar_date"] == "2100-12-31"

    # 1940-06-15 in Asia/Shanghai triggers historical DST UTC+9 advisory
    r1940 = lunar_to_solar(1940, 5, 10, timezone="Asia/Shanghai")
    assert r1940["solar_date"] == "1940-06-15"
    assert (
        r1940["candidates"][0]["timezone_advisory"]["code"]
        == "historical_timezone_ambiguous"
    )


def test_error_handling_and_request_validation() -> None:
    """Verify invalid leap months, invalid day lengths, out-of-range dates, and request checks."""
    with pytest.raises(ParameterError) as err_leap:
        lunar_to_solar(2023, 3, 1, is_leap_month=True)
    assert err_leap.value.issues[0]["code"] == "invalid_lunar_leap_month"

    # 2023 regular month 1 has 29 days (or find exact 29-day month)
    # 2023-01-22 is lunar 2023-01-01, 2023-02-20 is lunar 2023-02-01 (29 days in month 1!)
    with pytest.raises(ParameterError) as err_day:
        lunar_to_solar(2023, 1, 30, is_leap_month=False)
    assert err_day.value.issues[0]["code"] == "invalid_lunar_day"

    with pytest.raises(ParameterError) as err_1899:
        lunar_to_solar(1899, 11, 1)
    assert err_1899.value.issues[0]["code"] == "out_of_supported_range"

    with pytest.raises(ParameterError) as err_2100:
        lunar_to_solar(2100, 12, 2)
    assert err_2100.value.issues[0]["code"] == "out_of_supported_range"

    with pytest.raises(ParameterError) as err_tz:
        lunar_to_solar(2023, 1, 1, timezone="Invalid/Zone")
    assert err_tz.value.issues[0]["code"] == "invalid_timezone"

    req = LunarToSolarRequest(lunar_year=2023, lunar_month=2, lunar_day=15)
    assert req.is_leap_month is None
    assert req.timezone == "Asia/Shanghai"

    with pytest.raises(ValidationError):
        LunarToSolarRequest(lunar_year=1898, lunar_month=12, lunar_day=1)

    with pytest.raises(ValidationError):
        LunarToSolarRequest(
            lunar_year=2023, lunar_month=2, lunar_day=15, is_leap_month=1  # type: ignore[arg-type]
        )
