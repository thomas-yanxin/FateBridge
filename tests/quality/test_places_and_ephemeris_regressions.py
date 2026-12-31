"""Regression tests for place resolution, fixed-star catalogue loading, and calendar advisories."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

import fatebridge


def test_place_lookup_and_calc_agree_on_ambiguous_chaoyang() -> None:
    lk = fatebridge.run("place_lookup", {"query": "朝阳"}, format="json")
    if lk["status"] == "ambiguous":
        calc = fatebridge.run(
            "lunar_calendar_time",
            {
                "analysis_year": 2024,
                "analysis_month": 2,
                "analysis_day": 9,
                "analysis_hour": 17,
                "analysis_minute": 10,
                "analysis_place": "朝阳",
            },
            format="json",
        )
        assert calc.get("error_code") == "validation_error"
        assert calc["issues"][0]["code"] == "ambiguous_place"


def test_place_lookup_rejects_contradictory_cn_admin_pairs() -> None:
    for q in ("北京市浦东新区", "上海市海淀区"):
        lk = fatebridge.run("place_lookup", {"query": q}, format="json")
        assert lk["status"] != "resolved", f"{q} unexpectedly resolved to {lk}"


def test_fixed_star_catalogue_reuses_readable_bundled_file_without_tmp(
    tmp_path: Path,
) -> None:
    import fatebridge.core.fixed_star_paths as fsp

    with patch.object(fsp, "TemporaryDirectory", side_effect=PermissionError("no tmp")):
        res = fatebridge.run(
            "astrology_chart",
            {
                "birth_date": "1990-05-15",
                "birth_time": "10:30",
                "birth_timezone": "Asia/Shanghai",
                "birth_longitude": 116.4,
                "birth_latitude": 39.9,
            },
            fields=["angles.ascendant.longitude"],
            format="json",
        )
    assert "error" not in res
    assert abs(res["angles"]["ascendant"]["longitude"] - 117.68917686) < 1e-4


def test_lunar_to_solar_projected_preserves_skipped_date_advisory() -> None:
    res = fatebridge.run(
        "lunar_to_solar",
        {
            "lunar_year": 2011,
            "lunar_month": 12,
            "lunar_day": 6,
            "timezone": "Pacific/Apia",
        },
        fields=["solar_date"],
        format="json",
    )
    assert res["solar_date"] == "2011-12-30"
    meta = res.get("run_metadata") or {}
    assert any("nonexistent_local_date" in str(w) for w in (meta.get("warnings") or []))


def test_qimen_rejects_conflicting_place_and_explicit_longitude() -> None:
    for place, lon in (("北京", 0.0), ("北京", 112.0), ("北京市东城区", 115.5)):
        res = fatebridge.run(
            "qimen",
            {
                "analysis_year": 2024,
                "analysis_month": 2,
                "analysis_day": 9,
                "analysis_hour": 17,
                "analysis_minute": 30,
                "analysis_place": place,
                "analysis_longitude": lon,
            },
            format="json",
        )
        assert res["error_code"] == "validation_error", (place, lon)
        assert res["issues"][0]["code"] == "conflicting_place_and_coordinates", (
            place,
            lon,
        )


def test_fixed_star_catalogue_falls_back_on_erofs() -> None:
    import errno

    import fatebridge.core.fixed_star_paths as fsp

    with patch.object(
        fsp, "TemporaryDirectory", side_effect=OSError(errno.EROFS, "read-only fs")
    ):
        res = fatebridge.run(
            "astrology_chart",
            {
                "birth_date": "1990-05-15",
                "birth_time": "10:30",
                "birth_timezone": "Asia/Shanghai",
                "birth_longitude": 116.4,
                "birth_latitude": 39.9,
            },
            fields=["angles.ascendant.longitude"],
            format="json",
        )
    assert "error" not in res
    assert abs(res["angles"]["ascendant"]["longitude"] - 117.68917686) < 1e-4


def test_qimen_catalog_aware_place_bounds() -> None:
    ok = fatebridge.run(
        "qimen",
        {
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 9,
            "analysis_hour": 17,
            "analysis_minute": 29,
            "analysis_place": "北京市",
            "analysis_longitude": 117.115026,
        },
        format="json",
    )
    assert "error_code" not in ok, ok

    bad = fatebridge.run(
        "qimen",
        {
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 9,
            "analysis_hour": 17,
            "analysis_minute": 29,
            "analysis_place": "东城区",
            "analysis_longitude": 116.21695,
        },
        format="json",
    )
    assert bad["error_code"] == "validation_error", bad
    assert bad["issues"][0]["code"] == "conflicting_place_and_coordinates", bad

    lk = fatebridge.run("place_lookup", {"query": "福建宁德霞浦县"}, format="json")
    assert lk["status"] == "resolved", lk
    assert lk["resolved"]["canonical_name"] == "霞浦县", lk

    bachu_bad = fatebridge.run(
        "qimen",
        {
            "analysis_year": 2024,
            "analysis_month": 2,
            "analysis_day": 9,
            "analysis_hour": 20,
            "analysis_minute": 1,
            "analysis_place": "巴楚县",
            "analysis_longitude": 77.606601,
            "analysis_latitude": 38.899167,
        },
        format="json",
    )
    assert bachu_bad["error_code"] == "validation_error", bachu_bad
    assert (
        bachu_bad["issues"][0]["code"] == "conflicting_place_and_coordinates"
    ), bachu_bad

    tj_bad = fatebridge.run(
        "qimen",
        {
            "analysis_year": 2024,
            "analysis_month": 1,
            "analysis_day": 9,
            "analysis_hour": 17,
            "analysis_minute": 18,
            "analysis_place": "天津市和平区",
            "analysis_longitude": 117.217099,
            "analysis_latitude": 39.10868,
        },
        format="json",
    )
    assert tj_bad["error_code"] == "validation_error", tj_bad
    assert tj_bad["issues"][0]["code"] == "conflicting_place_and_coordinates", tj_bad

    for addr, expected in (
        ("北京市东城区和平里医院", "东城区"),
        ("天津市河西区友谊路", "河西区"),
    ):
        r = fatebridge.run("place_lookup", {"query": addr}, format="json")
        assert r["status"] == "resolved", (addr, r)
        assert r["resolved"]["canonical_name"] == expected, (addr, r)

    alxa_bad = fatebridge.run(
        "qimen",
        {
            "analysis_year": 2024,
            "analysis_month": 1,
            "analysis_day": 9,
            "analysis_hour": 18,
            "analysis_minute": 3,
            "analysis_place": "阿拉善左旗",
            "analysis_longitude": 106.156679,
            "analysis_latitude": 38.501749,
        },
        format="json",
    )
    assert alxa_bad["error_code"] == "validation_error", alxa_bad
    assert (
        alxa_bad["issues"][0]["code"] == "conflicting_place_and_coordinates"
    ), alxa_bad

    for addr, expected in (
        ("北京市清华大学北区", "北京"),
        ("北京市人民医院北区", "北京"),
        ("上海市复旦大学南区", "上海"),
    ):
        r = fatebridge.run("place_lookup", {"query": addr}, format="json")
        assert r["status"] == "resolved", (addr, r)
        assert r["resolved"]["canonical_name"] == expected, (addr, r)

    hk_bad = fatebridge.run(
        "qimen",
        {
            "analysis_year": 2024,
            "analysis_month": 1,
            "analysis_day": 9,
            "analysis_hour": 17,
            "analysis_minute": 31,
            "analysis_place": "香港",
            "analysis_longitude": 113.259172,
            "analysis_latitude": 23.132739,
        },
        format="json",
    )
    assert hk_bad["error_code"] == "validation_error", hk_bad
    assert hk_bad["issues"][0]["code"] == "conflicting_place_and_coordinates", hk_bad


_CLOCK_WARNING = "xinjiang_clock_assumed_beijing_time"
_BIRTH_TOOLS = (
    "bazi_birth_chart",
    "ziwei_birth_chart",
    "astrology_chart",
    "vedic_chart",
)
_URUMQI = {"birth_date": "1996-05-15", "birth_time": "10:30", "birth_place": "乌鲁木齐"}


@pytest.mark.parametrize("tool", _BIRTH_TOOLS)
def test_partial_birth_location_must_agree_with_place_before_filling_axes(
    tool: str,
) -> None:
    bad = fatebridge.run(tool, {**_URUMQI, "birth_longitude": 116.4}, format="json")
    assert bad.get("error_code") == "validation_error"
    issue = bad["issues"][0]
    assert (issue["path"], issue["code"]) == (
        "birth_place",
        "conflicting_place_and_coordinates",
    )
    ok = fatebridge.run(
        tool,
        {**_URUMQI, "birth_longitude": 87.61},
        format="json",
        fields=["person_info"],
    )
    assert ok["person_info"]["birth_longitude"] == 87.61
    assert ok["person_info"]["birth_timezone"] == "Asia/Shanghai"


def test_subject_location_conflict_points_to_the_shared_profile() -> None:
    bad = fatebridge.batch(
        [{"id": "me", "subject": "me", "tool": "bazi_birth_chart"}],
        subjects={"me": {**_URUMQI, "birth_longitude": 116.4}},
        format="json",
    )
    assert bad["error_code"] == "validation_error"
    issue = bad["issues"][0]
    assert (issue["path"], issue["code"]) == (
        "subjects.me.birth_place",
        "conflicting_place_and_coordinates",
    )


def test_complete_shared_profile_uses_explicit_location() -> None:
    profile = {
        **_URUMQI,
        "birth_longitude": 116.4,
        "birth_latitude": 39.9,
        "birth_timezone": "Asia/Shanghai",
    }
    result = fatebridge.batch(
        [
            {
                "id": "chart",
                "subject": "me",
                "tool": "astrology_chart",
                "fields": ["person_info"],
            }
        ],
        subjects={"me": profile},
        format="json",
    )
    chart = result["results"][0]["result"]
    assert chart["person_info"]["birth_longitude"] == 116.4
    assert chart["person_info"]["birth_latitude"] == 39.9
    assert _CLOCK_WARNING not in chart.get("run_metadata", {}).get("warnings", [])


@pytest.mark.parametrize("tool", _BIRTH_TOOLS)
def test_timezone_does_not_supply_missing_longitude_for_ambiguous_place(
    tool: str,
) -> None:
    args = {**_URUMQI, "birth_place": "朝阳", "birth_timezone": "Asia/Shanghai"}
    bad = fatebridge.run(tool, args, format="json")
    assert bad.get("error_code") == "validation_error"
    issue = bad["issues"][0]
    assert (issue["path"], issue["code"]) == ("birth_place", "ambiguous_place")
    assert "北京市 / 朝阳区" in issue["constraints"]["candidates"]


def test_label_only_place_needs_no_lookup_when_solar_inputs_are_complete() -> None:
    args = {**_URUMQI, "birth_place": "朝阳", "birth_timezone": "Asia/Shanghai"}
    civil = fatebridge.run(
        "bazi_birth_chart", {**args, "use_true_solar_time": False}, format="json"
    )
    assert civil["four_pillars"]["hour"]["branch"] == "巳"
    explicit = fatebridge.run(
        "bazi_birth_chart", {**args, "birth_longitude": 116.4}, format="json"
    )
    assert (
        explicit["person_info"]["time_adjustment"]["longitude_source"]
        == "birth_longitude"
    )


def test_pair_location_conflict_names_the_person_to_correct() -> None:
    args = {
        "person1_birth_date": "1996-05-15",
        "person1_birth_time": "10:30",
        "person1_birth_place": "北京",
        "person2_birth_date": "1992-04-12",
        "person2_birth_time": "09:25",
        "person2_birth_place": "乌鲁木齐",
        "person2_birth_longitude": 116.4,
    }
    for tool in ("bazi_compatibility", "ziwei_compatibility"):
        result = fatebridge.run(tool, args, format="json")
        assert result.get("error_code") == "validation_error", tool
        issue = result["issues"][0]
        assert (issue["path"], issue["code"]) == (
            "person2_birth_place",
            "conflicting_place_and_coordinates",
        )


@pytest.mark.parametrize("tool", (*_BIRTH_TOOLS, "fengshui_minggua"))
def test_xinjiang_clock_warning_depends_on_explicit_timezone(tool: str) -> None:
    for extra, warn in (
        ({}, True),
        ({"birth_place": "喀什"}, True),
        ({"birth_timezone": "Asia/Shanghai"}, False),
        ({"birth_timezone": "Asia/Urumqi"}, False),
        ({"birth_utc_offset": "+08:00"}, False),
        ({"birth_place": "北京"}, False),
    ):
        result = fatebridge.run(tool, {**_URUMQI, **extra}, format="json")
        warnings = result["run_metadata"].get("warnings", [])
        assert (_CLOCK_WARNING in warnings) == warn, (extra, result)


def test_xinjiang_clock_warning_survives_selection_and_distinguishes_batch_overrides() -> (
    None
):
    fields = ["four_pillars"]
    md = fatebridge.run("bazi_birth_chart", _URUMQI, fields=fields, format="markdown")
    assert _CLOCK_WARNING in md and "Asia/Shanghai" in md and "Asia/Urumqi" in md
    calls = [
        {
            "id": name,
            "tool": "bazi_birth_chart",
            "subject": "p",
            "fields": fields,
            "arguments": extra,
        }
        for name, extra in (
            ("default", {}),
            ("beijing", {"birth_timezone": "Asia/Shanghai"}),
            ("xinjiang", {"birth_timezone": "Asia/Urumqi"}),
        )
    ]
    batch = fatebridge.batch(
        calls, subjects={"p": _URUMQI}, format="json", hoist_shared=False
    )
    rows = [item["result"] for item in batch["results"]]
    assert [r["four_pillars"]["hour"]["branch"] for r in rows] == ["辰", "辰", "巳"]
    assert [_CLOCK_WARNING in r["run_metadata"].get("warnings", []) for r in rows] == [
        True,
        False,
        False,
    ]


def test_compatibility_warns_only_for_the_implicit_clock() -> None:
    args = {
        prefix + k: v for prefix in ("person1_", "person2_") for k, v in _URUMQI.items()
    }
    result = fatebridge.run(
        "bazi_compatibility",
        {**args, "person1_birth_timezone": "Asia/Urumqi"},
        format="json",
    )
    warnings = result["run_metadata"]["warnings"]
    assert "person1_" + _CLOCK_WARNING not in warnings
    assert "person2_" + _CLOCK_WARNING in warnings


@pytest.mark.parametrize(
    "time", [{"birth_time_unknown": True}, {"birth_time_window": ["10:30", "10:32"]}]
)
def test_geocentric_chart_does_not_require_a_unique_place(
    time: dict[str, object],
) -> None:
    result = fatebridge.run(
        "astrology_chart",
        {
            "birth_date": "1999-01-01",
            "birth_place": "朝阳",
            "birth_timezone": "Asia/Shanghai",
            "use_true_solar_time": False,
            **time,
        },
        format="json",
    )
    assert result["status"] == "partial"
    assert result["person_info"]["birth_longitude"] is None


def test_clock_warning_needs_a_birth_date_and_a_nonblank_zone_clears_it() -> None:
    year_only = fatebridge.run(
        "fengshui_minggua",
        {"birth_place": "乌鲁木齐", "effective_birth_year": 1990},
        format="json",
    )
    assert year_only["status"] == "partial"
    assert _CLOCK_WARNING not in year_only.get("run_metadata", {}).get("warnings", [])
    profile = fatebridge.run(
        "cross_tradition_profile",
        {**_URUMQI, "birth_timezone": " ", "traditions": ["bazi"]},
        format="json",
    )
    assert profile["subject_profile"]["birth_timezone"] == "Asia/Shanghai"
    assert _CLOCK_WARNING in profile["run_metadata"]["warnings"]
