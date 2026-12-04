"""
FateBridge astrology services.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Literal

from fatebridge.core.astro import runtime
from fatebridge.core.astro.aspects import (
    _build_aspects,
    build_declination_aspects,
    build_natal_antiscia,
    compute_lunar_phase,
    detect_aspect_patterns,
)
from fatebridge.core.astro.astrology_tables import SIGN_LABELS_ZH
from fatebridge.core.astro.birth import AstroBirthInfo, build_astro_birth_info
from fatebridge.core.astro.chart import build_core_chart_payload, build_midpoint_payload
from fatebridge.core.astro.ephemeris import fast_swe_call
from fatebridge.core.astro.geometry import _sign_name, normalize_angle
from fatebridge.core.astro.opaque_solar import opaque_solar_positions
from fatebridge.core.astro.reference_frames import analytic_ecliptic_frame
from fatebridge.core.astro.relationship import build_relative_payload
from fatebridge.core.astro.sensitivity import enrich_specialty_sensitivity
from fatebridge.core.astro.solar_arc import enrich_solar_arc
from fatebridge.core.astro.time_scales import fallback_julian_day_tt
from fatebridge.core.classical_western import HERMETIC_LOT_ORDER
from fatebridge.utils.errors import (
    EphemerisSourceError,
    ParameterError,
)
from fatebridge.utils.house_systems import (
    normalize_offline_zodiac_code,
    resolve_offline_house_code,
)

SUPPORTED_CHART_VARIANTS = {
    "chart",
    "chart13",
    "hellen_chart",
}


def _build_birth_info(payload: dict[str, Any]) -> AstroBirthInfo:
    return build_astro_birth_info(
        birth_year=payload["birth_year"],
        birth_month=payload["birth_month"],
        birth_day=payload["birth_day"],
        birth_hour=payload["birth_hour"],
        birth_minute=payload.get("birth_minute", 0),
        birth_second=payload.get("birth_second") or 0,
        birth_microsecond=payload.get("birth_microsecond", 0),
        birth_clock_basis=payload.get("birth_clock_basis", "civil"),
        birth_timezone=payload.get("birth_timezone"),
        birth_utc_offset=payload.get("birth_utc_offset"),
        birth_longitude=payload.get("birth_longitude"),
        birth_latitude=payload.get("birth_latitude"),
        name=payload.get("name"),
        birth_place=payload.get("birth_place"),
        use_true_solar_time=payload.get("use_true_solar_time", False),
        require_resolved_timezone=payload.get("require_resolved_timezone", True),
        solar_clock_ephemeris_policy=payload.get(
            "solar_clock_ephemeris_policy", "auto"
        ),
        allow_native_solar_epoch=payload.get("allow_native_solar_epoch", False),
    )


def _angle_entry(longitude: float) -> dict[str, Any]:
    norm = normalize_angle(longitude)
    sign = _sign_name(norm)
    return {"longitude": norm, "sign": sign, "sign_zh": SIGN_LABELS_ZH[sign]}


def _enrich_natal_extras(
    result: dict[str, Any], birth_info: AstroBirthInfo, *, chart_variant: str
) -> None:
    """Attach Vertex/East Point, Aspect Patterns, Declination Parallels, Antiscia, Lunar Phase, and Hermetic Lots."""
    angles = result.get("angles") or {}
    asc_lon = (angles.get("ascendant") or {}).get("longitude")
    mc_lon = (angles.get("midheaven") or {}).get("longitude")
    if asc_lon is not None and abs(birth_info.latitude) < 90.0:
        ayan = float(result.get("chart_profile", {}).get("ayanamsa_degrees") or 0.0)
        is_sidereal = result.get("chart_profile", {}).get("zodiac") == "sidereal"
        vertex_lon: float | None = None
        east_point_lon: float | None = None
        if runtime.swe is not None:
            try:
                times = birth_info.time_scales
                with runtime.preserve_ephemeris_path():
                    _, ascmc = fast_swe_call(
                        "houses_ex",
                        times.ut1,
                        birth_info.latitude,
                        birth_info.longitude,
                        b"P",
                        _julian_day_tt=times.tt,
                    )
                vertex_lon = float(ascmc[3])
                east_point_lon = float(ascmc[4])
            except EphemerisSourceError:
                raise
            except runtime.native_ephemeris_errors():
                vertex_lon = None
                east_point_lon = None
        if east_point_lon is None and mc_lon is not None:
            mc_trop = (
                normalize_angle(float(mc_lon) + ayan) if is_sidereal else float(mc_lon)
            )
            obs_obliquity = (result.get("classical") or {}).get("obliquity")
            if not isinstance(obs_obliquity, (int, float)) or not math.isfinite(
                float(obs_obliquity)
            ):
                times = birth_info.time_scales
                frame_tt = (
                    times.tt
                    if times.tt is not None
                    else fallback_julian_day_tt(times.jd_ut1, None)
                )
                obs_obliquity = analytic_ecliptic_frame(frame_tt).true_obliquity
            eps_rad = math.radians(float(obs_obliquity))
            mc_rad = math.radians(mc_trop)
            armc_rad = math.atan2(
                math.sin(mc_rad) * math.cos(eps_rad), math.cos(mc_rad)
            )
            east_point_lon = math.degrees(
                math.atan2(math.cos(armc_rad), -math.sin(armc_rad) * math.cos(eps_rad))
            )
            colat_rad = math.radians(90.0 - abs(birth_info.latitude)) * (
                1.0 if birth_info.latitude >= 0.0 else -1.0
            )
            vertex_lon = math.degrees(
                math.atan2(
                    math.cos(armc_rad + math.pi),
                    -math.sin(armc_rad + math.pi) * math.cos(eps_rad)
                    - math.tan(colat_rad) * math.sin(eps_rad),
                )
            )
        if vertex_lon is not None:
            angles["vertex"] = _angle_entry(
                vertex_lon - ayan if is_sidereal else vertex_lon
            )
        if east_point_lon is not None:
            angles["east_point"] = _angle_entry(
                east_point_lon - ayan if is_sidereal else east_point_lon
            )

    planets = result.get("planets") or []
    full_aspects = (
        [
            {key: item[key] for key in ("source", "target", "aspect", "orb")}
            for item in _build_aspects(planets, include_evidence=False)
        ]
        if result.get("aspects_truncated")
        else (result.get("aspects") or [])
    )
    if "aspect_patterns" not in result:
        result["aspect_patterns"] = detect_aspect_patterns(
            planets, full_aspects, result.get("minor_aspects") or ()
        )
    result["declination_aspects"] = build_declination_aspects(planets)
    result["antiscia_contacts"] = build_natal_antiscia(planets)
    lunar_phase = compute_lunar_phase(
        planets, julian_day_ut=birth_info.time_scales.jd_ut1
    )
    if lunar_phase is not None:
        result["lunar_phase"] = lunar_phase

    if chart_variant == "hellen_chart" and isinstance(result.get("hellenistic"), dict):
        lots = (result.get("classical") or {}).get("lots") or {}
        hermetic_lots: dict[str, Any] = {}
        for lot_id in HERMETIC_LOT_ORDER:
            lot = lots.get(lot_id)
            if isinstance(lot, dict):
                hermetic_lots[lot_id] = {
                    **lot,
                    "sign_zh": SIGN_LABELS_ZH.get(str(lot.get("sign") or "")),
                }
        result["hellenistic"]["hermetic_lots"] = hermetic_lots


def calculate_core_chart_analysis(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_longitude: float | None,
    birth_latitude: float | None,
    chart_variant: str = "chart",
    apparent_model: Literal["native", "opaque_solar"] = "native",
    birth_minute: int = 0,
    birth_second: int = 0,
    birth_clock_basis: str = "civil",
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    name: str | None = None,
    birth_place: str | None = None,
    house_system: str | None = None,
    zodiac_type: str | None = None,
    use_true_solar_time: bool = False,
    node_mode: str = "mean",
    high_latitude_fallback: str = "error",
    max_aspects: int | None = None,
    extra_bodies: list[str] | tuple[str, ...] = (),
    birth_time_uncertainty_minutes: float | None = None,
    analysis_datetime: datetime | None = None,
) -> dict[str, Any]:
    """
    Build an offline core astrology chart family payload.

    Core charts prefer a local Swiss Ephemeris runtime when available and fall
    back to the bundled approximate orbital model when it is not.
    """
    if use_true_solar_time and chart_variant in {"germany", "chart13"}:
        raise ParameterError(
            "use_true_solar_time is unsupported for chart_variant=germany or chart13; use birth_clock_basis",
            [
                {
                    "path": "use_true_solar_time",
                    "code": "invalid_parameter",
                    "constraints": {
                        "allowed": [False],
                        "disallowed_chart_variants": ["chart13", "germany"],
                    },
                }
            ],
        )
    if birth_clock_basis != "civil" and chart_variant not in {
        "germany",
        "chart13",
    }:
        raise ParameterError(
            "Noncivil birth_clock_basis requires chart_variant=germany or chart13",
            [
                {
                    "path": "birth_clock_basis",
                    "code": "invalid_parameter",
                    "constraints": {
                        "allowed": ["civil"],
                        "required_chart_variants": ["chart13", "germany"],
                    },
                }
            ],
        )
    if birth_second and chart_variant not in {
        "germany",
        "chart13",
    }:
        raise ParameterError(
            "nonzero birth_second requires chart_variant=germany or chart13",
            [
                {
                    "path": "birth_second",
                    "code": "invalid_parameter",
                    "constraints": {
                        "required_chart_variants": ["chart13", "germany"],
                    },
                }
            ],
        )
    if chart_variant == "germany":
        return calculate_germany_chart_analysis(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_hour=birth_hour,
            birth_minute=birth_minute,
            birth_second=birth_second,
            birth_clock_basis=birth_clock_basis,
            birth_longitude=birth_longitude,
            birth_latitude=birth_latitude,
            birth_timezone=birth_timezone,
            birth_utc_offset=birth_utc_offset,
            name=name,
            birth_place=birth_place,
            house_system=house_system,
            zodiac_type=zodiac_type,
            birth_time_uncertainty_minutes=birth_time_uncertainty_minutes,
            analysis_datetime=analysis_datetime,
        )
    if house_system is not None:
        resolve_offline_house_code(house_system)
    hsys = house_system
    zodiacal = (
        None if zodiac_type is None else normalize_offline_zodiac_code(zodiac_type)
    )

    if analysis_datetime is not None:
        raise ParameterError(
            "analysis_datetime requires chart_variant=germany",
            [
                {
                    "path": "analysis_datetime",
                    "code": "invalid_parameter",
                    "constraints": {"required_chart_variants": ["germany"]},
                }
            ],
        )
    if chart_variant not in SUPPORTED_CHART_VARIANTS:
        allowed_variants = sorted(SUPPORTED_CHART_VARIANTS)
        raise ParameterError(
            f"不支持的 chart_variant: {chart_variant}。"
            f"可选值：{', '.join(allowed_variants)}",
            [
                {
                    "path": "chart_variant",
                    "code": "enum",
                    "constraints": {"allowed": allowed_variants},
                }
            ],
        )

    birth_info = _build_birth_info(
        {
            "birth_year": birth_year,
            "birth_month": birth_month,
            "birth_day": birth_day,
            "birth_hour": birth_hour,
            "birth_minute": birth_minute,
            "birth_second": birth_second,
            "birth_clock_basis": birth_clock_basis,
            "birth_timezone": birth_timezone,
            "birth_utc_offset": birth_utc_offset,
            "birth_longitude": birth_longitude,
            "birth_latitude": birth_latitude,
            "name": name,
            "birth_place": birth_place,
            "use_true_solar_time": use_true_solar_time,
            "require_resolved_timezone": True,
            "allow_native_solar_epoch": False,
            "birth_microsecond": 0,
            "solar_clock_ephemeris_policy": "auto",
        }
    )
    result = build_core_chart_payload(
        birth_info,
        chart_variant,
        hsys=hsys,
        zodiacal=zodiacal,
        node_mode=node_mode,
        high_latitude_fallback=high_latitude_fallback,
        max_aspects=max_aspects,
        extra_bodies=extra_bodies,
    )
    if chart_variant == "chart13":
        enrich_specialty_sensitivity(
            result,
            birth_info,
            kind="chart13",
            uncertainty_minutes=birth_time_uncertainty_minutes,
        )
    if apparent_model == "opaque_solar":
        result["apparent_model_positions"] = opaque_solar_positions(
            result["chart_profile"]["julian_day_tt"]
        )
    _enrich_natal_extras(result, birth_info, chart_variant=chart_variant)
    return result


def calculate_germany_chart_analysis(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_longitude: float | None,
    birth_latitude: float | None,
    birth_minute: int = 0,
    birth_second: int = 0,
    birth_clock_basis: str = "civil",
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    name: str | None = None,
    birth_place: str | None = None,
    house_system: str | None = None,
    zodiac_type: str | None = None,
    birth_time_uncertainty_minutes: float | None = None,
    analysis_datetime: datetime | None = None,
    high_latitude_fallback: str = "error",
    dial_degrees: str | None = None,
    sensitive_point_query: str | None = None,
    max_higher_factor_contacts: int | None = None,
    max_mixed_pair_contacts: int | None = None,
) -> dict[str, Any]:
    """
    Build the FateBridge midpoint/germany chart payload.
    """
    if house_system is not None:
        resolve_offline_house_code(house_system)
    hsys = house_system
    zodiacal = (
        None if zodiac_type is None else normalize_offline_zodiac_code(zodiac_type)
    )
    birth_info = _build_birth_info(
        {
            "birth_year": birth_year,
            "birth_month": birth_month,
            "birth_day": birth_day,
            "birth_hour": birth_hour,
            "birth_minute": birth_minute,
            "birth_second": birth_second,
            "birth_clock_basis": birth_clock_basis,
            "birth_timezone": birth_timezone,
            "birth_utc_offset": birth_utc_offset,
            "birth_longitude": birth_longitude,
            "birth_latitude": birth_latitude,
            "name": name,
            "birth_place": birth_place,
            "use_true_solar_time": False,
        }
    )
    result = build_midpoint_payload(
        birth_info,
        hsys=hsys,
        zodiacal=zodiacal,
        high_latitude_fallback=high_latitude_fallback,
        dial_degrees=dial_degrees,
        sensitive_point_query=sensitive_point_query,
        max_higher_factor_contacts=max_higher_factor_contacts,
    )
    sample_times = enrich_specialty_sensitivity(
        result,
        birth_info,
        kind="germany",
        uncertainty_minutes=birth_time_uncertainty_minutes,
    )
    enrich_solar_arc(
        result,
        birth_info,
        analysis_datetime,
        sample_times=sample_times,
        max_higher_factor_contacts=max_higher_factor_contacts,
        max_mixed_pair_contacts=max_mixed_pair_contacts,
    )
    return result


def calculate_relative_chart_analysis(
    *,
    inner_payload: dict[str, Any],
    outer_payload: dict[str, Any],
    relative_mode: Any = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    davison_variant: str = "uncorrected",
    composite_house_method: str = "mc_latitude",
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    """
    Build synastry/composite payloads for two parties.

    house_system defaults to 'placidus', matching both published request forms.
    """
    resolve_offline_house_code(house_system)
    zodiacal = normalize_offline_zodiac_code(zodiac_type)
    inner_birth = _build_birth_info(inner_payload)
    outer_birth = _build_birth_info(outer_payload)
    return build_relative_payload(
        inner_birth=inner_birth,
        outer_birth=outer_birth,
        relative_mode=relative_mode,
        hsys=house_system,
        zodiacal=zodiacal,
        davison_variant=davison_variant,
        composite_house_method=composite_house_method,
        high_latitude_fallback=high_latitude_fallback,
    )
