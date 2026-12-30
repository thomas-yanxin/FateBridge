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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
            "gender": "male",
        },
        include=["palaces"],
        format="json",
    )
    assert single_zw["status"] == "complete"
    assert single_zw["birth_time_window"]["shichen_count"] == 1
    assert len(single_zw["palaces"]) == 12

    single_zw_unknown_gender = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "1992-04-12",
            "birth_time_window": ["07:30", "08:30"],
            "birth_place": "上海",
            "use_true_solar_time": False,
        },
        format="json",
    )
    assert single_zw_unknown_gender["status"] == "partial"
    assert "daxian_direction" in single_zw_unknown_gender["unavailable_fields"]

    multi_zw = fatebridge.run(
        "ziwei_birth_chart",
        {
            "birth_date": "1992-04-12",
            "birth_time_window": ["07:30", "11:30"],
            "birth_place": "上海",
            "use_true_solar_time": False,
        },
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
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
        format="json",
    )
    assert zw_unknown["status"] == "partial"
    assert zw_unknown["coverage"]["mode"] == "birth_time_unknown"
    assert len(zw_unknown["candidates"]) == 14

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
        format="json",
    )
    assert zw_compat["status"] == "partial"
    assert zw_compat["coverage"]["person1_birth_time_unknown"] is True
    assert zw_compat["coverage"]["person2_birth_time_unknown"] is False
    assert len(zw_compat["person1_candidates"]) == 14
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
        format="json",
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
        format="json",
    )
    assert rel_comp["status"] == "partial"
    assert "chart" in rel_comp
    assert all(p["id"] != "moon" for p in rel_comp["chart"]["planets"])


def test_lunar_batch_subset_catalog_and_timezone_validation() -> None:
    from fatebridge.application.batch import BatchRequest, execute_batch
    from fatebridge.application.tool_catalog import get_spec

    bazi_spec = get_spec("bazi_birth_chart")
    assert bazi_spec is not None
    subset = {"bazi_birth_chart": bazi_spec}
    solar_direct = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1990-05-15",
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
            "gender": "male",
        },
        format="json",
    )
    req = BatchRequest.model_validate(
        {
            "subjects": {
                "p1": {
                    "birth_calendar": "lunar",
                    "birth_date": "1990-04-21",
                    "birth_hour": 10,
                    "birth_minute": 30,
                    "birth_place": "北京",
                    "gender": "male",
                }
            },
            "calls": [{"id": "bz", "tool": "bazi_birth_chart", "subject": "p1"}],
        }
    )
    batch_res = execute_batch(subset, req)
    assert batch_res["status"] == "ok"
    assert batch_res["results"][0]["ok"] is True
    assert (
        batch_res["results"][0]["result"]["four_pillars"]
        == solar_direct["four_pillars"]
    )

    bad_tz = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_date": "1990-04-21",
            "birth_hour": 10,
            "birth_timezone": "Mars/Olympus",
        },
        format="json",
    )
    assert "error" in bad_tz
    assert bad_tz["error_code"] == "validation_error"
    assert bad_tz["issues"][0]["path"] == "birth_timezone"

    ny_lunar = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_calendar": "lunar",
            "birth_date": "1990-04-01",
            "birth_hour": 8,
            "birth_place": "纽约",
            "gender": "male",
        },
        include=["calendar_basis"],
        format="json",
    )
    assert ny_lunar["calendar_context"]["timezone"] == "America/New_York"


def test_birth_time_shorthand_and_pair_remaining_lunar_symmetry() -> None:
    bz_time = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30:15",
            "birth_place": "北京",
            "gender": "male",
        },
        format="json",
    )
    bz_explicit = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1990-05-15",
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_second": 15,
            "birth_place": "北京",
            "gender": "male",
        },
        format="json",
    )
    assert bz_time["four_pillars"] == bz_explicit["four_pillars"]
    assert (
        bz_time["person_info"]["birth_datetime"]
        == bz_explicit["person_info"]["birth_datetime"]
    )

    as_time = fatebridge.run(
        "astrology_chart",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_place": "北京",
        },
        format="json",
    )
    assert "error" not in as_time
    assert as_time["person_info"]["birth_datetime"].startswith("1990-05-15T10:30:00")

    conflict_time = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_date": "1990-05-15",
            "birth_time": "10:30",
            "birth_hour": 11,
            "birth_place": "北京",
        },
        format="json",
    )
    assert conflict_time["error_code"] == "validation_error"
    assert conflict_time["issues"][0]["code"] == "conflicting_birth_time"

    compat_lunar = fatebridge.run(
        "bazi_compatibility",
        {
            "person1_birth_calendar": "lunar",
            "person1_birth_date": "1990-04-21",
            "person1_birth_hour": 10,
            "person1_birth_place": "北京",
            "person1_gender": "male",
            "person2_birth_calendar": "lunar",
            "person2_birth_date": "1992-01-28",
            "person2_birth_hour": 8,
            "person2_birth_place": "上海",
            "person2_gender": "female",
        },
        format="json",
    )
    assert "error" not in compat_lunar
    assert compat_lunar["natal_contexts"]["person1"]["four_pillars"]["day"] == {
        "stem": "庚",
        "branch": "辰",
    }

    rel_lunar = fatebridge.run(
        "relationship_chart",
        {
            "inner_birth_calendar": "lunar",
            "inner_birth_date": "1990-04-21",
            "inner_birth_hour": 10,
            "inner_birth_place": "北京",
            "outer_birth_calendar": "lunar",
            "outer_birth_date": "1992-01-28",
            "outer_birth_hour": 8,
            "outer_birth_place": "上海",
            "relative_mode": "compare",
        },
        format="json",
    )
    assert "error" not in rel_lunar

    mg_lunar = fatebridge.run(
        "fengshui_minggua",
        {"birth_calendar": "lunar", "birth_date": "1990-01-01", "gender": "male"},
        format="json",
    )
    mg_solar = fatebridge.run(
        "fengshui_minggua",
        {"birth_date": "1990-01-27", "gender": "male"},
        format="json",
    )
    assert (
        mg_lunar["layers"]["minggua"]["candidates"]
        == mg_solar["layers"]["minggua"]["candidates"]
    )
    assert mg_lunar["layers"]["minggua"]["time_context"]["effective_year"] == 1989
    assert mg_lunar["layers"]["minggua"]["time_context"]["birth_date"] == "1990-01-27"

    cp_lunar = fatebridge.run(
        "canping",
        {
            "birth_calendar": "lunar",
            "birth_date": "1990-04-21",
            "birth_hour": 10,
            "birth_place": "北京",
            "gender": "male",
        },
        format="json",
    )
    assert "error" not in cp_lunar

    hl_lunar = fatebridge.run(
        "heluo",
        {
            "birth_calendar": "lunar",
            "birth_date": "1990-04-21",
            "birth_hour": 10,
            "birth_place": "北京",
            "gender": "male",
        },
        format="json",
    )
    assert "error" not in hl_lunar

    import json
    from pathlib import Path

    from fatebridge.application.tool_catalog import known_tool_names

    examples = json.loads(
        Path("src/fatebridge/data/agent_examples.json").read_text(encoding="utf-8")
    )["tools"]
    for tool_name in known_tool_names():
        assert tool_name in examples, tool_name


def test_birth_time_window_across_compatibility_tools() -> None:
    bz_single = fatebridge.run(
        "bazi_compatibility",
        {
            "person1_birth_date": "1992-05-15",
            "person1_birth_time_window": ["07:15", "08:45"],
            "person1_birth_place": "北京",
            "person1_gender": "male",
            "person2_birth_date": "1992-08-20",
            "person2_birth_hour": 14,
            "person2_birth_place": "上海",
            "person2_gender": "female",
        },
        include=["coverage"],
        format="json",
    )
    assert bz_single["status"] == "complete"
    assert bz_single["coverage"]["mode"] == "birth_time_window"
    assert bz_single["birth_time_window"]["person1"]["shichen_count"] == 1

    bz_multi = fatebridge.run(
        "bazi_compatibility",
        {
            "person1_birth_date": "1990-05-15",
            "person1_birth_time_window": ["07:00", "10:00"],
            "person1_birth_place": "北京",
            "person1_gender": "male",
            "person2_birth_date": "1992-08-20",
            "person2_birth_hour": 14,
            "person2_birth_place": "上海",
            "person2_gender": "female",
        },
        include=["coverage"],
        format="json",
    )
    assert bz_multi["status"] == "partial"
    assert len(bz_multi["birth_time_window_candidates"]["person1"]) == 2

    zw_single = fatebridge.run(
        "ziwei_compatibility",
        {
            "person1_birth_date": "1992-05-15",
            "person1_birth_time_window": ["07:15", "08:45"],
            "person1_birth_place": "北京",
            "person1_gender": "male",
            "person2_birth_date": "1992-08-20",
            "person2_birth_time_window": ["13:15", "14:45"],
            "person2_birth_place": "上海",
            "person2_gender": "female",
        },
        format="json",
    )
    assert zw_single["status"] == "complete"
    assert zw_single["person1_to_person2_flying_sihua"] is not None

    zw_multi = fatebridge.run(
        "ziwei_compatibility",
        {
            "person1_birth_date": "1990-05-15",
            "person1_birth_time_window": ["07:00", "10:00"],
            "person1_birth_place": "北京",
            "person1_gender": "male",
            "person2_birth_date": "1992-08-20",
            "person2_birth_hour": 14,
            "person2_birth_place": "上海",
            "person2_gender": "female",
        },
        format="json",
    )
    assert zw_multi["status"] == "partial"
    assert zw_multi["coverage"]["mode"] == "birth_time_window"
    assert len(zw_multi["person1_candidates"]) == 2

    vd_compat = fatebridge.run(
        "vedic_compatibility",
        {
            "person1_birth_date": "1995-01-15",
            "person1_birth_time_window": ["08:00", "10:00"],
            "person1_birth_place": "北京",
            "person1_gender": "male",
            "person2_birth_date": "1992-08-20",
            "person2_birth_hour": 14,
            "person2_birth_place": "上海",
            "person2_gender": "female",
        },
        format="json",
    )
    assert "error" not in vd_compat
    assert vd_compat["coverage"]["windowed_persons"] == ["person1"]
    assert isinstance(vd_compat["koota_points_total"], float)

    rel_win = fatebridge.run(
        "relationship_chart",
        {
            "inner_birth_date": "1990-05-15",
            "inner_birth_time_window": ["08:00", "10:00"],
            "inner_birth_place": "北京",
            "outer_birth_date": "1992-08-20",
            "outer_birth_hour": 14,
            "outer_birth_place": "上海",
            "relative_mode": "compare",
        },
        format="json",
    )
    assert rel_win["status"] == "partial"
    assert rel_win["coverage"]["mode"] == "birth_time_window"
    assert rel_win["birth_time_window"]["inner"]["sample_count"] == 5

    sk_win = fatebridge.run(
        "sukuyo_compatibility",
        {
            "person1_birth_date": "1990-05-15",
            "person1_birth_time_window": ["08:00", "10:00"],
            "person1_birth_timezone": "Asia/Shanghai",
            "person2_birth_date": "1992-08-20",
            "person2_birth_hour": 14,
            "person2_birth_timezone": "Asia/Shanghai",
        },
        format="json",
    )
    assert sk_win["status"] == "complete"
    assert sk_win["birth_time_window"]["person1"]["host_date_invariant"] is True


def test_birth_time_window_across_timing_tools_and_batch() -> None:
    bt_yearly = fatebridge.run(
        "bazi_timing",
        {
            "birth_date": "1992-05-15",
            "birth_time_window": ["07:15", "08:45"],
            "birth_place": "北京",
            "gender": "male",
            "scope": "yearly",
            "analysis_year": 2026,
        },
        format="json",
    )
    assert bt_yearly["status"] == "complete"
    assert bt_yearly["birth_time_window"]["shichen_count"] == 1

    bt_luck = fatebridge.run(
        "bazi_timing",
        {
            "birth_date": "1992-05-15",
            "birth_time_window": ["07:15", "08:45"],
            "birth_place": "北京",
            "gender": "male",
            "scope": "luck_cycles",
            "analysis_year": 2026,
        },
        format="json",
    )
    assert bt_luck["status"] == "partial"
    assert "dayun_exact_onset_hour" in bt_luck["unavailable_fields"]
    assert bt_luck["dayun"]["onset_interval"] is not None

    zw_single = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1992-05-15",
            "birth_time_window": ["07:15", "08:45"],
            "birth_place": "北京",
            "gender": "male",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
        format="json",
    )
    assert zw_single["status"] == "complete"
    zw_multi = fatebridge.run(
        "ziwei_timing",
        {
            "birth_date": "1990-05-15",
            "birth_time_window": ["07:00", "10:00"],
            "birth_place": "北京",
            "gender": "male",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
        format="json",
    )
    assert zw_multi["status"] == "partial"
    assert len(zw_multi["candidates"]) == 2

    vim_win = fatebridge.run(
        "vimshottari_dasha",
        {
            "birth_date": "1990-05-15",
            "birth_time_window": ["08:00", "10:00"],
            "birth_place": "北京",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
        include=["coverage"],
        format="json",
    )
    assert vim_win["status"] == "partial"
    assert vim_win["coverage"]["mode"] == "birth_time_window"

    tr_win = fatebridge.run(
        "transit_chart",
        {
            "birth_date": "1990-05-15",
            "birth_time_window": ["08:00", "10:00"],
            "birth_place": "北京",
            "analysis_year": 2026,
            "analysis_month": 5,
            "analysis_day": 15,
        },
        format="json",
    )
    assert tr_win["status"] == "partial"
    assert tr_win["house_emphasis"] is None
    assert all(
        a["target"] not in {"ascendant", "midheaven", "moon"} for a in tr_win["aspects"]
    )

    rect_win = fatebridge.run(
        "birth_time_rectification",
        {
            "birth_date": "1990-05-15",
            "birth_time_window": ["07:00", "10:30"],
            "birth_place": "北京",
            "traditions": ["bazi"],
            "use_true_solar_time": False,
        },
        include=["candidates"],
        format="json",
    )
    assert "error" not in rect_win
    assert len(rect_win["candidates"]) == 2

    ct_win = fatebridge.run(
        "cross_tradition_timeline",
        {
            "birth_date": "1992-05-15",
            "birth_time_window": ["07:15", "08:45"],
            "birth_place": "北京",
            "gender": "male",
            "window_start": "2026-01-01",
            "window_end": "2027-01-01",
            "traditions": ["bazi", "ziwei", "western"],
        },
        format="json",
    )
    assert ct_win["birth_time_window"]["window"] == ["07:15", "08:45"]
    assert "ziwei" in ct_win["coverage"]["included_traditions"]

    batch_win = fatebridge.batch(
        [
            {
                "id": "bt",
                "tool": "bazi_timing",
                "subject": "p1",
                "arguments": {"scope": "yearly", "analysis_year": 2026},
            },
            {
                "id": "zt",
                "tool": "ziwei_timing",
                "subject": "p1",
                "arguments": {
                    "analysis_year": 2026,
                    "analysis_month": 5,
                    "analysis_day": 15,
                },
            },
            {
                "id": "tr",
                "tool": "transit_chart",
                "subject": "p1",
                "arguments": {
                    "analysis_year": 2026,
                    "analysis_month": 5,
                    "analysis_day": 15,
                },
            },
            {"id": "zc", "tool": "ziwei_compatibility", "subjects": ["p1", "p2"]},
        ],
        subjects={
            "p1": {
                "birth_date": "1990-05-15",
                "birth_time_window": ["07:15", "08:45"],
                "birth_place": "北京",
                "gender": "male",
            },
            "p2": {
                "birth_date": "1992-08-20",
                "birth_hour": 14,
                "birth_place": "上海",
                "gender": "female",
            },
        },
        format="json",
    )
    assert batch_win["status"] == "ok", batch_win

    batch_unk_err = fatebridge.batch(
        [{"id": "ac", "tool": "astrocartography", "subject": "unk"}],
        subjects={
            "unk": {
                "birth_date": "1990-05-15",
                "birth_time_unknown": True,
                "birth_place": "北京",
                "gender": "male",
            }
        },
        format="json",
    )
    assert batch_unk_err["status"] == "error"
    assert (
        batch_unk_err["results"][0]["error"]["issues"][0]["code"]
        == "birth_time_unknown_unsupported"
    )


@pytest.mark.parametrize(
    "tool", ["bazi_birth_chart", "bazi_timing", "bazi_compatibility"]
)
def test_term_splits_candidates_within_one_shichen(tool: str) -> None:
    birth: dict[str, object] = {
        "birth_date": "2024-02-04",
        "birth_timezone": "Asia/Shanghai",
        "birth_time_window": ["16:20", "16:35"],
        "gender": "male",
        "use_true_solar_time": False,
    }
    if tool == "bazi_compatibility":
        birth = {f"person1_{k}": v for k, v in birth.items()}
        birth.update(
            person2_birth_date="1994-11-24",
            person2_birth_time_unknown=True,
            person2_gender="female",
            person2_use_true_solar_time=False,
        )
    result = fatebridge.run(
        tool, birth, as_of="2026-04-01T12:00:00+08:00", format="json"
    )
    window = result["birth_time_window"]
    candidates = result["birth_time_window_candidates"]
    if tool == "bazi_compatibility":
        window = window["person1"]
        candidates = candidates["person1"]
    assert [c["shichen"] for c in candidates] == ["申", "申"]
    assert window["shichen_count"] == 1
    assert window["candidate_count"] == 2
    assert result["status"] == "partial"


def test_ziwei_candidates_map_previous_solar_day_to_input_clock() -> None:
    result = fatebridge.run(
        "ziwei_birth_chart",
        dict(
            birth_date="2024-02-10",
            birth_timezone="Asia/Shanghai",
            birth_longitude=104.0,
            birth_time_window=["00:00", "03:59"],
            gender="male",
        ),
        format="json",
    )
    first = result["candidates"][0]
    assert first["shichen"] == "亥"
    assert first["effective_date"] == "2024-02-09"
    assert first["civil_samples"][0] == "2024-02-10T00:00:00+08:00"
    assert first["civil_samples"][1].startswith("2024-02-10T00:")


def test_lunar_conversion_marks_date_skipped_in_reference_zone() -> None:
    converted = fatebridge.run(
        "lunar_to_solar",
        dict(lunar_year=2011, lunar_month=12, lunar_day=6, timezone="Pacific/Apia"),
        format="json",
    )
    assert converted["solar_date"] == "2011-12-30"
    candidate = converted["candidates"][0]
    assert candidate["timezone_advisory"]["code"] == "nonexistent_local_date"


def test_birth_time_window_rejects_trailing_newline_and_non_ascii_digits() -> None:
    from pydantic_core import PydanticCustomError

    from fatebridge.utils.birth_time_window import (
        parse_hhmm_minutes,
        validate_birth_time_window,
    )

    assert parse_hhmm_minutes("00:00") == 0
    assert parse_hhmm_minutes("23:59") == 1439
    assert validate_birth_time_window(["00:00", "23:59"]) == ("00:00", "23:59")

    for bad in ("08:00\n", " 08:00", "０８:００", "٠٨:٠٠"):
        with pytest.raises(PydanticCustomError):
            parse_hhmm_minutes(bad)
        with pytest.raises(PydanticCustomError):
            validate_birth_time_window([bad, "12:00"])
        with pytest.raises(PydanticCustomError):
            validate_birth_time_window(["08:00", bad])
