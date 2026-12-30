"""
FateBridge astrology services.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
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
from fatebridge.core.astro.astrology_tables import (
    ELEMENT_BY_SIGN,
    MODALITY_BY_SIGN,
    SIGN_LABELS_ZH,
)
from fatebridge.core.astro.birth import (
    AstroBirthInfo,
    GeocentricBirthInfo,
    build_astro_birth_info,
    build_geocentric_birth_info,
    resolve_astro_birth_request_inputs,
)
from fatebridge.core.astro.chart import build_core_chart_payload, build_midpoint_payload
from fatebridge.core.astro.ephemeris import fast_swe_call
from fatebridge.core.astro.geometry import _sign_name, normalize_angle
from fatebridge.core.astro.opaque_solar import opaque_solar_positions
from fatebridge.core.astro.parts import _essential_dignity
from fatebridge.core.astro.reference_frames import analytic_ecliptic_frame
from fatebridge.core.astro.relationship import (
    build_relative_payload,
    build_unknown_time_relative_payload,
)
from fatebridge.core.astro.sensitivity import enrich_specialty_sensitivity
from fatebridge.core.astro.solar_arc import enrich_solar_arc
from fatebridge.core.astro.time_scales import fallback_julian_day_tt
from fatebridge.core.classical_western import HERMETIC_LOT_ORDER
from fatebridge.services._window_runner import unique_preserving_order
from fatebridge.utils.birth_time_window import sample_window_times
from fatebridge.utils.civil_clock import resolve_civil_day_probes
from fatebridge.utils.errors import (
    EphemerisSourceError,
    LocalClockError,
    ParameterError,
    prefix_local_clock_error,
    prefix_parameter_error,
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


def _as_float(value: object) -> float:
    assert isinstance(value, (int, float))
    return float(value)


def _longitude_range_from_samples(longitudes: list[float]) -> dict[str, float]:
    base = longitudes[0]
    rel = [((lon - base + 180.0) % 360.0) - 180.0 for lon in longitudes]
    min_lon = normalize_angle(base + min(rel))
    max_lon = normalize_angle(base + max(rel))
    return {
        "start": longitudes[0],
        "end": longitudes[-1],
        "min": min_lon,
        "max": max_lon,
        "span_degrees": round(max(rel) - min(rel), 6),
    }


def _resolve_civil_day_birth_samples(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_longitude: float | None,
    birth_latitude: float | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    name: str | None,
    birth_place: str | None,
    hm_points: tuple[tuple[int, int, int], ...],
    allow_geocentric: bool = False,
) -> list[tuple[str, AstroBirthInfo | GeocentricBirthInfo]]:
    resolved = resolve_astro_birth_request_inputs(
        {
            "birth_year": birth_year,
            "birth_month": birth_month,
            "birth_day": birth_day,
            "birth_longitude": birth_longitude,
            "birth_latitude": birth_latitude,
            "birth_timezone": birth_timezone,
            "birth_place": birth_place,
        },
        allow_geocentric=allow_geocentric,
    )
    tz_name = str(resolved["birth_timezone"])
    eff_lon = resolved.get("birth_longitude")
    eff_lat = resolved.get("birth_latitude")
    probes = resolve_civil_day_probes(
        birth_year,
        birth_month,
        birth_day,
        tz_name,
        hm_points,
        explicit_offset=birth_utc_offset,
    )
    samples: list[tuple[str, AstroBirthInfo | GeocentricBirthInfo]] = []
    for label, local_dt in probes:
        if eff_lon is not None and eff_lat is not None:
            info: AstroBirthInfo | GeocentricBirthInfo = build_astro_birth_info(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_hour=local_dt.hour,
                birth_minute=local_dt.minute,
                birth_second=local_dt.second,
                birth_timezone=tz_name,
                birth_utc_offset=None,
                birth_longitude=float(eff_lon),
                birth_latitude=float(eff_lat),
                name=name,
                birth_place=birth_place,
                use_true_solar_time=False,
                require_resolved_timezone=True,
                resolved_local_datetime=local_dt,
            )
        else:
            info = build_geocentric_birth_info(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_hour=local_dt.hour,
                birth_minute=local_dt.minute,
                birth_second=local_dt.second,
                birth_timezone=tz_name,
                birth_utc_offset=None,
                name=name,
                birth_place=birth_place,
                require_resolved_timezone=True,
                resolved_local_datetime=local_dt,
            )
        samples.append((label, info))
    return samples


def _aggregate_unknown_planets(
    charts: list[tuple[str, AstroBirthInfo | GeocentricBirthInfo, dict[str, Any]]],
) -> list[dict[str, object]]:
    sample_planets_by_id: list[dict[str, dict[str, object]]] = [
        {str(p["id"]): p for p in chart["planets"]} for _, _, chart in charts
    ]
    ordered_ids = [str(p["id"]) for p in charts[0][2]["planets"]]
    planets_out: list[dict[str, object]] = []
    for pid in ordered_ids:
        records = [by_id[pid] for by_id in sample_planets_by_id]
        longitudes = [_as_float(r["longitude"]) for r in records]
        signs_seen = unique_preserving_order([str(r["sign"]) for r in records])
        sign_invariant = len(signs_seen) == 1
        invariant_sign = signs_seen[0] if sign_invariant else None
        retros = {
            bool(r["retrograde"]) for r in records if r.get("retrograde") is not None
        }
        planets_out.append(
            {
                "id": pid,
                "longitude": None,
                "longitude_range": _longitude_range_from_samples(longitudes),
                "degree_in_sign": None,
                "sign": invariant_sign,
                "sign_zh": SIGN_LABELS_ZH[invariant_sign] if invariant_sign else None,
                "sign_invariant": sign_invariant,
                "sign_candidates": signs_seen,
                "house": None,
                "element": ELEMENT_BY_SIGN[invariant_sign] if invariant_sign else None,
                "modality": (
                    MODALITY_BY_SIGN[invariant_sign] if invariant_sign else None
                ),
                "dignity": (
                    (_essential_dignity(pid, invariant_sign) or None)
                    if invariant_sign
                    else None
                ),
                "retrograde": next(iter(retros)) if len(retros) == 1 else None,
                "stationary": any(bool(r.get("stationary")) for r in records)
                or len(retros) > 1,
            }
        )
    return planets_out


def _aggregate_unknown_aspects(
    charts: list[tuple[str, AstroBirthInfo | GeocentricBirthInfo, dict[str, Any]]],
    max_aspects: int | None,
) -> tuple[
    list[dict[str, object]],
    list[dict[str, object]],
    list[dict[str, object]],
    bool,
]:
    aspect_map: dict[tuple[str, str, str], list[tuple[str, dict[str, object]]]] = {}
    for label, _, chart in charts:
        for asp in chart.get("aspect_evidence") or []:
            key = (str(asp["source"]), str(asp["target"]), str(asp["aspect"]))
            aspect_map.setdefault(key, []).append((label, asp))

    invariant_aspects: list[dict[str, object]] = []
    invariant_evidence: list[dict[str, object]] = []
    time_sensitive_aspects: list[dict[str, object]] = []
    total_samples = len(charts)
    for (source, target, asp_name), hits in aspect_map.items():
        orbs = [_as_float(hit["orb"]) for _, hit in hits]
        orb_range = {"min": min(orbs), "max": max(orbs)}
        if len(hits) == total_samples:
            first_hit = hits[0][1]
            invariant_aspects.append(
                {
                    "source": source,
                    "target": target,
                    "aspect": asp_name,
                    "orb": min(orbs),
                    "orb_range": orb_range,
                    "invariant": True,
                }
            )
            invariant_evidence.append(
                {
                    "source": source,
                    "target": target,
                    "aspect": asp_name,
                    "orb": min(orbs),
                    "orb_range": orb_range,
                    "invariant": True,
                    "exact_angle": first_hit.get("exact_angle"),
                    "orb_limit": first_hit.get("orb_limit"),
                    "rule_id": first_hit.get("rule_id"),
                }
            )
        else:
            time_sensitive_aspects.append(
                {
                    "source": source,
                    "target": target,
                    "aspect": asp_name,
                    "orb": min(orbs),
                    "orb_range": orb_range,
                    "invariant": False,
                    "present_at_samples": [label for label, _ in hits],
                }
            )
    sort_key = lambda row: (
        _as_float(row["orb"]),
        str(row["source"]),
        str(row["target"]),
    )
    invariant_aspects.sort(key=sort_key)
    invariant_evidence.sort(key=sort_key)
    time_sensitive_aspects.sort(key=sort_key)
    if max_aspects is not None:
        aspects_truncated = len(invariant_aspects) > max_aspects
        invariant_aspects = invariant_aspects[:max_aspects]
        invariant_evidence = invariant_evidence[:max_aspects]
    else:
        aspects_truncated = False
    return (
        invariant_aspects,
        invariant_evidence,
        time_sensitive_aspects,
        aspects_truncated,
    )


def _aggregate_unknown_minor_aspects(
    charts: list[tuple[str, AstroBirthInfo | GeocentricBirthInfo, dict[str, Any]]],
) -> list[dict[str, object]]:
    minor_aspect_map: dict[tuple[str, str, str], list[dict[str, object]]] = {}
    for _, _, chart in charts:
        for asp in chart.get("minor_aspects") or []:
            src = str(asp["source"])
            tgt = str(asp["target"])
            if "moon" in (src, tgt):
                continue
            minor_aspect_map.setdefault((src, tgt, str(asp["aspect"])), []).append(asp)
    total_samples = len(charts)
    invariant_minor: list[dict[str, object]] = []
    for (source, target, asp_name), minor_hits in minor_aspect_map.items():
        if len(minor_hits) != total_samples:
            continue
        orbs = [_as_float(hit["orb"]) for hit in minor_hits]
        invariant_minor.append(
            {
                "source": source,
                "target": target,
                "aspect": asp_name,
                "orb": min(orbs),
                "orb_range": {"min": min(orbs), "max": max(orbs)},
                "invariant": True,
            }
        )
    invariant_minor.sort(
        key=lambda row: (_as_float(row["orb"]), str(row["source"]), str(row["target"]))
    )
    return invariant_minor


def _build_unknown_chart_metadata(
    *,
    first_chart: dict[str, Any],
    birth_year: int,
    birth_month: int,
    birth_day: int,
    node_mode: str,
    birth_time_window: list[str] | None,
    aspects_truncated: bool,
) -> tuple[dict[str, object], dict[str, object]]:
    base_profile = dict(first_chart["chart_profile"])
    chart_profile: dict[str, object] = {
        "chart_type": base_profile.get("chart_type", "chart"),
        "zodiac": base_profile.get("zodiac"),
        "zodiac_label_zh": base_profile.get("zodiac_label_zh"),
        "coordinate_precision": base_profile.get("coordinate_precision"),
        "house_system": None,
        "house_system_code": None,
        "house_system_label_zh": None,
        "house_system_source": (
            "unavailable_birth_time_window"
            if birth_time_window is not None
            else "unavailable_birth_time_unknown"
        ),
        "node_mode": node_mode,
        "engine_precision": base_profile.get("engine_precision"),
        "engine_backend": base_profile.get("engine_backend"),
        "ephemeris_model": base_profile.get("ephemeris_model"),
        "calendar": base_profile.get("calendar"),
        "aspect_policy": base_profile.get("aspect_policy"),
        "birth_time_unknown": birth_time_window is None,
    }
    if aspects_truncated:
        chart_profile["aspects_truncated"] = True
    person_info = dict(first_chart["person_info"])
    tag = (
        f"{birth_time_window[0]}-{birth_time_window[1]}"
        if birth_time_window is not None
        else "birth_time_unknown"
    )
    person_info["birth_datetime"] = (
        f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d} ({tag})"
    )
    person_info["utc_datetime"] = None
    person_info["true_solar"] = {"applied": False, "correction_minutes": 0.0}
    return person_info, chart_profile


def _calculate_unknown_birth_time_astro_chart(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_longitude: float | None,
    birth_latitude: float | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    name: str | None,
    birth_place: str | None,
    zodiacal: int | None,
    node_mode: str,
    high_latitude_fallback: str,
    max_aspects: int | None,
    extra_bodies: list[str] | tuple[str, ...],
    hm_points: Sequence[tuple[int, int, int]] = (
        (0, 0, 0),
        (6, 0, 0),
        (12, 0, 0),
        (18, 0, 0),
        (23, 59, 59),
    ),
    birth_time_window: list[str] | None = None,
) -> dict[str, object]:
    samples = _resolve_civil_day_birth_samples(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        name=name,
        birth_place=birth_place,
        hm_points=tuple(hm_points),
        allow_geocentric=True,
    )
    charts = [
        (
            label,
            info,
            build_core_chart_payload(
                info,
                "chart",
                hsys=None,
                zodiacal=zodiacal,
                include_planetary_hours=False,
                include_classical=False,
                include_fixed_stars=False,
                include_aspects=True,
                node_mode=node_mode,
                high_latitude_fallback=high_latitude_fallback,
                extra_bodies=extra_bodies,
            ),
        )
        for label, info in samples
    ]
    planets_out = _aggregate_unknown_planets(charts)
    (
        invariant_aspects,
        invariant_evidence,
        time_sensitive_aspects,
        aspects_truncated,
    ) = _aggregate_unknown_aspects(charts, max_aspects)
    invariant_minor_aspects = _aggregate_unknown_minor_aspects(charts)
    first_chart = charts[0][2]
    person_info, chart_profile = _build_unknown_chart_metadata(
        first_chart=first_chart,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        node_mode=node_mode,
        birth_time_window=birth_time_window,
        aspects_truncated=aspects_truncated,
    )
    payload: dict[str, object] = {
        "status": "partial",
        "sampling_policy": (
            f"birth_time_window_{birth_time_window[0]}_{birth_time_window[1]}"
            if birth_time_window is not None
            else "civil_day_5point_grid"
        ),
        "evaluated_instants": [info.local_isoformat for _, info, _ in charts],
        "unavailable_fields": [
            "angles",
            "houses",
            "ascendant",
            "midheaven",
            "vertex",
            "east_point",
            "planet_houses",
            "classical",
            "classical_patterns",
            "planetary_hours",
            "fixed_stars",
            "element_balance",
            "modality_balance",
        ],
        "person_info": person_info,
        "chart_profile": chart_profile,
        "angles": None,
        "houses": None,
        "planets": planets_out,
        "aspects": invariant_aspects,
        "minor_aspects": invariant_minor_aspects,
        "time_sensitive_aspects": time_sensitive_aspects,
        "aspect_evidence": invariant_evidence,
        "aspects_truncated": aspects_truncated if aspects_truncated else None,
        "classical": None,
        "classical_patterns": None,
        "planetary_hours": None,
        "fixed_stars": None,
        "element_balance": None,
        "modality_balance": None,
        "balance_basis": first_chart.get("balance_basis"),
    }
    if birth_time_window is not None:
        payload["birth_time_window"] = {
            "window": list(birth_time_window),
            "sample_count": len(charts),
        }
        payload["coverage"] = {
            "mode": "birth_time_window",
            "window": list(birth_time_window),
            "sample_count": len(charts),
        }
    else:
        payload["coverage"] = {
            "mode": "birth_time_unknown",
            "sample_count": len(charts),
        }
    return payload


def _validate_core_chart_inputs(
    *,
    chart_variant: str,
    use_true_solar_time: bool,
    birth_clock_basis: str,
    birth_second: int,
    analysis_datetime: datetime | None,
) -> None:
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
    if birth_clock_basis != "civil" and chart_variant not in {"germany", "chart13"}:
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
    if birth_second and chart_variant == "hellen_chart":
        raise ParameterError(
            "hellenistic 仅支持分钟精度，出生时间请用 HH:MM",
            [
                {
                    "path": "birth_second",
                    "code": "invalid_parameter",
                    "constraints": {"allowed": [0]},
                }
            ],
        )
    if chart_variant != "germany":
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


def _resolve_core_window_points(
    *,
    chart_variant: str,
    birth_time_window: list[str],
    birth_longitude: float | None,
    birth_latitude: float | None,
    birth_timezone: str | None,
    birth_place: str | None,
) -> tuple[tuple[tuple[int, int, int], ...], bool]:
    if chart_variant != "chart":
        raise ParameterError(
            f"birth_time_window 仅支持 chart_variant='chart'，不支持 {chart_variant}",
            [{"path": "birth_time_window", "code": "unsupported_for_chart_variant"}],
        )
    pts = tuple(
        (h, m, 0)
        for h, m in sample_window_times(
            birth_time_window[0], birth_time_window[1], step_minutes=30
        )
    )
    if len(pts) > 1:
        return pts, True
    if birth_longitude is None or birth_latitude is None:
        resolved_win = resolve_astro_birth_request_inputs(
            {
                "birth_place": birth_place,
                "birth_longitude": birth_longitude,
                "birth_latitude": birth_latitude,
                "birth_timezone": birth_timezone,
            },
            allow_geocentric=True,
        )
        if (
            resolved_win.get("birth_longitude") is None
            or resolved_win.get("birth_latitude") is None
        ):
            return pts, True
    return pts, False


def _finalize_core_chart_result(
    *,
    birth_info: AstroBirthInfo,
    chart_variant: str,
    apparent_model: Literal["native", "opaque_solar"],
    hsys: str | None,
    zodiacal: int | None,
    node_mode: str,
    high_latitude_fallback: str,
    max_aspects: int | None,
    extra_bodies: list[str] | tuple[str, ...],
    birth_time_uncertainty_minutes: float | None,
    birth_time_window: list[str] | None,
) -> dict[str, Any]:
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
    if birth_time_window is not None:
        result["status"] = "complete"
        result["birth_time_window"] = {
            "window": list(birth_time_window),
            "sample_count": 1,
        }
        result["coverage"] = {
            "mode": "birth_time_window",
            "window": list(birth_time_window),
            "sample_count": 1,
        }
    return result


def _route_core_window(
    *,
    chart_variant: str,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_longitude: float | None,
    birth_latitude: float | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    name: str | None,
    birth_place: str | None,
    zodiacal: int | None,
    node_mode: str,
    high_latitude_fallback: str,
    max_aspects: int | None,
    extra_bodies: list[str] | tuple[str, ...],
    birth_time_window: list[str] | None,
) -> tuple[dict[str, Any] | None, tuple[int, int, int] | None]:
    if chart_variant != "chart":
        field = (
            "birth_time_window"
            if birth_time_window is not None
            else "birth_time_unknown"
        )
        msg = (
            f"birth_time_window 仅支持 chart_variant='chart'，不支持 {chart_variant}"
            if birth_time_window is not None
            else f"birth_time_unknown=True 仅支持 chart_variant='chart'，不支持 {chart_variant}"
        )
        raise ParameterError(
            msg, [{"path": field, "code": "unsupported_for_chart_variant"}]
        )
    if birth_time_window is not None:
        pts, use_unknown = _resolve_core_window_points(
            chart_variant=chart_variant,
            birth_time_window=birth_time_window,
            birth_longitude=birth_longitude,
            birth_latitude=birth_latitude,
            birth_timezone=birth_timezone,
            birth_place=birth_place,
        )
        if not use_unknown:
            return None, pts[0]
        return (
            _calculate_unknown_birth_time_astro_chart(
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_longitude=birth_longitude,
                birth_latitude=birth_latitude,
                birth_timezone=birth_timezone,
                birth_utc_offset=birth_utc_offset,
                name=name,
                birth_place=birth_place,
                zodiacal=zodiacal,
                node_mode=node_mode,
                high_latitude_fallback=high_latitude_fallback,
                max_aspects=max_aspects,
                extra_bodies=extra_bodies,
                hm_points=pts,
                birth_time_window=birth_time_window,
            ),
            None,
        )
    return (
        _calculate_unknown_birth_time_astro_chart(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_longitude=birth_longitude,
            birth_latitude=birth_latitude,
            birth_timezone=birth_timezone,
            birth_utc_offset=birth_utc_offset,
            name=name,
            birth_place=birth_place,
            zodiacal=zodiacal,
            node_mode=node_mode,
            high_latitude_fallback=high_latitude_fallback,
            max_aspects=max_aspects,
            extra_bodies=extra_bodies,
        ),
        None,
    )


def calculate_core_chart_analysis(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None = None,
    birth_time_unknown: bool = False,
    birth_time_window: list[str] | None = None,
    birth_longitude: float | None = None,
    birth_latitude: float | None = None,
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
    _validate_core_chart_inputs(
        chart_variant=chart_variant,
        use_true_solar_time=use_true_solar_time,
        birth_clock_basis=birth_clock_basis,
        birth_second=birth_second,
        analysis_datetime=analysis_datetime,
    )
    if chart_variant == "germany":
        if birth_time_unknown or birth_hour is None:
            raise ParameterError(
                "chart_variant='germany' 需要确定的 birth_hour，不支持 birth_time_unknown=True",
                [{"path": "birth_hour", "code": "missing_birth_hour"}],
            )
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
    if birth_time_window is not None or birth_time_unknown:
        partial, exact_hms = _route_core_window(
            chart_variant=chart_variant,
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_longitude=birth_longitude,
            birth_latitude=birth_latitude,
            birth_timezone=birth_timezone,
            birth_utc_offset=birth_utc_offset,
            name=name,
            birth_place=birth_place,
            zodiacal=zodiacal,
            node_mode=node_mode,
            high_latitude_fallback=high_latitude_fallback,
            max_aspects=max_aspects,
            extra_bodies=extra_bodies,
            birth_time_window=birth_time_window,
        )
        if partial is not None:
            return partial
        assert exact_hms is not None
        birth_hour, birth_minute, birth_second = exact_hms
    if birth_hour is None:
        raise ParameterError(
            "缺少出生时辰 birth_hour；如确实未知请显式设置 birth_time_unknown=True",
            [{"path": "birth_hour", "code": "missing_birth_hour"}],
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
    return _finalize_core_chart_result(
        birth_info=birth_info,
        chart_variant=chart_variant,
        apparent_model=apparent_model,
        hsys=hsys,
        zodiacal=zodiacal,
        node_mode=node_mode,
        high_latitude_fallback=high_latitude_fallback,
        max_aspects=max_aspects,
        extra_bodies=extra_bodies,
        birth_time_uncertainty_minutes=birth_time_uncertainty_minutes,
        birth_time_window=birth_time_window,
    )


def calculate_western_specialized_chart(
    *,
    chart_kind: Literal[
        "thirteen_sector", "hellenistic", "hamburg_midpoint", "harmonic"
    ],
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int = 0,
    birth_second: int = 0,
    birth_clock_basis: str = "civil",
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_longitude: float | None = None,
    birth_latitude: float | None = None,
    name: str | None = None,
    birth_place: str | None = None,
    house_system: str | None = None,
    zodiac_type: str | None = None,
    use_true_solar_time: bool = False,
    birth_time_uncertainty_minutes: float | None = None,
    high_latitude_fallback: str = "error",
    dial_degrees: str = "90",
    sensitive_point_query: str | None = None,
    analysis_datetime: datetime | None = None,
    max_higher_factor_contacts: int | None = None,
    max_mixed_pair_contacts: int | None = None,
    harmonic: int = 9,
    orb_limit: float = 2.0,
) -> dict[str, object]:
    """Unified dispatch for thirteen_sector, hellenistic, hamburg_midpoint, and harmonic charts."""
    if chart_kind == "thirteen_sector":
        return calculate_core_chart_analysis(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_hour=birth_hour,
            birth_minute=birth_minute,
            birth_second=birth_second,
            birth_clock_basis=birth_clock_basis,
            birth_timezone=birth_timezone,
            birth_utc_offset=birth_utc_offset,
            birth_longitude=birth_longitude,
            birth_latitude=birth_latitude,
            name=name,
            birth_place=birth_place,
            chart_variant="chart13",
            house_system=house_system,
            zodiac_type=zodiac_type,
            high_latitude_fallback=high_latitude_fallback,
            birth_time_uncertainty_minutes=birth_time_uncertainty_minutes,
        )
    if chart_kind == "hellenistic":
        return calculate_core_chart_analysis(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_hour=birth_hour,
            birth_minute=birth_minute,
            birth_timezone=birth_timezone,
            birth_utc_offset=birth_utc_offset,
            birth_longitude=birth_longitude,
            birth_latitude=birth_latitude,
            name=name,
            birth_place=birth_place,
            chart_variant="hellen_chart",
            house_system=house_system,
            zodiac_type=zodiac_type,
            high_latitude_fallback=high_latitude_fallback,
            use_true_solar_time=use_true_solar_time,
        )
    if chart_kind == "hamburg_midpoint":
        return calculate_germany_chart_analysis(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_hour=birth_hour,
            birth_minute=birth_minute,
            birth_second=birth_second,
            birth_clock_basis=birth_clock_basis,
            birth_timezone=birth_timezone,
            birth_utc_offset=birth_utc_offset,
            birth_longitude=birth_longitude,
            birth_latitude=birth_latitude,
            name=name,
            birth_place=birth_place,
            house_system=house_system,
            zodiac_type=zodiac_type,
            birth_time_uncertainty_minutes=birth_time_uncertainty_minutes,
            analysis_datetime=analysis_datetime,
            high_latitude_fallback=high_latitude_fallback,
            dial_degrees=dial_degrees,
            sensitive_point_query=sensitive_point_query,
            max_higher_factor_contacts=max_higher_factor_contacts,
            max_mixed_pair_contacts=max_mixed_pair_contacts,
        )
    from fatebridge.services.western_lifespan import calculate_harmonic_chart

    harmonic_res = calculate_harmonic_chart(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        name=name,
        birth_place=birth_place,
        house_system=house_system or "placidus",
        zodiac_type=zodiac_type or "tropical",
        high_latitude_fallback=high_latitude_fallback,
        harmonic=harmonic,
        orb_limit=orb_limit,
    )
    harmonic_res["chart_profile"] = {
        "chart_type": f"harmonic_{harmonic}",
        "engine_backend": str(harmonic_res.get("engine") or "swiss_ephemeris"),
        "house_system": house_system or "placidus",
        "zodiac": zodiac_type or "tropical",
    }
    return harmonic_res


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


def _resolve_relative_party(
    payload: dict[str, Any],
    unknown: bool,
    window: object,
    prefix: str,
) -> tuple[list[AstroBirthInfo | GeocentricBirthInfo], bool, dict[str, object] | None]:
    try:
        if unknown:
            probe_pts = ((0, 0, 0), (6, 0, 0), (12, 0, 0), (18, 0, 0), (23, 59, 59))
            samples = [
                info
                for _, info in _resolve_civil_day_birth_samples(
                    birth_year=payload["birth_year"],
                    birth_month=payload["birth_month"],
                    birth_day=payload["birth_day"],
                    birth_longitude=payload.get("birth_longitude"),
                    birth_latitude=payload.get("birth_latitude"),
                    birth_timezone=payload.get("birth_timezone"),
                    birth_utc_offset=payload.get("birth_utc_offset"),
                    name=payload.get("name"),
                    birth_place=payload.get("birth_place"),
                    hm_points=probe_pts,
                    allow_geocentric=True,
                )
            ]
            return samples, True, None
        if isinstance(window, list) and len(window) == 2:
            pts = tuple(
                (h, m, 0)
                for h, m in sample_window_times(
                    str(window[0]), str(window[1]), step_minutes=30
                )
            )
            if len(pts) > 1:
                samples = [
                    info
                    for _, info in _resolve_civil_day_birth_samples(
                        birth_year=payload["birth_year"],
                        birth_month=payload["birth_month"],
                        birth_day=payload["birth_day"],
                        birth_longitude=payload.get("birth_longitude"),
                        birth_latitude=payload.get("birth_latitude"),
                        birth_timezone=payload.get("birth_timezone"),
                        birth_utc_offset=payload.get("birth_utc_offset"),
                        name=payload.get("name"),
                        birth_place=payload.get("birth_place"),
                        hm_points=pts,
                        allow_geocentric=True,
                    )
                ]
                return (
                    samples,
                    True,
                    {"window": list(window), "sample_count": len(samples)},
                )
            resolved_payload = dict(payload)
            resolved_payload["birth_hour"] = pts[0][0]
            resolved_payload["birth_minute"] = pts[0][1]
            resolved_payload["birth_second"] = 0
            if (
                resolved_payload.get("birth_longitude") is None
                or resolved_payload.get("birth_latitude") is None
            ):
                res_loc = resolve_astro_birth_request_inputs(
                    resolved_payload, allow_geocentric=True
                )
                if (
                    res_loc.get("birth_longitude") is None
                    or res_loc.get("birth_latitude") is None
                ):
                    geo_samples = [
                        info
                        for _, info in _resolve_civil_day_birth_samples(
                            birth_year=payload["birth_year"],
                            birth_month=payload["birth_month"],
                            birth_day=payload["birth_day"],
                            birth_longitude=None,
                            birth_latitude=None,
                            birth_timezone=res_loc.get("birth_timezone"),
                            birth_utc_offset=payload.get("birth_utc_offset"),
                            name=payload.get("name"),
                            birth_place=payload.get("birth_place"),
                            hm_points=pts,
                            allow_geocentric=True,
                        )
                    ]
                    return (
                        geo_samples,
                        True,
                        {"window": list(window), "sample_count": len(geo_samples)},
                    )
            return (
                [_build_birth_info(resolved_payload)],
                False,
                {"window": list(window), "sample_count": 1},
            )
        return [_build_birth_info(payload)], False, None
    except ParameterError as exc:
        raise prefix_parameter_error(exc, prefix) from exc
    except LocalClockError as exc:
        raise prefix_local_clock_error(exc, prefix) from exc


def _resolve_composite_tertiary_datetime(
    inner_b: AstroBirthInfo,
    *,
    analysis_datetime: str | None,
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    analysis_hour: int | None,
    analysis_minute: int | None,
    analysis_timezone: str | None,
) -> datetime:
    if analysis_timezone and not analysis_datetime and analysis_year is not None:
        from fatebridge.utils.civil_clock import validate_local_clock
        from fatebridge.utils.timezones import parse_timezone_name

        tz_obj = parse_timezone_name(analysis_timezone)
        resolved_analysis_dt = datetime(
            analysis_year,
            analysis_month or 1,
            analysis_day or 1,
            analysis_hour or 12,
            analysis_minute or 0,
            tzinfo=tz_obj,
        )
        validate_local_clock(resolved_analysis_dt)
        return resolved_analysis_dt
    from fatebridge.core.predictive._common import build_analysis_datetime

    return build_analysis_datetime(
        inner_b,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_datetime=analysis_datetime,
    )


def calculate_relative_chart_analysis(
    *,
    inner_payload: dict[str, Any],
    outer_payload: dict[str, Any],
    relative_mode: str | None = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    davison_variant: str = "uncorrected",
    composite_house_method: str = "mc_latitude",
    high_latitude_fallback: str = "error",
    analysis_datetime: str | None = None,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    analysis_timezone: str | None = None,
    composite_progression_method: Literal[
        "progressed_then_composite", "davison_tertiary"
    ] = "progressed_then_composite",
    tertiary_month_basis: Literal[
        "tropical_month", "sidereal_month", "synodic_month"
    ] = "tropical_month",
    tertiary_house_method: Literal[
        "quotidian_at_progressed_utc", "naibod_in_ra"
    ] = "quotidian_at_progressed_utc",
) -> dict[str, Any]:
    """
    Build synastry/composite payloads for two parties.

    house_system defaults to 'placidus', matching both published request forms.
    """
    resolve_offline_house_code(house_system)
    zodiacal = normalize_offline_zodiac_code(zodiac_type)
    inner_unknown = bool(inner_payload.get("birth_time_unknown", False))
    outer_unknown = bool(outer_payload.get("birth_time_unknown", False))
    inner_samples, inner_multi, inner_win_meta = _resolve_relative_party(
        inner_payload, inner_unknown, inner_payload.get("birth_time_window"), "inner_"
    )
    outer_samples, outer_multi, outer_win_meta = _resolve_relative_party(
        outer_payload, outer_unknown, outer_payload.get("birth_time_window"), "outer_"
    )
    window_meta = {
        k: v
        for k, v in (("inner", inner_win_meta), ("outer", outer_win_meta))
        if v is not None
    }
    if inner_multi or outer_multi:
        res = build_unknown_time_relative_payload(
            inner_samples=inner_samples,
            outer_samples=outer_samples,
            inner_unknown=inner_multi,
            outer_unknown=outer_multi,
            relative_mode=relative_mode,
            hsys=house_system,
            zodiacal=zodiacal,
            davison_variant=davison_variant,
            composite_house_method=composite_house_method,
            high_latitude_fallback=high_latitude_fallback,
        )
        if window_meta:
            res["birth_time_window"] = window_meta
            cov = dict(res.get("coverage") or {})
            if not inner_unknown and not outer_unknown:
                cov["mode"] = "birth_time_window"
            cov["inner_birth_time_window"] = inner_win_meta
            cov["outer_birth_time_window"] = outer_win_meta
            res["coverage"] = cov
        return res
    inner_b = inner_samples[0]
    outer_b = outer_samples[0]
    assert isinstance(inner_b, AstroBirthInfo) and isinstance(outer_b, AstroBirthInfo)
    if relative_mode == "composite_tertiary":
        from fatebridge.core.predictive.composite_tertiary import (
            build_composite_tertiary_payload,
        )

        resolved_analysis_dt = _resolve_composite_tertiary_datetime(
            inner_b,
            analysis_datetime=analysis_datetime,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            analysis_timezone=analysis_timezone,
        )
        return build_composite_tertiary_payload(
            inner_birth=inner_b,
            outer_birth=outer_b,
            analysis_datetime=resolved_analysis_dt,
            hsys=house_system,
            zodiacal=zodiacal,
            davison_variant=davison_variant,
            composite_house_method=composite_house_method,
            composite_progression_method=composite_progression_method,
            tertiary_month_basis=tertiary_month_basis,
            tertiary_house_method=tertiary_house_method,
            high_latitude_fallback=high_latitude_fallback,
        )
    res = build_relative_payload(
        inner_birth=inner_b,
        outer_birth=outer_b,
        relative_mode=relative_mode,
        hsys=house_system,
        zodiacal=zodiacal,
        davison_variant=davison_variant,
        composite_house_method=composite_house_method,
        high_latitude_fallback=high_latitude_fallback,
    )
    if window_meta:
        res["status"] = "complete"
        res["birth_time_window"] = window_meta
        res["coverage"] = {
            "mode": "birth_time_window",
            "inner_birth_time_window": inner_win_meta,
            "outer_birth_time_window": outer_win_meta,
        }
    return res
