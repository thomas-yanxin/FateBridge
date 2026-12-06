"""Tests for native lunar birthdays, birth_time_window, and full unknown-time coverage."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

import fatebridge
from fatebridge.application.batch import BatchRequest
from fatebridge.core.lunar_converter import lunar_to_solar


def test_lunar_birthday_direct_and_batch_subject_profile() -> None:
    expected = lunar_to_solar(1990, 4, 1)
    assert expected["status"] == "complete"
    solar_expected = expected["solar_date"]

    direct = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_date": "1990-04-01",
            "birth_hour": 8,
            "birth_place": "北京",
            "gender": "male",
        },
        include=["calendar_basis"],
    )
    assert direct["calendar_context"]["lunar_calendar"]["solar_datetime"].startswith(
        solar_expected
    )

    zw = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_year": 1990,
            "birth_month": 4,
            "birth_day": 1,
            "birth_hour": 8,
            "birth_place": "北京",
            "gender": "male",
        },
    )
    assert zw["lunar_date"]["month"] == 4
    assert zw["lunar_date"]["day"] == 1

    batch_out = fatebridge.batch(
        [
            {
                "id": "bz",
                "tool": "bazi_birth_chart",
                "subject": "alice",
                "include": ["calendar_basis"],
            },
            {"id": "as", "tool": "astrology_chart", "subject": "alice"},
        ],
        subjects={
            "alice": {
                "birth_calendar": "lunar",
                "birth_date": "1990-04-01",
                "birth_hour": 8,
                "birth_place": "北京",
                "gender": "female",
            }
        },
    )
    assert batch_out["status"] == "ok"
    assert batch_out["results"][0]["result"]["calendar_context"]["lunar_calendar"][
        "solar_datetime"
    ].startswith(solar_expected)
    assert (
        batch_out["results"][1]["result"]["chart_profile"].get("birth_time_unknown")
        is not True
    )
    assert batch_out["results"][1]["result"]["person_info"][
        "birth_datetime"
    ].startswith(solar_expected)


def test_lunar_leap_month_ambiguity_disambiguation_and_guards() -> None:
    ambiguous = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_date": "1995-08-15",
            "birth_hour": 9,
            "birth_place": "北京",
        },
    )
    assert "error" in ambiguous
    issue = ambiguous["issues"][0]
    assert issue["code"] == "ambiguous_lunar_leap_month"
    assert len(issue["constraints"]["candidates"]) == 2

    leap_true = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_date": "1995-08-15",
            "birth_is_leap_month": True,
            "birth_hour": 9,
            "birth_place": "北京",
        },
        include=["calendar_basis"],
    )
    leap_false = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_date": "1995-08-15",
            "birth_is_leap_month": False,
            "birth_hour": 9,
            "birth_place": "北京",
        },
        include=["calendar_basis"],
    )
    assert leap_true["calendar_context"]["lunar_calendar"]["solar_datetime"].startswith(
        "1995-10-09"
    )
    assert leap_false["calendar_context"]["lunar_calendar"][
        "solar_datetime"
    ].startswith("1995-09-09")

    solar_err = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "solar",
            "birth_is_leap_month": True,
            "birth_date": "1995-08-15",
            "birth_hour": 9,
            "birth_place": "北京",
        },
    )
    assert "error" in solar_err
    assert solar_err["issues"][0]["code"] == "invalid_lunar_options"

    with pytest.raises(ValidationError):
        BatchRequest.model_validate(
            {
                "subjects": {
                    "x": {
                        "birth_is_leap_month": True,
                        "birth_date": "1995-08-15",
                    }
                },
                "calls": [{"tool": "bazi_birth_chart", "subject": "x"}],
            }
        )


def test_birth_time_window_bazi_and_ziwei_single_vs_multi_and_late_zi() -> None:
    single_bz = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1992-04-12",
            "birth_time_window": ["07:30", "08:30"],
            "birth_place": "上海",
            "use_true_solar_time": False,
            "gender": "male",
        },
    )
    assert single_bz["status"] == "complete"
    assert single_bz["four_pillars"]["hour"]["branch"] == "辰"
    assert single_bz["birth_time_window"]["shichen_count"] == 1

    multi_bz = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1992-04-12",
            "birth_time_window": ["08:00", "12:00"],
            "birth_place": "上海",
            "use_true_solar_time": False,
            "gender": "male",
        },
    )
    assert multi_bz["status"] == "partial"
    assert multi_bz["coverage"]["mode"] == "birth_time_window"
    assert len(multi_bz["birth_time_window_candidates"]) == 3
    assert [c["shichen"] for c in multi_bz["birth_time_window_candidates"]] == [
        "辰",
        "巳",
        "午",
    ]
    assert multi_bz["day_master"].get("strength") is None

    late_zi_bz = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1992-04-12",
            "birth_time_window": ["22:30", "23:30"],
            "birth_place": "上海",
            "use_true_solar_time": False,
        },
    )
    assert [c["slot_id"] for c in late_zi_bz["birth_time_window_candidates"]] == [
        "hai",
        "late_zi",
    ]

    single_zw = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "1992-04-12",
            "birth_time_window": ["07:30", "08:30"],
            "birth_place": "上海",
            "use_true_solar_time": False,
        },
        include=["palaces"],
    )
    assert single_zw["status"] == "complete"
    assert single_zw["birth_time_window"]["shichen_count"] == 1
    assert len(single_zw["palaces"]) == 12

    multi_zw = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "1992-04-12",
            "birth_time_window": ["07:30", "11:30"],
            "birth_place": "上海",
            "use_true_solar_time": False,
        },
    )
    assert multi_zw["status"] == "partial"
    assert len(multi_zw["candidates"]) == 3
    assert "palaces" in multi_zw["unavailable_fields"]


def test_birth_time_window_western_vedic_hd_and_batch_guards() -> None:
    exact_w = fatebridge.run(
        "astrology_chart",
        {
            "birth_date": "1994-06-15",
            "birth_time_window": ["08:00", "08:00"],
            "birth_place": "北京",
        },
        include=["houses"],
    )
    assert exact_w["status"] == "complete"
    assert len(exact_w["houses"]) == 12

    win_w = fatebridge.run(
        "astrology_chart",
        {
            "birth_date": "1994-06-15",
            "birth_time_window": ["08:00", "10:00"],
            "birth_place": "北京",
        },
    )
    assert win_w["status"] == "partial"
    assert win_w["coverage"]["mode"] == "birth_time_window"
    assert win_w["birth_time_window"]["sample_count"] == 5

    win_v = fatebridge.run(
        "vedic_chart",
        {
            "birth_date": "1994-06-15",
            "birth_time_window": ["08:00", "10:00"],
            "birth_place": "New Delhi",
        },
    )
    assert win_v["status"] == "partial"
    assert win_v["coverage"]["mode"] == "birth_time_window"

    win_hd = fatebridge.run(
        "human_design",
        {
            "birth_date": "1994-06-15",
            "birth_time_window": ["08:00", "10:00"],
            "birth_place": "北京",
        },
    )
    assert win_hd["status"] == "partial"
    assert win_hd["coverage"]["mode"] == "birth_time_window"

    bad_order = fatebridge.run(
        "astrology_chart",
        {
            "birth_date": "1994-06-15",
            "birth_time_window": ["10:00", "08:00"],
            "birth_place": "北京",
        },
    )
    assert "error" in bad_order
    assert bad_order["issues"][0]["code"] == "invalid_birth_time_window"

    batch_supported = fatebridge.batch(
        [
            {"id": "bz", "tool": "bazi_birth_chart", "subject": "s1"},
            {"id": "zw", "tool": "ziwei_birth_chart", "subject": "s1"},
            {"id": "w", "tool": "astrology_chart", "subject": "s1"},
            {"id": "v", "tool": "vedic_chart", "subject": "s1"},
            {"id": "hd", "tool": "human_design", "subject": "s1"},
        ],
        subjects={
            "s1": {
                "birth_date": "1994-06-15",
                "birth_time_window": ["08:00", "09:30"],
                "birth_place": "北京",
            }
        },
    )
    assert batch_supported["status"] == "ok"
    assert all(r["ok"] for r in batch_supported["results"])

    batch_unsupported = fatebridge.batch(
        [{"id": "g", "tool": "guolao_chart", "subject": "s1"}],
        subjects={
            "s1": {
                "birth_date": "1994-06-15",
                "birth_time_window": ["08:00", "09:30"],
                "birth_place": "北京",
            }
        },
    )
    assert batch_unsupported["status"] != "ok"
    assert (
        batch_unsupported["results"][0]["error"]["issues"][0]["code"]
        == "birth_time_window_unsupported"
    )


def test_unknown_birth_time_hourly_ziwei_compat_and_relationship() -> None:
    hourly = fatebridge.run(
        "bazi_timing",
        {
            "scope": "hourly",
            "birth_date": "1991-03-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "analysis_year": 2025,
            "analysis_month": 5,
            "analysis_day": 10,
            "analysis_hour": 14,
        },
    )
    assert hourly["status"] == "partial"
    assert hourly["coverage"]["mode"] == "three_pillars_hour_unknown"
    assert "birth_hour_pillar" in hourly["unavailable_fields"]

    zw_unknown = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "1991-03-15",
            "birth_time_unknown": True,
            "birth_place": "北京",
            "gender": "female",
        },
    )
    assert zw_unknown["status"] == "partial"
    assert zw_unknown["coverage"]["mode"] == "birth_time_unknown"
    assert len(zw_unknown["candidates"]) == 12

    zw_compat = fatebridge.run(
        "ziwei_compatibility",
        {
            "person1_birth_date": "1991-03-15",
            "person1_birth_time_unknown": True,
            "person1_birth_place": "北京",
            "person1_gender": "male",
            "person2_birth_date": "1992-07-20",
            "person2_birth_hour": 10,
            "person2_birth_place": "上海",
            "person2_gender": "female",
        },
    )
    assert zw_compat["status"] == "partial"
    assert zw_compat["coverage"]["person1_birth_time_unknown"] is True
    assert zw_compat["coverage"]["person2_birth_time_unknown"] is False
    assert len(zw_compat["person1_candidates"]) == 12
    assert "person2_candidates" not in zw_compat

    rel_compare = fatebridge.run(
        "relationship_chart",
        {
            "inner_birth_date": "1991-03-15",
            "inner_birth_time_unknown": True,
            "inner_birth_place": "北京",
            "outer_birth_date": "1992-07-20",
            "outer_birth_hour": 10,
            "outer_birth_place": "上海",
            "relative_mode": "compare",
        },
    )
    assert rel_compare["status"] == "partial"
    assert rel_compare["coverage"]["mode"] == "birth_time_unknown"
    assert "angles" in rel_compare["unavailable_fields"]
    assert all(a["invariant"] is True for a in rel_compare["synastry_aspects"])

    rel_comp = fatebridge.run(
        "relationship_chart",
        {
            "inner_birth_date": "1991-03-15",
            "inner_birth_time_unknown": True,
            "inner_birth_place": "北京",
            "outer_birth_date": "1992-07-20",
            "outer_birth_time_unknown": True,
            "outer_birth_place": "上海",
            "relative_mode": "composite",
        },
    )
    assert rel_comp["status"] == "partial"
    assert "chart" in rel_comp
    assert all(p["id"] != "moon" for p in rel_comp["chart"]["planets"])
