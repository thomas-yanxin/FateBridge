"""Regression tests for Western natal, relationship, horary, election, Hamburg, and event fixes."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from fatebridge.core.astro.aspects import (
    _get_dynamic_orb,
    build_declination_aspects,
    build_natal_antiscia,
    compute_lunar_phase,
    detect_aspect_patterns,
)
from fatebridge.core.astro.astrology_election import build_election_payload
from fatebridge.core.astro.astrology_events import (
    RETURN_BODIES,
    _return_step_days,
    planet_longitude_at_utc,
    resolve_planet_returns_in_window,
)
from fatebridge.core.astro.astrology_horary import (
    _applying_aspect,
    _summarize_perfection,
)
from fatebridge.core.astro.horary_event_paths import evaluate_event_paths
from fatebridge.core.astro.lilly_fortitudes import evaluate_fortitudes
from fatebridge.core.astro.lilly_fortune import evaluate_fortune
from fatebridge.core.astro.midpoints import midpoint_geometry
from fatebridge.core.astro.solar_arc import biwheel_geometry
from fatebridge.core.classical_western import build_classical_patterns, in_halb
from fatebridge.core.requests.astrology import AstroRelativeFlatRequest
from fatebridge.core.requests.western_events import AstroExtraReturnsRequest
from fatebridge.services.astrology import (
    calculate_core_chart_analysis,
    calculate_relative_chart_analysis,
)
from fatebridge.services.tool_catalog import all_catalog
from fatebridge.services.western_events import calculate_extrareturns, calculate_mundane
from tests.fixtures.western_event_cases import synthetic_subject


def _horary_state(planet: str, longitude: float, speed: float) -> dict[str, object]:
    return {
        "id": planet,
        "label_zh": planet,
        "longitude": longitude % 360.0,
        "longitude_speed": speed,
        "sign": "aries",
        "dignities": [],
    }


def test_composite_defaults_to_mc_latitude_and_unwraps_six_month_cusps() -> None:
    req = AstroRelativeFlatRequest(
        inner_birth_year=1990,
        inner_birth_month=1,
        inner_birth_day=15,
        inner_birth_hour=10,
        inner_birth_longitude=116.4,
        inner_birth_latitude=39.9,
        inner_birth_timezone="Asia/Shanghai",
        outer_birth_year=1990,
        outer_birth_month=7,
        outer_birth_day=15,
        outer_birth_hour=10,
        outer_birth_longitude=116.4,
        outer_birth_latitude=39.9,
        outer_birth_timezone="Asia/Shanghai",
        relative_mode="composite",
    )
    assert req.composite_house_method == "mc_latitude"

    p1 = dict(
        birth_year=1990,
        birth_month=1,
        birth_day=15,
        birth_hour=10,
        birth_minute=0,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4,
        birth_latitude=39.9,
        name="A",
    )
    for day in (1, 10, 15, 22):
        p2 = dict(
            birth_year=1990,
            birth_month=7,
            birth_day=day,
            birth_hour=10,
            birth_minute=0,
            birth_timezone="Asia/Shanghai",
            birth_longitude=116.4,
            birth_latitude=39.9,
            name="B",
        )
        cusp_res = calculate_relative_chart_analysis(
            inner_payload=p1,
            outer_payload=p2,
            relative_mode="composite",
            composite_house_method="cusp_midpoints",
        )
        assert "error" not in cusp_res, (day, cusp_res)
        assert len(cusp_res["chart"]["houses"]) == 12
        assert (
            cusp_res["chart"]["chart_profile"]["derivation_policy"]["house_policy"]
            == "corresponding_cusp_short_arc_midpoints"
        )

    trop = calculate_relative_chart_analysis(
        inner_payload=p1,
        outer_payload={**p1, "birth_month": 7, "name": "B"},
        relative_mode="composite",
    )
    sid = calculate_relative_chart_analysis(
        inner_payload=p1,
        outer_payload={**p1, "birth_month": 7, "name": "B"},
        relative_mode="composite",
        zodiac_type="sidereal",
    )
    assert (
        trop["chart"]["chart_profile"]["derivation_policy"]["house_policy"]
        == "composite_mc_mean_latitude_houses"
    )
    assert (
        sid["chart"]["chart_profile"]["derivation_policy"]["house_policy"]
        == "composite_mc_mean_latitude_houses"
    )
    assert (
        trop["chart"]["chart_profile"]["derivation_policy"]["mercury_venus_policy"]
        == "relocate_180_when_sun_elongation_gt_90_deg"
    )
    ayan = sid["inner_chart"]["chart_profile"]["ayanamsa_degrees"]
    asc_diff = (
        trop["chart"]["angles"]["ascendant"]["longitude"]
        - sid["chart"]["angles"]["ascendant"]["longitude"]
        - ayan
        + 180.0
    ) % 360.0 - 180.0
    assert abs(asc_diff) < 0.05


def test_relationship_forwards_high_lat_influence_motion_and_modern_synastry() -> None:
    arctic_a = dict(
        birth_year=1990,
        birth_month=1,
        birth_day=15,
        birth_hour=10,
        birth_minute=0,
        birth_timezone="UTC",
        birth_longitude=0.0,
        birth_latitude=70.0,
        name="A",
    )
    arctic_b = dict(
        birth_year=1992,
        birth_month=6,
        birth_day=15,
        birth_hour=14,
        birth_minute=0,
        birth_timezone="UTC",
        birth_longitude=10.0,
        birth_latitude=70.0,
        name="B",
    )
    for mode in ("timespace", "marks"):
        res = calculate_relative_chart_analysis(
            inner_payload=arctic_a,
            outer_payload=arctic_b,
            relative_mode=mode,
            house_system="placidus",
            high_latitude_fallback="porphyry",
        )
        assert "error" not in res, (mode, res)

    inf = calculate_relative_chart_analysis(
        inner_payload={**arctic_a, "birth_latitude": 39.9},
        outer_payload={**arctic_b, "birth_latitude": 31.2},
        relative_mode="influence",
    )
    for planet in inf["inner"]["chart"]["planets"]:
        assert planet["longitude_speed"] is not None
        assert planet["declination"] is not None
    syn_ids = {a["source"] for a in inf["synastry_aspects"]} | {
        a["target"] for a in inf["synastry_aspects"]
    }
    assert {
        "uranus",
        "neptune",
        "pluto",
        "north_node",
        "ascendant",
        "midheaven",
    } & syn_ids


def test_outer_planet_triple_returns_and_untruncated_windowed_returns() -> None:
    assert _return_step_days(RETURN_BODIES["uranus"]["period_days"]) <= 25.0
    assert _return_step_days(RETURN_BODIES["neptune"]["period_days"]) <= 25.0
    assert _return_step_days(RETURN_BODIES["pluto"]["period_days"]) <= 25.0

    for body, b_dt, w0, w1 in (
        (
            "uranus",
            datetime(1940, 5, 15, tzinfo=timezone.utc),
            datetime(2023, 1, 1, tzinfo=timezone.utc),
            datetime(2025, 12, 31, tzinfo=timezone.utc),
        ),
        (
            "neptune",
            datetime(1861, 6, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2027, 12, 31, tzinfo=timezone.utc),
        ),
        (
            "pluto",
            datetime(1778, 6, 1, tzinfo=timezone.utc),
            datetime(2024, 1, 1, tzinfo=timezone.utc),
            datetime(2028, 12, 31, tzinfo=timezone.utc),
        ),
    ):
        spec = RETURN_BODIES[body]
        lon = planet_longitude_at_utc(spec["planet_id"], b_dt)
        hits = resolve_planet_returns_in_window(
            spec["planet_id"],
            lon,
            period_days=spec["period_days"],
            start_utc=w0,
            end_utc=w1,
        )
        assert len(hits) >= 3, (body, len(hits))

    birth = dict(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=0,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4,
        birth_latitude=39.9,
    )
    with pytest.raises(ValidationError):
        AstroExtraReturnsRequest(
            **birth,
            analysis_year=2025,
            analysis_month=1,
            analysis_day=1,
            max_returns=5,
        )
    all_res = calculate_extrareturns(
        **birth,
        analysis_year=2025,
        analysis_month=1,
        analysis_day=1,
        window_start="2015-01-01",
        window_end="2030-12-31",
    )
    merc_all = next(r for r in all_res["returns"] if r["id"] == "mercury")
    assert len(merc_all["returns_in_window"]) > 10
    assert merc_all["returns_total_count"] == len(merc_all["returns_in_window"])
    assert merc_all["returns_truncated"] is False

    cap_res = calculate_extrareturns(
        **birth,
        analysis_year=2025,
        analysis_month=1,
        analysis_day=1,
        window_start="2015-01-01",
        window_end="2030-12-31",
        max_returns=5,
    )
    merc_cap = next(r for r in cap_res["returns"] if r["id"] == "mercury")
    assert len(merc_cap["returns_in_window"]) == 5
    assert merc_cap["returns_total_count"] == merc_all["returns_total_count"]
    assert merc_cap["returns_truncated"] is True


@pytest.mark.parametrize(
    "aspect_name, target_lon",
    [
        ("sextile", 70.0),
        ("square", 100.0),
        ("trine", 130.0),
        ("opposition", 190.0),
    ],
)
def test_horary_obstructions_generalized_to_ptolemaic_aspects_and_retrograde(
    aspect_name: str, target_lon: float
) -> None:
    epoch = 2451545.0
    states = {
        "sun": _horary_state("sun", 250.0, 1.0),
        "moon": _horary_state("moon", 3.0, 13.0),
        "mercury": _horary_state("mercury", 220.0, 1.2),
        "venus": _horary_state("venus", 7.0, 0.8),
        "mars": _horary_state("mars", target_lon, 0.2),
        "jupiter": _horary_state("jupiter", 300.0, 0.05),
        "saturn": _horary_state("saturn", 330.0, 0.02),
    }
    history = {
        "status": "computed",
        "constant_velocity_projection": False,
        "question_julian_day_tt": epoch,
        "events": [
            {
                "kind": "contact",
                "bodies": ["moon", "venus"],
                "aspect": "conjunction",
                "epoch_relation": "future",
                "topology": "crossing",
                "julian_day_tt": epoch + 0.3,
                "root_bracket_tt": [epoch + 0.29, epoch + 0.31],
                "states": {
                    "moon": {"longitude": 7.1, "speed": 13.0},
                    "venus": {"longitude": 7.1, "speed": 0.8},
                },
                "state_brackets": {
                    "moon": [{"longitude": 7.1}],
                    "venus": [{"longitude": 7.1}],
                },
            },
            {
                "kind": "contact",
                "bodies": ["moon", "mars"],
                "aspect": aspect_name,
                "epoch_relation": "future",
                "topology": "crossing",
                "julian_day_tt": epoch + 0.5,
                "root_bracket_tt": [epoch + 0.49, epoch + 0.51],
                "states": {
                    "moon": {"longitude": 10.1, "speed": 13.0},
                    "mars": {"longitude": target_lon + 0.1, "speed": 0.2},
                },
                "state_brackets": {
                    "moon": [{"longitude": 10.1}],
                    "mars": [{"longitude": target_lon + 0.1}],
                },
            },
            {
                "kind": "contact",
                "bodies": ["venus", "mars"],
                "aspect": aspect_name,
                "epoch_relation": "future",
                "topology": "crossing",
                "julian_day_tt": epoch + 5.0,
                "root_bracket_tt": [epoch + 4.99, epoch + 5.01],
                "states": {
                    "venus": {"longitude": 11.0, "speed": 0.8},
                    "mars": {"longitude": target_lon + 1.0, "speed": 0.2},
                },
                "state_brackets": {
                    "venus": [{"longitude": 11.0}],
                    "mars": [{"longitude": target_lon + 1.0}],
                },
            },
        ],
    }
    res = evaluate_event_paths(
        history, "venus", "mars", "day", states, _applying_aspect
    )
    assert len(res["prohibition_patterns"]) == 1
    assert len(res["frustration_patterns"]) == 1

    # Retrograde applying planet turning direct before completion -> refranation
    retro_states = {**states, "venus": _horary_state("venus", 13.0, -0.8)}
    retro_history = {
        "status": "computed",
        "constant_velocity_projection": False,
        "question_julian_day_tt": epoch,
        "events": [
            {
                "kind": "station",
                "bodies": ["venus"],
                "direction": 1,
                "epoch_relation": "future",
                "julian_day_tt": epoch + 2.0,
                "root_bracket_tt": [epoch + 1.99, epoch + 2.01],
            }
        ],
    }
    retro_res = evaluate_event_paths(
        retro_history, "venus", "mars", "day", retro_states, _applying_aspect
    )
    assert len(retro_res["refranation_patterns"]) == 1


def test_summarize_perfection_none_handling() -> None:
    # Missing root_bracket_tt on future_contact must not certify direct perfection.
    summary = _summarize_perfection(
        "venus",
        "mars",
        {
            "event_paths": {
                "paths": [
                    {
                        "mode": "direct",
                        "actors": ["venus", "mars"],
                        "future_contact": {"bodies": ["venus", "mars"]},
                        "transitions": [None],
                    }
                ]
            }
        },
        None,
    )
    assert summary["status"] == "direct_ingress_unverified"
    assert "perfected" not in summary

    same_unknown = _summarize_perfection("sun", "sun", None, {"void_of_course": None})
    assert same_unknown["status"] == "same_ruler_unverified"
    assert "perfected" not in same_unknown


def test_classical_in_halb_bonification_and_benefic_besiegement() -> None:
    assert in_halb("venus", "day", False, None) is True
    assert in_halb("venus", "day", True, None) is False
    assert in_halb("jupiter", "night", False, None) is True
    assert in_halb("jupiter", "night", True, None) is False

    patterns = build_classical_patterns(
        [
            {"id": "sun", "longitude": 10.0, "sign": "aries"},
            {"id": "moon", "longitude": 130.0, "sign": "leo"},
            {"id": "mars", "longitude": 10.0, "sign": "aries"},
            {"id": "saturn", "longitude": 20.0, "sign": "aries"},
            {"id": "venus", "longitude": 15.0, "sign": "aries"},
            {"id": "jupiter", "longitude": 200.0, "sign": "libra"},
            {"id": "mercury", "longitude": 250.0, "sign": "sagittarius"},
        ],
        [
            {"source": "mars", "target": "moon", "aspect": "trine", "orb": 0.0},
            {"source": "venus", "target": "moon", "aspect": "trine", "orb": 5.0},
            {"source": "jupiter", "target": "sun", "aspect": "opposition", "orb": 10.0},
            {"source": "saturn", "target": "mercury", "aspect": "square", "orb": 2.0},
        ],
        "day",
    )
    assert patterns["besiegement"].get("venus") == "besieged_by_malefics"
    assert "mars" not in patterns["bonification"].get("moon", {}).get(
        "maltreated_by", []
    )
    assert "venus" in patterns["bonification"].get("moon", {}).get("bonified_by", [])
    assert "jupiter" not in patterns["bonification"].get("sun", {}).get(
        "bonified_by", []
    )
    assert "saturn" in patterns["bonification"].get("mercury", {}).get(
        "maltreated_by", []
    )


def test_lilly_partile_within_one_degree_in_fortitudes_and_fortune() -> None:
    states = {
        "sun": {"longitude": 0.0, "sign": "aries"},
        "moon": {"longitude": 40.0, "sign": "taurus"},
        "mercury": {"longitude": 10.3, "sign": "aries"},
        "venus": {"longitude": 10.8, "sign": "aries"},
        "mars": {"longitude": 100.4, "sign": "cancer"},
        "jupiter": {"longitude": 130.9, "sign": "leo"},
        "saturn": {"longitude": 220.0, "sign": "scorpio"},
    }
    physical_inputs = {
        "motion": {},
        "north_node_longitude": 11.0,
        "node_model": "mean",
        "star_longitudes": {},
        "star_position_policy": "none",
    }
    fort = evaluate_fortitudes(
        states,
        "day",
        physical_inputs,
        house_system="regiomontanus",
        zodiac_type="tropical",
    )
    merc_rows = {
        row["code"]: row
        for row in fort["planets"]["mercury"]["rows"]
        if row["status"] == "satisfied"
    }
    assert "f13" in merc_rows  # Mercury 10.3 conj Venus 10.8 (0.5 deg <= 1)
    assert "f15" in merc_rows  # Mercury 10.3 trine Jupiter 130.9 (0.6 deg <= 1)
    assert "d14" in merc_rows  # Mercury 10.3 square Mars 100.4 (0.1 deg <= 1)
    assert "f14" in merc_rows  # Mercury 10.3 conj North Node 11.0 (0.7 deg <= 1)

    # Fortune = Asc (30) + Moon (40) - Sun (0) = 70.0; Jupiter 130.9 is 60.9 deg (sextile <= 1)
    fortune = evaluate_fortune(
        30.0,
        states,
        physical_inputs,
        house_system="regiomontanus",
        zodiac_type="tropical",
    )
    p07 = next(row for row in fortune["rows"] if row["code"] == "P07")
    assert p07["satisfied"] is True


def test_hamburg_catalog_axes_half_degree_dial_and_biwheel_orb() -> None:
    spec = next(s for s in all_catalog() if s.name == "western_specialized_chart")
    assert "231" in spec.omit_views["midpoint_axes"].purpose
    assert "253" not in spec.omit_views["midpoint_axes"].purpose

    mg = midpoint_geometry(
        {"sun": 0.0, "moon": 22.5, "mars": 90.0}, dial_degrees="22.5"
    )
    contact = next(
        c
        for c in mg["dials"]["22.5"]["two_factor_contacts"]
        if {c["id_a"], c["id_b"]} == {"sun", "moon"}
    )
    assert contact["factor_offset_degrees"] == 22.5
    assert contact["aspect_degrees"] == 22.5

    lons = {"sun": 10.0, "moon": 11.4, "mars": 56.8, "venus": 100.0}
    bw_05 = biwheel_geometry(lons, 0.0, orb_degrees=0.5)
    bw_20 = biwheel_geometry(lons, 0.0, orb_degrees=2.0)
    assert all(
        c["orb"] <= 0.5 + 1e-9 for c in bw_05["dials"]["90"]["two_factor_contacts"]
    )
    assert any(c["orb"] > 1.0 for c in bw_20["dials"]["90"]["two_factor_contacts"])


def test_election_dsc_ic_angularity_via_combusta_and_under_beams() -> None:
    # Default synthetic_subject has ascendant=70 (DSC=250), medium_coeli=160 (IC=340).
    # Put Venus near DSC (252), Mars near IC (342), Sun=210, Moon=220 (10 deg apart -> under_beams & Via Combusta).
    subj = synthetic_subject(
        venus=(252.0, 1.0),
        mars=(342.0, 0.5),
        sun=(210.0, 1.0),
        moon=(220.0, 13.0),
    )
    res = build_election_payload(subj, topic_id="general")
    by_code = {f["code"]: f for f in res["factors"]}
    assert "moon_under_beams" in by_code
    assert "moon_via_combusta" in by_code
    assert "descendant" in by_code["benefic_on_angle_venus"]["resolved_hit_axes"]
    assert "imum_coeli" in by_code["malefic_on_angle_mars"]["resolved_hit_axes"]

    # Boundary 225.0 is outside half-open [195, 225)
    subj.moon.abs_pos = 225.0
    subj.sun.abs_pos = 0.0
    res_end = build_election_payload(subj, topic_id="general")
    assert not any(f["code"] == "moon_via_combusta" for f in res_end["factors"])


def test_natal_p2_square_orb_patterns_declination_antiscia_angles_phase_lots_mundane() -> (
    None
):
    assert _get_dynamic_orb("sun", "mars", "square") == pytest.approx(
        (10.0 + 7.5) / 2.0
    )
    assert _get_dynamic_orb("sun", "mars", "sextile") == pytest.approx(
        0.8 * (10.0 + 7.5) / 2.0
    )

    synthetic_planets = [
        {
            "id": "sun",
            "longitude": 10.0,
            "sign": "aries",
            "degree_in_sign": 10.0,
            "element": "fire",
            "declination": 12.0,
        },
        {
            "id": "moon",
            "longitude": 130.0,
            "sign": "leo",
            "degree_in_sign": 10.0,
            "element": "fire",
            "declination": 12.4,
        },
        {
            "id": "jupiter",
            "longitude": 250.0,
            "sign": "sagittarius",
            "degree_in_sign": 10.0,
            "element": "fire",
            "declination": -12.2,
        },
        {
            "id": "venus",
            "longitude": 190.0,
            "sign": "libra",
            "degree_in_sign": 10.0,
            "element": "air",
            "declination": 5.0,
        },
        {
            "id": "mars",
            "longitude": 100.0,
            "sign": "cancer",
            "degree_in_sign": 10.0,
            "element": "water",
            "declination": 20.0,
        },
        {
            "id": "mercury",
            "longitude": 12.0,
            "sign": "aries",
            "degree_in_sign": 12.0,
            "element": "fire",
            "declination": 1.0,
        },
        {
            "id": "saturn",
            "longitude": 15.0,
            "sign": "aries",
            "degree_in_sign": 15.0,
            "element": "fire",
            "declination": 2.0,
        },
    ]
    synthetic_aspects = [
        {"source": "sun", "target": "moon", "aspect": "trine"},
        {"source": "sun", "target": "jupiter", "aspect": "trine"},
        {"source": "moon", "target": "jupiter", "aspect": "trine"},
        {"source": "sun", "target": "venus", "aspect": "opposition"},
        {"source": "venus", "target": "moon", "aspect": "sextile"},
        {"source": "venus", "target": "jupiter", "aspect": "sextile"},
        {"source": "sun", "target": "mars", "aspect": "square"},
        {"source": "venus", "target": "mars", "aspect": "square"},
    ]
    synthetic_minor = [
        {"source": "moon", "target": "saturn", "aspect": "quincunx"},
        {"source": "jupiter", "target": "saturn", "aspect": "quincunx"},
    ]
    patterns = detect_aspect_patterns(
        synthetic_planets, synthetic_aspects, synthetic_minor
    )
    assert patterns["grand_trines"]
    assert patterns["kites"]
    assert patterns["t_squares"]
    assert patterns["stelliums"]

    decl = build_declination_aspects(synthetic_planets)
    assert any(d["aspect"] == "parallel" for d in decl)
    assert any(d["aspect"] == "contra_parallel" for d in decl)

    ant = build_natal_antiscia(
        [{"id": "sun", "longitude": 15.0}, {"id": "moon", "longitude": 165.0}]
    )
    assert ant and ant[0]["aspect"] == "antiscia"

    phase = compute_lunar_phase(synthetic_planets)
    assert phase is not None and phase["phase"] == "first_quarter"

    birth = dict(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4,
        birth_latitude=39.9,
    )
    nat = calculate_core_chart_analysis(**birth, chart_variant="chart")
    assert nat["angles"]["vertex"]["longitude"] is not None
    assert nat["angles"]["east_point"]["longitude"] is not None
    assert "lunar_phase" in nat
    assert "aspect_patterns" in nat
    assert "declination_aspects" in nat
    assert "antiscia_contacts" in nat

    hel = calculate_core_chart_analysis(**birth, chart_variant="hellen_chart")
    assert set(hel["hellenistic"]["hermetic_lots"]) == {
        "fortune",
        "spirit",
        "eros",
        "necessity",
        "courage",
        "victory",
        "nemesis",
    }

    mun = calculate_mundane(
        analysis_year=2026,
        analysis_longitude=0.0,
        analysis_latitude=70.0,
        analysis_timezone="UTC",
        house_system="placidus",
        high_latitude_fallback="porphyry",
    )
    assert "error" not in mun
    assert mun["analysis_context"]["house_system"] == "porphyry"
