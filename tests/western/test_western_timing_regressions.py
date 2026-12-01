"""Regression tests locking in all P0/P1/P2 fixes across western timing, predictive, and lifespan tools."""

from __future__ import annotations

from fractions import Fraction

import pytest

from fatebridge.core.astro.astrology_lifespan import (
    _true_obliquity_tt,
    build_jaynes_declination_payload,
)
from fatebridge.core.astro.geometry import oblique_ascension_for_longitude
from fatebridge.core.astro.time_scales import SECONDARY_PROGRESSION_YEAR_KEY
from fatebridge.core.astro.western_points import (
    TRANSIT_POINT_NAMES,
    longitude_to_point_dict,
)
from fatebridge.core.predictive._common import (
    build_natal_house_locator,
    build_natal_subject,
    build_predictive_birth_info,
)
from fatebridge.core.predictive.primary_directions import (
    PRIMARY_DIRECTION_TIME_KEY_RATES,
    primary_direction_houses_armc,
)
from fatebridge.core.requests.western_timing import (
    WesternDecennialsRequest,
    WesternTimingRequest,
)
from fatebridge.services.western_lifespan import (
    calculate_age_point,
    calculate_distributions,
    calculate_harmonic_chart,
    calculate_jaynesprog,
    calculate_keypoints,
    calculate_lunation_phase,
    calculate_persian_directed,
    calculate_vedicprog,
)
from fatebridge.services.western_timing import (
    calculate_timing_tool,
    calculate_western_timing_analysis,
)

LONDON_BIRTH = dict(
    birth_year=1990,
    birth_month=5,
    birth_day=15,
    birth_hour=10,
    birth_minute=30,
    birth_timezone="Europe/London",
    birth_longitude=-0.1278,
    birth_latitude=51.5074,
)

BEIJING_BIRTH = dict(
    birth_year=1990,
    birth_month=5,
    birth_day=15,
    birth_hour=10,
    birth_minute=30,
    birth_timezone="Asia/Shanghai",
    birth_longitude=116.4,
    birth_latitude=39.9,
)


def test_longitude_to_point_dict_preserves_fraction_sign() -> None:
    point = longitude_to_point_dict("sun", Fraction(125))
    assert point["sign"] == "leo"
    assert point["degree_in_sign"] == 5.0
    assert point["longitude"] == 125.0


def test_mundane_primary_directions_51_5n_match_across_house_methods() -> None:
    arcs: dict[str, float] = {}
    for method in ("placidus", "regiomontanus", "campanus"):
        payload = calculate_timing_tool(
            "primary_directions",
            **LONDON_BIRTH,
            analysis_year=2026,
            analysis_month=10,
            analysis_day=12,
            pd_method=method,
            pd_direction_mode="mundane",
            pd_max_age_years=150.0,
        )
        assert "error" not in payload, payload
        asc_mc = [
            row
            for row in payload["timeline"]
            if row["promissor"] == "ascendant"
            and row["significator"] == "midheaven"
            and row["aspect"] == "conjunction"
        ]
        assert len(asc_mc) == 1
        arcs[method] = asc_mc[0]["arc_degrees"]
        assert asc_mc[0]["coordinate_system"] in {
            "mundane_semiarc",
            "circle_of_position",
            "prime_vertical",
        }

    assert arcs["placidus"] == pytest.approx(arcs["regiomontanus"], abs=1e-6)
    assert arcs["placidus"] == pytest.approx(arcs["campanus"], abs=1e-6)
    assert 110.0 <= arcs["placidus"] <= 125.0

    # Converse direction should invert the sign of applied arc cleanly.
    conv = calculate_timing_tool(
        "primary_directions",
        **LONDON_BIRTH,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
        pd_method="placidus",
        pd_type="converse",
        pd_direction_mode="mundane",
    )
    assert conv["current_arc_degrees"] < 0
    assert conv["coordinate_points"]["sun"]["coordinate_system"] == "right_ascension"


def test_primary_directions_chart_51_5n_advances_ramc_via_houses_armc() -> None:
    chart = calculate_timing_tool(
        "primary_directions_chart",
        **LONDON_BIRTH,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
        pd_method="placidus",
        pd_direction_mode="zodiacal",
    )
    assert "error" not in chart, chart
    assert len(chart["directed_houses"]) == 12

    from fatebridge.core.predictive.primary_directions import (
        build_primary_direction_equatorial_context,
    )

    birth_info = build_predictive_birth_info(**LONDON_BIRTH)
    ctx = build_primary_direction_equatorial_context(birth_info)
    assert ctx is not None
    expected_asc, expected_mc, expected_cusps = primary_direction_houses_armc(
        armc=(ctx.armc + chart["current_arc_degrees"]) % 360.0,
        latitude=birth_info.latitude,
        obliquity=ctx.obliquity,
        house_code=b"P",
        longitude_origin=ctx.longitude_origin,
    )
    assert chart["directed_ascendant"]["longitude"] == pytest.approx(
        expected_asc, abs=1e-3
    )
    assert chart["directed_midheaven"]["longitude"] == pytest.approx(
        expected_mc, abs=1e-3
    )
    for row, cusp in zip(chart["directed_houses"], expected_cusps):
        assert row["cusp_longitude"] == pytest.approx(cusp, abs=1e-3)


def test_bounds_directions_51_5n_uses_oblique_ascension_rising_times() -> None:
    payload = calculate_distributions(**LONDON_BIRTH, max_age_years=90)
    assert "error" not in payload, payload
    assert payload["direction_model"] == "oblique_ascension"
    first_period = payload["periods"][0]
    asc_lon = payload["natal_reference"]["ascendant"]["longitude"]
    birth_info = build_predictive_birth_info(**LONDON_BIRTH)
    natal_subject = build_natal_subject(birth_info)
    obl = _true_obliquity_tt(natal_subject.tt.as_float())
    end_lon = (asc_lon - (asc_lon % 30.0)) + first_period["bound_end_degree"]
    oa_start = oblique_ascension_for_longitude(
        asc_lon, latitude=birth_info.latitude, obliquity=obl
    )
    oa_end = oblique_ascension_for_longitude(
        end_lon, latitude=birth_info.latitude, obliquity=obl
    )
    assert oa_start is not None and oa_end is not None
    expected_oa_age = round(
        ((oa_end - oa_start) % 360.0) / payload["rate_deg_per_year"], 3
    )
    assert first_period["end_age_years"] == expected_oa_age
    naive_zodiacal_end = first_period["bound_end_degree"] - (asc_lon % 30.0)
    # At 51.5°N Leo rising ascends far faster/slower than 1°/yr ecliptic arc.
    assert abs(first_period["end_age_years"] - naive_zodiacal_end) > 1.0


def test_van_dam_and_solar_arc_pd_time_keys_solve_nonlinear_bisection_at_age_90() -> (
    None
):
    equinox_birth = dict(
        birth_year=1990,
        birth_month=3,
        birth_day=21,
        birth_hour=12,
        birth_minute=0,
        birth_timezone="UTC",
        birth_longitude=0.0,
        birth_latitude=51.5,
    )
    for time_key in ("van_dam", "solar_arc"):
        payload = calculate_timing_tool(
            "primary_directions",
            **equinox_birth,
            analysis_year=2080,
            analysis_month=3,
            analysis_day=21,
            pd_time_key=time_key,
            pd_direction_mode="zodiacal",
            pd_max_age_years=100.0,
        )
        assert "error" not in payload, payload
        # At age 90, Sun advances ~87.2-87.4° (~88.7 days from equinox), not 90°.
        assert 86.5 < payload["current_arc_degrees"] < 88.2
        assert payload["current_coordinate_points"]["sun"]["coordinate_system"] == (
            "right_ascension"
        )


def test_solar_return_full_chart_and_uncapped_window() -> None:
    sr = calculate_timing_tool(
        "solar_return",
        **BEIJING_BIRTH,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
    )
    assert "error" not in sr, sr
    assert set(sr["planets"]) == {
        "sun",
        "moon",
        "mercury",
        "venus",
        "mars",
        "jupiter",
        "saturn",
        "uranus",
        "neptune",
        "pluto",
        "north_node",
        "south_node",
    }
    assert len(sr["houses"]) == 12
    assert sr["aspects"] and all(
        "applying" in a
        for a in sr["aspects"]
        if a["source"] not in {"ascendant", "midheaven"}
    )
    assert 1 <= sr["ascendant_natal_house"] <= 12
    assert sr["muntha"]["sign"] and sr["lord_of_year"]

    sr_win = calculate_timing_tool(
        "solar_return",
        **BEIJING_BIRTH,
        window_start="2000-01-01",
        window_end="2028-12-31",
    )
    assert len(sr_win["returns_in_window"]) == 29
    assert sr_win["returns_total_count"] == 29
    assert sr_win.get("returns_truncated") is None

    sr_capped = calculate_timing_tool(
        "solar_return",
        **BEIJING_BIRTH,
        window_start="2000-01-01",
        window_end="2028-12-31",
        max_returns=5,
    )
    assert len(sr_capped["returns_in_window"]) == 5
    assert sr_capped["returns_total_count"] == 29
    assert sr_capped["returns_truncated"] is True


def test_transit_projects_onto_natal_houses_and_includes_applying_flag() -> None:
    birth_info = build_predictive_birth_info(**BEIJING_BIRTH)
    natal_subject = build_natal_subject(birth_info)
    locator = build_natal_house_locator(natal_subject)
    assert locator is not None

    snap = calculate_timing_tool(
        "transit_chart",
        **BEIJING_BIRTH,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
    )
    assert "error" not in snap, snap
    for name, pt in snap["transit_reference"].items():
        if name in {"ascendant", "midheaven"}:
            continue
        assert pt["house"] == locator(pt["longitude"])
    assert snap["aspects"]
    assert all(isinstance(a["applying"], bool) for a in snap["aspects"])

    scan = calculate_timing_tool(
        "transit_chart",
        **BEIJING_BIRTH,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
        window_start="2026-10-01",
        window_end="2026-10-31",
    )
    assert scan["aspect_events"]
    assert all(isinstance(ev["applying"], bool) for ev in scan["aspect_events"])

    # Sidereal non-prograde houses use natal-epoch ayanamsa cleanly.
    sidereal_birth = build_predictive_birth_info(**LONDON_BIRTH)
    sidereal_subject = build_natal_subject(sidereal_birth, zodiac_type="sidereal")
    assert build_natal_house_locator(sidereal_subject) is not None


def test_secondary_progression_uses_naibod_in_ra_and_includes_outer_planets() -> None:
    wt = calculate_western_timing_analysis(
        **BEIJING_BIRTH,
        analysis_year=2026,
        analysis_month=5,
        analysis_day=15,
        techniques=["secondary_progression"],
    )
    sp = wt["directions"]["secondary_progression"]
    assert sp["calculation_options"]["house_method"] == "naibod_in_ra"
    assert set(sp["positions"]) == set(TRANSIT_POINT_NAMES)
    # After 36 years, Naibod MC advances ~35.5° (~1°/yr), not Quotidian 360°/yr spin.
    natal_mc = wt["natal_reference"]["midheaven"]["longitude"]
    prog_mc = sp["midheaven"]["longitude"]
    delta_mc = (prog_mc - natal_mc) % 360.0
    assert 30.0 < delta_mc < 42.0
    expected_rate = PRIMARY_DIRECTION_TIME_KEY_RATES["naibod"]
    assert 35.0 * expected_rate - 2.0 < delta_mc < 37.0 * expected_rate + 2.0

    vedic = calculate_vedicprog(
        **BEIJING_BIRTH, analysis_year=2026, analysis_month=5, analysis_day=15
    )
    assert "pluto" in vedic["positions"]


def test_solar_arc_truncation_flags_outer_planets_and_excludes_birth_self_conjunction() -> (
    None
):
    at_birth = calculate_timing_tool(
        "solar_arc",
        **BEIJING_BIRTH,
        analysis_year=1990,
        analysis_month=5,
        analysis_day=15,
    )
    assert "error" not in at_birth, at_birth
    assert set(at_birth["positions"]) == set(TRANSIT_POINT_NAMES)
    assert [
        a
        for a in at_birth["aspects"]
        if a["source"] == a["target"] and a["aspect"] == "conjunction"
    ] == []

    capped = calculate_timing_tool(
        "solar_arc",
        **BEIJING_BIRTH,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
        orb_limit=5.0,
        max_hits=2,
        window_start="2020-01-01",
        window_end="2035-12-31",
    )
    assert len(capped["aspects"]) == 2
    assert capped["aspects_truncated"] is True
    assert len(capped["aspect_events"]) == 2
    assert capped["aspect_events_total_count"] > 2
    assert capped["aspect_events_truncated"] is True


def test_p1_p2_lifespan_and_timing_refinements() -> None:
    persian = calculate_persian_directed(**BEIJING_BIRTH, max_age_years=90.0)
    assert "ascendant" in persian["target_bodies"]
    assert "midheaven" in persian["target_bodies"]
    assert persian["promissors"]
    assert persian["calculation_options"]["rate_deg_per_year"] == 1.0

    harmonic = calculate_harmonic_chart(**BEIJING_BIRTH, harmonic=5)
    assert set(harmonic["positions"]) == set(TRANSIT_POINT_NAMES)
    assert harmonic["aspects"] and harmonic["aspects_total_count"] == len(
        harmonic["aspects"]
    )

    ap = calculate_age_point(**BEIJING_BIRTH)
    assert any(c["id"] == "north_node" for c in ap["contacts"])
    assert any(
        a["aspect"] in {"sextile", "square", "trine", "quincunx"} for a in ap["aspects"]
    )
    assert ap["aspect_count"] == len(ap["aspects"])
    assert len(ap["low_points"]) == 12
    assert all(lp["ratio"] == 0.618 for lp in ap["low_points"])

    near_zero = build_jaynes_declination_payload(
        {"sun": 0.2}, {"moon": -0.3}, orb_limit=0.8
    )
    assert [p["kind"] for p in near_zero["parallels"]] == ["contraparallel", "parallel"]

    jp = calculate_jaynesprog(
        **BEIJING_BIRTH,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
        window_start="2020-01-01",
        window_end="2035-12-31",
    )
    assert "out_of_bounds" in jp
    assert "progressed" in jp["out_of_bounds"]
    assert jp["out_of_bounds_events"]

    kp = calculate_keypoints(**BEIJING_BIRTH)
    assert kp["activations"][0]["age"] == 1
    assert kp["activations"][0]["date"] == "1990-05-15"

    lp = calculate_lunation_phase(**BEIJING_BIRTH, max_age_years=30)
    assert lp["phase_ingresses"]
    first_ing = lp["phase_ingresses"][0]
    birth_dt = build_predictive_birth_info(**BEIJING_BIRTH).local_datetime
    assert first_ing["event_date"] >= birth_dt.strftime("%Y-%m-%d")
    assert float(SECONDARY_PROGRESSION_YEAR_KEY) == pytest.approx(365.24219, abs=1e-9)

    prof = calculate_timing_tool(
        "profection",
        **BEIJING_BIRTH,
        window_start="2000-01-01",
        window_end="2028-12-31",
    )
    assert len(prof["profections"]) == 30

    cfy = calculate_timing_tool(
        "chart_for_year",
        **BEIJING_BIRTH,
        window_start="2010-01-01",
        window_end="2025-12-31",
    )
    assert len(cfy["monthly_profections"]) >= 180

    dec = calculate_timing_tool(
        "decennials",
        **BEIJING_BIRTH,
        decennial_start_mode="jupiter",
        decennial_order_type="chaldean",
        decennial_calendar_type="calendar_365_25",
    )
    assert dec["resolved_start_planet"] == "jupiter"
    assert dec["calculation_options"]["order_type"] == "chaldean"
    assert dec["calculation_options"]["calendar_type"] == "calendar_365_25"
    assert "decennial_start_mode" in WesternDecennialsRequest.model_fields
    assert "decennial_start_mode" in WesternTimingRequest.model_fields

    zr = calculate_timing_tool(
        "zodiacal_releasing",
        **BEIJING_BIRTH,
        analysis_year=2026,
        analysis_month=10,
        analysis_day=12,
        window_start="2026-10-01",
        window_end="2026-11-30",
        max_level=4,
    )
    for lvl in (
        "current_level_1",
        "current_level_2",
        "current_level_3",
        "current_level_4",
    ):
        assert zr["spirit"][lvl] is not None
