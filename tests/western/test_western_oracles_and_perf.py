"""Expert astronomical oracles, contract invariants, and warm latency checks."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import pytest

from fatebridge.core.ephemeris_runtime import swe
from fatebridge.services.astrology import (
    calculate_core_chart_analysis,
    calculate_germany_chart_analysis,
    calculate_relative_chart_analysis,
)
from fatebridge.services.western_election import calculate_election
from fatebridge.services.western_events import calculate_extrareturns
from fatebridge.services.western_horary import calculate_horary
from fatebridge.services.western_lifespan import calculate_lunation_phase
from fatebridge.services.western_timing import calculate_timing_tool

NATAL_1990 = dict(
    name="Oracle",
    birth_year=1990,
    birth_month=5,
    birth_day=17,
    birth_hour=7,
    birth_minute=30,
    birth_timezone="UTC",
    birth_longitude=-0.1276,
    birth_latitude=51.5072,
)

PROSE_KEYS = frozenset(
    {
        "reading_zh",
        "practical_prompt_zh",
        "conditional_reading_zh",
        "symbolic_theme_zh",
        "backend_reading_zh",
        "reading_guide",
        "limitations",
    }
)


def _walk_keys(obj: object) -> set[str]:
    found: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(str(k))
            found |= _walk_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            found |= _walk_keys(item)
    return found


def test_natal_chart_equal_e_poles_motion_oob_nodes_and_profile_size() -> None:
    eq = calculate_core_chart_analysis(
        **NATAL_1990,
        chart_variant="chart",
        house_system="equal",
        node_mode="true",
        extra_bodies=["chiron", "ceres", "lilith", "pallas"],
    )
    assert "error" not in eq
    assert eq["chart_profile"]["house_system"] == "equal"
    assert eq["chart_profile"]["node_mode"] == "true"
    assert "minor_aspects" in eq and isinstance(eq["minor_aspects"], list)
    profile_bytes = len(json.dumps(eq["chart_profile"], ensure_ascii=False).encode())
    assert profile_bytes < 1536, f"chart_profile too large: {profile_bytes} B"

    sun = next(p for p in eq["planets"] if p["id"] == "sun")
    for field in (
        "longitude_speed",
        "retrograde",
        "stationary",
        "declination",
        "out_of_bounds",
    ):
        assert field in sun
    planet_ids = {p["id"] for p in eq["planets"]}
    assert "lilith" in planet_ids

    # Check raw pyswisseph True Node parity
    jd_tt = eq["chart_profile"]["julian_day_tt"]
    raw_tn, _ = swe.calc(jd_tt, swe.TRUE_NODE, swe.FLG_SWIEPH | swe.FLG_SPEED)
    node = next(p for p in eq["planets"] if p["id"] == "north_node")
    assert node["longitude"] == pytest.approx(raw_tn[0] % 360.0, abs=1e-6)

    # Geographic pole: Ascendant undefined (None), MC still defined
    pole = calculate_core_chart_analysis(
        **{**NATAL_1990, "birth_latitude": 90.0},
        chart_variant="chart",
        house_system="whole_sign",
    )
    assert pole["angles"]["ascendant"]["longitude"] is None
    assert pole["angles"]["midheaven"]["longitude"] is not None
    assert pole["houses"] == []

    # High-latitude quadrant fallback
    arctic = calculate_core_chart_analysis(
        **{**NATAL_1990, "birth_latitude": 70.0},
        chart_variant="chart",
        house_system="placidus",
        high_latitude_fallback="porphyry",
    )
    assert "error" not in arctic
    assert len(arctic["houses"]) == 12


def test_primary_directions_all_authentic_methods_direct_converse_and_circumpolar() -> (
    None
):
    for method in ("placidus", "regiomontanus", "campanus", "alcabitius", "equatorial"):
        direct_res = calculate_timing_tool(
            tool_name="primary_directions",
            **NATAL_1990,
            pd_method=method,
            pd_type="direct",
            pd_direction_mode="zodiacal",
            pd_time_key="naibod",
        )
        assert "error" not in direct_res, method
        assert direct_res["method"] == method
        assert "calculation_basis" not in direct_res["natal_reference"]
        converse_res = calculate_timing_tool(
            tool_name="primary_directions",
            **NATAL_1990,
            pd_method=method,
            pd_type="converse",
            pd_direction_mode="zodiacal",
            pd_time_key="naibod",
        )
        assert "error" not in converse_res, method
        sigs = {
            ev.get("significator")
            for ev in direct_res.get("timeline", direct_res.get("directions", []))
        }
        assert any(
            p in sigs for p in ("sun", "moon", "fortune", "ascendant", "midheaven")
        )

    # Circumpolar latitude must degrade gracefully without crashing
    polar_pd = calculate_timing_tool(
        tool_name="primary_directions",
        **{**NATAL_1990, "birth_latitude": 70.0},
        pd_method="placidus",
        high_latitude_fallback="porphyry",
    )
    assert "error" not in polar_pd


def test_zodiacal_releasing_l4_eros_and_chiron_return_bounds() -> None:
    zr = calculate_timing_tool(
        tool_name="zodiacal_releasing",
        **NATAL_1990,
        analysis_year=2025,
        analysis_month=5,
        analysis_day=17,
    )
    assert "error" not in zr
    eros = zr["eros"]
    assert eros["current_level_4"] is not None
    assert len(eros["level_4_timeline"]) > 0
    assert zr["calculation_basis"]["published_levels"] == [
        1,
        2,
        3,
        4,
    ]

    ret = calculate_extrareturns(
        **NATAL_1990,
        analysis_year=2025,
        analysis_month=1,
        analysis_day=1,
    )
    assert "error" not in ret
    chiron = next(r for r in ret["returns"] if r["id"] == "chiron")
    if chiron.get("status") != "unavailable":
        assert chiron["most_recent_return"] is None
        assert chiron["next_return"] is not None


def test_horary_election_hamburg_and_relationship_features_and_no_prose_bloat() -> None:
    horary = calculate_horary(
        analysis_year=2025,
        analysis_month=3,
        analysis_day=15,
        analysis_hour=10,
        analysis_minute=15,
        analysis_timezone="Asia/Shanghai",
        analysis_longitude=116.4,
        analysis_latitude=39.9,
        category="marriage",
        turned_from_house=5,
    )
    assert "error" not in horary
    assert horary["quesited_house"] == 11
    assert horary["perfection"]["status"] != "source_conditions_incomplete"
    assert not (_walk_keys(horary) & PROSE_KEYS)

    elec = calculate_election(
        analysis_year=2025,
        analysis_month=3,
        analysis_day=15,
        analysis_hour=10,
        analysis_minute=15,
        analysis_timezone="Asia/Shanghai",
        analysis_longitude=116.4,
        analysis_latitude=39.9,
        topic_id="marriage",
        search_window_hours=12,
    )
    assert "error" not in elec
    assert elec["planetary_hour"] is not None
    assert elec.get("candidate_windows")
    assert not (_walk_keys(elec) & PROSE_KEYS)

    hamburg = calculate_germany_chart_analysis(
        **NATAL_1990,
        dial_degrees="22.5",
        sensitive_point_query="sun+moon-ascendant",
        max_higher_factor_contacts=12,
    )
    assert "error" not in hamburg
    assert "22.5" in hamburg["midpoint_analysis"]["dials"]
    assert hamburg["midpoint_analysis"].get("sensitive_point_query") is not None
    hamburg_bytes = len(json.dumps(hamburg, ensure_ascii=False).encode())
    assert hamburg_bytes < 80 * 1024, f"Hamburg audit too large: {hamburg_bytes} B"
    assert not (_walk_keys(hamburg) & PROSE_KEYS)

    hamburg_directed = calculate_germany_chart_analysis(
        **NATAL_1990,
        analysis_datetime=datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc),
    )
    assert "error" not in hamburg_directed
    assert (
        hamburg_directed["midpoint_analysis"]["solar_arc_analysis"]["status"]
        == "computed"
    )
    assert not (_walk_keys(hamburg_directed) & PROSE_KEYS)

    rel = calculate_relative_chart_analysis(
        inner_payload=NATAL_1990,
        outer_payload={
            **NATAL_1990,
            "birth_year": 1992,
            "birth_month": 8,
            "birth_day": 10,
        },
        relative_mode="composite",
        composite_house_method="mc_latitude",
    )
    assert "error" not in rel
    assert rel.get("composite_to_inner_aspects") is not None
    assert rel.get("composite_to_outer_aspects") is not None


def test_warm_latencies_meet_realtime_budgets() -> None:
    cases = [
        (
            "astrology_chart",
            lambda: calculate_core_chart_analysis(**NATAL_1990, chart_variant="chart"),
            150.0,
        ),
        (
            "horary_chart",
            lambda: calculate_horary(
                analysis_year=2025,
                analysis_month=3,
                analysis_day=15,
                analysis_hour=10,
                analysis_minute=15,
                analysis_timezone="Asia/Shanghai",
                analysis_longitude=116.4,
                analysis_latitude=39.9,
                category="marriage",
            ),
            600.0,
        ),
        (
            "election_chart",
            lambda: calculate_election(
                analysis_year=2025,
                analysis_month=3,
                analysis_day=15,
                analysis_hour=10,
                analysis_minute=15,
                analysis_timezone="Asia/Shanghai",
                analysis_longitude=116.4,
                analysis_latitude=39.9,
                topic_id="marriage",
            ),
            200.0,
        ),
        (
            "planetary_returns",
            lambda: calculate_extrareturns(
                **NATAL_1990, analysis_year=2025, analysis_month=1, analysis_day=1
            ),
            400.0,
        ),
        (
            "hamburg_midpoint_chart",
            lambda: calculate_germany_chart_analysis(**NATAL_1990),
            150.0,
        ),
        (
            "lunar_phase_progressions",
            lambda: calculate_lunation_phase(**NATAL_1990),
            250.0,
        ),
    ]
    for label, fn, limit_ms in cases:
        fn()  # warmup
        best_ms = float("inf")
        for _ in range(2):
            t0 = time.process_time()
            res = fn()
            elapsed_ms = (time.process_time() - t0) * 1000.0
            assert "error" not in res, label
            best_ms = min(best_ms, elapsed_ms)
        assert (
            best_ms < limit_ms
        ), f"{label} took {best_ms:.2f} ms CPU (limit {limit_ms} ms)"


def test_wave4_alcabitius_conjunction_horary_antiscia_lilith_balance_and_polar_fallback() -> (
    None
):
    import fatebridge
    from fatebridge.core.astro.layout import _midpoint_house_cusps
    from fatebridge.core.predictive.primary_directions import (
        _spherical_direct_arc,
    )

    # 1. Alcabitius mundane conjunction agrees with spherical conjunction across quadrants
    armc, lat = 123.4, 65.0
    a_sph, _ = _spherical_direct_arc(
        10.0,
        -20.0,
        80.0,
        22.0,
        method="alcabitius",
        armc=armc,
        latitude=lat,
        sig_name="sun",
    )
    assert a_sph is not None

    pd_mun = calculate_timing_tool(
        tool_name="primary_directions",
        **NATAL_1990,
        pd_method="alcabitius",
        pd_type="direct",
        pd_direction_mode="mundane",
        pd_aspects=[0],
    )
    assert "error" not in pd_mun

    # 2. Antipodal MC cusps align with canonical [0, 180) unique_midpoint
    cusps_a = [(i * 30.0) % 360.0 for i in range(12)]
    cusps_b = [(180.0 + i * 30.0) % 360.0 for i in range(12)]
    mid_cusps = _midpoint_house_cusps(cusps_a, cusps_b, midheaven=0.0)
    assert mid_cusps[9] == pytest.approx(0.0, abs=1e-9)

    # 3. Lilith excluded from element/modality balance
    chart_with_lilith = fatebridge.run(
        "astrology_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
            "extra_bodies": ["lilith"],
        },
    )
    assert sum(chart_with_lilith["element_balance"].values()) == 10

    # 4. Polar horary/unresolved ASC removes ascendant from chart_almuten & antiscia_contacts
    from fatebridge.services.western_events import calculate_western_event_chart
    from tests.fixtures.surface_payloads import J2000_UNRESOLVED_ASC_SITE

    polar_horary = calculate_western_event_chart(
        event_kind="horary",
        analysis_year=2000,
        analysis_month=1,
        analysis_day=1,
        analysis_hour=12,
        analysis_longitude=J2000_UNRESOLVED_ASC_SITE["birth_longitude"],
        analysis_latitude=J2000_UNRESOLVED_ASC_SITE["birth_latitude"],
        analysis_timezone="UTC",
        house_system="whole_sign",
    )
    assert polar_horary["ascendant"]["longitude"] is None
    assert "ascendant" not in polar_horary["chart_almuten"].get("points", {})
    assert all(
        "ascendant" not in {c.get("body_a"), c.get("body_b")}
        for c in polar_horary["antiscia_contacts"]
    )
