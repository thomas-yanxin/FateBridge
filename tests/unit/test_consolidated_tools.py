"""Comprehensive tests for all 11 consolidated unified tools and their discriminators."""

from __future__ import annotations

import pytest

import fatebridge
from fatebridge.application.tool_catalog import all_catalog, get_spec
from fatebridge.core.contracts.bazi import BAZI_TIMING_SCOPE_OUTPUT_MODELS
from fatebridge.core.requests.astrology import (
    AstroChartRequest,
    WesternSpecializedChartRequest,
)
from tests.fixtures.fengshui import LEGACY_PAYLOADS

_BIRTH_BAZI = {
    "name": "测试甲",
    "gender": "male",
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "北京",
    "birth_longitude": 116.4074,
    "analysis_year": 2026,
    "analysis_month": 6,
    "analysis_day": 15,
    "analysis_hour": 12,
}

_BIRTH_ASTRO = {
    "name": "测试甲",
    "gender": "male",
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "北京",
    "birth_longitude": 116.4074,
    "birth_latitude": 39.9042,
    "analysis_year": 2026,
    "analysis_month": 6,
    "analysis_day": 15,
    "analysis_hour": 12,
    "analysis_minute": 0,
}

_EVENT_CLOCK = {
    "name": "事件测试",
    "analysis_year": 2026,
    "analysis_month": 6,
    "analysis_day": 15,
    "analysis_hour": 12,
    "analysis_minute": 0,
    "analysis_timezone": "Asia/Shanghai",
    "analysis_longitude": 116.4074,
    "analysis_latitude": 39.9042,
}


def test_consolidated_catalog_surface_is_exactly_66_tools() -> None:
    specs = {s.name: s for s in all_catalog()}
    assert len(specs) == 66
    consolidated = {
        "bazi_timing",
        "meihua",
        "liuren",
        "fengshui_flying_stars",
        "fengshui_school_analysis",
        "western_return",
        "hellenistic_timing",
        "primary_directions",
        "western_progression",
        "western_event_chart",
        "western_specialized_chart",
    }
    assert consolidated <= set(specs)
    removed = {
        "bazi_luck_cycles",
        "bazi_yearly_timing",
        "bazi_monthly_timing",
        "bazi_daily_timing",
        "bazi_hourly_timing",
        "meihua_time_cast",
        "meihua_cast",
        "liuren_chart",
        "liuren_yearly_timing",
        "fengshui_annual_stars",
        "fengshui_monthly_stars",
        "fengshui_xuankong_house_chart",
        "fengshui_bazhai",
        "fengshui_jinsuo",
        "solar_return",
        "lunar_return",
        "planetary_returns",
        "profection",
        "zodiacal_releasing",
        "firdaria",
        "decennials",
        "primary_directions_chart",
        "solar_arc",
        "chart_for_year",
        "horary_chart",
        "election_chart",
        "mundane_ingress_chart",
        "thirteen_sector_chart",
        "hellenistic_chart",
        "hamburg_midpoint_chart",
        "harmonic_chart",
    }
    assert removed.isdisjoint(specs)


def test_bazi_timing_all_6_scopes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    for scope in BAZI_TIMING_SCOPE_OUTPUT_MODELS:
        res = fatebridge.run(
            "bazi_timing", {**_BIRTH_BAZI, "scope": scope}, format="json"
        )
        assert "error" not in res, (scope, res)
        assert "analysis_context" in res


def test_meihua_both_modes_and_cross_mode_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    r_time = fatebridge.run(
        "meihua",
        {
            "mode": "time",
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
            "analysis_timezone": "Asia/Shanghai",
        },
        format="json",
    )
    assert "error" not in r_time, r_time

    r_exp = fatebridge.run(
        "meihua",
        {
            "mode": "explicit",
            "casting": {
                "method": "sound_groups",
                "first_count": 3,
                "second_count": 5,
                "hour_branch": "wu",
            },
        },
        format="json",
    )
    assert "error" not in r_exp, r_exp

    bad_time = fatebridge.run(
        "meihua",
        {
            "mode": "time",
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "casting": {
                "method": "sound_groups",
                "first_count": 3,
                "second_count": 5,
                "hour_branch": "wu",
            },
        },
        format="json",
    )
    assert bad_time["error_code"] == "validation_error"

    bad_exp = fatebridge.run(
        "meihua",
        {
            "mode": "explicit",
            "analysis_year": 2026,
            "casting": {
                "method": "sound_groups",
                "first_count": 3,
                "second_count": 5,
                "hour_branch": "wu",
            },
        },
        format="json",
    )
    assert bad_exp["error_code"] == "validation_error"


def test_liuren_both_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    r_chart = fatebridge.run(
        "liuren",
        {
            "mode": "chart",
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 4,
            "analysis_hour": 21,
            "analysis_minute": 18,
            "analysis_timezone": "Asia/Shanghai",
            "use_true_solar_time": False,
        },
        format="json",
    )
    assert "error" not in r_chart, r_chart
    assert "four_lessons" in r_chart

    r_yearly = fatebridge.run(
        "liuren",
        {
            "mode": "yearly_timing",
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 4,
            "analysis_hour": 21,
            "analysis_minute": 18,
            "analysis_timezone": "Asia/Shanghai",
            "use_true_solar_time": False,
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "gender": "male",
        },
        format="json",
    )
    assert "error" not in r_yearly, r_yearly
    assert "runyear" in r_yearly

    bad_chart = fatebridge.run(
        "liuren",
        {
            "mode": "chart",
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 4,
            "analysis_hour": 21,
            "window_start": "2026-01-01",
            "window_end": "2027-01-01",
        },
        format="json",
    )
    assert bad_chart["error_code"] == "validation_error"


def test_fengshui_consolidated_tools_all_variants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    for scope, key in (
        ("annual", "annual_stars"),
        ("monthly", "monthly_stars"),
        ("house_chart", "xuankong_house_chart"),
    ):
        res = fatebridge.run(
            "fengshui_flying_stars",
            {"scope": scope, **LEGACY_PAYLOADS[key]},
            format="json",
        )
        assert "error" not in res, (scope, res)
        assert res["status"] == "complete"

    bad_fs = fatebridge.run(
        "fengshui_flying_stars",
        {
            "scope": "annual",
            "effective_year": 2026,
            **LEGACY_PAYLOADS["xuankong_house_chart"],
        },
        format="json",
    )
    assert bad_fs["error_code"] == "validation_error"

    for school in ("bazhai", "jinsuo"):
        res = fatebridge.run(
            "fengshui_school_analysis",
            {"school": school, **LEGACY_PAYLOADS[school]},
            format="json",
        )
        assert "error" not in res, (school, res)
        assert res["status"] == "complete"

    bad_school = fatebridge.run(
        "fengshui_school_analysis",
        {"school": "jinsuo", **LEGACY_PAYLOADS["bazhai"]},
        format="json",
    )
    assert bad_school["error_code"] == "validation_error"


def test_western_consolidated_tools_all_variants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")

    for return_type in ("solar", "lunar", "planetary"):
        payload = (
            {
                k: v
                for k, v in _BIRTH_ASTRO.items()
                if k not in {"analysis_hour", "analysis_minute"}
            }
            if return_type == "planetary"
            else _BIRTH_ASTRO
        )
        res = fatebridge.run(
            "western_return",
            {**payload, "return_type": return_type},
            format="json",
        )
        assert "error" not in res, (return_type, res)
        assert "analysis_context" in res

    bad_ret = fatebridge.run(
        "western_return",
        {**_BIRTH_ASTRO, "return_type": "planetary", "orb_limit": 2.0},
        format="json",
    )
    assert bad_ret["error_code"] == "validation_error"

    for technique in ("profection", "zodiacal_releasing", "firdaria", "decennials"):
        res = fatebridge.run(
            "hellenistic_timing",
            {**_BIRTH_ASTRO, "technique": technique},
            format="json",
        )
        assert "error" not in res, (technique, res)
        assert "analysis_context" in res

    bad_hell = fatebridge.run(
        "hellenistic_timing",
        {
            **_BIRTH_ASTRO,
            "technique": "profection",
            "firdaria_night_order": "classical_al_biruni",
        },
        format="json",
    )
    assert bad_hell["error_code"] == "validation_error"

    for mode in ("table", "chart"):
        res = fatebridge.run(
            "primary_directions",
            {**_BIRTH_ASTRO, "mode": mode},
            format="json",
        )
        assert "error" not in res, (mode, res)
        assert "current_arc_degrees" in res

    for technique in ("solar_arc", "secondary_progression", "given_year"):
        res = fatebridge.run(
            "western_progression",
            {**_BIRTH_ASTRO, "technique": technique},
            format="json",
        )
        assert "error" not in res, (technique, res)
        assert "analysis_context" in res

    event_cases = [
        {**_EVENT_CLOCK, "event_kind": "horary", "category": "general"},
        {**_EVENT_CLOCK, "event_kind": "election", "topic_id": "marriage"},
        {
            "event_kind": "mundane_ingress",
            "analysis_year": 2026,
            "ingress_term": "vernal_equinox",
            "analysis_timezone": "Asia/Shanghai",
            "analysis_longitude": 116.4074,
            "analysis_latitude": 39.9042,
        },
    ]
    for payload in event_cases:
        res = fatebridge.run("western_event_chart", payload, format="json")
        assert "error" not in res, (payload["event_kind"], res)
        assert "analysis_context" in res

    bad_evt = fatebridge.run(
        "western_event_chart",
        {**_EVENT_CLOCK, "event_kind": "horary", "topic_id": "marriage"},
        format="json",
    )
    assert bad_evt["error_code"] == "validation_error"

    natal_only_astro = {
        k: v
        for k, v in _BIRTH_ASTRO.items()
        if k
        not in {
            "gender",
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "analysis_hour",
            "analysis_minute",
        }
    }
    for chart_kind in (
        "thirteen_sector",
        "hellenistic",
        "hamburg_midpoint",
        "harmonic",
    ):
        res = fatebridge.run(
            "western_specialized_chart",
            {**natal_only_astro, "chart_kind": chart_kind},
            format="json",
        )
        assert "error" not in res, (chart_kind, res)
        assert "chart_profile" in res

    bad_spec = fatebridge.run(
        "western_specialized_chart",
        {**natal_only_astro, "chart_kind": "hellenistic", "harmonic": 9},
        format="json",
    )
    assert bad_spec["error_code"] == "validation_error"

    assert "chart_variant" not in AstroChartRequest.model_fields
    assert "chart_kind" in WesternSpecializedChartRequest.model_fields
    assert get_spec("western_specialized_chart") is not None
