"""Tests for Astrocartography (ACG), Local Space, Parans, and Relocated Charts."""

from __future__ import annotations

import math
import re
from typing import Any

import pytest

from fatebridge.core.astro import runtime as astro_runtime
from fatebridge.core.astro.astrocartography import _wrap_signed_deg
from fatebridge.core.astro.birth import build_astro_birth_info
from fatebridge.core.astro.horizon import horizon_altitude
from fatebridge.core.contracts.astrocartography import AstrocartographyOutput
from fatebridge.core.public_output import is_audit_model, schema_audit_paths
from fatebridge.core.requests.astrocartography import (
    AstrocartographyRequest,
    GeoCoordinateInput,
)
from fatebridge.services.astrocartography import calculate_astrocartography
from fatebridge.services.astrology import calculate_core_chart_analysis
from fatebridge.utils.place_catalog import get_place_index

SNAKE_CASE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

SAMPLE_BIRTH = {
    "name": "acg_tester",
    "birth_year": 1990,
    "birth_month": 5,
    "birth_day": 15,
    "birth_hour": 10,
    "birth_minute": 30,
    "birth_timezone": "Asia/Shanghai",
    "birth_place": "北京",
}


def _assert_recursive_snake_case_and_no_cjk_keys(node: Any, path: str = "$") -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            key_str = str(key)
            assert not CJK_RE.search(key_str), f"CJK key at {path}.{key_str}"
            assert SNAKE_CASE_RE.match(
                key_str
            ), f"Non-snake_case key at {path}.{key_str}"
            _assert_recursive_snake_case_and_no_cjk_keys(value, f"{path}.{key_str}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _assert_recursive_snake_case_and_no_cjk_keys(item, f"{path}[{idx}]")


def _walk_schema_properties(node: Any, path: str = "$") -> list[tuple[str, str]]:
    bad: list[tuple[str, str]] = []
    if not isinstance(node, dict):
        return bad
    props = node.get("properties")
    if isinstance(props, dict):
        for name, sub in props.items():
            if not SNAKE_CASE_RE.match(name):
                bad.append((f"{path}.{name}", name))
            bad.extend(_walk_schema_properties(sub, f"{path}.{name}"))
    for sub_key in ("items", "additionalProperties"):
        sub = node.get(sub_key)
        if isinstance(sub, dict):
            bad.extend(_walk_schema_properties(sub, path))
    for comb in ("anyOf", "oneOf", "allOf"):
        for opt in node.get(comb, ()):
            bad.extend(_walk_schema_properties(opt, path))
    for def_name, def_schema in node.get("$defs", {}).items():
        bad.extend(_walk_schema_properties(def_schema, f"$defs.{def_name}"))
    return bad


def test_sqlite_place_index_iter_major_places() -> None:
    index = get_place_index()
    cn_places = index.iter_major_places(country="CN")
    assert len(cn_places) >= 350
    assert [p["id"] for p in cn_places] == sorted(p["id"] for p in cn_places)
    assert all(p["country"] == "CN" for p in cn_places)
    assert all(
        p["level"] in {"city", "municipality", "special_region"} for p in cn_places
    )
    cn_ids = {p["id"] for p in cn_places}
    assert {"CN:110000", "CN:310000", "CN:810000"}.issubset(cn_ids)

    all_major = index.iter_major_places()
    assert len(all_major) > len(cn_places)
    assert [p["id"] for p in all_major] == sorted(p["id"] for p in all_major)
    for p in all_major:
        assert p["level"] in {"city", "municipality", "special_region"}
        if p["country"] != "CN":
            assert p.get("population", 0) >= 1_000_000

    eu_major = index.iter_major_places(continent="EU", min_population=2_000_000)
    assert eu_major
    assert all(p["continent"] == "EU" for p in eu_major)
    assert all(p.get("population", 0) >= 2_000_000 for p in eu_major)

    assert index.iter_major_places(country="CN", continent="EU") == []


def test_horizon_curves_and_meridians_precision() -> None:
    result = calculate_astrocartography(**SAMPLE_BIRTH)
    assert "error" not in result

    birth_info = build_astro_birth_info(**SAMPLE_BIRTH, require_resolved_timezone=True)
    times = birth_info.time_scales
    gast_deg = result["chart_profile"]["gast_degrees"]

    coord_probes: list[dict[str, Any]] = []
    for line in result["planetary_lines"]:
        body_id = line["id"]
        ecl_lon = line["ecliptic_longitude"]
        ecl_lat = line["ecliptic_latitude"]
        ra_deg = line["ra_deg"]
        dec_deg = line["dec_deg"]
        max_lat = 90.0 - abs(dec_deg)
        assert line["zenith_latitude"] == pytest.approx(dec_deg, abs=1e-12)
        assert line["nadir_latitude"] == pytest.approx(-dec_deg, abs=1e-12)

        asc_curve = line["line_samples"]["asc_curve"]
        dsc_curve = line["line_samples"]["dsc_curve"]
        assert asc_curve and dsc_curve
        assert len(asc_curve) == len(dsc_curve)

        for pt in asc_curve:
            assert -66.0 - 1e-12 <= pt["latitude"] <= 66.0 + 1e-12
            assert abs(pt["latitude"]) <= max_lat + 1e-12
            alt, _ = horizon_altitude(
                times.ut1,
                pt["longitude"],
                pt["latitude"],
                ecl_lon,
                ecl_lat,
                julian_day_tt=times.tt,
            )
            assert abs(alt) < 1e-4, f"{body_id} ASC alt={alt} at {pt}"
            ha = _wrap_signed_deg(gast_deg + pt["longitude"] - ra_deg)
            assert -180.0 - 1e-9 <= ha <= 1e-9 or abs(abs(ha) - 180.0) < 1e-6

        for pt in dsc_curve:
            assert -66.0 - 1e-12 <= pt["latitude"] <= 66.0 + 1e-12
            assert abs(pt["latitude"]) <= max_lat + 1e-12
            alt, _ = horizon_altitude(
                times.ut1,
                pt["longitude"],
                pt["latitude"],
                ecl_lon,
                ecl_lat,
                julian_day_tt=times.tt,
            )
            assert abs(alt) < 1e-4, f"{body_id} DSC alt={alt} at {pt}"
            ha = _wrap_signed_deg(gast_deg + pt["longitude"] - ra_deg)
            assert -1e-9 <= ha <= 180.0 + 1e-9 or abs(abs(ha) - 180.0) < 1e-6

        if body_id in {"sun", "moon", "mars"}:
            coord_probes.append(
                {
                    "label": f"{body_id}_mc",
                    "latitude": 15.0,
                    "longitude": line["mc_longitude"],
                }
            )
            coord_probes.append(
                {
                    "label": f"{body_id}_ic",
                    "latitude": 15.0,
                    "longitude": line["ic_longitude"],
                }
            )

    probed = calculate_astrocartography(**SAMPLE_BIRTH, target_coordinates=coord_probes)
    targets = {item["label"]: item for item in probed["target_locations"]}
    for body_id in ("sun", "moon", "mars"):
        mc_site = targets[f"{body_id}_mc"]
        mc_prox = next(
            p for p in mc_site["body_line_proximities"] if p["body"] == body_id
        )
        assert abs(mc_prox["hour_angle_deg"]) < 1e-6
        assert mc_prox["mc_orb_deg"] < 1e-6
        assert mc_prox["mc_distance_km"] < 1e-4
        assert abs(mc_prox["mc_signed_lon_delta_deg"]) < 1e-6

        ic_site = targets[f"{body_id}_ic"]
        ic_prox = next(
            p for p in ic_site["body_line_proximities"] if p["body"] == body_id
        )
        assert abs(abs(ic_prox["hour_angle_deg"]) - 180.0) < 1e-6
        assert ic_prox["ic_orb_deg"] < 1e-6
        assert ic_prox["ic_distance_km"] < 1e-4
        assert abs(ic_prox["ic_signed_lon_delta_deg"]) < 1e-6


def test_parans_exact_analytical_precision() -> None:
    result = calculate_astrocartography(**SAMPLE_BIRTH)
    parans = result["parans"]
    assert len(parans) > 50
    crossing_types = {p["crossing_type"] for p in parans}
    assert crossing_types == {"meridian_horizon", "horizon_horizon"}

    lines_by_id = {line["id"]: line for line in result["planetary_lines"]}
    gast_deg = result["chart_profile"]["gast_degrees"]
    birth_info = build_astro_birth_info(**SAMPLE_BIRTH, require_resolved_timezone=True)
    times = birth_info.time_scales

    for paran in parans:
        lat = paran["latitude"]
        lon = paran["longitude"]
        assert -90.0 < lat < 90.0
        assert -180.0 <= lon < 180.0
        for body_key, angle_key in (("body_a", "angle_a"), ("body_b", "angle_b")):
            body_id = paran[body_key]
            angle = paran[angle_key]
            line = lines_by_id[body_id]
            ha = _wrap_signed_deg(gast_deg + lon - line["ra_deg"])
            if angle == "mc":
                assert abs(ha) < 1e-4
            elif angle == "ic":
                assert abs(abs(ha) - 180.0) < 1e-4
            else:
                alt, _ = horizon_altitude(
                    times.ut1,
                    lon,
                    lat,
                    line["ecliptic_longitude"],
                    line["ecliptic_latitude"],
                    julian_day_tt=times.tt,
                )
                assert abs(alt) < 1e-4, f"Paran {paran} {body_id} {angle} alt={alt}"
                sin_h = math.sin(math.radians(ha))
                if angle == "asc":
                    assert sin_h <= 1e-6
                else:
                    assert sin_h >= -1e-6


def test_local_space_azimuth_and_altitude() -> None:
    result = calculate_astrocartography(**SAMPLE_BIRTH)
    sun = next(line for line in result["planetary_lines"] if line["id"] == "sun")
    sun_dec = sun["dec_deg"]
    # Evaluate on Sun MC line north of Sun's declination (azimuth ~ 180 S)
    # and south of Sun's declination (azimuth ~ 0 N), plus on Sun ASC at equator (azimuth < 180 E).
    asc_eq_lon = next(
        pt["longitude"]
        for pt in sun["line_samples"]["asc_curve"]
        if abs(pt["latitude"]) < 1e-9
    )
    dsc_eq_lon = next(
        pt["longitude"]
        for pt in sun["line_samples"]["dsc_curve"]
        if abs(pt["latitude"]) < 1e-9
    )
    probed = calculate_astrocartography(
        **SAMPLE_BIRTH,
        target_coordinates=[
            {
                "label": "north_of_sun",
                "latitude": min(80.0, sun_dec + 20.0),
                "longitude": sun["mc_longitude"],
            },
            {
                "label": "south_of_sun",
                "latitude": max(-80.0, sun_dec - 20.0),
                "longitude": sun["mc_longitude"],
            },
            {"label": "sun_asc_eq", "latitude": 0.0, "longitude": asc_eq_lon},
            {"label": "sun_dsc_eq", "latitude": 0.0, "longitude": dsc_eq_lon},
        ],
    )
    by_label = {item["label"]: item for item in probed["target_locations"]}
    ls_north = next(
        x for x in by_label["north_of_sun"]["local_space"] if x["body"] == "sun"
    )
    assert ls_north["azimuth_deg"] == pytest.approx(180.0, abs=1e-4)

    ls_south = next(
        x for x in by_label["south_of_sun"]["local_space"] if x["body"] == "sun"
    )
    assert min(ls_south["azimuth_deg"], 360.0 - ls_south["azimuth_deg"]) < 1e-4

    ls_asc = next(
        x for x in by_label["sun_asc_eq"]["local_space"] if x["body"] == "sun"
    )
    assert 0.0 < ls_asc["azimuth_deg"] < 180.0
    assert abs(ls_asc["altitude_deg"]) < 1e-4

    ls_dsc = next(
        x for x in by_label["sun_dsc_eq"]["local_space"] if x["body"] == "sun"
    )
    assert 180.0 < ls_dsc["azimuth_deg"] < 360.0
    assert abs(ls_dsc["altitude_deg"]) < 1e-4


def test_birth_location_relocated_chart_matches_natal_chart() -> None:
    natal = calculate_core_chart_analysis(
        chart_variant="chart",
        house_system="placidus",
        birth_longitude=None,
        birth_latitude=None,
        **SAMPLE_BIRTH,
    )
    acg = calculate_astrocartography(
        house_system="placidus",
        **SAMPLE_BIRTH,
    )
    birth_loc = acg["birth_location"]
    assert birth_loc["source"] == "birth_location"
    assert (
        birth_loc["relocated_angles"]["ascendant"]["longitude"]
        == natal["angles"]["ascendant"]["longitude"]
    )
    assert (
        birth_loc["relocated_angles"]["midheaven"]["longitude"]
        == natal["angles"]["midheaven"]["longitude"]
    )
    assert birth_loc["relocated_houses"] == natal["houses"]

    natal_planets = {p["id"]: p for p in natal["planets"]}
    relocated_planets = {p["id"]: p for p in birth_loc["relocated_planets"]}
    for body_id, natal_planet in natal_planets.items():
        rel_planet = relocated_planets[body_id]
        assert rel_planet["longitude"] == natal_planet["longitude"]
        assert rel_planet["house"] == natal_planet["house"]
        assert rel_planet["sign"] == natal_planet["sign"]


def test_targets_country_scan_and_strict_contracts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    req = AstrocartographyRequest(
        **SAMPLE_BIRTH,
        target_places=["上海", "Tokyo"],
        target_coordinates=[
            GeoCoordinateInput(label="London", latitude=51.5074, longitude=-0.1278)
        ],
        country="CN",
        orb_degrees=3.0,
        max_cities=10,
    )
    result = calculate_astrocartography(**req.service_inputs())
    assert "error" not in result

    assert len(result["target_locations"]) == 3
    assert [t["source"] for t in result["target_locations"]] == [
        "target_place",
        "target_place",
        "target_coordinate",
    ]
    assert result["target_locations"][0]["canonical_name"] == "上海"
    assert len(result["target_locations"][0]["relocated_houses"]) == 12
    assert len(result["target_locations"][2]["relocated_houses"]) == 12

    matched = result["matched_cities"]
    assert 0 < len(matched) <= 10
    assert result["total_matched_cities"] >= len(matched)
    assert all(city["country"] == "CN" for city in matched)
    assert all(city["min_angular_orb_deg"] <= 3.0 for city in matched)
    assert [city["min_angular_orb_deg"] for city in matched] == sorted(
        city["min_angular_orb_deg"] for city in matched
    )
    for city in matched:
        assert "ascendant" in city["relocated_angles"]
        assert "midheaven" in city["relocated_angles"]
        assert "descendant" in city["relocated_angles"]
        assert "imum_coeli" in city["relocated_angles"]
        assert city["line_hits"]

    validated = AstrocartographyOutput.model_validate(
        result, context={"full_result": True}
    )
    assert validated.chart_profile is not None
    assert validated.calculation_basis is not None
    assert is_audit_model(type(validated.calculation_basis))
    assert "calculation_basis" in schema_audit_paths(AstrocartographyOutput)

    _assert_recursive_snake_case_and_no_cjk_keys(result)
    assert _walk_schema_properties(AstrocartographyOutput.model_json_schema()) == []
    assert _walk_schema_properties(AstrocartographyRequest.model_json_schema()) == []

    from fatebridge.utils.errors import ParameterError

    with pytest.raises(ParameterError) as bad_place_exc:
        calculate_astrocartography(
            **SAMPLE_BIRTH,
            target_places=["完全不存在的神秘城镇XYZ"],
        )
    assert bad_place_exc.value.status_code == 422
    assert bad_place_exc.value.issues[0]["path"] == "target_places[0]"


def test_analytic_fallback_parity_without_swisseph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(astro_runtime, "swe", None)
    natal = calculate_core_chart_analysis(
        chart_variant="chart",
        house_system="whole_sign",
        birth_longitude=None,
        birth_latitude=None,
        **SAMPLE_BIRTH,
    )
    acg = calculate_astrocartography(
        house_system="whole_sign",
        **SAMPLE_BIRTH,
    )
    assert acg["chart_profile"]["engine_precision"] == "approximate_orbital_model"
    assert (
        acg["birth_location"]["relocated_angles"]["ascendant"]["longitude"]
        == natal["angles"]["ascendant"]["longitude"]
    )
    assert (
        acg["birth_location"]["relocated_angles"]["midheaven"]["longitude"]
        == natal["angles"]["midheaven"]["longitude"]
    )
    birth_info = build_astro_birth_info(**SAMPLE_BIRTH, require_resolved_timezone=True)
    times = birth_info.time_scales
    sun = next(line for line in acg["planetary_lines"] if line["id"] == "sun")
    for pt in sun["line_samples"]["asc_curve"]:
        alt, method = horizon_altitude(
            times.ut1,
            pt["longitude"],
            pt["latitude"],
            sun["ecliptic_longitude"],
            sun["ecliptic_latitude"],
            julian_day_tt=times.tt,
        )
        assert method == "approximate_geometric_altitude"
        assert abs(alt) < 1e-4

    AstrocartographyOutput.model_validate(acg, context={"full_result": True})
    _assert_recursive_snake_case_and_no_cjk_keys(acg)


def test_extra_bodies_chiron_and_continent_filter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fatebridge.core.astro import ephemeris as astro_ephemeris

    orig_state = astro_ephemeris._swisseph_planet_state

    def fake_chiron_state(
        planet: str,
        julian_day: float | None = None,
        *,
        julian_day_tt: Any = None,
        source_trace: Any = None,
        include_declination: bool = True,
        node_mode: str = "mean",
    ) -> tuple[dict[str, float], str] | None:
        if planet == "chiron":
            return (
                {
                    "longitude": 102.5,
                    "latitude": -1.25,
                    "longitude_speed": 0.04,
                    "declination": 21.6,
                },
                "swisseph_mock_chiron",
            )
        return orig_state(
            planet,
            julian_day,
            julian_day_tt=julian_day_tt,
            source_trace=source_trace,
            include_declination=include_declination,
            node_mode=node_mode,
        )

    monkeypatch.setattr(astro_ephemeris, "_swisseph_planet_state", fake_chiron_state)
    res = calculate_astrocartography(
        **SAMPLE_BIRTH,
        continent="EU",
        max_cities=5,
        orb_degrees=5.0,
        extra_bodies=["lilith"],
    )
    assert "error" not in res
    line_ids = [line["id"] for line in res["planetary_lines"]]
    assert "chiron" in line_ids
    assert "lilith" in line_ids
    assert res["chart_profile"]["unavailable_bodies"] == []
    assert len(res["matched_cities"]) <= 5
    assert all(city["continent"] == "EU" for city in res["matched_cities"])
    AstrocartographyOutput.model_validate(res, context={"full_result": True})
    _assert_recursive_snake_case_and_no_cjk_keys(res)


def test_south_node_in_mundo_shift_active_parans_and_angle_aspects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FATEBRIDGE_STRICT_OUTPUT_VALIDATION", "1")
    mid_lat_paran = next(
        p
        for p in calculate_astrocartography(**SAMPLE_BIRTH)["parans"]
        if abs(p["latitude"]) < 60.0
    )
    res = calculate_astrocartography(
        **SAMPLE_BIRTH,
        target_places=["上海", "纽约"],
        target_coordinates=[
            GeoCoordinateInput(
                label="paran_lat_probe",
                latitude=mid_lat_paran["latitude"],
                longitude=120.0,
            )
        ],
        country="CN",
        orb_degrees=3.0,
        max_cities=8,
    )
    assert "error" not in res
    assert res["chart_profile"]["paran_latitude_orb_deg"] == 1.0

    lines_by_id = {line["id"]: line for line in res["planetary_lines"]}
    assert "south_node" in lines_by_id
    nn = lines_by_id["north_node"]
    sn = lines_by_id["south_node"]
    assert sn["ecliptic_longitude"] == pytest.approx(
        (nn["ecliptic_longitude"] + 180.0) % 360.0, abs=1e-9
    )
    assert sn["dec_deg"] == pytest.approx(-nn["dec_deg"], abs=1e-9)
    assert abs(
        _wrap_signed_deg(sn["mc_longitude"] - nn["mc_longitude"])
    ) == pytest.approx(180.0, abs=1e-9)

    sun = lines_by_id["sun"]
    pluto = lines_by_id["pluto"]
    assert abs(sun["in_mundo_mc_shift_deg"]) < 1e-3
    assert abs(pluto["in_mundo_mc_shift_deg"]) > 1.0

    assert any(
        site["active_parans"]
        for site in (res["birth_location"], *res["target_locations"])
    )
    for site in (res["birth_location"], *res["target_locations"]):
        assert isinstance(site["active_parans"], list)
        expected_paran_count = sum(
            1 for p in res["parans"] if abs(site["latitude"] - p["latitude"]) <= 1.0
        )
        assert len(site["active_parans"]) == expected_paran_count
        for ap in site["active_parans"]:
            assert ap["latitude_orb_deg"] <= 1.0 + 1e-12
            assert abs(site["latitude"] - ap["paran_latitude"]) == pytest.approx(
                ap["latitude_orb_deg"], abs=1e-9
            )
            assert ap["crossing_distance_km"] >= 0.0

        for prox in site["body_line_proximities"]:
            assert 0.0 <= prox["zodiacal_mc_orb_deg"] <= 180.0
            assert 0.0 <= prox["zodiacal_ic_orb_deg"] <= 180.0
            assert 0.0 <= prox["zodiacal_asc_orb_deg"] <= 180.0
            assert 0.0 <= prox["zodiacal_dsc_orb_deg"] <= 180.0
            assert prox["zodiacal_mc_orb_deg"] + prox[
                "zodiacal_ic_orb_deg"
            ] == pytest.approx(180.0, abs=1e-9)

        for hit in site["angle_aspect_hits"]:
            assert hit["aspect"] in {"sextile", "square", "trine"}
            assert hit["orb_deg"] <= 3.0 + 1e-12
            assert abs(hit["separation_deg"] - hit["exact_angle_deg"]) == pytest.approx(
                hit["orb_deg"], abs=1e-9
            )

    for city in res["matched_cities"]:
        assert isinstance(city["active_parans"], list)
        for ap in city["active_parans"]:
            assert ap["latitude_orb_deg"] <= 1.0 + 1e-12
            assert ap["crossing_distance_km"] >= 0.0

    AstrocartographyOutput.model_validate(res, context={"full_result": True})
    _assert_recursive_snake_case_and_no_cjk_keys(res)
