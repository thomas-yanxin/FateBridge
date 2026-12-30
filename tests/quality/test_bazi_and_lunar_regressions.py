"""Regression tests for BaZi, overseas lunar conversion, and Chinese zodiac boundaries."""

from __future__ import annotations

import fatebridge


def test_unknown_time_and_window_include_post_lichun_dayun_onset() -> None:
    point_after = fatebridge.run(
        "bazi_timing",
        {"birth_date": "2026-02-04", "birth_time": "04:02:08", "gender": "male"},
        include=["*"],
        format="json",
    )
    unknown = fatebridge.run(
        "bazi_timing",
        {"birth_date": "2026-02-04", "birth_time_unknown": True, "gender": "male"},
        include=["*"],
        format="json",
    )
    window = fatebridge.run(
        "bazi_timing",
        {
            "birth_date": "2026-02-04",
            "birth_time_window": ["04:01", "04:03"],
            "gender": "male",
        },
        include=["*"],
        format="json",
    )
    point_start = point_after["dayun"]["child_limit"]["start_at"]
    assert unknown["dayun"]["onset_window"]["latest_start_at"] >= point_start
    assert window["dayun"]["onset_window"]["latest_start_at"] >= point_start


def test_dst_fallback_equal_window_preserves_both_folds() -> None:
    res = fatebridge.run(
        "bazi_timing",
        {
            "birth_date": "1990-09-16",
            "gender": "male",
            "birth_time_window": ["01:30", "01:30"],
            "analysis_year": 1998,
            "analysis_month": 4,
            "analysis_day": 26,
        },
        include=["*"],
        format="json",
    )
    assert res["status"] == "partial"
    assert res["birth_time_window"]["candidate_count"] >= 2


def test_unknown_time_detects_last_minute_solar_day_pillar_crossing() -> None:
    res = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "2000-01-01",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 105.9,
            "gender": "male",
            "birth_time_unknown": True,
        },
        include=["*"],
        format="json",
    )
    assert res["four_pillars"]["day"] is None
    assert "day" in res["coverage"]["boundary_sensitive_pillars"]
    assert "day" not in res["coverage"]["known_pillars"]


def test_overseas_lunar_birth_round_trips_under_utc8() -> None:
    ny = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_date": "2024-01-01",
            "birth_time": "20:30",
            "birth_timezone": "America/New_York",
            "gender": "male",
        },
        include=["*"],
        format="json",
    )
    assert ny["person_info"]["birth_datetime"].startswith("2024年02月09日")
    assert ny["calendar_context"]["lunar_calendar"]["display"] == "正月初一"
    assert ny["four_pillars"]["day"]["stem"] == "癸"
    assert ny["four_pillars"]["day"]["branch"] == "卯"

    tyo = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_date": "2024-01-01",
            "birth_time": "00:30",
            "birth_timezone": "Asia/Tokyo",
            "gender": "male",
        },
        include=["*"],
        format="json",
    )
    assert tyo["person_info"]["birth_datetime"].startswith("2024年02月10日") or (
        tyo["calendar_context"]["lunar_calendar"]["display"] == "正月初一"
    )
    assert tyo["calendar_context"]["lunar_calendar"]["display"] == "正月初一"


def test_chinese_zodiac_overseas_cny_and_unknown_time_utc8() -> None:
    timed = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_date": "2024-02-09",
            "birth_time": "20:30",
            "birth_timezone": "America/New_York",
        },
        format="json",
    )
    assert timed["lunar_new_year"]["year_ganzhi"] == "甲辰"
    assert timed["boundary_conflict"] is False

    unknown = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_date": "2024-02-09",
            "birth_timezone": "America/New_York",
            "birth_time_unknown": True,
        },
        format="json",
    )
    assert unknown["status"] == "partial"
    assert unknown["coverage"]["lunar_new_year_resolved"] is False


def test_bazi_birth_chart_unknown_time_redacts_dayun_point_estimate() -> None:
    res = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "2000-02-29",
            "gender": "male",
            "birth_time_unknown": True,
        },
        include=["*"],
        format="json",
    )
    dayun = res["timing_overview"]["dayun"]
    assert dayun.get("child_limit") is None
    assert dayun.get("start_age_precise") is None


def test_bazi_timing_monthly_end_contains_exact_term_second() -> None:
    res = fatebridge.run(
        "bazi_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "gender": "male",
            "scope": "monthly",
            "window_start": "2026-02-04T04:02:07",
            "window_end": "2026-02-04T04:02:07",
        },
        include=["*"],
        format="json",
    )
    row = res["monthly_timeline"][0]
    assert row["pillar"] == "己丑"
    assert row["end"] > "2026-02-04T04:02:07+08:00"


def test_chinese_zodiac_validation_paths_and_contradictory_inputs() -> None:
    amb = fatebridge.run(
        "chinese_zodiac",
        {"birth_date": "1990-09-16", "birth_time": "01:30"},
        format="json",
    )
    assert amb["error_code"] == "validation_error"
    assert amb["issues"][0]["path"] == "birth_utc_offset"

    bad_off = fatebridge.run(
        "chinese_zodiac",
        {"birth_date": "2024-02-06", "birth_utc_offset": "bogus"},
        format="json",
    )
    assert bad_off["error_code"] == "validation_error"

    orphan_min = fatebridge.run(
        "chinese_zodiac",
        {"birth_date": "2024-02-06", "birth_minute": 59},
        format="json",
    )
    assert orphan_min["error_code"] == "validation_error"

    p2_conflict = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_date": "2024-02-06",
            "person2_birth_time": "06:30",
            "person2_birth_time_unknown": True,
        },
        format="json",
    )
    assert p2_conflict["error_code"] == "validation_error"
