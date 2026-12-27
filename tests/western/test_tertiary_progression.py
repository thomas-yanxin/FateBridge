"""Behavior tests for tertiary progressions (day-for-a-lunar-month)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fractions import Fraction

import pytest

import fatebridge
from fatebridge.core.astro.time_scales import TERTIARY_MONTH_KEYS
from fatebridge.core.predictive._common import build_predictive_birth_info
from fatebridge.core.predictive.progressions import calculate_tertiary_progression_clock
from fatebridge.utils.errors import ParameterError

_BASE_BIRTH = {
    "name": "张三",
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "北京",
    "birth_longitude": 116.4074,
    "birth_latitude": 39.9042,
}


@pytest.mark.parametrize(
    ("month_basis", "key_fraction"),
    list(TERTIARY_MONTH_KEYS.items()),
)
def test_tertiary_progression_clock_advances_exactly_one_day_per_month(
    month_basis: str,
    key_fraction: Fraction,
) -> None:
    birth_info = build_predictive_birth_info(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_second=0,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4074,
        birth_latitude=39.9042,
        name="张三",
    )
    birth_utc = birth_info.utc_calendar.as_datetime()
    assert birth_utc is not None
    target_months = 30
    elapsed_days = key_fraction * target_months
    elapsed_us = round(elapsed_days * 86_400_000_000)
    analysis_dt = birth_utc + timedelta(microseconds=elapsed_us)

    prog_utc, opts = calculate_tertiary_progression_clock(
        birth_info,
        analysis_datetime=analysis_dt,
        month_basis=month_basis,  # type: ignore[arg-type]
    )
    expected_utc = birth_utc + timedelta(days=target_months)
    assert prog_utc.as_datetime() == expected_utc
    assert opts["method"] == "direct_tertiary_progression"
    assert opts["month_key_numerator"] == key_fraction.numerator
    assert opts["month_key_denominator"] == key_fraction.denominator


def test_western_progression_tertiary_quotidian_vs_naibod_and_month_basis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    common = {
        **_BASE_BIRTH,
        "technique": "tertiary_progression",
        "analysis_year": 2026,
        "analysis_month": 6,
        "analysis_day": 15,
        "analysis_hour": 12,
        "analysis_minute": 0,
    }
    quotidian = fatebridge.run(
        "western_progression",
        {**common, "tertiary_house_method": "quotidian_at_progressed_utc"},
        include=["audit"],
    )
    naibod = fatebridge.run(
        "western_progression",
        {**common, "tertiary_house_method": "naibod_in_ra"},
        include=["audit"],
    )
    synodic = fatebridge.run(
        "western_progression",
        {
            **common,
            "tertiary_month_basis": "synodic_month",
            "tertiary_house_method": "quotidian_at_progressed_utc",
        },
        include=["audit"],
    )

    assert quotidian["analysis_type"] == "西占三限盘"
    assert (
        quotidian["calculation_options"]["house_method"]
        == "quotidian_at_progressed_utc"
    )
    assert naibod["calculation_options"]["house_method"] == "naibod_in_ra"
    assert quotidian["progressed_datetime"] == naibod["progressed_datetime"]
    assert quotidian["moon"]["longitude"] == pytest.approx(
        naibod["moon"]["longitude"], abs=1e-6
    )
    assert quotidian["ascendant"]["longitude"] != pytest.approx(
        naibod["ascendant"]["longitude"], abs=1e-3
    )
    assert len(quotidian["houses"]) == 12
    assert len(naibod["houses"]) == 12

    # Synodic month is longer (~29.53d vs ~27.32d), so progressed date is earlier.
    dt_trop = datetime.fromisoformat(quotidian["progressed_datetime"])
    dt_syn = datetime.fromisoformat(synodic["progressed_datetime"])
    assert dt_syn.astimezone(timezone.utc) < dt_trop.astimezone(timezone.utc)
    assert (
        synodic["calculation_options"]["month_basis"]
        == "fixed_29_530588853_nominal_days"
    )


def test_western_timing_includes_tertiary_when_requested_and_guards_modes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    out = fatebridge.run(
        "western_timing",
        {
            **_BASE_BIRTH,
            "techniques": ["tertiary_progression"],
            "tertiary_month_basis": "sidereal_month",
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
        },
        include=["audit"],
    )
    tp = out["directions"]["tertiary_progression"]
    assert tp["calculation_options"]["month_basis"] == "fixed_27_321661_nominal_days"
    assert tp["moon"]["longitude"] is not None

    # Default western_timing omits tertiary_progression to preserve default size budget.
    default_wt = fatebridge.run(
        "western_timing",
        {
            **_BASE_BIRTH,
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
        },
    )
    assert "tertiary_progression" not in (default_wt.get("directions") or {})
    assert "tertiary_progression" in default_wt["run_metadata"]["omitted_views"]

    # Mode guards reject tertiary options on secondary_progression and windows on tertiary_progression.
    bad_sec = fatebridge.run(
        "western_progression",
        {
            **_BASE_BIRTH,
            "technique": "secondary_progression",
            "tertiary_month_basis": "synodic_month",
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
        },
    )
    assert bad_sec["error_code"] == "validation_error"
    assert bad_sec["issues"][0]["code"] == "invalid_mode_parameters"

    bad_win = fatebridge.run(
        "western_progression",
        {
            **_BASE_BIRTH,
            "technique": "tertiary_progression",
            "window_start": "2026-01-01",
            "window_end": "2026-12-31",
        },
    )
    assert bad_win["error_code"] == "validation_error"
    assert bad_win["issues"][0]["code"] == "invalid_mode_parameters"
