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


def _point(longitude: float, sign: str = "aries", **extra) -> dict:
    """Minimal natal_reference point stub for unit-testing builders directly."""
    return {
        "longitude": longitude,
        "sign": sign,
        "sign_zh": sign,
        "degree_in_sign": longitude % 30.0,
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
    payload = build_harmonic_payload(natal, harmonic=9, orb_limit=2.0)
    # 40 * 9 = 360 -> 0 ; 60 * 9 = 540 -> 180
    assert payload["positions"]["sun"]["longitude"] == 0.0
    assert payload["positions"]["moon"]["longitude"] == 180.0
    # 0 vs 180 are 180° apart -> not a conjunction within orb 2.
    assert payload["resonant_conjunctions"] == []


def test_harmonic_detects_conjunction_within_orb() -> None:
    # 10*9=90 ; 11*9=99 -> 9° apart, outside orb 2 but 10 vs 10.5 collapses:
    natal = {"sun": _point(10.0), "moon": _point(10.5)}
    payload = build_harmonic_payload(natal, harmonic=2, orb_limit=2.0)
    # 10*2=20 ; 10.5*2=21 -> 1° apart -> conjunction.
    assert len(payload["resonant_conjunctions"]) == 1
    assert payload["resonant_conjunctions"][0]["separation_degree"] == 1.0


def test_harmonic_degree_keeps_the_exact_product_below_the_boundary() -> None:
    """Three times the binary64 third is exactly halfway to one from below."""
    chart = build_harmonic_payload({"sun": _point(1 / 3)}, harmonic=3, orb_limit=2.0)

    assert chart["positions"]["sun"]["degree_in_sign"] == math.nextafter(1.0, 0.0)


def test_planetary_ages_table_is_ptolemaic_and_flags_active_band() -> None:
    natal = {
        name: _point(0.0)
        for name in ("sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn")
    }
    payload = build_planetary_ages_payload(natal, current_age_years=30.0)
    planets = [band["planet"] for band in payload["bands"]]
    assert planets == ["moon", "mercury", "venus", "sun", "mars", "jupiter", "saturn"]
    # Age 30 falls in the Sun band (22-41).
    assert payload["active_planet"] == "sun"
    sun_band = next(b for b in payload["bands"] if b["planet"] == "sun")
    assert sun_band["start_age"] == 22.0 and sun_band["end_age"] == 41.0
    assert sun_band["active"] is True
    # Saturn band is open-ended.
    saturn_band = next(b for b in payload["bands"] if b["planet"] == "saturn")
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
    natal = {"sun": _point(125.0, sign="leo"), "moon": _point(0.0, sign="aries")}
    payload = build_triplicity_rulers_payload(natal, sect="day")
    assert payload["element"] == "fire"
    assert [stage["ruler"] for stage in payload["stages"]] == [
        "sun",
        "jupiter",
        "saturn",
    ]


def test_triplicity_rulers_order_by_sect_night() -> None:
    # Night birth reads the Moon as the sect light; Moon in Taurus (Earth)
    # -> night order: Moon, Venus, Mars.
    natal = {"sun": _point(0.0, sign="aries"), "moon": _point(40.0, sign="taurus")}
    payload = build_triplicity_rulers_payload(natal, sect="night")
    assert payload["element"] == "earth"
    assert [stage["ruler"] for stage in payload["stages"]] == ["moon", "venus", "mars"]
    assert payload["sect_light"] == "moon"


def test_triplicity_age_bands_match_reference_default() -> None:
    # Default max_age_years 75, thirds -> 0-25 / 25-50 / 50-75 (matches Horosa reference).
    natal = {"sun": _point(125.0, sign="leo"), "moon": _point(0.0, sign="aries")}
    payload = build_triplicity_rulers_payload(natal, sect="day")
    assert payload["max_age_years"] == 75.0
    assert payload["division"] == "thirds"
    bands = [(s["start_age"], s["end_age"]) for s in payload["stages"]]
    assert bands == [(0.0, 25.0), (25.0, 50.0), (50.0, 75.0)]
    # Planetary period years exposed per ruler (Sun=19, Jupiter=12, Saturn=30).
    assert [s["planetary_period_years"] for s in payload["stages"]] == [19, 12, 30]


def test_triplicity_halves_division() -> None:
    natal = {"sun": _point(125.0, sign="leo"), "moon": _point(0.0, sign="aries")}
    payload = build_triplicity_rulers_payload(
        natal, sect="day", max_age_years=80.0, division="halves"
    )
    bands = [(s["start_age"], s["end_age"]) for s in payload["stages"]]
    # main 0-40, secondary 40-80, participating spans the whole life.
    assert bands == [(0.0, 40.0), (40.0, 80.0), (0.0, 80.0)]


def test_dorothean_triplicity_table_is_canonical() -> None:
    assert DOROTHEAN_TRIPLICITY_RULERS["fire"] == {
        "day": "sun",
        "night": "jupiter",
        "participating": "saturn",
    }
    assert DOROTHEAN_TRIPLICITY_RULERS["water"] == {
        "day": "venus",
        "night": "mars",
        "participating": "moon",
    }


def test_distributions_first_period_starts_at_ascendant_bound() -> None:
    # Ascendant at 2° Aries -> Jupiter bound (0-6°), Ptolemy 1°/yr.
    natal = {
        "ascendant": _point(2.0, sign="aries"),
        "midheaven": _point(272.0, sign="capricorn"),
        "sun": _point(20.0, sign="aries"),
        "moon": _point(200.0, sign="libra"),
        "mercury": _point(25.0, sign="aries"),
        "venus": _point(15.0, sign="aries"),
        "mars": _point(50.0, sign="taurus"),
        "jupiter": _point(80.0, sign="gemini"),
        "saturn": _point(120.0, sign="leo"),
    }
    payload = build_distributions_payload(natal, time_key="ptolemy", max_age_years=90.0)
    first = payload["periods"][0]
    assert first["distributor"] == "jupiter"
    assert first["start_age_years"] == 0.0
    # Asc at 2° in a bound ending at 6° -> 4° of arc -> 4 years at 1°/yr.
    assert abs(first["end_age_years"] - 4.0) < 1e-6
    # Sun at 20° Aries -> 18° from Asc -> participant contact at age 18.
    contacts = {
        p["planet"]: p["contact_age_years"]
        for period in payload["periods"]
        for p in period["participants"]
    }
    assert abs(contacts["sun"] - 18.0) < 1e-6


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
        "sun": 10.0,
        "moon": 50.0,
        "mercury": 100.0,
        "venus": 150.0,
        "mars": 200.0,
        "jupiter": 250.0,
        "saturn": 300.0,
    }
    payload = build_balbillus_payload(_seven_planet_natal(lons), start_planet="mercury")
    # Ascending by longitude is Sun..Saturn; rotated to start at Mercury.
    assert payload["zodiacal_order"] == [
        "mercury",
        "venus",
        "mars",
        "jupiter",
        "saturn",
        "sun",
        "moon",
    ]


def test_keypoints_period_numbers_table() -> None:
    assert KEYPOINTS_PERIOD_NUMBERS == {
        "saturn": 3,
        "mercury": 8,
        "sun": 18,
        "venus": 5,
        "mars": 7,
        "jupiter": 9,
        "moon": 13,
    }


def test_keypoints_position_number_and_activation() -> None:
    # Release = Moon at 0° Aries (sign 0). Sun at 60° Gemini (sign 2) -> k = 3.
    natal = _seven_planet_natal(
        {
            "sun": 60.0,
            "moon": 0.0,
            "mercury": 0.0,
            "venus": 0.0,
            "mars": 0.0,
            "jupiter": 0.0,
            "saturn": 0.0,
        }
    )
    payload = build_keypoints_payload(natal, release_mode="soul", max_age_years=20)
    sun_pos = next(p for p in payload["positions"] if p["id"] == "sun")
    assert sun_pos["position_number"] == 3
    assert sun_pos["period_number"] == 18
    by_age = {row["age"]: row for row in payload["activations"]}
    # Age 3 = multiple of k(3) -> Sun position-active.
    assert any(x["id"] == "sun" for x in by_age[3]["position_active"])
    # Age 18 = multiple of Sun's period (18) -> Sun period-active.
    assert any(x["id"] == "sun" for x in by_age[18]["period_active"])


def test_yearsystem129_uses_full_small_years_in_balbillus_order() -> None:
    lons = {
        "sun": 10.0,
        "moon": 50.0,
        "mercury": 100.0,
        "venus": 150.0,
        "mars": 200.0,
        "jupiter": 250.0,
        "saturn": 300.0,
    }
    payload = build_yearsystem129_payload(_seven_planet_natal(lons), start_planet="sun")
    # Full small-years, no exaltation reduction.
    first = payload["periods"][0]
    assert first["planet"] == "sun"
    assert first["duration_years"] == float(BALBILLUS_SMALL_YEARS["sun"])
    assert payload["total_cycle_years"] == 129
    # Same zodiacal ordering primitive as Balbillus.
    assert payload["zodiacal_order"][0] == "sun"
    assert payload["sequence_model"] == "zodiacal"


def test_planetary_arc_directs_whole_chart_by_source_arc() -> None:
    natal = {"sun": 10.0, "moon": 100.0, "mars": 200.0}
    progressed = {"sun": 40.0, "moon": 130.0, "mars": 250.0}
    # arc_source=moon -> arc = 130-100 = 30; every point advances 30°.
    payload = build_planetary_arc_payload(
        natal, progressed, arc_source="moon", orb_limit=1.0
    )
    assert payload["arc_degrees"] == 30.0
    assert payload["positions"]["sun"]["longitude"] == 40.0
    assert payload["positions"]["mars"]["longitude"] == 230.0


def test_planetary_arc_with_sun_source_equals_solar_arc() -> None:
    """planetaryarc(arc_source=sun) must reproduce FateBridge's own solar arc."""
    common = dict(analysis_year=2025, analysis_month=4, analysis_day=6)
    pa = calculate_planetary_arc(**BIRTH, arc_source="sun", **common)
    sa = calculate_timing_tool("solar_arc", **BIRTH, **common)
    assert abs(pa["arc_degrees"] - sa["arc_degrees"]) < 1e-6


# Service envelope contract.


def test_services_return_envelope_with_snapshot_and_no_error() -> None:
    cases = [
        (calculate_harmonic_chart, {}, "positions"),
        (
            calculate_planetary_ages,
            {"analysis_year": 2025, "analysis_month": 6, "analysis_day": 3},
            "bands",
        ),
        (calculate_triplicity_rulers, {}, "stages"),
        (calculate_lunation_phase, {}, "phase_ingresses"),
        (calculate_distributions, {}, "periods"),
        (calculate_balbillus, {}, "periods"),
        (calculate_keypoints, {}, "activations"),
        (calculate_yearsystem129, {}, "periods"),
        (calculate_planetary_arc, {}, "positions"),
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
    sun = result["positions"]["sun"]
    expected = (sun["natal_absolute_degree"] * 7) % 360.0
    assert abs(sun["longitude"] - round(expected, 4)) < 1e-3


def test_planetary_ages_pre_birth_date_reports_pre_birth_status() -> None:
    pre_birth = calculate_planetary_ages(
        **BIRTH, analysis_year=1990, analysis_month=1, analysis_day=1
    )
    assert pre_birth["status"] == "pre_birth"
    assert pre_birth["active_planet"] is None
    assert pre_birth["active_planet_label"] is None
    assert pre_birth["current_age_years"] < 0
    assert all(band["active"] is False for band in pre_birth["bands"])
    assert "summary" not in pre_birth

    unspecified = calculate_planetary_ages(**BIRTH)
    assert unspecified["status"] == "reference_date_unspecified"
    assert "summary" not in unspecified

    active = calculate_planetary_ages(
        **BIRTH, analysis_year=2025, analysis_month=6, analysis_day=3
    )
    assert active["status"] == "active"
    assert active["active_planet"] == "sun"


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
    distributions = calculate_distributions(**singular_birth, house_system="whole_sign")
    assert "calculation_basis" not in distributions["natal_reference"]
    assert distributions["status"] == "underdetermined_ascendant"
    assert distributions["ascendant_resolved"] is False
    assert distributions["ascendant_absolute_degree"] is None
    assert distributions["periods"] == []
    assert "summary" not in distributions

    harmonic = calculate_harmonic_chart(
        **singular_birth, house_system="whole_sign", orb_limit=15.0
    )
    assert "sun" in harmonic["positions"]
    assert "ascendant" not in harmonic["positions"]
    assert all(
        "ascendant" not in conjunction["points"]
        for conjunction in harmonic["resonant_conjunctions"]
    )

    body_kp = calculate_keypoints(
        **singular_birth, house_system="whole_sign", release_mode="body"
    )
    assert body_kp["status"] == "underdetermined_ascendant"
    assert body_kp["ascendant_resolved"] is False
    assert body_kp["release_sign_index"] is None
    assert body_kp["positions"] == []
    assert body_kp["activations"] == []
    assert "summary" not in body_kp

    soul_kp = calculate_keypoints(
        **singular_birth, house_system="whole_sign", release_mode="soul"
    )
    assert "status" not in soul_kp
    assert len(soul_kp["positions"]) == 7
    assert len(soul_kp["activations"]) > 0
    assert soul_kp["release_sign_index"] is not None


@pytest.mark.parametrize(
    "age_limit,expected_count", [(19.0, 1), (math.nextafter(19.0, math.inf), 2)]
)
def test_small_year_preview_is_half_open_on_all_surfaces(
    age_limit: float, expected_count: int, surface_calls
) -> None:
    response, protocol, code, cli = surface_calls(
        SPECS["western_lifespan_technique"],
        {
            **BIRTH,
            "technique": "planetary_periods_129_years",
            "max_age_years": age_limit,
            "start_planet": "sun",
        },
        projection={
            "fields": ["periods"],
        },
        rest_as_of=AS_OF,
    )
    assert response.status_code == 200, response.text
    assert code == 0 and not protocol.is_error
    result = response.json()
    assert business(result) == business(protocol.structured_content) == business(cli)
    periods = result["periods"]
    assert len(periods) == expected_count
    assert periods[0]["planet"] == "sun"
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
        ("lunar_phase_progressions", "phase_ingresses"),
        ("bounds_directions", "periods"),
        ("balbillus_periods", "periods"),
        ("numeric_aspect_periods", "activations"),
        ("planetary_periods_129_years", "periods"),
        ("planetary_arc_directions", "aspect_events"),
        ("persian_directions", "aspects"),
        ("age_point", "points"),
        ("sidereal_progressions", "aspect_events"),
        ("declination_progressions", "aspect_events"),
    ]
    spec = SPECS["western_lifespan_technique"]
    for tool_name, timeline_key in windowed_expectations:
        req = spec.request_model.model_validate(
            {**windowed_args, "technique": tool_name}
        )
        raw = execute_with_receipt(spec, req, options=opts)
        delivered = deliver_response(raw, spec=spec, request=req)
        size = len(json.dumps(delivered, ensure_ascii=False).encode("utf-8"))
        size_limit = 40960 if tool_name == "planetary_arc_directions" else 16384
        assert size <= size_limit, f"{tool_name} windowed size {size} > {size_limit}"
        assert delivered["window_start"] == w_start
        assert delivered["window_end"] == w_end
        assert isinstance(
            delivered[timeline_key], list
        ), f"{tool_name}.{timeline_key} missing"
        assert delivered[timeline_key], f"{tool_name}.{timeline_key} unexpectedly empty"
        if tool_name == "balbillus_periods":
            assert "subperiods" in delivered["periods"][0]
            for sp in delivered["periods"][0]["subperiods"]:
                assert sp["end_date"] >= w_start and sp["start_date"] <= w_end
        elif tool_name == "persian_directions":
            # BIRTH (1995) in 2025-2030 is ages 29.5..35.6; verify window filter ran cleanly
            for row in delivered["aspects"]:
                assert w_start <= row["date"] <= w_end
            assert delivered["aspect_count"] == len(delivered["aspects"])
        elif tool_name in {
            "planetary_arc_directions",
            "sidereal_progressions",
            "declination_progressions",
        }:
            for row in delivered[timeline_key]:
                assert w_start <= row["peak_at"][:10] <= w_end

    # Explicit max_hits=40 caps planetary_arc_directions <= 16 KiB and surfaces truncation signals.
    pa_spec = SPECS["western_lifespan_technique"]
    pa_capped_req = pa_spec.request_model.model_validate(
        {**windowed_args, "technique": "planetary_arc_directions", "max_hits": 40}
    )
    pa_capped_raw = execute_with_receipt(pa_spec, pa_capped_req, options=opts)
    pa_capped_del = deliver_response(pa_capped_raw, spec=pa_spec, request=pa_capped_req)
    assert len(json.dumps(pa_capped_del, ensure_ascii=False).encode("utf-8")) <= 16384
    assert len(pa_capped_del["aspect_events"]) == 40
    assert pa_capped_del["aspect_events_truncated"] is True
    assert "hits_truncated" in pa_capped_del["run_metadata"]["warnings"]

    # Pre-birth window returns empty [] cleanly (never None).
    pre_birth_args = {**BIRTH, "window_start": "1950-01-01", "window_end": "1960-01-01"}
    for tool_name, timeline_key in windowed_expectations:
        req = spec.request_model.model_validate(
            {**pre_birth_args, "technique": tool_name}
        )
        raw = execute_with_receipt(spec, req, options=opts)
        delivered = deliver_response(raw, spec=spec, request=req)
        assert delivered[timeline_key] == []

    # Every western_lifespan / specialized chart tool publishes evidence_views including natal_reference.
    for tool_name in ("western_specialized_chart", "western_lifespan_technique"):
        views = evidence_views(SPECS[tool_name]) or {}
        assert "natal_reference" in views


def test_planetary_arc_angles_fast_and_complete_over_50_years() -> None:
    import time
    from datetime import datetime, timezone

    from fatebridge.core.astro.western_points import ASPECT_DEGREES
    from fatebridge.core.predictive.progressions import (
        build_secondary_progression_payload,
    )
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
        **birth, house_system="placidus", zodiac_type="tropical"
    )
    natal_lons = extract_reference_longitudes(natal_subject)
    aspect_deg = {k: d for k, _, d in ASPECT_DEGREES}

    for src in ("ascendant", "midheaven"):
        t0 = time.process_time()
        res_50yr = calculate_planetary_arc(
            **birth,
            arc_source=src,
            window_start="2000-01-01",
            window_end="2050-12-31",
            max_hits=40,
        )
        elapsed_50yr = time.process_time() - t0
        assert elapsed_50yr < 15.0
        assert len(res_50yr["aspect_events"]) == 40
        assert res_50yr["aspect_events_truncated"] is True
        assert res_50yr["aspect_events_total_count"] > 40

        # Verify Naibod-in-RA snapshot parity and angular precision < 0.001° on sample hits.
        for ev in res_50yr["aspect_events"][:10]:
            t_peak = datetime.strptime(ev["peak_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc
            )
            prog = build_secondary_progression_payload(
                birth_info,
                natal_subject,
                analysis_datetime=t_peak,
                house_system="placidus",
                zodiac_type="tropical",
            )
            prog_src = float(prog["positions"][src]["longitude"]) % 360.0
            arc = (prog_src - natal_lons[src]) % 360.0
            assert abs(math.remainder(arc - ev["arc_degrees"], 360.0)) < 0.005
            directed = (natal_lons[ev["source"]] + arc) % 360.0
            sep = abs(math.remainder(directed - natal_lons[ev["target"]], 360.0))
            assert abs(sep - aspect_deg[ev["aspect"]]) < 0.005


def test_open_ended_window_start_beyond_default_max_age_returns_items() -> None:
    import json

    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.execution_context import ExecutionOptions

    opts = ExecutionOptions(as_of=AS_OF)
    open_start = "2085-01-01"
    spec = SPECS["western_lifespan_technique"]
    for tool_name, list_key in (
        ("lunar_phase_progressions", "phase_ingresses"),
        ("bounds_directions", "periods"),
        ("persian_directions", "aspects"),
        ("age_point", "points"),
        ("balbillus_periods", "periods"),
        ("planetary_periods_129_years", "periods"),
    ):
        req = spec.request_model.model_validate(
            {**BIRTH, "technique": tool_name, "window_start": open_start}
        )
        raw = execute_with_receipt(spec, req, options=opts)
        delivered = deliver_response(raw, spec=spec, request=req)
        size = len(json.dumps(delivered, ensure_ascii=False).encode("utf-8"))
        assert size <= 16384, f"{tool_name} open-ended size {size} > 16384"
        assert delivered[list_key], f"{tool_name}.{list_key} empty"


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
        arc_source="ascendant",
        window_start="2000-01-01",
        window_end="2050-12-31",
        max_hits=40,
    )
    elapsed = time.process_time() - t0
    assert elapsed < 15.0, f"lat={latitude} Asc 50yr took {elapsed:.3f}s"
    assert len(res["aspect_events"]) == 40
    assert res["aspect_events_truncated"] is True
    assert res["aspect_events_total_count"] >= 40


def test_planetary_arc_fast_path_matches_fallback_across_epochs_and_latitudes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import datetime, timezone

    import fatebridge.core.astro.astrology_lifespan as al
    from fatebridge.core.predictive.progressions import (
        build_secondary_progression_payload,
    )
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
            "tropical",
            "ascendant",
            "1965-01-01",
            "1975-01-01",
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
            "tropical",
            "ascendant",
            "1972-01-01",
            "1982-01-01",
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
            "sidereal",
            "midheaven",
            "1972-01-01",
            "1982-01-01",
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
            "sidereal",
            "ascendant",
            "2000-01-01",
            "2010-01-01",
        ),
    ]
    for birth, zodiac, src, ws, we in cases:
        bi, ns, _, _ = _prepare_chart(
            **birth, house_system="placidus", zodiac_type=zodiac
        )
        lons = extract_reference_longitudes(ns)
        events, total = al.scan_planetary_arc_events(
            bi,
            ns,
            natal_longitudes=lons,
            arc_source=src,
            window_start=ws,
            window_end=we,
        )
        assert total > 0
        sample = events[0]
        t_peak = datetime.strptime(sample["peak_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
        prog = build_secondary_progression_payload(
            bi,
            ns,
            analysis_datetime=t_peak,
            house_system="placidus",
            zodiac_type=zodiac,
        )
        prog_src = float(prog["positions"][src]["longitude"]) % 360.0
        arc = (prog_src - lons[src]) % 360.0
        assert abs(math.remainder(arc - sample["arc_degrees"], 360.0)) < 0.01


@pytest.mark.parametrize(
    "planet,exaltation,years",
    [
        ("sun", 19.0, 19),
        ("moon", 33.0, 25),
        ("saturn", 201.0, 30),
        ("jupiter", 105.0, 12),
        ("mars", 298.0, 15),
        ("venus", 357.0, 8),
        ("mercury", 165.0, 20),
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
        name: {"longitude": longitude}
        for name, longitude in (
            ("sun", 19.0),
            ("moon", 33.0),
            ("saturn", 201.0),
            ("jupiter", 105.0),
            ("mars", 298.0),
            ("venus", 357.0),
            ("mercury", 165.0),
        )
    }
    natal[planet]["longitude"] = (exaltation + distance) % 360
    result = build_balbillus_payload(natal, start_planet=planet, mode="nearest")
    first = result["periods"][0]
    assert first["planet"] == planet
    assert first["duration_years"] == years * fraction
    # The critical edition corrects the manuscript total 119 to 129 and Sun 119
    # to 19 in note 24. Each parent gives its own period these seven proportions;
    # no child's separately reduced duration or final filler enters this rule.
    source_years = {
        "sun": 19,
        "moon": 25,
        "saturn": 30,
        "jupiter": 12,
        "mars": 15,
        "venus": 8,
        "mercury": 20,
    }
    assert len(first["subperiods"]) == 7
    assert first["subperiods"][0]["planet"] == planet
    for child in first["subperiods"]:
        assert child["duration_years"] == round(
            years * fraction * source_years[child["planet"]] / 129, 4
        )
    assert result["reduction_model"]["fitted_offsets_used"] is False
    assert "whole_procedure_certified" not in result["reduction_model"]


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
                        {"sun": {"longitude": longitude}},
                        harmonic=harmonic,
                        orb_limit=2,
                    )
                    displayed = result["positions"]["sun"]["longitude"]
                    assert 0 <= displayed < 360
                    assert int(displayed // 30) == int(exact // 30)


def test_harmonic_conjunction_orb_uses_the_product_before_float_display() -> None:
    # 1.6 is a binary double above the exact decimal; the exact separation
    # of these supplied values times 20 exceeds 2, although float products tie.
    result = build_harmonic_payload(
        {"sun": {"longitude": 1.5}, "moon": {"longitude": 1.6}},
        harmonic=20,
        orb_limit=2,
    )
    assert result["resonant_conjunctions"] == []


def test_harmonic_contacts_are_ordered_before_rounding_four_decimal_labels() -> None:
    result = build_harmonic_payload(
        {
            "sun": {"longitude": 0},
            "moon": {"longitude": 1.00004},
            "mercury": {"longitude": 1.00001},
        },
        harmonic=1,
        orb_limit=2,
    )
    assert [row["points"] for row in result["resonant_conjunctions"]] == [
        ["moon", "mercury"],
        ["sun", "mercury"],
        ["sun", "moon"],
    ]


@pytest.mark.parametrize(
    ("tool", "fields", "options"),
    [
        (
            "harmonic_chart",
            ["positions"],
            {"chart_kind": "harmonic", "harmonic": 7},
        ),
        ("age_point", ["points"], {"technique": "age_point", "max_age_years": 72}),
        (
            "persian_directions",
            ["aspects"],
            {"technique": "persian_directions", "max_age_years": 90},
        ),
        (
            "balbillus_periods",
            ["mode", "reduction_model"],
            {"technique": "balbillus_periods", "mode": "nearest", "max_age_years": 30},
        ),
        (
            "balbillus_periods",
            ["mode", "reduction_model"],
            {"technique": "balbillus_periods", "mode": "forward", "max_age_years": 30},
        ),
        (
            "zodiacal_releasing",
            ["spirit", "fortune", "calculation_basis"],
            {
                "technique": "zodiacal_releasing",
                "analysis_year": 2030,
                "analysis_month": 1,
                "analysis_day": 1,
            },
        ),
        (
            "zodiacal_releasing",
            ["spirit", "fortune", "calculation_basis"],
            {
                "technique": "zodiacal_releasing",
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
            ["spirit", "fortune", "calculation_basis"],
            {
                "technique": "zodiacal_releasing",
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
            ["spirit", "fortune", "calculation_basis"],
            {
                "technique": "zodiacal_releasing",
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
    tool: str, fields: list[str], options, surface_calls
) -> None:
    spec_name = (
        "western_lifespan_technique"
        if tool in {"age_point", "persian_directions", "balbillus_periods"}
        else (
            "hellenistic_timing"
            if tool == "zodiacal_releasing"
            else ("western_specialized_chart" if tool == "harmonic_chart" else tool)
        )
    )
    spec = SPECS[spec_name]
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
    query = [("fields", field) for field in fields]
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
    for field in fields:
        assert field in outputs[0]
    if tool == "balbillus_periods":
        calculation = outputs[0]
        assert calculation["mode"] == options["mode"]
        assert calculation["reduction_model"]["method_id"] == (
            "balbillus_continuous_proportional_v3"
        )
        assert not calculation["reduction_model"]["fitted_offsets_used"]
        assert "whole_procedure_certified" not in calculation["reduction_model"]
    if tool == "zodiacal_releasing":
        # Independent Kerykeion 6.0.5 natal factories agree on Can/Leo and
        # Lib/Lib. Brennan/Schaim episode 192 fixes Fortune as angular reference
        # and shifts only same-sign Spirit. Kerykeion's missing shift and its
        # tropical-year convention are not used as the historical rule oracle.
        calculation = outputs[0]
        spirit = calculation["spirit"]
        fortune, natal_spirit, origin, peaks, relative, phase = {
            1995: (
                "libra",
                "libra",
                "scorpio",
                ["libra", "capricorn", "aries", "cancer"],
                2,
                "succedent",
            ),
            2000: (
                "cancer",
                "leo",
                "leo",
                ["cancer", "libra", "capricorn", "aries"],
                2,
                "succedent",
            ),
            1990: (
                "gemini",
                "capricorn",
                "capricorn",
                ["gemini", "virgo", "sagittarius", "pisces"],
                8,
                "succedent",
            ),
            1984: (
                "gemini",
                "virgo",
                "virgo",
                ["gemini", "virgo", "sagittarius", "pisces"],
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


def test_firdaria_and_triplicity_project_natal_reference_sect_identically() -> None:
    import fatebridge

    birth_inputs = {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "birth_longitude": 116.4074,
        "birth_latitude": 39.9042,
    }
    firdaria_res = fatebridge.run(
        "hellenistic_timing",
        {
            **birth_inputs,
            "technique": "firdaria",
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
        },
        fields=["natal_reference.sect", "sect"],
    )
    triplicity_res = fatebridge.run(
        "western_lifespan_technique",
        {**birth_inputs, "technique": "triplicity_ruler_periods"},
        fields=["natal_reference.sect", "sect"],
    )
    assert firdaria_res["sect"] == firdaria_res["natal_reference"]["sect"] == "day"
    assert triplicity_res["natal_reference"]["sect"] == "day"


def test_planetary_age_matches_active_band_before_fourth_birthday() -> None:
    natal = {
        name: _point(0.0)
        for name in ("sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn")
    }
    ages = build_planetary_ages_payload(natal, current_age_years=3.999)
    assert ages["active_planet"] == "moon"
    assert ages["current_age_years"] < 4


def test_harmonic_chart_resolves_place_before_computing_angles() -> None:
    import fatebridge

    birth = dict(birth_date="2000-02-29", birth_time="08:58:40", birth_place="南京")
    chart = fatebridge.run("astrology_chart", birth)
    harmonic = fatebridge.run(
        "western_specialized_chart", birth | {"chart_kind": "harmonic", "harmonic": 1}
    )
    for angle in ("ascendant", "midheaven"):
        assert harmonic["positions"][angle]["natal_absolute_degree"] == round(
            chart["angles"][angle]["longitude"], 4
        )
