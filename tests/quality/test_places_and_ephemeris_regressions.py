"""Regression tests for place resolution, fixed-star catalogue loading, and calendar advisories."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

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
