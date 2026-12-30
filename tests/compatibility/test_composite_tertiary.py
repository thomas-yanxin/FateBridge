"""Behavior tests for composite tertiary progressions."""

from __future__ import annotations

import math

import pytest

import fatebridge
from fatebridge.core.astro.relationship_geometry import unique_midpoint

_PAIR = {
    "inner_name": "甲",
    "inner_birth_year": 1990,
    "inner_birth_month": 5,
    "inner_birth_day": 15,
    "inner_birth_hour": 10,
    "inner_birth_minute": 30,
    "inner_birth_timezone": "Asia/Shanghai",
    "inner_birth_longitude": 116.4074,
    "inner_birth_latitude": 39.9042,
    "outer_name": "乙",
    "outer_birth_year": 1992,
    "outer_birth_month": 8,
    "outer_birth_day": 20,
    "outer_birth_hour": 14,
    "outer_birth_minute": 0,
    "outer_birth_timezone": "Asia/Shanghai",
    "outer_birth_longitude": 121.4737,
    "outer_birth_latitude": 31.2304,
}


def test_progressed_then_composite_matches_independent_midpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    target = {
        "analysis_year": 2026,
        "analysis_month": 6,
        "analysis_day": 15,
        "analysis_hour": 12,
        "analysis_minute": 0,
    }
    comp_tert = fatebridge.run(
        "relationship_chart",
        {
            **_PAIR,
            "relative_mode": "composite_tertiary",
            "composite_progression_method": "progressed_then_composite",
            **target,
        },
        include=["natal_composite_chart", "audit"],
        format="json",
    )
    assert (
        comp_tert["relationship_profile"]["relative_mode_normalized"]
        == "composite_tertiary"
    )
    assert (
        comp_tert["relationship_profile"]["primary_layer"] == "composite_tertiary_chart"
    )
    assert comp_tert["chart"]["chart_profile"]["chart_type"] == "composite_tertiary"
    assert (
        comp_tert["natal_composite_chart"]["chart_profile"]["chart_type"] == "composite"
    )
    assert "progression_context" in comp_tert
    assert comp_tert["composite_tertiary_to_natal_aspects"] is not None

    inner_tp = fatebridge.run(
        "western_progression",
        {
            "name": "甲",
            "birth_year": _PAIR["inner_birth_year"],
            "birth_month": _PAIR["inner_birth_month"],
            "birth_day": _PAIR["inner_birth_day"],
            "birth_hour": _PAIR["inner_birth_hour"],
            "birth_minute": _PAIR["inner_birth_minute"],
            "birth_timezone": _PAIR["inner_birth_timezone"],
            "birth_longitude": _PAIR["inner_birth_longitude"],
            "birth_latitude": _PAIR["inner_birth_latitude"],
            "technique": "tertiary_progression",
            **target,
        },
        format="json",
    )
    outer_tp = fatebridge.run(
        "western_progression",
        {
            "name": "乙",
            "birth_year": _PAIR["outer_birth_year"],
            "birth_month": _PAIR["outer_birth_month"],
            "birth_day": _PAIR["outer_birth_day"],
            "birth_hour": _PAIR["outer_birth_hour"],
            "birth_minute": _PAIR["outer_birth_minute"],
            "birth_timezone": _PAIR["outer_birth_timezone"],
            "birth_longitude": _PAIR["outer_birth_longitude"],
            "birth_latitude": _PAIR["outer_birth_latitude"],
            "technique": "tertiary_progression",
            **target,
        },
        format="json",
    )
    comp_planets = {p["id"]: p for p in comp_tert["chart"]["planets"]}
    expected_sun = unique_midpoint(
        inner_tp["sun"]["longitude"], outer_tp["sun"]["longitude"]
    )
    expected_moon = unique_midpoint(
        inner_tp["moon"]["longitude"], outer_tp["moon"]["longitude"]
    )
    assert math.remainder(
        comp_planets["sun"]["longitude"] - expected_sun, 360.0
    ) == pytest.approx(0.0, abs=1e-5)
    assert math.remainder(
        comp_planets["moon"]["longitude"] - expected_moon, 360.0
    ) == pytest.approx(0.0, abs=1e-5)


def test_davison_tertiary_and_naibod_house_method(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    dav_out = fatebridge.run(
        "relationship_chart",
        {
            **_PAIR,
            "relative_mode": "composite_tertiary",
            "composite_progression_method": "davison_tertiary",
            "davison_variant": "spherical",
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
        },
        include=["chart_details", "audit"],
        format="json",
    )
    assert dav_out["relationship_profile"]["davison_variant"] == "spherical"
    assert dav_out["progression_context"]["davison_progressed_datetime"] is not None
    assert len(dav_out["chart"]["houses"]) == 12

    naibod_out = fatebridge.run(
        "relationship_chart",
        {
            **_PAIR,
            "relative_mode": "composite_tertiary",
            "composite_progression_method": "progressed_then_composite",
            "tertiary_house_method": "naibod_in_ra",
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 15,
            "analysis_hour": 12,
            "analysis_minute": 0,
        },
        include=["chart_details"],
        format="json",
    )
    assert naibod_out["progression_context"]["tertiary_house_method"] == "naibod_in_ra"
    assert len(naibod_out["chart"]["houses"]) == 12


def test_composite_tertiary_mode_guards() -> None:
    bad_mode = fatebridge.run(
        "relationship_chart",
        {**_PAIR, "relative_mode": "compare", "analysis_year": 2026},
        format="json",
    )
    assert bad_mode["error_code"] == "validation_error"
    assert bad_mode["issues"][0]["code"] == "invalid_mode_parameters"

    bad_unknown = fatebridge.run(
        "relationship_chart",
        {
            "inner_birth_year": 1990,
            "inner_birth_month": 5,
            "inner_birth_day": 15,
            "inner_birth_time_unknown": True,
            "inner_birth_timezone": "Asia/Shanghai",
            "inner_birth_longitude": 116.4074,
            "inner_birth_latitude": 39.9042,
            "outer_birth_year": 1992,
            "outer_birth_month": 8,
            "outer_birth_day": 20,
            "outer_birth_hour": 14,
            "outer_birth_timezone": "Asia/Shanghai",
            "outer_birth_longitude": 121.4737,
            "outer_birth_latitude": 31.2304,
            "relative_mode": "composite_tertiary",
            "analysis_year": 2026,
        },
        format="json",
    )
    assert bad_unknown["error_code"] == "validation_error"
    assert bad_unknown["issues"][0]["code"] == "invalid_mode_parameters"
