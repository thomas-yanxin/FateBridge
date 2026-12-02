"""Standard Western Predictive Solar Arc Directions (distinct from core/astro/solar_arc.py)."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.ephemeris import _swisseph_planet_state
from fatebridge.core.astro.geometry import longitude_float, native_lahiri_ayanamsha
from fatebridge.core.astro.native_chart import NativeSubject
from fatebridge.core.astro.profiles import summarize_observed_models
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.astro.western_points import (
    ASPECT_DEGREES,
    TRANSIT_POINT_NAMES,
    collect_aspect_hits,
    longitude_to_point_dict,
    planet_label,
    point_absolute_position,
    source_arc_positions,
    swe_body_key,
)
from fatebridge.core.predictive._common import extract_named_longitudes
from fatebridge.core.predictive.progressions import (
    ProgressionCalculationOptions,
    calculate_secondary_progression_clock,
)
from fatebridge.core.time_window import parse_window_bound


def _unresolved_ascendant_point() -> dict[str, Any]:
    return {
        "id": "ascendant",
        "label_zh": "上升点",
        "sign": None,
        "sign_zh": None,
        "degree_in_sign": None,
        "longitude": None,
        "status": "underdetermined_ascendant",
    }


def _solar_arc_at(
    birth_info: AstroBirthInfo,
    natal_sun_lon: float,
    moment_utc: datetime,
    *,
    sidereal: bool,
    observed_models: set[str] | None = None,
) -> float:
    prog_utc, _ = calculate_secondary_progression_clock(
        birth_info, analysis_datetime=moment_utc
    )
    jd_prog = ephemeris_time(prog_utc).jd_tt
    if jd_prog is None:
        raise ModuleNotFoundError("Swiss Ephemeris is required for solar arc scan")
    state_res = _swisseph_planet_state(
        swe_body_key("sun"), julian_day_tt=jd_prog, include_declination=False
    )
    if state_res is None:
        raise ValueError("Solar arc ephemeris failed for progressed Sun")
    if observed_models is not None and state_res[1]:
        observed_models.add(state_res[1])
    prog_sun = float(state_res[0]["longitude"]) % 360.0
    if sidereal:
        prog_sun = (prog_sun - native_lahiri_ayanamsha(julian_day_tt=jd_prog)) % 360.0
    return (prog_sun - natal_sun_lon) % 360.0


def _scan_solar_arc_events(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    natal_longitudes: dict[str, float],
    window_start: str | None,
    window_end: str | None,
    max_hits: int | None,
    observed_models: set[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    if window_start is not None and window_end is not None:
        ws_utc = parse_window_bound(window_start, is_end=False)
        we_utc = parse_window_bound(window_end, is_end=True)
    elif window_start is not None:
        ws_utc = parse_window_bound(window_start, is_end=False)
        we_utc = ws_utc + timedelta(days=5 * 365)
    else:
        assert window_end is not None
        we_utc = parse_window_bound(window_end, is_end=True)
        ws_utc = we_utc - timedelta(days=5 * 365)

    birth_dt = birth_info.utc_calendar.as_datetime()
    if birth_dt is not None:
        if we_utc < birth_dt:
            return [], 0
        if ws_utc < birth_dt:
            ws_utc = birth_dt

    sidereal = str(natal_subject.zodiac_type).casefold() == "sidereal"
    natal_sun_lon = point_absolute_position(natal_subject, "sun")
    total_seconds = max((we_utc - ws_utc).total_seconds(), 1.0)
    steps = min(80, max(1, int(math.ceil((total_seconds / 86400.0) / 90.0))))
    ts = [
        ws_utc + timedelta(seconds=total_seconds * i / steps) for i in range(steps + 1)
    ]
    arcs = [
        _solar_arc_at(
            birth_info,
            natal_sun_lon,
            t,
            sidereal=sidereal,
            observed_models=observed_models,
        )
        for t in ts
    ]

    events: list[dict[str, Any]] = []
    for source_name, source_lon in natal_longitudes.items():
        for target_name, target_lon in natal_longitudes.items():
            for aspect_key, aspect_label_text, aspect_deg in ASPECT_DEGREES:
                if source_name == target_name and aspect_deg == 0.0:
                    continue
                angles = (
                    [(target_lon + aspect_deg) % 360.0]
                    if aspect_deg in (0.0, 180.0)
                    else [
                        (target_lon + aspect_deg) % 360.0,
                        (target_lon - aspect_deg) % 360.0,
                    ]
                )
                for tgt in angles:
                    res = [
                        math.remainder((source_lon + arc) - tgt, 360.0) for arc in arcs
                    ]
                    for i in range(steps):
                        r0, r1 = res[i], res[i + 1]
                        if abs(r1 - r0) >= 90.0:
                            continue
                        if (r0 == 0.0 and i == 0) or (r0 * r1 < 0.0) or (r1 == 0.0):
                            lo, hi = ts[i], ts[i + 1]
                            f_lo = r0
                            for _ in range(24):
                                mid = lo + (hi - lo) / 2
                                arc_m = _solar_arc_at(
                                    birth_info, natal_sun_lon, mid, sidereal=sidereal
                                )
                                f_mid = math.remainder(
                                    (source_lon + arc_m) - tgt, 360.0
                                )
                                if f_mid == 0.0:
                                    lo = hi = mid
                                    break
                                if (f_lo < 0.0 and f_mid < 0.0) or (
                                    f_lo > 0.0 and f_mid > 0.0
                                ):
                                    lo, f_lo = mid, f_mid
                                else:
                                    hi = mid
                            t_peak = lo + (hi - lo) / 2
                            arc_p = _solar_arc_at(
                                birth_info, natal_sun_lon, t_peak, sidereal=sidereal
                            )
                            events.append(
                                {
                                    "source": source_name,
                                    "source_label": planet_label(source_name),
                                    "target": target_name,
                                    "target_label": planet_label(target_name),
                                    "aspect": aspect_key,
                                    "aspect_label": aspect_label_text,
                                    "orb": 0.0,
                                    "arc_degrees": round(arc_p, 4),
                                    "peak_at": t_peak.replace(microsecond=0).strftime(
                                        "%Y-%m-%dT%H:%M:%SZ"
                                    ),
                                }
                            )
    events.sort(key=lambda item: item["peak_at"])
    total = len(events)
    selected = events[:max_hits] if max_hits is not None else events
    return selected, total


def build_solar_arc_payload(
    natal_subject: NativeSubject,
    progressed_subject: NativeSubject,
    *,
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    progression_options: ProgressionCalculationOptions | None = None,
    birth_info: AstroBirthInfo | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    natal_longitudes = extract_named_longitudes(natal_subject, TRANSIT_POINT_NAMES)
    arc_degrees, directed_points = source_arc_positions(
        natal_longitudes,
        point_absolute_position(natal_subject, "sun"),
        point_absolute_position(progressed_subject, "sun"),
    )
    hits = collect_aspect_hits(
        source_longitudes=directed_points,
        target_longitudes=natal_longitudes,
        orb_limit=orb_limit,
    )
    if abs(math.remainder(float(arc_degrees), 360.0)) <= 0.05:
        hits = [
            h
            for h in hits
            if not (h["source"] == h["target"] and h["aspect"] == "conjunction")
        ]
    hits_total_count = len(hits)
    selected_hits = hits[:max_hits] if max_hits is not None else hits
    positions = {
        name: longitude_to_point_dict(name, longitude_float(deg))
        for name, deg in directed_points.items()
    }
    calculation_options: dict[str, object] = {
        "arc_method": "true_progressed_Sun_ecliptic_longitude",
        "angle_method": "rigid_natal_longitude_rotation",
    }
    if progression_options is not None:
        calculation_options["progression"] = progression_options
    payload: dict[str, Any] = {
        "calculation_options": calculation_options,
        "arc_degrees": round(float(arc_degrees), 4),
        "sun": positions["sun"],
        "moon": positions["moon"],
        "ascendant": (
            positions["ascendant"]
            if "ascendant" in positions
            else _unresolved_ascendant_point()
        ),
        "midheaven": positions["midheaven"],
        "positions": positions,
        "aspects": selected_hits,
        "aspects_total_count": hits_total_count,
    }
    if len(selected_hits) < hits_total_count:
        payload["aspects_truncated"] = True
    natal_basis = dict(natal_subject.calculation_basis)
    prog_basis = dict(progressed_subject.calculation_basis)
    observed_solar_models: set[str] = set()
    all_models: set[str] = set()
    for basis in (natal_basis, prog_basis):
        basis_model = basis.get("ephemeris_model")
        if isinstance(basis_model, str) and basis_model:
            all_models.add(basis_model)
        basis_models = basis.get("ephemeris_models")
        if isinstance(basis_models, (list, tuple, set)):
            all_models.update(m for m in basis_models if isinstance(m, str) and m)
    if (window_start is not None or window_end is not None) and birth_info is not None:
        aspect_events, aspect_events_total = _scan_solar_arc_events(
            birth_info,
            natal_subject,
            natal_longitudes=natal_longitudes,
            window_start=window_start,
            window_end=window_end,
            max_hits=max_hits,
            observed_models=observed_solar_models,
        )
        payload["aspect_events"] = aspect_events
        payload["aspect_events_total_count"] = aspect_events_total
        if len(aspect_events) < aspect_events_total:
            payload["aspect_events_truncated"] = True
        if window_start is not None:
            payload["window_start"] = window_start
        if window_end is not None:
            payload["window_end"] = window_end
    all_models.update(observed_solar_models)
    summary_model, sorted_models = summarize_observed_models(all_models)
    _, sorted_solar_models = summarize_observed_models(observed_solar_models)
    if sorted_solar_models:
        payload["solar_ephemeris_models"] = sorted_solar_models
    if summary_model is not None or sorted_models:
        payload["calculation_basis"] = {
            **natal_basis,
            "ephemeris_model": summary_model or natal_basis.get("ephemeris_model"),
            "ephemeris_models": sorted_models,
        }
    return payload
