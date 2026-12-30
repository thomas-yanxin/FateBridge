"""Natal/chart-variant and midpoint payload assembly."""

from __future__ import annotations

from fractions import Fraction
from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.core.astro.angle_definitions import (
    geographic_pole_angle_definition,
    is_ascendant_resolved,
)
from fatebridge.core.astro.aspects import (
    _build_aspects,
    _build_minor_aspects,
    detect_aspect_patterns,
)
from fatebridge.core.astro.astrology_tables import RULER_BY_SIGN, SIGN_LABELS_ZH
from fatebridge.core.astro.birth import (
    AstroBirthInfo,
    GeocentricBirthInfo,
    require_resolved_birth_timezone,
)
from fatebridge.core.astro.classical import (
    _build_classical_layer,
    _build_classical_patterns,
    _build_fixed_stars,
    _planetary_hours,
    _sect,
)
from fatebridge.core.astro.context_geometry import build_context_geometry
from fatebridge.core.astro.earth_attitude import physical_equator
from fatebridge.core.astro.ephemeris import (
    _build_planet_states,
    _planet_set,
    fast_swe_call,
)
from fatebridge.core.astro.geometry import (
    _ayanamsha,
    _nakshatra,
    _sign_name,
    combine_longitudes,
    is_prograde_house_partition,
)
from fatebridge.core.astro.horizon import populate_horizon
from fatebridge.core.astro.house_positions import build_ecliptic_house_projection
from fatebridge.core.astro.iers_ut1 import active_ut1
from fatebridge.core.astro.layout import _relative_house_layout
from fatebridge.core.astro.midpoints import build_midpoint_analysis
from fatebridge.core.astro.orbits import FALLBACK_MODELS
from fatebridge.core.astro.parts import (
    _balance,
    _build_houses,
    _build_planet_record,
)
from fatebridge.core.astro.physical_sources import (
    PhysicalEphemerisTrace,
    assert_physical_configuration,
)
from fatebridge.core.astro.profiles import (
    _derive_engine_profile,
    _resolve_core_chart_house_system,
    _resolve_core_chart_zodiacal_mode,
)
from fatebridge.core.astro.ptolemy import build_ptolemy_layer
from fatebridge.core.astro.reference import (
    ASPECTS,
    BALANCE_BASIS,
    DEFAULT_PLANET_ORBS,
    RELATIVE_HOUSE_SYSTEM_SPECS,
)
from fatebridge.core.astro.reference_frames import analytic_ecliptic_frame
from fatebridge.core.astro.sectors import sector_profile, thirteen_sectors
from fatebridge.core.astro.seven_planets import seven_planet_view
from fatebridge.core.astro.solar_position import apparent_position_policy
from fatebridge.core.astro.terrestrial_observer import terrestrial_frame
from fatebridge.core.astro.time_scales import fallback_julian_day_tt
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.zodiac import native_lahiri_positions
from fatebridge.core.ephemeris_runtime import configured_ephemeris_path
from fatebridge.core.execution_context import active_default_omit_paths
from fatebridge.core.jpl_ephemeris import configured_jpl_file
from fatebridge.utils.errors import EphemerisSourceError
from fatebridge.utils.timezones import format_local_time_or_utc


def build_core_chart_payload(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    chart_variant: str,
    *,
    hsys: Any = None,
    zodiacal: Any = None,
    include_context_geometry: bool = False,
    context_fortune_method: str = "sect_reversing",
    include_physical_source: bool = False,
    lot_longitudes: dict[str, Fraction] | None = None,
    include_planetary_hours: bool = True,
    include_classical: bool = True,
    include_fixed_stars: bool = True,
    include_aspects: bool = True,
    node_mode: str = "mean",
    high_latitude_fallback: str = "error",
    max_aspects: int | None = None,
    extra_bodies: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    """Keep one physical chart on one managed ephemeris configuration."""
    require_resolved_birth_timezone(birth_info.timezone_source)
    with runtime.preserve_ephemeris_path():
        selected = configured_ephemeris_path()
        result = _build_core_chart_payload(
            birth_info,
            chart_variant,
            hsys=hsys,
            zodiacal=zodiacal,
            include_context_geometry=include_context_geometry,
            context_fortune_method=context_fortune_method,
            include_physical_source=include_physical_source,
            lot_longitudes=lot_longitudes,
            include_planetary_hours=include_planetary_hours,
            include_classical=include_classical,
            include_fixed_stars=include_fixed_stars,
            include_aspects=include_aspects,
            node_mode=node_mode,
            high_latitude_fallback=high_latitude_fallback,
            max_aspects=max_aspects,
            extra_bodies=extra_bodies,
        )
        assert_physical_configuration(selected)
        return result


def _person_place_provenance(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "timezone_source": birth_info.timezone_source,
        "coordinate_source": birth_info.coordinate_source,
    }
    resolution = birth_info.place_resolution
    if resolution is not None:
        summary: dict[str, Any] = {
            "resolved_name": resolution.canonical_name,
            "precision": resolution.level,
            "match_source": resolution.match_source,
        }
        if (
            birth_info.coordinate_source == "birth_place"
            and resolution.level == "province"
        ):
            approx = (
                "省级近似" if resolution.match_source == "province_fallback" else "省级"
            )
            summary["advisory"] = (
                f"出生地『{birth_info.birth_place}』按{approx}代表点"
                f"（{resolution.canonical_name}）补全经纬度，实际出生地点坐标未确认；"
                "若需精确宫位/上升点，请显式传入 birth_longitude 与 birth_latitude。"
            )
        payload["place_resolution"] = summary
    return payload


def _format_angle(longitude: float) -> dict[str, Any]:
    sign = _sign_name(longitude)
    return {
        "longitude": longitude,
        "sign": sign,
        "sign_zh": SIGN_LABELS_ZH[sign],
    }


def _apply_high_latitude_fallback(
    house_system_info: dict[str, Any], fallback_system: str | None
) -> dict[str, Any]:
    if fallback_system == "whole_sign":
        return {
            **house_system_info,
            "key": "whole_sign",
            "value": 0,
            "label_zh": RELATIVE_HOUSE_SYSTEM_SPECS[0]["label_zh"],
            "source": "high_latitude_fallback",
        }
    if fallback_system == "porphyry":
        return {
            **house_system_info,
            "key": "porphyry",
            "value": None,
            "label_zh": "Porphyry",
            "source": "high_latitude_fallback",
        }
    return house_system_info


def _resolve_chart_layout(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    chart_variant: str,
    *,
    hsys: Any,
    zodiacal: Any,
    high_latitude_fallback: str,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    bool,
    float | None,
    float | None,
]:
    times = birth_info.time_scales
    house_system_info = _resolve_core_chart_house_system(
        hsys,
        chart_variant=chart_variant,
    )
    zodiacal_info = _resolve_core_chart_zodiacal_mode(
        zodiacal,
        chart_variant=chart_variant,
    )
    sidereal = zodiacal_info["sidereal"]
    birth_lon = getattr(birth_info, "longitude", None)
    birth_lat = getattr(birth_info, "latitude", None)
    has_coords = birth_lon is not None and birth_lat is not None
    if has_coords:
        assert isinstance(birth_info, AstroBirthInfo)
        layout = _relative_house_layout(
            birth_info,
            house_system_info=house_system_info,
            zodiacal_info=zodiacal_info,
            high_latitude_fallback=high_latitude_fallback,
        )
    else:
        ayan_deg = _ayanamsha(times.jd_ut1, julian_day_tt=times.tt) if sidereal else 0.0
        layout = {
            "ascendant": None,
            "midheaven": None,
            "house_cusps": [],
            "ayanamsa_degrees": ayan_deg if sidereal else None,
            "angle_method": "none_geocentric",
            "angle_definition": {"geometric_ascendant_resolved": False},
        }
    house_system_info = _apply_high_latitude_fallback(
        house_system_info, layout.get("fallback_house_system")
    )
    return house_system_info, zodiacal_info, layout, has_coords, birth_lon, birth_lat


def _resolve_chart_obliquity(times: Any) -> float:
    obliquity: float | None = None
    if runtime.swe is not None:
        obliquity_errors: tuple[type[BaseException], ...] = (
            *runtime.native_ephemeris_errors(),
            TypeError,
            ValueError,
        )
        try:
            ecl_angles, ecl_flag = fast_swe_call(
                "calc",
                (
                    TTInstant.from_value(times.tt).as_float()
                    if times.tt is not None
                    else times.jd_ut1
                ),
                runtime.swe.ECL_NUT,
            )
            if ecl_flag >= 0:
                obliquity = float(ecl_angles[0])
        except EphemerisSourceError:
            raise
        except obliquity_errors as error:
            runtime._log_swe_runtime_failure("calc(ECL_NUT)", error)
            obliquity = None
    if obliquity is None:
        frame_tt = (
            times.tt
            if times.tt is not None
            else fallback_julian_day_tt(times.jd_ut1, None)
        )
        obliquity = analytic_ecliptic_frame(frame_tt).true_obliquity
    return obliquity


def _resolve_zodiac_and_interpretation_states(
    planet_states: dict[str, dict[str, Any]],
    planetary_models: dict[str, str],
    times: Any,
    *,
    sidereal: bool,
    ayanamsha: float,
    physical_trace: PhysicalEphemerisTrace,
    node_mode: str,
) -> tuple[
    list[str],
    list[str],
    dict[str, dict[str, Any]] | None,
    dict[str, dict[str, Any]],
]:
    native_planets = [
        name for name, model in planetary_models.items() if model not in FALLBACK_MODELS
    ]
    approximate_planets = [
        name for name in planetary_models if name not in native_planets
    ]
    zodiac_states = (
        native_lahiri_positions(
            native_planets,
            julian_day_ut1=times.jd_ut1,
            julian_day_tt=times.tt,
            source_trace=physical_trace,
            node_mode=node_mode,
        )
        if sidereal and native_planets
        else None
    )
    if zodiac_states is not None:
        for name in approximate_planets:
            zodiac_states[name] = {
                **planet_states[name],
                "longitude": combine_longitudes(
                    planet_states[name]["longitude"], -ayanamsha
                ),
            }
    interpretation_states = (
        {
            name: {**state, **zodiac_states[name]}
            for name, state in planet_states.items()
        }
        if zodiac_states is not None
        else planet_states
    )
    return native_planets, approximate_planets, zodiac_states, interpretation_states


def _resolve_angle_definition_and_flags(
    times: Any,
    *,
    has_coords: bool,
    birth_lon: float | None,
    birth_lat: float | None,
    layout: dict[str, Any],
    house_system_info: dict[str, Any],
    effective_ascendant: float | None,
    include_context_geometry: bool,
) -> tuple[dict[str, Any] | None, bool, float | None, bool]:
    pole_frame = None
    if (
        has_coords
        and birth_lat is not None
        and birth_lon is not None
        and abs(birth_lat) == 90
        and layout["angle_method"] == "swisseph"
        and active_ut1.get() is not None
    ):
        pole_frame = terrestrial_frame(
            physical_equator(runtime.swe, times.ut1, julian_day_tt=times.tt),
            longitude=birth_lon,
            latitude=birth_lat,
        )
    angle_definition = (
        geographic_pole_angle_definition(birth_lat, frame=pole_frame)
        if has_coords and birth_lat is not None
        else None
    ) or layout.get("angle_definition")
    ascendant_resolved = bool(has_coords and is_ascendant_resolved(angle_definition))
    if (
        has_coords
        and birth_lat is not None
        and abs(birth_lat) == 90.0
        and not include_context_geometry
    ):
        ascendant_resolved = False
    reference_ascendant = effective_ascendant if ascendant_resolved else None
    houses_resolved = bool(
        has_coords and (ascendant_resolved or house_system_info["key"] == "equal_mc")
    )
    return angle_definition, ascendant_resolved, reference_ascendant, houses_resolved


def _build_chart_planets_and_projection(
    times: Any,
    chart_variant: str,
    *,
    planet_names: list[str],
    planet_states: dict[str, dict[str, Any]],
    interpretation_states: dict[str, dict[str, Any]],
    zodiac_states: dict[str, dict[str, Any]] | None,
    house_system_info: dict[str, Any],
    layout: dict[str, Any],
    house_cusps: list[float] | None,
    effective_ascendant: float | None,
    has_coords: bool,
    birth_lon: float | None,
    birth_lat: float | None,
    sidereal: bool,
    ayanamsha: float,
    obliquity: float,
    houses_resolved: bool,
) -> tuple[list[dict[str, Any]], Any, dict[str, Any]]:
    house_projection = (
        build_ecliptic_house_projection(
            julian_day_ut1=times.ut1,
            julian_day_tt=times.tt,
            geographic_latitude=birth_lat,
            geographic_longitude=birth_lon,
            house_code=house_system_info["swisseph_code"],
        )
        if has_coords
        and birth_lat is not None
        and birth_lon is not None
        and houses_resolved
        and house_system_info.get("swisseph_code") is not None
        and not is_prograde_house_partition(layout["house_cusps"])
        else None
    )
    projected_coordinates = (
        {
            planet: house_projection.coordinate(planet_states[planet]["longitude"])
            for planet in planet_names
            if planet in planet_states
        }
        if house_projection is not None
        else {}
    )
    planets = [
        _build_planet_record(
            planet,
            planet_states[planet]["longitude"],
            interpretation_states[planet]["latitude"],
            effective_ascendant,
            house_system_info["key"],
            house_cusps=house_cusps,
            sidereal=sidereal,
            ayanamsha=ayanamsha,
            include_sector13=chart_variant == "chart13",
            include_nakshatra=chart_variant == "india_chart",
            include_su28=False,
            zodiac_longitude=(
                zodiac_states[planet]["longitude"]
                if zodiac_states is not None
                else None
            ),
            projected_house_position=(
                projected_coordinates[planet].position
                if house_projection is not None
                else None
            ),
            longitude_speed=interpretation_states[planet].get("longitude_speed"),
            declination=planet_states[planet].get("declination"),
            obliquity=obliquity,
            houses_resolved=houses_resolved,
            _cusps_validated=(house_projection is None and bool(house_cusps)),
        )
        for planet in planet_names
        if planet in planet_states
    ]
    return planets, house_projection, projected_coordinates


def _build_chart_aspects(
    planets: list[dict[str, Any]],
    *,
    include_aspects: bool,
    max_aspects: int | None,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    int,
]:
    if not include_aspects:
        return [], [], [], [], 0
    all_aspect_evidence = _build_aspects(planets, include_evidence=True)
    minor_aspects = _build_minor_aspects(planets)
    aspects_total_count = len(all_aspect_evidence)
    aspect_evidence = (
        all_aspect_evidence[:max_aspects]
        if max_aspects is not None
        else all_aspect_evidence
    )
    all_aspects = [
        {key: item[key] for key in ("source", "target", "aspect", "orb")}
        for item in all_aspect_evidence
    ]
    aspects = all_aspects[:max_aspects] if max_aspects is not None else all_aspects
    return all_aspects, aspects, aspect_evidence, minor_aspects, aspects_total_count


def _build_chart_person_info(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    chart_variant: str,
    birth_lon: float | None,
    birth_lat: float | None,
) -> dict[str, Any]:
    return {
        "name": birth_info.name,
        "birth_place": birth_info.birth_place,
        "birth_timezone": birth_info.timezone,
        **(
            _person_place_provenance(birth_info)
            if chart_variant != "india_chart"
            else {}
        ),
        "birth_longitude": birth_lon,
        "birth_latitude": birth_lat,
        "birth_datetime": format_local_time_or_utc(birth_info.local_datetime),
        "utc_datetime": birth_info.utc_isoformat,
        **(
            {"clock_conversion": dict(birth_info.clock_conversion)}
            if birth_info.clock_conversion is not None
            else {}
        ),
        "true_solar": {
            "applied": birth_info.applied_true_solar,
            "correction_minutes": birth_info.solar_correction_minutes,
        },
    }


def _apply_chart_profile_details(
    result: dict[str, Any],
    *,
    batch: Any,
    fixed_star_profile: dict[str, Any],
    house_projection: Any,
    layout: dict[str, Any],
    include_aspects: bool,
    aspects: list[dict[str, Any]],
    aspects_total_count: int,
    native_planets: list[str],
    approximate_planets: list[str],
    planetary_models: dict[str, str],
    include_physical_source: bool,
    sidereal: bool,
    zodiac_states: dict[str, dict[str, Any]] | None,
    angle_definition: dict[str, Any] | None,
) -> None:
    profile = result["chart_profile"]
    profile["fixed_stars"] = {
        k: v
        for k, v in fixed_star_profile.items()
        if k in {"model_id", "status", "orb_limit", "unavailable_reason"}
    }
    if include_aspects and len(aspects) < aspects_total_count:
        result["aspects_truncated"] = True
        profile["aspects_truncated"] = True
    if batch.unavailable_bodies:
        profile["unavailable_extra_bodies"] = {
            body: "ephemeris_file_unavailable" for body in batch.unavailable_bodies
        }
    if house_projection is not None:
        profile["house_position_projection"] = house_projection.metadata()
    if layout.get("house_axis_convention") is not None:
        profile["house_axis_convention"] = layout["house_axis_convention"]
    if approximate_planets:
        assert batch.fallback is not None
        profile["planetary_models"] = planetary_models
        profile["orbital_fallback"] = {
            **batch.fallback.provenance(approximate_planets),
            "approximate_planets": approximate_planets,
            "note_zh": "轨道近似天体：" + "、".join(approximate_planets) + "。",
        }
    elif include_physical_source:
        profile["planetary_models"] = planetary_models
    if batch.unavailable_bodies:
        profile["unavailable_bodies"] = list(batch.unavailable_bodies)
    if sidereal:
        profile.update(
            {
                "sidereal_position_method": (
                    "mixed_native_lahiri_and_ayanamsha_offset_approximation"
                    if native_planets and approximate_planets
                    else (
                        "swisseph_calc_sidereal_lahiri"
                        if zodiac_states is not None
                        else "ayanamsha_offset_approximation"
                    )
                ),
                "sidereal_house_method": layout.get(
                    "sidereal_house_method", "ayanamsha_offset_approximation"
                ),
                "ayanamsa_mean_degrees": layout.get("ayanamsa_mean_degrees"),
                "ayanamsa_includes_nutation": layout.get(
                    "ayanamsa_includes_nutation", False
                ),
                **(
                    {
                        "sidereal_planetary_methods": {
                            name: (
                                "swisseph_calc_sidereal_lahiri"
                                if name in native_planets
                                else "ayanamsha_offset_approximation"
                            )
                            for name in planetary_models
                        }
                    }
                    if approximate_planets or include_physical_source
                    else {}
                ),
            }
        )
    if angle_definition is not None:
        profile["angle_definition"] = angle_definition


def _apply_chart_variant_blocks(
    result: dict[str, Any],
    chart_variant: str,
    *,
    planets: list[dict[str, Any]],
    planet_states: dict[str, dict[str, Any]],
    interpretation_states: dict[str, dict[str, Any]],
    zodiac_states: dict[str, dict[str, Any]] | None,
    planet_names: list[str],
    planetary_models: dict[str, str],
    house_system_info: dict[str, Any],
    layout: dict[str, Any],
    house_projection: Any,
    projected_coordinates: dict[str, Any],
    effective_ascendant: float,
    effective_midheaven: float,
    reference_ascendant: float | None,
    ayanamsha: float,
    sidereal: bool,
    chart_sect: str | None,
    angle_definition: dict[str, Any] | None,
    ascendant_resolved: bool,
    houses_resolved: bool,
    include_classical: bool,
    skip_classical: bool,
    include_context_geometry: bool,
    context_fortune_method: str,
    include_physical_source: bool,
    times: Any,
    physical_trace: PhysicalEphemerisTrace,
) -> None:
    if include_classical and not skip_classical:
        result["classical"]["source_profile"] = "mixed_dorothean_egyptian_lilly"
        if chart_sect is not None:
            result["classical"]["ptolemy"] = build_ptolemy_layer(
                {planet: state["longitude"] for planet, state in planet_states.items()},
                chart_sect,
                tropical=not sidereal,
                ascendant=reference_ascendant,
            )
    if include_context_geometry and chart_sect is not None:
        result["context_geometry"] = build_context_geometry(
            planet_states,
            planet_names,
            ascendant=effective_ascendant,
            midheaven=effective_midheaven,
            house_system=house_system_info["key"],
            house_cusps=layout["house_cusps"],
            ayanamsha=ayanamsha,
            chart_sect=chart_sect,
            fortune_method=context_fortune_method,
            ascendant_resolved=ascendant_resolved,
            houses_resolved=houses_resolved,
            zodiac_longitudes=(
                {name: state["longitude"] for name, state in zodiac_states.items()}
                if zodiac_states is not None
                else None
            ),
            house_projection=house_projection,
            house_coordinates=projected_coordinates,
            planetary_models=planetary_models,
            motion_rates={
                name: state.get("longitude_speed")
                for name, state in interpretation_states.items()
            },
            motion_states=interpretation_states,
            motion_frame=(
                "lahiri_sidereal_ecliptic_of_date"
                if sidereal
                else "tropical_ecliptic_of_date"
            ),
        )
    if chart_variant == "chart13":
        result["thirteen_sectors"] = thirteen_sectors(effective_ascendant)
        result["sector_profile"] = sector_profile(effective_ascendant)
        if angle_definition:
            result["sector_profile"]["angle_definition"] = angle_definition
            for planet in result["planets"]:
                planet["sector13_evidence"]["angle_definition"] = angle_definition
            if angle_definition.get("geometric_ascendant_resolved") is False:
                profile = result["sector_profile"]
                profile.update(
                    status="underdetermined_ascendant",
                    anchor_longitude=None,
                    backend_convention_anchor_longitude=effective_ascendant,
                    backend_convention_sectors=result["thirteen_sectors"],
                )
                result["thirteen_sectors"] = []
                for planet in result["planets"]:
                    planet["sector13_evidence"].update(
                        assignment_status="underdetermined_ascendant",
                        backend_convention_sector=planet["sector13"],
                    )
                    planet["sector13"] = None
    if chart_variant == "hellen_chart" and include_classical:
        fortune = result["classical"]["lots"].get("fortune")
        result["hellenistic"] = {
            "sect": chart_sect,
            "lot_of_fortune": (
                {
                    "longitude": fortune["longitude"],
                    "sign": fortune["sign"],
                    "sign_zh": SIGN_LABELS_ZH[fortune["sign"]],
                    "degree_in_sign": fortune["degree_in_sign"],
                }
                if fortune is not None
                else None
            ),
            "ascendant_ruler": (
                RULER_BY_SIGN[_sign_name(reference_ascendant)]
                if reference_ascendant is not None
                else None
            ),
            "angular_planets": (
                [item["id"] for item in planets if item["house"] in {1, 4, 7, 10}]
                if houses_resolved
                else None
            ),
        }
    if chart_variant == "india_chart":
        result["india"] = {
            "ayanamsa_degrees": round(ayanamsha, 4),
            "rising_nakshatra": (
                _nakshatra(reference_ascendant)
                if reference_ascendant is not None
                else None
            ),
            "moon_nakshatra": next(
                (item["nakshatra"] for item in planets if item["id"] == "moon"),
                None,
            ),
        }
    source = physical_trace.finish()
    if (
        chart_variant == "chart13"
        or include_physical_source
        or configured_jpl_file() is not None
    ):
        result["chart_profile"]["physical_ephemeris_source"] = source
    if include_physical_source:
        result["chart_profile"]["apparent_position_policy"] = apparent_position_policy(
            times.jd_tt, planetary_models, physical_trace
        )


def _build_chart_profile(
    chart_variant: str,
    *,
    zodiacal_info: dict[str, Any],
    house_system_info: dict[str, Any],
    ayanamsha: float,
    node_mode: str,
    high_latitude_fallback: str,
    engine_precision: str,
    engine_backend: str,
    ephemeris_model: Any,
    times: Any,
    horizon_method: str,
    angle_method: str,
    include_aspects: bool,
    aspects_total_count: int,
    aspects_returned_count: int,
) -> dict[str, Any]:
    return {
        "chart_type": chart_variant,
        "zodiac": zodiacal_info["zodiac"],
        "zodiac_label_zh": zodiacal_info["label_zh"],
        "ayanamsa_degrees": ayanamsha,
        "coordinate_precision": "unrounded_computation_and_numeric_output",
        "house_system": house_system_info["key"],
        "house_system_code": house_system_info["value"],
        "house_system_label_zh": house_system_info["label_zh"],
        "house_system_source": house_system_info.get("source", "explicit"),
        "node_mode": node_mode,
        "high_latitude_fallback": high_latitude_fallback,
        "tradition": chart_variant in {"hellen_chart", "guolao_chart"},
        "engine_precision": engine_precision,
        "engine_backend": engine_backend,
        "ephemeris_model": ephemeris_model,
        "calendar": "proleptic_gregorian",
        "time_scale": times.method,
        "julian_day_tt": times.jd_tt,
        "julian_day_ut1": times.jd_ut1,
        "horizon_method": horizon_method,
        "angle_method": angle_method,
        "sect_convention": "geocentric_solar_centre_true_altitude_ge_0",
        "aspect_policy": {
            "planet_orbs": {k.lower(): v for k, v in DEFAULT_PLANET_ORBS.items()},
            "fallback_orb": 6.0,
            "exact_angles": dict(ASPECTS),
        },
        **(
            {
                "aspects_total_count": aspects_total_count,
                "aspects_returned_count": aspects_returned_count,
            }
            if include_aspects
            else {}
        ),
    }


def _resolve_horizon_and_sect(
    planet_states: dict[str, dict[str, Any]],
    batch: Any,
    layout: dict[str, Any],
    *,
    has_coords: bool,
    julian_day: Any,
    birth_lon: float | None,
    birth_lat: float | None,
    tt: Any,
) -> tuple[str, str, str, str | None]:
    if not has_coords:
        return "none_geocentric", batch.precision, batch.backend, None
    assert birth_lon is not None and birth_lat is not None
    horizon_method = populate_horizon(
        planet_states, julian_day, birth_lon, birth_lat, julian_day_tt=tt
    )
    engine_precision, engine_backend = batch.precision, batch.backend
    if engine_precision == "ephemeris_runtime_model" and (
        horizon_method != "swisseph_true_altitude"
        or layout["angle_method"] != "swisseph"
    ):
        engine_precision = "mixed_precision_runtime_model"
        engine_backend = "swisseph_api_with_approximate_geometry"
    return (
        horizon_method,
        engine_precision,
        engine_backend,
        _sect(planet_states["sun"]["altitude"]),
    )


def _chart_omit_flags(
    *,
    chart_variant: str,
    include_classical: bool,
    include_planetary_hours: bool,
    chart_sect: str | None,
    approximate_planets: list[str],
    birth_lon: float | None,
    birth_lat: float | None,
    jd_tt: float | None,
) -> tuple[bool, bool]:
    omitted = active_default_omit_paths()
    skip_classical = bool(
        include_classical
        and chart_sect is not None
        and chart_variant != "hellen_chart"
        and omitted is not None
        and "classical" in omitted
        and "classical_patterns" in omitted
        and not approximate_planets
        and jd_tt is not None
        and 2396758.5 <= jd_tt <= 2506333.5
    )
    skip_planetary_hours = bool(
        include_planetary_hours
        and birth_lon is not None
        and birth_lat is not None
        and omitted is not None
        and "planetary_hours" in omitted
        and abs(birth_lat) < 60.0
        and runtime.swe is not None
        and active_ut1.get() is None
    )
    return skip_classical, skip_planetary_hours


def _build_core_chart_payload(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    chart_variant: str,
    *,
    hsys: Any = None,
    zodiacal: Any = None,
    include_context_geometry: bool = False,
    context_fortune_method: str = "sect_reversing",
    include_physical_source: bool = False,
    lot_longitudes: dict[str, Fraction] | None = None,
    include_planetary_hours: bool = True,
    include_classical: bool = True,
    include_fixed_stars: bool = True,
    include_aspects: bool = True,
    node_mode: str = "mean",
    high_latitude_fallback: str = "error",
    max_aspects: int | None = None,
    extra_bodies: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    times = birth_info.time_scales
    hs_info, z_info, layout, has_coords, birth_lon, birth_lat = _resolve_chart_layout(
        birth_info,
        chart_variant,
        hsys=hsys,
        zodiacal=zodiacal,
        high_latitude_fallback=high_latitude_fallback,
    )
    sidereal = z_info["sidereal"]
    eff_asc, eff_mc = layout["ascendant"], layout["midheaven"]
    ayanamsha = layout["ayanamsa_degrees"] or 0.0
    house_cusps = None if hs_info["key"] == "whole_sign" else layout["house_cusps"]
    trace = PhysicalEphemerisTrace()
    batch = _build_planet_states(
        chart_variant,
        times.jd_ut1,
        julian_day_tt=times.tt,
        source_trace=trace,
        node_mode=node_mode,
        extra_bodies=extra_bodies,
    )
    p_states, p_models = batch.states, batch.models
    horizon_method, engine_precision, engine_backend, chart_sect = (
        _resolve_horizon_and_sect(
            p_states,
            batch,
            layout,
            has_coords=has_coords,
            julian_day=times.ut1,
            birth_lon=birth_lon,
            birth_lat=birth_lat,
            tt=times.tt,
        )
    )
    native_p, approx_p, z_states, interp_states = (
        _resolve_zodiac_and_interpretation_states(
            p_states,
            p_models,
            times,
            sidereal=sidereal,
            ayanamsha=ayanamsha,
            physical_trace=trace,
            node_mode=node_mode,
        )
    )
    obliquity = _resolve_chart_obliquity(times)
    angle_def, asc_resolved, ref_asc, houses_resolved = (
        _resolve_angle_definition_and_flags(
            times,
            has_coords=has_coords,
            birth_lon=birth_lon,
            birth_lat=birth_lat,
            layout=layout,
            house_system_info=hs_info,
            effective_ascendant=eff_asc,
            include_context_geometry=include_context_geometry,
        )
    )
    planet_names = _planet_set(
        chart_variant, extra_bodies=extra_bodies, node_mode=node_mode
    )
    planets, house_proj, proj_coords = _build_chart_planets_and_projection(
        times,
        chart_variant,
        planet_names=planet_names,
        planet_states=p_states,
        interpretation_states=interp_states,
        zodiac_states=z_states,
        house_system_info=hs_info,
        layout=layout,
        house_cusps=house_cusps,
        effective_ascendant=eff_asc,
        has_coords=has_coords,
        birth_lon=birth_lon,
        birth_lat=birth_lat,
        sidereal=sidereal,
        ayanamsha=ayanamsha,
        obliquity=obliquity,
        houses_resolved=houses_resolved,
    )
    all_aspects, aspects, aspect_evidence, minor_aspects, aspects_total = (
        _build_chart_aspects(
            planets, include_aspects=include_aspects, max_aspects=max_aspects
        )
    )
    house_list = (
        _build_houses(
            ref_asc, hs_info["key"], house_cusps=house_cusps, midheaven=eff_mc
        )
        if houses_resolved
        else []
    )
    fixed_stars, fixed_star_profile = (
        _build_fixed_stars(
            planets,
            ref_asc,
            eff_mc,
            times.jd_ut1,
            julian_day_tt=times.tt,
            sidereal=sidereal,
        )
        if include_fixed_stars
        else ([], {})
    )
    asc_angle = (
        _format_angle(ref_asc)
        if ref_asc is not None
        else {
            "longitude": None,
            "sign": None,
            "sign_zh": None,
            "status": "underdetermined_ascendant",
        }
    )
    skip_classical, skip_hours = _chart_omit_flags(
        chart_variant=chart_variant,
        include_classical=include_classical,
        include_planetary_hours=include_planetary_hours,
        chart_sect=chart_sect,
        approximate_planets=approx_p,
        birth_lon=birth_lon,
        birth_lat=birth_lat,
        jd_tt=times.jd_tt,
    )
    classical_layer = (
        {"_omitted": True}
        if skip_classical
        else (
            _build_classical_layer(
                planets,
                house_list,
                ref_asc,
                states=interp_states,
                source_ecliptic_coordinates={
                    name: (st["longitude"], st["latitude"])
                    for name, st in p_states.items()
                },
                julian_day=times.ut1,
                julian_day_tt=times.tt,
                sidereal=sidereal,
                chart_sect=chart_sect,
                lot_longitudes=lot_longitudes,
                houses_resolved=houses_resolved,
            )
            if include_classical and chart_sect is not None
            else {}
        )
    )
    classical_patterns = (
        []
        if skip_classical or not (include_classical and include_aspects and chart_sect)
        else _build_classical_patterns(
            planets, all_aspects, interp_states, chart_sect=chart_sect
        )
    )
    clock_basis = (
        birth_info.clock_conversion["input_clock_basis"]
        if birth_info.clock_conversion is not None
        else "civil"
    )
    planetary_hours = (
        {"_omitted": True}
        if skip_hours
        else (
            _planetary_hours(
                times.ut1,
                birth_lon,
                birth_lat,
                birth_info.timezone,
                weekday_clock_basis=clock_basis,
            )
            if include_planetary_hours
            and birth_lon is not None
            and birth_lat is not None
            else None
        )
    )
    result: dict[str, Any] = {
        "person_info": _build_chart_person_info(
            birth_info, chart_variant, birth_lon, birth_lat
        ),
        "chart_profile": _build_chart_profile(
            chart_variant,
            zodiacal_info=z_info,
            house_system_info=hs_info,
            ayanamsha=ayanamsha,
            node_mode=node_mode,
            high_latitude_fallback=high_latitude_fallback,
            engine_precision=engine_precision,
            engine_backend=engine_backend,
            ephemeris_model=batch.physical_model,
            times=times,
            horizon_method=horizon_method,
            angle_method=layout["angle_method"],
            include_aspects=include_aspects,
            aspects_total_count=aspects_total,
            aspects_returned_count=len(aspects),
        ),
        "angles": (
            {"ascendant": asc_angle, "midheaven": _format_angle(eff_mc)}
            if eff_mc is not None
            else None
        ),
        "houses": house_list,
        "planets": planets,
        "aspects": aspects,
        "minor_aspects": minor_aspects,
        "aspect_evidence": aspect_evidence,
        "aspect_patterns": detect_aspect_patterns(planets, all_aspects, minor_aspects),
        "classical": classical_layer,
        "classical_patterns": classical_patterns,
        "planetary_hours": planetary_hours,
        "fixed_stars": fixed_stars,
        "element_balance": _balance(planets, "element"),
        "modality_balance": _balance(planets, "modality"),
        "balance_basis": BALANCE_BASIS,
    }
    _apply_chart_profile_details(
        result,
        batch=batch,
        fixed_star_profile=fixed_star_profile,
        house_projection=house_proj,
        layout=layout,
        include_aspects=include_aspects,
        aspects=aspects,
        aspects_total_count=aspects_total,
        native_planets=native_p,
        approximate_planets=approx_p,
        planetary_models=p_models,
        include_physical_source=include_physical_source,
        sidereal=sidereal,
        zodiac_states=z_states,
        angle_definition=angle_def,
    )
    _apply_chart_variant_blocks(
        result,
        chart_variant,
        planets=planets,
        planet_states=p_states,
        interpretation_states=interp_states,
        zodiac_states=z_states,
        planet_names=planet_names,
        planetary_models=p_models,
        house_system_info=hs_info,
        layout=layout,
        house_projection=house_proj,
        projected_coordinates=proj_coords,
        effective_ascendant=eff_asc,
        effective_midheaven=eff_mc,
        reference_ascendant=ref_asc,
        ayanamsha=ayanamsha,
        sidereal=sidereal,
        chart_sect=chart_sect,
        angle_definition=angle_def,
        ascendant_resolved=asc_resolved,
        houses_resolved=houses_resolved,
        include_classical=include_classical,
        skip_classical=skip_classical,
        include_context_geometry=include_context_geometry,
        context_fortune_method=context_fortune_method,
        include_physical_source=include_physical_source,
        times=times,
        physical_trace=trace,
    )
    return result


def build_midpoint_payload(
    birth_info: AstroBirthInfo,
    *,
    hsys: Any = None,
    zodiacal: Any = None,
    high_latitude_fallback: str = "error",
    dial_degrees: str | None = None,
    sensitive_point_query: str | None = None,
    max_higher_factor_contacts: int | None = None,
) -> dict[str, Any]:
    base_chart = build_core_chart_payload(
        birth_info,
        "chart",
        hsys=hsys,
        zodiacal=zodiacal,
        include_planetary_hours=False,
        include_classical=False,
        include_fixed_stars=False,
        include_aspects=False,
        high_latitude_fallback=high_latitude_fallback,
    )
    slim_base_chart = {
        k: v
        for k, v in base_chart.items()
        if k
        in {
            "person_info",
            "chart_profile",
            "angles",
            "houses",
            "planets",
        }
    }
    engine_profile = _derive_engine_profile(base_chart.get("chart_profile", {}))
    midpoint_analysis = build_midpoint_analysis(
        birth_info,
        base_chart,
        dial_degrees=dial_degrees,
        sensitive_point_query=sensitive_point_query,
        max_higher_factor_contacts=max_higher_factor_contacts,
    )
    if midpoint_analysis["status"] == "computed":
        raw_factors = midpoint_analysis["factors"]
        coordinate_source = "native_unrounded_same_instant"
    else:
        times = birth_info.time_scales
        raw_states = _build_planet_states(
            "chart", times.jd_ut1, julian_day_tt=times.tt
        ).states
        ayan = (
            _ayanamsha(times.jd_ut1, julian_day_tt=times.tt)
            if base_chart["chart_profile"]["zodiac"] == "sidereal"
            else 0.0
        )
        raw_factors = [
            {"id": name, "longitude": (state["longitude"] - ayan) % 360}
            for name, state in raw_states.items()
        ]
        coordinate_source = "approximate_raw_orbits"
    seven = seven_planet_view(raw_factors)
    midpoints, midpoint_aspects = seven["midpoints"], seven["midpoint_aspects"]
    return {
        "chart_profile": {
            "chart_type": "germany",
            "analysis_focus": "midpoints",
            "midpoint_coordinate_source": coordinate_source,
            "house_system": base_chart["chart_profile"]["house_system"],
            "house_system_code": base_chart["chart_profile"].get("house_system_code"),
            "house_system_label_zh": base_chart["chart_profile"].get(
                "house_system_label_zh"
            ),
            "zodiac": base_chart["chart_profile"]["zodiac"],
            "zodiac_label_zh": base_chart["chart_profile"].get("zodiac_label_zh"),
            "ayanamsa_degrees": base_chart["chart_profile"].get("ayanamsa_degrees"),
            **engine_profile,
        },
        "base_chart": slim_base_chart,
        "planets": base_chart["planets"],
        "midpoint_analysis": midpoint_analysis,
        "midpoints": midpoints,
        "midpoint_aspects": midpoint_aspects,
    }
