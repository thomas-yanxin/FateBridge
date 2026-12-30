"""Behavioral regressions from the 16-domain consumer audit."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest

import fatebridge
from fatebridge.core import ephemeris_runtime
from fatebridge.core.ephemeris_runtime import default_ephe_dir


def test_default_ephe_dir_appends_repo_ephe_without_shadowing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo_ephe = tmp_path / "ephe"
    repo_ephe.mkdir()
    (repo_ephe / "sepl_12.se1").write_bytes(b"SWdata")
    user_dir = tmp_path / "user_ephe"
    monkeypatch.delenv("SE_EPHE_PATH", raising=False)
    monkeypatch.delenv("FATEBRIDGE_HOME", raising=False)
    monkeypatch.setattr(ephemeris_runtime, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(
        ephemeris_runtime, "verified_user_ephemeris_dir", lambda: str(user_dir)
    )
    monkeypatch.setattr(
        ephemeris_runtime, "ephemeris_search_path_fits", lambda _p: True
    )
    assert default_ephe_dir() == f"{user_dir}{os.pathsep}{repo_ephe}"


def test_bazi_unknown_time_dst_omitted_longitude_flags_day_boundary() -> None:
    res = fatebridge.run(
        "bazi_birth_chart",
        {
            "gender": "male",
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
            "birth_timezone": "Asia/Shanghai",
            "use_true_solar_time": True,
            "zi_hour_policy": "night_zi_same_day_next_hour_stem",
        },
        format="json",
    )
    assert res["status"] == "partial"
    assert res["four_pillars"]["day"] is None
    assert "day_pillar" in res["unavailable_fields"]


def test_ziwei_timing_discloses_lichun_cny_doujun_mismatch() -> None:
    res = fatebridge.run(
        "ziwei_timing",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "gender": "male",
            "use_true_solar_time": False,
            "year_boundary_policy": "lichun",
            "horoscope_divide": "normal",
            "analysis_year": 2026,
            "analysis_month": 2,
            "analysis_day": 10,
            "analysis_hour": 12,
        },
        include=["*"],
        format="json",
    )
    basis = res["scopes"]["monthly"]["flowing_star_basis"]
    assert res["doujun_branch"] == "申"
    assert basis["monthly_doujun_branch"] == "未"
    assert basis["year_boundary_mismatch"] is True


def test_taiyi_minute_accumulation_starts_at_one_after_solstice() -> None:
    res = fatebridge.run(
        "taiyi",
        {
            "calculation_mode": "minute",
            "analysis_year": 2025,
            "analysis_month": 12,
            "analysis_day": 21,
            "analysis_hour": 23,
            "analysis_minute": 4,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_longitude": 116.4074,
            "use_true_solar_time": True,
        },
        format="json",
    )
    assert res["core_board"]["accumulation"] == 1
    assert res["core_board"]["kook_number"] == 1


def test_guolao_sidereal_keeps_tropical_seasonal_sun_palace_basis() -> None:
    res = fatebridge.run(
        "guolao_chart",
        {
            "birth_year": 1990,
            "birth_month": 1,
            "birth_day": 10,
            "birth_hour": 12,
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4074,
            "birth_latitude": 39.9042,
            "zodiac_type": "sidereal",
        },
        include=["*"],
        format="json",
    )
    assert (
        res["life_palace"]["sun_palace_basis"] == "tropical_seasonal_30_degree_palaces"
    )
    assert res["validation"]["limitations"]


def test_lunar_calendar_time_warns_when_utc8_crosses_local_day() -> None:
    res = fatebridge.run(
        "lunar_calendar_time",
        {
            "analysis_year": 2026,
            "analysis_month": 2,
            "analysis_day": 16,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "America/New_York",
            "use_true_solar_time": False,
        },
        format="json",
    )
    assert res["lunar_date_basis"] == "civil_utc8_gb_t_33661_2017"
    assert res["warnings"]


def test_vimshottari_dasha_polar_ascendant_unresolved_is_partial() -> None:
    res = fatebridge.run(
        "vimshottari_dasha",
        {
            "birth_year": 2000,
            "birth_month": 6,
            "birth_day": 21,
            "birth_hour": 0,
            "birth_minute": 0,
            "birth_timezone": "UTC",
            "birth_longitude": 0.0,
            "birth_latitude": 90.0,
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 22,
        },
        include=["chara", "ashtottari"],
        format="json",
    )
    assert res["status"] == "partial"
    assert res["chara"] is None
    assert "chara" in res["unavailable_fields"]
    assert res["coverage"]["mode"] == "polar_ascendant_unresolved"


def test_firdaria_calendar_anniversary_honors_explicit_utc_offset() -> None:
    base = {
        "technique": "firdaria",
        "birth_year": 2024,
        "birth_month": 11,
        "birth_day": 3,
        "birth_hour": 1,
        "birth_minute": 30,
        "birth_timezone": "America/New_York",
        "birth_longitude": -74.006,
        "birth_latitude": 40.7128,
        "analysis_year": 2026,
        "analysis_month": 12,
        "analysis_day": 1,
        "firdaria_year_basis": "calendar_anniversary",
    }
    ok = fatebridge.run(
        "hellenistic_timing", {**base, "birth_utc_offset": "-04:00"}, format="json"
    )
    assert "error" not in ok
    bad = fatebridge.run("hellenistic_timing", base, format="json")
    assert bad["error_code"] == "validation_error"


@pytest.mark.local_data
def test_human_design_require_data_files_fails_loud_in_cycle_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_ephe = Path.home() / ".fatebridge" / "ephe"
    if (
        not (user_ephe / "sepl_18.se1").is_file()
        or (user_ephe / "sepl_24.se1").is_file()
    ):
        pytest.skip("requires minimal 3-file ~/.fatebridge/ephe fixture")
    monkeypatch.setenv("SE_EPHE_PATH", str(user_ephe))
    res = fatebridge.run(
        "human_design",
        {
            "birth_year": 2399,
            "birth_month": 12,
            "birth_day": 31,
            "birth_hour": 12,
            "birth_timezone": "UTC",
            "cycle_reference_datetime": "2450-01-01T00:00:00Z",
            "ephemeris_policy": "require_data_files",
        },
        format="json",
    )
    assert res["error_code"] == "ephemeris_source_inconsistent"
    assert res["status_code"] == 503


def test_sky_calendar_lunation_refines_apparent_syzygy_and_window_bounds() -> None:
    sc = fatebridge.run(
        "sky_calendar",
        {
            "start_date": "2026-03-02",
            "end_date": "2026-03-04",
            "event_types": ["lunation"],
        },
        format="json",
    )
    fm = next(e for e in sc["events"] if e.get("phase") == "full_moon")
    ts = datetime.fromisoformat(fm["at_utc"].replace("Z", "+00:00"))
    target = datetime.fromisoformat("2026-03-03T11:37:54+00:00")
    assert abs((ts - target).total_seconds()) <= 2.0

    tl = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_timezone": "Asia/Shanghai",
            "window_start": "2020-01-01",
            "window_end": "2030-01-07",
        },
        format="json",
    )
    assert tl["error_code"] == "validation_error"


def test_rectification_rejects_pre_birth_event_and_compare_insufficient_items() -> None:
    rt = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_timezone": "Asia/Shanghai",
            "traditions": ["bazi"],
            "life_events": [{"date": "1985-01-01", "label": "pre-birth"}],
        },
        format="json",
    )
    assert rt["error_code"] == "validation_error"

    pc = fatebridge.run(
        "psychometrics_compare",
        {
            "scale": "ipip_big_five",
            "person1_answers": {"1": 3},
            "person2_answers": {"1": 3},
        },
        format="json",
    )
    assert pc["status"] == "insufficient_items"


def test_fengshui_accepts_chinese_mountain_characters() -> None:
    fs = fatebridge.run(
        "fengshui_school_analysis",
        {
            "school": "jinsuo",
            "features": [
                {
                    "object_id": "h",
                    "mountain": "午",
                    "classification": "sand",
                    "classification_basis": "user_confirmed",
                }
            ],
        },
        format="json",
    )
    assert "error" not in fs
