"""Behavior regression tests for domain accuracy, DST, and boundary fixes."""

from __future__ import annotations

import pytest

import fatebridge
from fatebridge.core.solar_time import calculate_solar_time_adjustment
from fatebridge.utils.errors import LocalClockError, ParameterError


def test_antimeridian_true_solar_time_preserves_calendar_day() -> None:
    adj = calculate_solar_time_adjustment(
        __import__("datetime").datetime(2024, 6, 15, 12, 0, 0),
        "Pacific/Apia",
        -171.75,
    )
    assert pytest.approx(adj["longitude_correction_minutes"], abs=1e-6) == -27.0

    chart = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 2024,
            "birth_month": 6,
            "birth_day": 15,
            "birth_hour": 12,
            "birth_minute": 0,
            "birth_timezone": "Pacific/Apia",
            "birth_longitude": -171.75,
            "use_true_solar_time": True,
            "gender": "male",
        },
    )
    assert "error" not in chart
    assert chart["person_info"]["normalized_birth_datetime"].startswith(
        "2024年06月15日"
    )
    day_p = chart["four_pillars"]["day"]
    assert f"{day_p['stem']}{day_p['branch']}" == "庚戌"

    # Intentional foreign timezone + longitude still applies full delta
    ny_sh = calculate_solar_time_adjustment(
        __import__("datetime").datetime(2024, 6, 15, 12, 0, 0),
        "Asia/Shanghai",
        -74.0,
    )
    assert ny_sh["longitude_correction_minutes"] < -700.0


def test_date_window_search_domain_boundaries_and_dst() -> None:
    # 4a: south_node works directly in western filter
    sn = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2024-05-01",
            "end_date": "2024-05-02",
            "western": {"planet_in_sign": {"south_node": ["libra"]}},
        },
    )
    assert "error" not in sn
    assert sn["returned_count"] >= 1

    # 4b: 23:00 hour granularity aligns day_pillar with hour_pillar (丙寅 戊子)
    late_zi = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2024-05-01",
            "end_date": "2024-05-01",
            "granularity": "hour",
            "almanac": {"hour_branch_in": ["zi"]},
        },
    )
    row_23 = next(
        r
        for r in late_zi["matches"]
        if r["datetime_local"].startswith("2024-05-01T23:")
    )
    assert row_23["almanac"]["day_pillar"] == "丙寅"
    assert row_23["almanac"]["hour_pillar"] == "戊子"

    # 4c: solar-term day evaluates month_branch/jianchu at reference_clock & slot_clock
    day_20 = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2024-02-04",
            "end_date": "2024-02-04",
            "granularity": "day",
            "reference_clock": "20:00:00",
            "almanac": {"day_branch_in": ["xu"]},
        },
    )
    assert day_20["matches"][0]["almanac"]["month_branch"] == "寅"
    assert day_20["matches"][0]["almanac"]["jianchu"] == "cheng"

    hour_yin = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2024-02-04",
            "end_date": "2024-02-04",
            "granularity": "hour",
            "almanac": {"month_branch_in": ["yin"]},
        },
    )
    assert hour_yin["returned_count"] == 7

    # 4d: DST spring-forward skips nonexistent 02:00 without duplicating 03:00
    dst_gap = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2024-03-10",
            "end_date": "2024-03-10",
            "timezone": "America/New_York",
            "granularity": "hour",
            "western": {"planet_in_sign": {"sun": ["pisces"]}},
        },
    )
    dts = [row["datetime_local"] for row in dst_gap["matches"]]
    assert len(dts) == 23
    assert len(set(dts)) == 23

    # 4d: bool rejected for lunar_month
    bool_err = fatebridge.run(
        "date_window_search",
        {
            "start_date": "2024-05-01",
            "end_date": "2024-05-02",
            "almanac": {"lunar_month": True},
        },
    )
    assert "error" in bool_err


def test_cross_tradition_timeline_firdaria_ziwei_prebirth_and_dst_window() -> None:
    win_tl = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_year": 1990,
            "birth_month": 6,
            "birth_day": 15,
            "birth_time_window": ["09:45", "10:15"],
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "birth_latitude": 39.9,
            "window_start": "2025-01-01",
            "window_end": "2026-12-31",
            "traditions": ["western"],
        },
    )
    kinds = {ev["event_kind"] for ev in win_tl["events"]}
    assert "firdaria_major" in kinds
    assert "firdaria_sub" in kinds

    prebirth_zw = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_year": 2000,
            "birth_month": 6,
            "birth_day": 15,
            "birth_hour": 10,
            "gender": "male",
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 116.4,
            "birth_latitude": 39.9,
            "window_start": "1995-01-01",
            "window_end": "1996-12-31",
            "traditions": ["ziwei"],
        },
    )
    assert "error" not in prebirth_zw
    assert prebirth_zw["unavailable_traditions"][0]["reason"] == "window_precedes_birth"

    dst_sydney = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_year": 2024,
            "birth_month": 4,
            "birth_day": 7,
            "birth_time_window": ["02:10", "02:15"],
            "gender": "male",
            "birth_timezone": "Australia/Sydney",
            "birth_longitude": 151.21,
            "birth_latitude": -33.87,
            "window_start": "2025-01-01",
            "window_end": "2026-12-31",
            "traditions": ["western"],
        },
    )
    assert "error" not in dst_sydney


def test_bazi_timing_unknown_gender_with_window() -> None:
    for scope in ("yearly", "monthly", "daily", "comprehensive"):
        res = fatebridge.run(
            "bazi_timing",
            {
                "birth_year": 1990,
                "birth_month": 6,
                "birth_day": 15,
                "birth_time_window": ["08:00", "12:00"],
                "gender": "unknown",
                "birth_timezone": "Asia/Shanghai",
                "scope": scope,
                "analysis_year": 2025,
            },
        )
        assert "error" not in res, (scope, res)


def test_vedic_compatibility_dst_noon_and_ambiguous_pada() -> None:
    dst_res = fatebridge.run(
        "vedic_compatibility",
        {
            "person1_birth_year": 2024,
            "person1_birth_month": 11,
            "person1_birth_day": 3,
            "person1_birth_time_window": ["00:30", "01:30"],
            "person1_birth_utc_offset": "-04:00",
            "person1_birth_timezone": "America/New_York",
            "person1_gender": "male",
            "person2_birth_year": 1995,
            "person2_birth_month": 1,
            "person2_birth_day": 15,
            "person2_birth_hour": 12,
            "person2_birth_timezone": "Asia/Kolkata",
            "person2_gender": "female",
        },
    )
    assert "error" not in dst_res

    pada_res = fatebridge.run(
        "vedic_compatibility",
        {
            "person1_birth_year": 2024,
            "person1_birth_month": 5,
            "person1_birth_day": 1,
            "person1_birth_time_window": ["02:00", "10:00"],
            "person1_birth_timezone": "UTC",
            "person1_gender": "male",
            "person2_birth_year": 2024,
            "person2_birth_month": 5,
            "person2_birth_day": 1,
            "person2_birth_time_window": ["08:00", "14:00"],
            "person2_birth_timezone": "UTC",
            "person2_gender": "female",
        },
    )
    assert pada_res["status"] == "partial"
    assert len(pada_res["candidates"]) >= 2
    cancelled_flags = {
        "nadi_dosha_cancelled_same_nakshatra_different_pada"
        in c["parihara_cancellations"]
        for c in pada_res["candidates"]
    }
    assert cancelled_flags == {False, True}


def test_rectification_dst_and_polar_latitudes() -> None:
    fall_back = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_year": 2024,
            "birth_month": 11,
            "birth_day": 3,
            "birth_timezone": "America/New_York",
            "birth_longitude": -74.0,
            "birth_latitude": 40.71,
            "birth_time_window": ["00:30", "02:30"],
            "traditions": ["bazi", "vedic", "ziwei"],
        },
    )
    assert "error" not in fall_back

    spring_gap = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_year": 2024,
            "birth_month": 3,
            "birth_day": 10,
            "birth_timezone": "America/New_York",
            "birth_longitude": -74.0,
            "birth_latitude": 40.71,
            "start_hour": 0,
            "end_hour": 4,
            "traditions": ["bazi"],
            "use_true_solar_time": False,
        },
        include=["candidates"],
    )
    chou = next(c for c in spring_gap["candidates"] if c["slot_id"] == "02:00")
    yin = next(c for c in spring_gap["candidates"] if c["slot_id"] == "04:00")
    assert chou["bazi"]["hour_pillar"] != yin["bazi"]["hour_pillar"]

    tromso = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_year": 1990,
            "birth_month": 6,
            "birth_day": 15,
            "birth_timezone": "UTC",
            "birth_longitude": 18.95,
            "birth_latitude": 69.65,
            "start_hour": 10,
            "end_hour": 14,
            "traditions": ["western"],
        },
    )
    assert "error" not in tromso

    pole_vedic = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_year": 1990,
            "birth_month": 6,
            "birth_day": 15,
            "birth_timezone": "UTC",
            "birth_longitude": 18.95,
            "birth_latitude": 90.0,
            "start_hour": 10,
            "end_hour": 14,
            "traditions": ["vedic"],
        },
        include=["candidates"],
    )
    assert pole_vedic["status"] == "partial"
    assert pole_vedic["candidates"][0]["vedic"]["rising_nakshatra"] is None
    assert "vedic.rising_nakshatra" in pole_vedic["unavailable_fields"]


def test_human_design_mixed_subtype_invariant_null() -> None:
    hd = fatebridge.run(
        "human_design",
        {
            "birth_year": 2024,
            "birth_month": 1,
            "birth_day": 11,
            "birth_time_unknown": True,
            "birth_timezone": "UTC",
        },
    )
    assert hd["bodygraph"]["type"] is None
    assert hd["bodygraph"]["subtype"] is None


def test_dst_gap_unknown_window_and_eastern_tst_solar_term_honesty() -> None:
    # 100% nonexistent DST gap window rejected
    gap_err = fatebridge.run(
        "astrology_chart",
        {
            "birth_year": 2024,
            "birth_month": 3,
            "birth_day": 10,
            "birth_time_window": ["02:00", "02:30"],
            "birth_timezone": "America/New_York",
            "birth_longitude": -74.0,
            "birth_latitude": 40.71,
        },
    )
    assert gap_err["error_code"] == "validation_error"

    # transit_chart on DST fall-back window
    tr = fatebridge.run(
        "transit_chart",
        {
            "birth_year": 2024,
            "birth_month": 11,
            "birth_day": 3,
            "birth_time_window": ["01:00", "03:00"],
            "birth_timezone": "America/New_York",
            "birth_longitude": -74.0,
            "birth_latitude": 40.71,
            "analysis_year": 2025,
            "analysis_month": 6,
            "analysis_day": 15,
        },
    )
    assert "error" not in tr

    # Eastern TST splitting a single civil shichen
    urumqi = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 6,
            "birth_day": 15,
            "birth_time_window": ["09:00", "10:50"],
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 87.62,
            "use_true_solar_time": True,
            "gender": "male",
        },
    )
    assert urumqi["status"] == "partial"
    assert len(urumqi["birth_time_window_candidates"]) == 2
    assert [c["shichen"] for c in urumqi["birth_time_window_candidates"]] == [
        "卯",
        "辰",
    ]

    # Intra-shichen solar-term crossing (2024-02-04 立春 at 16:26:53)
    lichun = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 2024,
            "birth_month": 2,
            "birth_day": 4,
            "birth_time_window": ["15:30", "16:50"],
            "birth_timezone": "Asia/Shanghai",
            "use_true_solar_time": False,
            "gender": "male",
        },
    )
    assert lichun["status"] == "partial"
    year_pillars = {
        f"{c['four_pillars']['year']['stem']}{c['four_pillars']['year']['branch']}"
        for c in lichun["birth_time_window_candidates"]
    }
    assert year_pillars == {"癸卯", "甲辰"}

    # Ziwei DST fall-back & 2100-12-31 late_zi rollover boundary
    zw_dst = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_year": 2024,
            "birth_month": 11,
            "birth_day": 3,
            "birth_time_unknown": True,
            "birth_timezone": "America/New_York",
            "gender": "male",
        },
    )
    assert zw_dst["status"] == "partial"

    zw_2100 = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_year": 2100,
            "birth_month": 12,
            "birth_day": 31,
            "birth_time_unknown": True,
            "day_divide": "forward",
            "gender": "male",
        },
    )
    assert zw_2100["status"] == "partial"
    assert "late_zi" in zw_2100["coverage"]["out_of_lunar_range_slots"]

    zw_1900 = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_year": 1900,
            "birth_month": 1,
            "birth_day": 1,
            "birth_hour": 0,
            "birth_minute": 10,
            "birth_timezone": "Asia/Shanghai",
            "birth_longitude": 87.62,
            "use_true_solar_time": True,
            "gender": "male",
        },
    )
    assert zw_1900["error_code"] == "validation_error"
