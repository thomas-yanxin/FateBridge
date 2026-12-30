"""Behavior tests for dual-boundary Chinese zodiac (立春 vs 农历正月初一)."""

from __future__ import annotations

import pytest

import fatebridge


def test_normal_mid_year_zodiac_agrees_across_boundaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    out = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
        },
        format="json",
    )
    assert out["status"] == "complete"
    assert out["boundary_conflict"] is False
    assert out["conflicts"] == []
    assert out["lichun"]["zodiac_zh"] == "马"
    assert out["lichun"]["zodiac_en"] == "horse"
    assert out["lunar_new_year"]["zodiac_zh"] == "马"
    assert out["coverage"]["lichun_resolved"] is True
    assert out["coverage"]["lunar_new_year_resolved"] is True


def test_dual_boundary_conflict_between_lichun_and_lunar_new_year() -> None:
    out = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_year": 2024,
            "birth_month": 2,
            "birth_day": 5,
            "birth_hour": 12,
            "birth_minute": 0,
            "birth_timezone": "Asia/Shanghai",
        },
        format="json",
    )
    assert out["status"] == "complete"
    assert out["boundary_conflict"] is True
    assert out["lichun"]["zodiac_zh"] == "龙"
    assert out["lunar_new_year"]["zodiac_zh"] == "兔"
    assert out["conflicts"][0]["kind"] == "lichun_vs_lunar_new_year"


def test_unknown_birth_time_on_lichun_day_preserves_both_candidates() -> None:
    out = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_date": "2024-02-04",
            "birth_time_unknown": True,
            "birth_timezone": "Asia/Shanghai",
        },
        format="json",
    )
    assert out["status"] == "partial"
    assert out["lichun"] is None
    assert out["coverage"]["lichun_boundary_time_sensitive"] is True
    assert [c["zodiac_zh"] for c in out["lichun_candidates"]] == ["兔", "龙"]
    assert out["lunar_new_year"]["zodiac_zh"] == "兔"


def test_annual_tai_sui_and_pair_relations() -> None:
    rat_2026 = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_year": 1996,
            "birth_month": 6,
            "birth_day": 15,
            "analysis_year": 2026,
        },
        format="json",
    )
    tags_rat = rat_2026["annual_tai_sui"]["by_convention"]["lichun"]["tai_sui_tags"]
    assert "chong_tai_sui" in tags_rat

    horse_2026 = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_year": 1990,
            "birth_month": 6,
            "birth_day": 15,
            "analysis_year": 2026,
        },
        format="json",
    )
    tags_horse = horse_2026["annual_tai_sui"]["by_convention"]["lichun"]["tai_sui_tags"]
    assert "zhi_tai_sui" in tags_horse and "xing_tai_sui" in tags_horse

    compat_he = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_year": 1996,
            "birth_month": 6,
            "birth_day": 15,
            "person2_birth_year": 1997,
            "person2_birth_month": 6,
            "person2_birth_day": 15,
        },
        format="json",
    )
    assert (
        compat_he["compatibility"]["relations_by_convention"]["lichun"]["six_harmony"]
        is True
    )

    compat_sanhe = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_year": 1996,
            "birth_month": 6,
            "birth_day": 15,
            "person2_birth_year": 1992,
            "person2_birth_month": 6,
            "person2_birth_day": 15,
        },
        format="json",
    )
    assert (
        compat_sanhe["compatibility"]["relations_by_convention"]["lichun"][
            "three_harmony"
        ]
        is True
    )

    compat_chong = fatebridge.run(
        "chinese_zodiac",
        {
            "birth_year": 1996,
            "birth_month": 6,
            "birth_day": 15,
            "person2_birth_year": 1990,
            "person2_birth_month": 6,
            "person2_birth_day": 15,
        },
        format="json",
    )
    assert (
        compat_chong["compatibility"]["relations_by_convention"]["lichun"]["six_clash"]
        is True
    )


def test_chinese_zodiac_lichun_day_omitted_birth_hour_returns_partial() -> None:
    """Omitting birth_hour on Lichun day without birth_time_unknown never guesses post-Lichun."""
    out = fatebridge.run(
        "chinese_zodiac",
        {"birth_year": 2024, "birth_month": 2, "birth_day": 4},
        format="json",
    )
    assert out["status"] == "partial"
    assert out["lichun"] is None
    assert out["coverage"]["lichun_boundary_time_sensitive"] is True
    assert out["coverage"]["birth_time_unknown"] is True
    assert len(out["lichun_candidates"]) == 2


def test_chinese_zodiac_cold_and_warm_solar_cache_emit_identical_metadata() -> None:
    """Warm solar-term cache hits replay ephemeris model observations identically to cold runs."""
    import json

    from fatebridge.core.almanac import get_solar_terms_for_year

    payload = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "analysis_year": 2026,
    }
    get_solar_terms_for_year.cache_clear()
    cold = fatebridge.run("chinese_zodiac", payload, format="json")
    warm = fatebridge.run("chinese_zodiac", payload, format="json")
    assert cold["run_metadata"] == warm["run_metadata"]
    assert json.dumps(cold, sort_keys=True, ensure_ascii=False) == json.dumps(
        warm, sort_keys=True, ensure_ascii=False
    )

    get_solar_terms_for_year.cache_clear()
    cold_audit = fatebridge.run(
        "chinese_zodiac", payload, include=["audit"], format="json"
    )
    warm_audit = fatebridge.run(
        "chinese_zodiac", payload, include=["audit"], format="json"
    )
    assert cold_audit["run_metadata"].get("ephemeris_model") == warm_audit[
        "run_metadata"
    ].get("ephemeris_model")
