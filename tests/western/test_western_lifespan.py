"""
Deterministic tests for the western *lifespan* techniques.

These controls check selected derived arithmetic and service contracts. They do
not certify natal ephemeris accuracy, complete classical methods or prediction.
"""

import math
from datetime import datetime, timedelta
from decimal import Decimal, localcontext

import pytest

from fatebridge.core.astro.astrology_lifespan import (
    BALBILLUS_SMALL_YEARS,
    DOROTHEAN_TRIPLICITY_RULERS,
    KEYPOINTS_PERIOD_NUMBERS,
    build_balbillus_payload,
    build_distributions_payload,
    build_harmonic_payload,
    build_keypoints_payload,
    build_planetary_ages_payload,
    build_planetary_arc_payload,
    build_triplicity_rulers_payload,
    build_yearsystem129_payload,
)
from fatebridge.services.western_lifespan import (
    calculate_balbillus,
    calculate_distributions,
    calculate_harmonic_chart,
    calculate_keypoints,
    calculate_lunation_phase,
    calculate_planetary_ages,
    calculate_planetary_arc,
    calculate_triplicity_rulers,
    calculate_yearsystem129,
)
from fatebridge.services.western_timing import calculate_timing_tool
from tests.fixtures.surface_payloads import J2000_UNRESOLVED_ASC_SITE
from tests.support.transports import AS_OF, SPECS, business

BIRTH = dict(
    name="测试者",
    birth_year=1995,
    birth_month=6,
    birth_day=3,
    birth_hour=5,
    birth_minute=30,
    birth_timezone="+08:00",
    birth_longitude=121.47,
    birth_latitude=31.23,
)


def _point(absolute_degree: float, sign: str = "Aries", **extra) -> dict:
    """Minimal natal_reference point stub for unit-testing builders directly."""
    return {
        "absolute_degree": absolute_degree,
        "sign": sign,
        "sign_label": sign,
        "degree": absolute_degree % 30.0,
        "house": extra.get("house"),
        "house_label": extra.get("house_label"),
        "retrograde": extra.get("retrograde", False),
    }


# Pure-builder math (exact values).


def test_harmonic_multiplies_longitude_mod_360() -> None:
    natal = {
        "sun": _point(40.0),
        "moon": _point(60.0),
    }
    payload = build_harmonic_payload(natal, harmonic=9, orb=2.0)
    # 40 * 9 = 360 -> 0 ; 60 * 9 = 540 -> 180
    assert payload["positions"]["sun"]["absolute_degree"] == 0.0
    assert payload["positions"]["moon"]["absolute_degree"] == 180.0
    # 0 vs 180 are 180° apart -> not a conjunction within orb 2.
    assert payload["resonant_conjunctions"] == []


def test_harmonic_detects_conjunction_within_orb() -> None:
    # 10*9=90 ; 11*9=99 -> 9° apart, outside orb 2 but 10 vs 10.5 collapses:
    natal = {"sun": _point(10.0), "moon": _point(10.5)}
    payload = build_harmonic_payload(natal, harmonic=2, orb=2.0)
    # 10*2=20 ; 10.5*2=21 -> 1° apart -> conjunction.
    assert len(payload["resonant_conjunctions"]) == 1
    assert payload["resonant_conjunctions"][0]["separation_degree"] == 1.0


def test_harmonic_degree_keeps_the_exact_product_below_the_boundary() -> None:
    """Three times the binary64 third is exactly halfway to one from below."""
    chart = build_harmonic_payload({"sun": _point(1 / 3)}, harmonic=3, orb=2.0)

    assert chart["positions"]["sun"]["degree"] == math.nextafter(1.0, 0.0)


def test_planetary_ages_table_is_ptolemaic_and_flags_active_band() -> None:
    natal = {
        name: _point(0.0)
        for name in ("sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn")
    }
    payload = build_planetary_ages_payload(natal, current_age_years=30.0)
    planets = [band["planet"] for band in payload["bands"]]
    assert planets == ["Moon", "Mercury", "Venus", "Sun", "Mars", "Jupiter", "Saturn"]
    # Age 30 falls in the Sun band (22-41).
    assert payload["active_planet"] == "Sun"
    sun_band = next(b for b in payload["bands"] if b["planet"] == "Sun")
    assert sun_band["start_age"] == 22.0 and sun_band["end_age"] == 41.0
    assert sun_band["active"] is True
    # Saturn band is open-ended.
    saturn_band = next(b for b in payload["bands"] if b["planet"] == "Saturn")
    assert saturn_band["end_age"] is None


def test_planetary_ages_without_reference_has_no_active_band() -> None:
    natal = {
        name: _point(0.0)
        for name in ("sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn")
    }
    payload = build_planetary_ages_payload(natal, current_age_years=None)
    assert payload["active_planet"] is None
    assert all(band["active"] is False for band in payload["bands"])


def test_triplicity_rulers_order_by_sect_day() -> None:
    # Sun in Leo (Fire) by day -> day order: Sun, Jupiter, Saturn.
    natal = {"sun": _point(125.0, sign="Leo"), "moon": _point(0.0, sign="Aries")}
    payload = build_triplicity_rulers_payload(natal, sect="day")
    assert payload["element"] == "Fire"
    assert [stage["ruler"] for stage in payload["stages"]] == [
        "Sun",
        "Jupiter",
        "Saturn",
    ]


def test_triplicity_rulers_order_by_sect_night() -> None:
    # Night birth reads the Moon as the sect light; Moon in Taurus (Earth)
    # -> night order: Moon, Venus, Mars.
    natal = {"sun": _point(0.0, sign="Aries"), "moon": _point(40.0, sign="Taurus")}
    payload = build_triplicity_rulers_payload(natal, sect="night")
    assert payload["element"] == "Earth"
    assert [stage["ruler"] for stage in payload["stages"]] == ["Moon", "Venus", "Mars"]
    assert payload["sect_light"] == "Moon"


def test_triplicity_age_bands_match_reference_default() -> None:
    # Default lifespan 75, thirds -> 0-25 / 25-50 / 50-75 (matches Horosa reference).
    natal = {"sun": _point(125.0, sign="Leo"), "moon": _point(0.0, sign="Aries")}
    payload = build_triplicity_rulers_payload(natal, sect="day")
    assert payload["lifespan_years"] == 75.0
    assert payload["division"] == "thirds"
    bands = [(s["start_age"], s["end_age"]) for s in payload["stages"]]
    assert bands == [(0.0, 25.0), (25.0, 50.0), (50.0, 75.0)]
    # Planetary period years exposed per ruler (Sun=19, Jupiter=12, Saturn=30).
    assert [s["planetary_period_years"] for s in payload["stages"]] == [19, 12, 30]


def test_triplicity_halves_division() -> None:
    natal = {"sun": _point(125.0, sign="Leo"), "moon": _point(0.0, sign="Aries")}
    payload = build_triplicity_rulers_payload(
        natal, sect="day", lifespan=80.0, division="halves"
    )
    bands = [(s["start_age"], s["end_age"]) for s in payload["stages"]]
    # main 0-40, secondary 40-80, participating spans the whole life.
    assert bands == [(0.0, 40.0), (40.0, 80.0), (0.0, 80.0)]


def test_dorothean_triplicity_table_is_canonical() -> None:
    assert DOROTHEAN_TRIPLICITY_RULERS["Fire"] == {
        "day": "Sun",
        "night": "Jupiter",
        "participating": "Saturn",
    }
    assert DOROTHEAN_TRIPLICITY_RULERS["Water"] == {
        "day": "Venus",
        "night": "Mars",
        "participating": "Moon",
    }


def test_distributions_first_period_starts_at_ascendant_bound() -> None:
    # Ascendant at 2° Aries -> Jupiter bound (0-6°), Ptolemy 1°/yr.
    natal = {
        "ascendant": _point(2.0, sign="Aries"),
        "medium_coeli": _point(272.0, sign="Capricorn"),
        "sun": _point(20.0, sign="Aries"),
        "moon": _point(200.0, sign="Libra"),
        "mercury": _point(25.0, sign="Aries"),
        "venus": _point(15.0, sign="Aries"),
        "mars": _point(50.0, sign="Taurus"),
        "jupiter": _point(80.0, sign="Gemini"),
        "saturn": _point(120.0, sign="Leo"),
    }
    payload = build_distributions_payload(natal, time_key="Ptolemy", max_age_years=90.0)
    first = payload["periods"][0]
    assert first["distributor"] == "Jupiter"
    assert first["start_age_years"] == 0.0
    # Asc at 2° in a bound ending at 6° -> 4° of arc -> 4 years at 1°/yr.
    assert abs(first["end_age_years"] - 4.0) < 1e-6
    # Sun at 20° Aries -> 18° from Asc -> participant contact at age 18.
    contacts = {
        p["planet"]: p["contact_age_years"]
        for period in payload["periods"]
        for p in period["participants"]
    }
    assert abs(contacts["Sun"] - 18.0) < 1e-6


def _seven_planet_natal(longitudes: dict) -> dict:
    """Build a natal_reference stub from {planet: absolute_degree}."""
    from fatebridge.core.astro.astrology_tables import SIGNS

    natal = {}
    for planet, lon in longitudes.items():
        sign = SIGNS[int(lon % 360 // 30)]
        natal[planet.lower()] = _point(lon, sign=sign)
    return natal


def test_balbillus_small_years_sum_to_129() -> None:
    assert sum(BALBILLUS_SMALL_YEARS.values()) == 129


def test_balbillus_order_sorts_by_longitude_then_rotates() -> None:
    lons = {
        "Sun": 10.0,
        "Moon": 50.0,
        "Mercury": 100.0,
        "Venus": 150.0,
        "Mars": 200.0,
        "Jupiter": 250.0,
        "Saturn": 300.0,
    }
    payload = build_balbillus_payload(_seven_planet_natal(lons), start_planet="Mercury")
    # Ascending by longitude is Sun..Saturn; rotated to start at Mercury.
    assert payload["zodiacal_order"] == [
        "Mercury",
        "Venus",
        "Mars",
        "Jupiter",
        "Saturn",
        "Sun",
        "Moon",
    ]


def test_keypoints_period_numbers_table() -> None:
    assert KEYPOINTS_PERIOD_NUMBERS == {
        "Saturn": 3,
        "Mercury": 8,
        "Sun": 18,
        "Venus": 5,
        "Mars": 7,
        "Jupiter": 9,
        "Moon": 13,
    }


def test_keypoints_position_number_and_activation() -> None:
    # Release = Moon at 0° Aries (sign 0). Sun at 60° Gemini (sign 2) -> k = 3.
    natal = _seven_planet_natal(
        {
            "Sun": 60.0,
            "Moon": 0.0,
            "Mercury": 0.0,
            "Venus": 0.0,
            "Mars": 0.0,
            "Jupiter": 0.0,
            "Saturn": 0.0,
        }
    )
    payload = build_keypoints_payload(natal, release_mode="soul", max_age_years=20)
    sun_pos = next(p for p in payload["positions"] if p["planet"] == "Sun")
    assert sun_pos["position_number"] == 3
    assert sun_pos["period_number"] == 18
    by_age = {row["age"]: row for row in payload["activations"]}
    # Age 3 = multiple of k(3) -> Sun position-active.
    assert any(x["planet"] == "Sun" for x in by_age[3]["position_active"])
    # Age 18 = multiple of Sun's period (18) -> Sun period-active.
    assert any(x["planet"] == "Sun" for x in by_age[18]["period_active"])


def test_yearsystem129_uses_full_small_years_in_balbillus_order() -> None:
    lons = {
        "Sun": 10.0,
        "Moon": 50.0,
        "Mercury": 100.0,
        "Venus": 150.0,
        "Mars": 200.0,
        "Jupiter": 250.0,
        "Saturn": 300.0,
    }
    payload = build_yearsystem129_payload(_seven_planet_natal(lons), start_planet="Sun")
    # Full small-years, no exaltation reduction.
    first = payload["periods"][0]
    assert first["planet"] == "Sun"
    assert first["duration_years"] == float(BALBILLUS_SMALL_YEARS["Sun"])
    assert payload["total_cycle_years"] == 129
    # Same zodiacal ordering primitive as Balbillus.
    assert payload["zodiacal_order"][0] == "Sun"
    assert payload["sequence_model"] == "zodiacal"


def test_planetary_arc_directs_whole_chart_by_source_arc() -> None:
    natal = {"Sun": 10.0, "Moon": 100.0, "Mars": 200.0}
    progressed = {"Sun": 40.0, "Moon": 130.0, "Mars": 250.0}
    # arc_source=Moon -> arc = 130-100 = 30; every point advances 30°.
    payload = build_planetary_arc_payload(natal, progressed, arc_source="Moon", orb=1.0)
    assert payload["arc_degrees"] == 30.0
    assert payload["positions"]["sun"]["absolute_degree"] == 40.0
    assert payload["positions"]["mars"]["absolute_degree"] == 230.0


def test_planetary_arc_with_sun_source_equals_solar_arc() -> None:
    """planetaryarc(arc_source=Sun) must reproduce FateBridge's own solar arc."""
    common = dict(analysis_year=2025, analysis_month=4, analysis_day=6)
    pa = calculate_planetary_arc(**BIRTH, arc_source="Sun", **common)
    sa = calculate_timing_tool("solar_arc", **BIRTH, **common)
    assert (
        abs(pa["planetary_arc"]["arc_degrees"] - sa["solar_arc"]["arc_degrees"]) < 1e-6
    )


# Service envelope contract.


def test_services_return_envelope_with_snapshot_and_no_error() -> None:
    cases = [
        (calculate_harmonic_chart, {}, "harmonic_chart"),
        (
            calculate_planetary_ages,
            {"analysis_year": 2025, "analysis_month": 6, "analysis_day": 3},
            "planetary_ages",
        ),
        (calculate_triplicity_rulers, {}, "triplicity_ruler_periods"),
        (calculate_lunation_phase, {}, "lunar_phase_progressions"),
        (calculate_distributions, {}, "bounds_directions"),
        (calculate_balbillus, {}, "balbillus"),
        (calculate_keypoints, {}, "numeric_aspect_periods"),
        (calculate_yearsystem129, {}, "planetary_periods_129_years"),
        (calculate_planetary_arc, {}, "planetary_arc"),
    ]
    for fn, extra, key in cases:
        result = fn(**BIRTH, **extra)
        assert "error" not in result, (fn.__name__, result)
        assert key in result, fn.__name__
        assert result["analysis_context"]["engine"] == "fatebridge-offline"
        assert result["natal_reference"], fn.__name__


def test_harmonic_natal_longitude_matches_chart_engine() -> None:
    """The harmonic value must equal natal_longitude * H mod 360 exactly."""
    result = calculate_harmonic_chart(**BIRTH, harmonic=7)
    sun = result["harmonic_chart"]["positions"]["sun"]
    expected = (sun["natal_absolute_degree"] * 7) % 360.0
    assert abs(sun["absolute_degree"] - round(expected, 4)) < 1e-3


def test_planetary_ages_pre_birth_date_reports_pre_birth_status() -> None:
    pre_birth = calculate_planetary_ages(
        **BIRTH, analysis_year=1990, analysis_month=1, analysis_day=1
    )
    ages = pre_birth["planetary_ages"]
    assert ages["status"] == "pre_birth"
    assert ages["active_planet"] is None
    assert ages["active_planet_label"] is None
    assert ages["current_age_years"] < 0
    assert all(band["active"] is False for band in ages["bands"])
    assert "未指定参照日期" not in pre_birth["summary"]
    assert "早于出生时刻" in pre_birth["summary"]

    unspecified = calculate_planetary_ages(**BIRTH)
    assert unspecified["planetary_ages"]["status"] == "reference_date_unspecified"
    assert "未指定参照日期" in unspecified["summary"]

    active = calculate_planetary_ages(
        **BIRTH, analysis_year=2025, analysis_month=6, analysis_day=3
    )
    assert active["planetary_ages"]["status"] == "active"
    assert active["planetary_ages"]["active_planet"] == "Sun"


def test_singular_ascendant_blocks_ascendant_dependent_results() -> None:
    singular_birth = dict(
        name="奇点",
        birth_year=2000,
        birth_month=1,
        birth_day=1,
        birth_hour=12,
        birth_minute=0,
        birth_timezone="UTC",
        **J2000_UNRESOLVED_ASC_SITE,
    )
    distributions = calculate_distributions(**singular_birth, house_system="W")
    dist_payload = distributions["bounds_directions"]
    assert "calculation_basis" not in distributions["natal_reference"]
    assert dist_payload["status"] == "underdetermined_ascendant"
    assert dist_payload["ascendant_resolved"] is False
    assert dist_payload["ascendant_absolute_degree"] is None
    assert dist_payload["periods"] == []
    assert "本命上升未解析" in distributions["summary"]

    harmonic = calculate_harmonic_chart(**singular_birth, house_system="W", orb=15.0)
    assert "sun" in harmonic["harmonic_chart"]["positions"]
    assert "ascendant" not in harmonic["harmonic_chart"]["positions"]
    assert all(
        "Ascendant" not in conjunction["points"]
        for conjunction in harmonic["harmonic_chart"]["resonant_conjunctions"]
    )

    body_kp = calculate_keypoints(
        **singular_birth, house_system="W", release_mode="body"
    )
    kp_body_payload = body_kp["numeric_aspect_periods"]
    assert kp_body_payload["status"] == "underdetermined_ascendant"
    assert kp_body_payload["ascendant_resolved"] is False
    assert kp_body_payload["release_sign_index"] is None
    assert kp_body_payload["positions"] == []
    assert kp_body_payload["activations"] == []
    assert "本命上升未解析" in body_kp["summary"]

    soul_kp = calculate_keypoints(
        **singular_birth, house_system="W", release_mode="soul"
    )
    kp_soul_payload = soul_kp["numeric_aspect_periods"]
    assert "status" not in kp_soul_payload
    assert len(kp_soul_payload["positions"]) == 7
    assert len(kp_soul_payload["activations"]) > 0
    assert kp_soul_payload["release_sign_index"] is not None


@pytest.mark.parametrize(
    "age_limit,expected_count", [(19.0, 1), (math.nextafter(19.0, math.inf), 2)]
)
def test_small_year_preview_is_half_open_on_all_surfaces(
    age_limit: float, expected_count: int, surface_calls
) -> None:
    response, protocol, code, cli = surface_calls(
        SPECS["planetary_periods_129_years"],
        {**BIRTH, "max_age_years": age_limit, "start_planet": "Sun"},
        projection={
            "fields": ["planetary_periods_129_years"],
        },
        rest_as_of=AS_OF,
    )
    assert response.status_code == 200, response.text
    assert code == 0 and not protocol.is_error
    result = response.json()
    assert business(result) == business(protocol.structured_content) == business(cli)
    periods = result["planetary_periods_129_years"]["periods"]
    assert len(periods) == expected_count
    assert periods[0]["planet"] == "Sun"
    assert periods[0]["duration_years"] == 19
    if expected_count == 2:
        assert periods[1]["start_age_years"] == 19


def test_lifespan_time_window_filtering_and_default_omit_resolver() -> None:
    import json

    from fatebridge.application.examples import evidence_views
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.execution_context import ExecutionOptions

    opts = ExecutionOptions(as_of=AS_OF)
    w_start, w_end = "2025-01-01", "2030-12-31"
    windowed_args = {**BIRTH, "window_start": w_start, "window_end": w_end}

    # All 10 time-indexed lifespan tools accept window_start/window_end, deliver <= 16 KB,
    # and un-omit filtered sub-arrays via default_omit_resolver where applicable.
    windowed_expectations = [
        ("lunar_phase_progressions", "lunar_phase_progressions", "phase_ingresses"),
        ("bounds_directions", "bounds_directions", "periods"),
        ("balbillus_periods", "balbillus", "periods"),
        ("numeric_aspect_periods", "numeric_aspect_periods", "activations"),
        ("planetary_periods_129_years", "planetary_periods_129_years", "periods"),
        ("planetary_arc_directions", "planetary_arc", "arc_events"),
        ("persian_directions", "persian_directions", "hits"),
        ("age_point", "age_point", "points"),
        ("sidereal_progressions", "sidereal_progressions", "progression_events"),
        ("declination_progressions", "declination_progressions", "parallel_events"),
    ]
    for tool_name, payload_key, timeline_key in windowed_expectations:
        spec = SPECS[tool_name]
        req = spec.request_model.model_validate(windowed_args)
        raw = execute_with_receipt(spec, req, options=opts)
        delivered = deliver_response(raw, spec=spec, request=req)
        size = len(json.dumps(delivered, ensure_ascii=False).encode("utf-8"))
        assert size <= 16384, f"{tool_name} windowed size {size} > 16384"
        inner = delivered[payload_key]
        assert inner["window_start"] == w_start
        assert inner["window_end"] == w_end
        assert isinstance(
            inner[timeline_key], list
        ), f"{tool_name}.{timeline_key} missing"
        assert inner[timeline_key], f"{tool_name}.{timeline_key} unexpectedly empty"
        if tool_name == "balbillus_periods":
            assert "subperiods" in inner["periods"][0]
            for sp in inner["periods"][0]["subperiods"]:
                assert sp["end_date"] >= w_start and sp["start_date"] <= w_end
        elif tool_name == "persian_directions":
            # BIRTH (1995) in 2025-2030 is ages 29.5..35.6; verify window filter ran BEFORE limit=120
            for row in inner["hits"]:
                assert w_start <= row["date"] <= w_end
            assert inner["hit_count"] == len(inner["hits"])
        elif tool_name in {
            "planetary_arc_directions",
            "sidereal_progressions",
            "declination_progressions",
        }:
            for row in inner[timeline_key]:
                assert w_start <= row["peak_at"][:10] <= w_end

    # Pre-birth window returns empty [] cleanly (never None).
    pre_birth_args = {**BIRTH, "window_start": "1950-01-01", "window_end": "1960-01-01"}
    for tool_name, payload_key, timeline_key in windowed_expectations:
        spec = SPECS[tool_name]
        req = spec.request_model.model_validate(pre_birth_args)
        raw = execute_with_receipt(spec, req, options=opts)
        delivered = deliver_response(raw, spec=spec, request=req)
        assert delivered[payload_key][timeline_key] == []

    # Every western_lifespan tool publishes evidence_views including natal_reference.
    for tool_name in (
        "harmonic_chart",
        "lunar_phase_progressions",
        "balbillus_periods",
        "numeric_aspect_periods",
        "persian_directions",
        "age_point",
    ):
        views = evidence_views(SPECS[tool_name]) or {}
        assert "natal_reference" in views


def test_planetary_arc_angles_fast_and_complete_over_50_years() -> None:
    import time
    from datetime import datetime, timezone

    from fatebridge.core.astro.astrology_lifespan import _progressed_utc_at
    from fatebridge.core.astro.ephemeris import fast_swe_call
    from fatebridge.core.astro.time_scales import ephemeris_time
    from fatebridge.core.astro.western_points import ASPECT_DEGREES
    from fatebridge.services.western_lifespan import (
        _prepare_chart,
        extract_reference_longitudes,
    )

    birth = {
        "birth_year": 1990,
        "birth_month": 6,
        "birth_day": 15,
        "birth_hour": 14,
        "birth_minute": 30,
        "birth_longitude": 116.4074,
        "birth_latitude": 39.9042,
        "birth_timezone": "+08:00",
    }
    birth_info, natal_subject, _, _ = _prepare_chart(
        **birth, house_system="P", zodiac_type="Tropic"
    )
    natal_lons = extract_reference_longitudes(natal_subject)
    aspect_deg = {k: d for k, _, d in ASPECT_DEGREES}

    for src in ("Ascendant", "Medium_Coeli"):
        t0 = time.process_time()
        res_1yr = calculate_planetary_arc(
            **birth,
            arc_source=src,
            window_start="2025-01-01",
            window_end="2025-12-31",
        )["planetary_arc"]
        elapsed_1yr = time.process_time() - t0
        assert elapsed_1yr < 15.0
        assert len(res_1yr["arc_events"]) == 40
        assert res_1yr["arc_events_total_count"] > 600

        # Verify swisseph angular precision < 0.001° on all 40 returned crossings.
        for ev in res_1yr["arc_events"]:
            t_peak = datetime.strptime(ev["peak_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc
            )
            times = ephemeris_time(_progressed_utc_at(birth_info, t_peak))
            _, angles = fast_swe_call("houses_ex", times.ut1, 39.9042, 116.4074, b"E")
            prog_src = float(angles[0] if src == "Ascendant" else angles[1]) % 360.0
            arc = (prog_src - natal_lons[src]) % 360.0
            directed = (natal_lons[ev["source"]] + arc) % 360.0
            sep = abs(math.remainder(directed - natal_lons[ev["target"]], 360.0))
            assert abs(sep - aspect_deg[ev["aspect"]]) < 0.001

        t0 = time.process_time()
        res_50yr = calculate_planetary_arc(
            **birth,
            arc_source=src,
            window_start="2000-01-01",
            window_end="2050-12-31",
        )["planetary_arc"]
        elapsed_50yr = time.process_time() - t0
        assert elapsed_50yr < 15.0
        assert len(res_50yr["arc_events"]) == 40
        assert res_50yr["arc_events_total_count"] > 30000


def test_open_ended_window_start_beyond_default_max_age_returns_items() -> None:
    import json

    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.execution_context import ExecutionOptions

    opts = ExecutionOptions(as_of=AS_OF)
    open_start = "2085-01-01"
    for tool_name, payload_key, list_key in (
        ("lunar_phase_progressions", "lunar_phase_progressions", "phase_ingresses"),
        ("bounds_directions", "bounds_directions", "periods"),
        ("persian_directions", "persian_directions", "hits"),
        ("age_point", "age_point", "points"),
        ("balbillus_periods", "balbillus", "periods"),
        ("planetary_periods_129_years", "planetary_periods_129_years", "periods"),
    ):
        spec = SPECS[tool_name]
        req = spec.request_model.model_validate({**BIRTH, "window_start": open_start})
        raw = execute_with_receipt(spec, req, options=opts)
        delivered = deliver_response(raw, spec=spec, request=req)
        size = len(json.dumps(delivered, ensure_ascii=False).encode("utf-8"))
        assert size <= 16384, f"{tool_name} open-ended size {size} > 16384"
        assert delivered[payload_key][list_key], f"{tool_name}.{list_key} empty"


@pytest.mark.parametrize("latitude", (65.8, 66.1))
def test_planetary_arc_near_arctic_ascendant_50_years_fast_and_complete(
    latitude: float,
) -> None:
    import time

    birth = {
        "birth_year": 1990,
        "birth_month": 6,
        "birth_day": 15,
        "birth_hour": 14,
        "birth_minute": 30,
        "birth_longitude": 25.0,
        "birth_latitude": latitude,
        "birth_timezone": "+02:00",
    }
    t0 = time.process_time()
    res = calculate_planetary_arc(
        **birth,
        arc_source="Ascendant",
        window_start="2000-01-01",
        window_end="2050-12-31",
    )["planetary_arc"]
    elapsed = time.process_time() - t0
    assert elapsed < 15.0, f"lat={latitude} Asc 50yr took {elapsed:.3f}s"
    assert len(res["arc_events"]) == 40
    assert res["arc_events_total_count"] >= 32000


def test_planetary_arc_fast_path_matches_fallback_across_epochs_and_latitudes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fatebridge.core.astro.astrology_lifespan as al
    from fatebridge.services.western_lifespan import (
        _prepare_chart,
        extract_reference_longitudes,
    )

    cases = [
        (
            {
                "birth_year": 1950,
                "birth_month": 1,
                "birth_day": 1,
                "birth_hour": 12,
                "birth_minute": 0,
                "birth_longitude": 116.4074,
                "birth_latitude": 39.9042,
                "birth_timezone": "+08:00",
            },
            "Tropic",
            "Ascendant",
            "1965-01-01",
            "1965-01-03",
        ),
        (
            {
                "birth_year": 1971,
                "birth_month": 12,
                "birth_day": 20,
                "birth_hour": 12,
                "birth_minute": 0,
                "birth_longitude": 116.4074,
                "birth_latitude": 39.9042,
                "birth_timezone": "+08:00",
            },
            "Tropic",
            "Ascendant",
            "1972-01-08",
            "1972-01-10",
        ),
        (
            {
                "birth_year": 1971,
                "birth_month": 12,
                "birth_day": 20,
                "birth_hour": 12,
                "birth_minute": 0,
                "birth_longitude": 116.4074,
                "birth_latitude": 39.9042,
                "birth_timezone": "+08:00",
            },
            "Sidereal",
            "Medium_Coeli",
            "1972-01-19",
            "1972-01-21",
        ),
        (
            {
                "birth_year": 1990,
                "birth_month": 6,
                "birth_day": 15,
                "birth_hour": 14,
                "birth_minute": 30,
                "birth_longitude": 25.0,
                "birth_latitude": -66.4,
                "birth_timezone": "+02:00",
            },
            "Sidereal",
            "Ascendant",
            "2000-01-31",
            "2000-02-02",
        ),
    ]
    for birth, zodiac, src, ws, we in cases:
        bi, ns, _, _ = _prepare_chart(**birth, house_system="P", zodiac_type=zodiac)
        lons = extract_reference_longitudes(ns)
        fast_ev, fast_tot = al.scan_planetary_arc_events(
            bi,
            ns,
            natal_longitudes=lons,
            arc_source=src,
            window_start=ws,
            window_end=we,
        )
        with monkeypatch.context() as mp:
            mp.setattr(al, "_can_use_fast_swe_angles", lambda _lat: False)
            slow_ev, slow_tot = al.scan_planetary_arc_events(
                bi,
                ns,
                natal_longitudes=lons,
                arc_source=src,
                window_start=ws,
                window_end=we,
            )
        assert fast_tot > 0
        assert fast_tot == slow_tot
        assert fast_ev == slow_ev


@pytest.mark.parametrize(
    "planet,exaltation,years",
    [
        ("Sun", 19.0, 19),
        ("Moon", 33.0, 25),
        ("Saturn", 201.0, 30),
        ("Jupiter", 105.0, 12),
        ("Mars", 298.0, 15),
        ("Venus", 357.0, 8),
        ("Mercury", 165.0, 20),
    ],
)
@pytest.mark.parametrize("distance,fraction", [(0, 1), (180, 0.5)])
def test_balbillus_matches_source_exaltation_and_129_subperiod_shares(
    planet: str, exaltation: float, years: int, distance: int, fraction: float | int
) -> None:
    # Independent literal controls for the selected continuous-angle reading:
    # CCAG VIII.4 (1921), p237.16-28 and p238.1-2:
    # https://archive.org/download/ccagtome-08-part-3/CCAGTome08Part4.pdf
    # Full small years at exaltation, half at the opposite degree.
    natal = {
        name.lower(): {"absolute_degree": longitude}
        for name, longitude in (
            ("Sun", 19.0),
            ("Moon", 33.0),
            ("Saturn", 201.0),
            ("Jupiter", 105.0),
            ("Mars", 298.0),
            ("Venus", 357.0),
            ("Mercury", 165.0),
        )
    }
    natal[planet.lower()]["absolute_degree"] = (exaltation + distance) % 360
    result = build_balbillus_payload(natal, start_planet=planet, mode="nearest")
    first = result["periods"][0]
    assert first["planet"] == planet
    assert first["duration_years"] == years * fraction
    # The critical edition corrects the manuscript total 119 to 129 and Sun 119
    # to 19 in note 24. Each parent gives its own period these seven proportions;
    # no child's separately reduced duration or final filler enters this rule.
    source_years = {
        "Sun": 19,
        "Moon": 25,
        "Saturn": 30,
        "Jupiter": 12,
        "Mars": 15,
        "Venus": 8,
        "Mercury": 20,
    }
    assert len(first["sub_periods"]) == 7
    assert first["sub_periods"][0]["planet"] == planet
    for child in first["sub_periods"]:
        assert child["duration_years"] == round(
            years * fraction * source_years[child["planet"]] / 129, 4
        )
    assert result["reduction_model"]["fitted_offsets_used"] is False
    assert not result["reduction_model"]["whole_procedure_certified"]


def test_harmonic_product_keeps_the_supplied_coordinate_on_its_side_of_each_sign() -> (
    None
):
    with localcontext() as context:
        context.prec = 100
        for harmonic in range(1, 361):
            for boundary in range(30, 361, 30):
                value = boundary / harmonic
                for longitude in (
                    math.nextafter(value, -math.inf),
                    value,
                    math.nextafter(value, math.inf),
                ):
                    exact = Decimal.from_float(longitude) * harmonic % 360
                    result = build_harmonic_payload(
                        {"sun": {"absolute_degree": longitude}},
                        harmonic=harmonic,
                        orb=2,
                    )
                    displayed = result["positions"]["sun"]["absolute_degree"]
                    assert 0 <= displayed < 360
                    assert int(displayed // 30) == int(exact // 30)


def test_harmonic_conjunction_orb_uses_the_product_before_float_display() -> None:
    # 1.6 is a binary double above the exact decimal; the exact separation
    # of these supplied values times 20 exceeds 2, although float products tie.
    result = build_harmonic_payload(
        {"sun": {"absolute_degree": 1.5}, "moon": {"absolute_degree": 1.6}},
        harmonic=20,
        orb=2,
    )
    assert result["resonant_conjunctions"] == []


def test_harmonic_contacts_are_ordered_before_rounding_four_decimal_labels() -> None:
    result = build_harmonic_payload(
        {
            "sun": {"absolute_degree": 0},
            "moon": {"absolute_degree": 1.00004},
            "mercury": {"absolute_degree": 1.00001},
        },
        harmonic=1,
        orb=2,
    )
    assert [row["points"] for row in result["resonant_conjunctions"]] == [
        ["Moon", "Mercury"],
        ["Sun", "Mercury"],
        ["Sun", "Moon"],
    ]


@pytest.mark.parametrize(
    ("tool", "field", "options"),
    [
        ("harmonic_chart", "harmonic_chart", {"harmonic": 7}),
        ("age_point", "age_point", {"max_age_years": 72}),
        ("persian_directions", "persian_directions", {"max_age_years": 90}),
        (
            "balbillus_periods",
            "balbillus",
            {"mode": "nearest", "max_age_years": 30},
        ),
        (
            "balbillus_periods",
            "balbillus",
            {"mode": "forward", "max_age_years": 30},
        ),
        (
            "zodiacal_releasing",
            "zodiacal_releasing",
            {"analysis_year": 2030, "analysis_month": 1, "analysis_day": 1},
        ),
        (
            "zodiacal_releasing",
            "zodiacal_releasing",
            {
                "birth_year": 1995,
                "birth_month": 7,
                "birth_day": 27,
                "birth_hour": 12,
                "birth_minute": 0,
                "birth_longitude": 116.4,
                "birth_latitude": 39.9,
                "analysis_year": 2030,
                "analysis_month": 1,
                "analysis_day": 1,
            },
        ),
        (
            "zodiacal_releasing",
            "zodiacal_releasing",
            {
                "birth_year": 1990,
                "birth_month": 5,
                "birth_day": 17,
                "birth_hour": 15,
                "birth_minute": 30,
                "birth_longitude": 121.4737,
                "birth_latitude": 31.2304,
                "analysis_year": 2030,
                "analysis_month": 1,
                "analysis_day": 1,
            },
        ),
        (
            "zodiacal_releasing",
            "zodiacal_releasing",
            {
                "birth_year": 1984,
                "birth_month": 1,
                "birth_day": 15,
                "birth_hour": 6,
                "birth_minute": 30,
                "birth_timezone": "Australia/Sydney",
                "birth_longitude": 151.2093,
                "birth_latitude": -33.8688,
                "analysis_year": 2030,
                "analysis_month": 1,
                "analysis_day": 1,
            },
        ),
    ],
)
def test_derived_calculations_reach_all_three_transports(
    tool: str, field: str, options, surface_calls
) -> None:
    spec = SPECS[tool]
    inputs = {
        "birth_year": 2000,
        "birth_month": 12,
        "birth_day": 10,
        "birth_hour": 9,
        "birth_minute": 55,
        "birth_timezone": "Asia/Shanghai",
        "birth_longitude": 120.45,
        "birth_latitude": 32.54,
        **options,
    }
    fields = [field]
    query = [("fields", field)]
    http, protocol, code, cli = surface_calls(
        spec,
        inputs,
        params=query,
        options={"fields": fields},
        flags=["--fields", *fields],
    )
    assert http.status_code == 200, http.text
    assert code == 0 and not protocol.is_error
    outputs = [http.json(), cli, protocol.structured_content]
    assert business(outputs[0]) == business(outputs[1]) == business(outputs[2])
    assert field in outputs[0]
    if field == "balbillus":
        calculation = outputs[0][field]
        assert calculation["mode"] == options["mode"]
        assert calculation["reduction_model"]["method_id"] == (
            "balbillus_continuous_proportional_v3"
        )
        assert not calculation["reduction_model"]["fitted_offsets_used"]
        assert not calculation["reduction_model"]["whole_procedure_certified"]
    if field == "zodiacal_releasing":
        # Independent Kerykeion 6.0.5 natal factories agree on Can/Leo and
        # Lib/Lib. Brennan/Schaim episode 192 fixes Fortune as angular reference
        # and shifts only same-sign Spirit. Kerykeion's missing shift and its
        # tropical-year convention are not used as the historical rule oracle.
        calculation = outputs[0][field]
        spirit = calculation["spirit"]
        fortune, natal_spirit, origin, peaks, relative, phase = {
            1995: (
                "Libra",
                "Libra",
                "Scorpio",
                ["Libra", "Capricorn", "Aries", "Cancer"],
                2,
                "succedent",
            ),
            2000: (
                "Cancer",
                "Leo",
                "Leo",
                ["Cancer", "Libra", "Capricorn", "Aries"],
                2,
                "succedent",
            ),
            1990: (
                "Gemini",
                "Capricorn",
                "Capricorn",
                ["Gemini", "Virgo", "Sagittarius", "Pisces"],
                8,
                "succedent",
            ),
            1984: (
                "Gemini",
                "Virgo",
                "Virgo",
                ["Gemini", "Virgo", "Sagittarius", "Pisces"],
                4,
                "angular",
            ),
        }[inputs["birth_year"]]
        assert spirit["lot"]["sign"] == natal_spirit
        assert spirit["release_start_sign"] == origin
        assert spirit["angular_reference_sign"] == fortune
        assert [row["sign"] for row in spirit["peak_signs"]] == peaks
        first = spirit["level_1_timeline"][0]
        assert first["sign"] == origin
        assert first["relative_sign_index"] == relative
        assert first["phase"] == phase
        assert first["is_peak_period"] == (phase == "angular")
        # Published 20x360 days from the physical birth instant. A civil-time
        # addition used to add an hour when the historical DST offset changed.
        source_boundary = {
            1990: "2010-02-01T14:30:00+08:00",
            1984: "2003-10-02T05:30:00+10:00",
        }.get(inputs["birth_year"])
        if source_boundary is not None:
            assert (
                calculation["fortune"]["level_1_timeline"][0]["end"] == source_boundary
            )
        basis = calculation["calculation_basis"]
        assert basis["year_days"] == 360.0
        assert basis["interval_time_basis"] == "elapsed_utc_days"
        assert basis["published_levels"] == [1, 2, 3, 4]
        assert "whole_procedure_certified" not in basis
        for track in (calculation["fortune"], calculation["spirit"]):
            for period in track["level_3_timeline"]:
                assert period["duration_unit"] == "days"
                elapsed = (
                    datetime.fromisoformat(period["end"])
                    - datetime.fromisoformat(period["start"])
                ) / timedelta(days=1)
                assert 0 < elapsed <= period["duration_value"]
