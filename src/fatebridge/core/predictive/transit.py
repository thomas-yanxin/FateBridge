"""行星过境（Transits）推运法。"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.ephemeris import _swisseph_planet_state
from fatebridge.core.astro.event_reference import ASC_INDEPENDENT_HOUSES
from fatebridge.core.astro.geometry import (
    is_prograde_house_partition,
    native_lahiri_ayanamsha,
)
from fatebridge.core.astro.house_positions import build_ecliptic_house_projection
from fatebridge.core.astro.native_chart import (
    HOUSE_ATTRIBUTES,
    NativeSubject,
    _house_for_longitude,
)
from fatebridge.core.astro.physical_epoch import PhysicalEpoch
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.astro.western_points import (
    ASPECT_DEGREES,
    TRANSIT_POINT_NAMES,
    collect_aspect_hits,
    swe_body_key,
)
from fatebridge.core.predictive._common import (
    build_subject,
    extract_named_longitudes,
    extract_named_points,
)
from fatebridge.core.time_window import parse_window_bound
from fatebridge.utils.astro_vocab import canonical_body_id
from fatebridge.utils.civil_time import ZonedCalendar, utc_calendar
from fatebridge.utils.house_systems import normalize_zodiac_type
from fatebridge.utils.timezones import format_local_time_or_utc, parse_timezone_name

_SCAN_PLANET_SEQUENCE = (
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
)
_SCAN_STEP_DAYS = {
    "moon": 0.25,
    "sun": 0.5,
    "mercury": 0.5,
    "venus": 0.5,
    "mars": 0.5,
    "jupiter": 1.0,
    "saturn": 1.0,
    "uranus": 1.0,
    "neptune": 1.0,
    "pluto": 1.0,
}


def _body_lon_speed_tt(
    body: str, jd_tt: float, *, sidereal: bool
) -> tuple[float, float]:
    result = _swisseph_planet_state(
        swe_body_key(body), julian_day_tt=jd_tt, include_declination=False
    )
    if result is None:
        raise ValueError(f"Native ephemeris failed for transit scan body {body}")
    state, _ = result
    lon = float(state["longitude"]) % 360.0
    if sidereal:
        lon = (lon - native_lahiri_ayanamsha(julian_day_tt=jd_tt)) % 360.0
    return lon, float(state["longitude_speed"])


def _format_tt_utc(jd_tt: float) -> str:
    epoch = PhysicalEpoch.from_tt(jd_tt)
    if epoch.utc_datetime is not None:
        return epoch.utc_datetime.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    label = epoch.utc_label or ""
    return label.split(".", 1)[0].removesuffix("+00:00") + "Z"


def _bisect_target_crossing(
    body: str,
    target_lon: float,
    t_low: float,
    t_high: float,
    *,
    sidereal: bool,
    iterations: int = 32,
) -> float:
    f_low = math.remainder(
        _body_lon_speed_tt(body, t_low, sidereal=sidereal)[0] - target_lon, 360.0
    )
    if abs(f_low) == 0.0:
        return t_low
    for _ in range(iterations):
        mid = 0.5 * (t_low + t_high)
        f_mid = math.remainder(
            _body_lon_speed_tt(body, mid, sidereal=sidereal)[0] - target_lon, 360.0
        )
        if f_mid == 0.0:
            return mid
        if (f_low < 0.0 and f_mid < 0.0) or (f_low > 0.0 and f_mid > 0.0):
            t_low, f_low = mid, f_mid
        else:
            t_high = mid
    return 0.5 * (t_low + t_high)


def _bisect_orb_boundary(
    body: str,
    target_lon: float,
    orb_limit: float,
    t_in: float,
    t_out: float,
    *,
    sidereal: bool,
    iterations: int = 24,
) -> float:
    for _ in range(iterations):
        mid = 0.5 * (t_in + t_out)
        lon_m, _ = _body_lon_speed_tt(body, mid, sidereal=sidereal)
        if abs(math.remainder(lon_m - target_lon, 360.0)) <= orb_limit:
            t_in = mid
        else:
            t_out = mid
    return 0.5 * (t_in + t_out)


def _bisect_station(
    body: str,
    t_low: float,
    t_high: float,
    *,
    sidereal: bool,
    iterations: int = 24,
) -> float:
    _, s_low = _body_lon_speed_tt(body, t_low, sidereal=sidereal)
    for _ in range(iterations):
        mid = 0.5 * (t_low + t_high)
        _, s_mid = _body_lon_speed_tt(body, mid, sidereal=sidereal)
        if (s_low < 0.0 and s_mid < 0.0) or (s_low > 0.0 and s_mid > 0.0):
            t_low, s_low = mid, s_mid
        else:
            t_high = mid
    return 0.5 * (t_low + t_high)


def _find_orb_entry_exit(
    body: str,
    target_lon: float,
    orb_limit: float,
    ts: list[float],
    res: list[float],
    center_idx: int,
    t_peak: float,
    *,
    sidereal: bool,
) -> tuple[str | None, str | None]:
    entry_at: str | None = None
    exit_at: str | None = None
    if abs(res[center_idx]) <= orb_limit:
        left_idx = center_idx
        while left_idx > 0 and abs(res[left_idx - 1]) <= orb_limit:
            left_idx -= 1
        if left_idx > 0:
            t_entry = _bisect_orb_boundary(
                body,
                target_lon,
                orb_limit,
                ts[left_idx],
                ts[left_idx - 1],
                sidereal=sidereal,
            )
            entry_at = _format_tt_utc(t_entry)
    else:
        t_entry = _bisect_orb_boundary(
            body, target_lon, orb_limit, t_peak, ts[center_idx], sidereal=sidereal
        )
        entry_at = _format_tt_utc(t_entry)

    right_idx = center_idx + 1 if center_idx + 1 < len(ts) else center_idx
    if abs(res[right_idx]) <= orb_limit:
        while right_idx < len(ts) - 1 and abs(res[right_idx + 1]) <= orb_limit:
            right_idx += 1
        if right_idx < len(ts) - 1:
            t_exit = _bisect_orb_boundary(
                body,
                target_lon,
                orb_limit,
                ts[right_idx],
                ts[right_idx + 1],
                sidereal=sidereal,
            )
            exit_at = _format_tt_utc(t_exit)
    else:
        t_exit = _bisect_orb_boundary(
            body, target_lon, orb_limit, t_peak, ts[right_idx], sidereal=sidereal
        )
        exit_at = _format_tt_utc(t_exit)
    return entry_at, exit_at


def _build_transit_range_scan(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    transit_longitude: float,
    transit_latitude: float,
    transit_timezone: str,
    house_system: str,
    zodiac_type: str,
    orb_limit: float,
    max_hits: int | None,
    window_start: str | None,
    window_end: str | None,
    scan_days: int | None = None,
    analysis_datetime: datetime | None = None,
    include_lunar_aspects: bool,
    include_lunar_ingresses: bool = False,
    transit_bodies: Sequence[str] | None,
) -> dict[str, Any]:
    if scan_days is not None:
        if analysis_datetime is None:
            raise ValueError("analysis_datetime is required when scan_days is set")
        ws_cal = utc_calendar(analysis_datetime)
        we_cal = ws_cal.shifted(timedelta(days=scan_days))
        ws_label = ws_cal.isoformat().removesuffix("+00:00") + "Z"
        we_label = we_cal.isoformat().removesuffix("+00:00") + "Z"
        jd_start = ephemeris_time(ws_cal).jd_tt
        jd_end = ephemeris_time(we_cal).jd_tt
    else:
        if window_start is not None and window_end is not None:
            ws_utc = parse_window_bound(window_start, is_end=False)
            we_utc = parse_window_bound(window_end, is_end=True)
        elif window_start is not None:
            ws_utc = parse_window_bound(window_start, is_end=False)
            we_utc = ws_utc + timedelta(days=30) - timedelta(microseconds=1)
        else:
            assert window_end is not None
            we_utc = parse_window_bound(window_end, is_end=True)
            ws_utc = we_utc - timedelta(days=30) + timedelta(microseconds=1)
        ws_label = window_start or ws_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        we_label = window_end or we_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        jd_start = ephemeris_time(utc_calendar(ws_utc)).jd_tt
        jd_end = ephemeris_time(utc_calendar(we_utc)).jd_tt
    if jd_start is None or jd_end is None:
        raise ModuleNotFoundError("Swiss Ephemeris is required for transit range scan")

    sidereal = str(zodiac_type).casefold() == "sidereal"
    body_set = (
        {canonical_body_id(b) for b in transit_bodies}
        if transit_bodies is not None
        else None
    )
    if body_set is not None:
        scan_bodies = [b for b in _SCAN_PLANET_SEQUENCE if b in body_set]
    else:
        scan_bodies = list(_SCAN_PLANET_SEQUENCE)

    aspect_bodies = {
        b
        for b in scan_bodies
        if b != "moon"
        or include_lunar_aspects
        or (body_set is not None and "moon" in body_set)
    }
    ingress_bodies = {
        b
        for b in scan_bodies
        if b != "moon"
        or include_lunar_ingresses
        or (body_set is not None and "moon" in body_set)
    }

    target_longitudes = extract_named_longitudes(natal_subject, TRANSIT_POINT_NAMES)
    houses_resolved = is_ascendant_resolved(natal_subject) or (
        natal_subject.houses_system_identifier in ASC_INDEPENDENT_HOUSES
    )
    natal_cusps: list[float] = []
    is_whole_sign = natal_subject.houses_system_identifier == "W"
    is_prograde = False
    house_projection = None
    if houses_resolved:
        natal_cusps = [
            float(getattr(natal_subject, attr).abs_pos) for attr in HOUSE_ATTRIBUTES
        ]
        is_prograde = is_prograde_house_partition(natal_cusps)
        if not is_prograde:
            basis = natal_subject.calculation_basis
            house_projection = build_ecliptic_house_projection(
                julian_day_ut1=basis["julian_day_ut1"],
                julian_day_tt=basis["julian_day_tt"],
                geographic_latitude=birth_info.latitude,
                geographic_longitude=birth_info.longitude,
                house_code=natal_subject.houses_system_identifier.encode("ascii"),
            )

    def _house_at(lon: float, jd_tt: float) -> int:
        if is_prograde:
            return _house_for_longitude(
                lon,
                natal_cusps[0],
                "whole_sign" if is_whole_sign else "cusps",
                natal_cusps,
            )
        assert house_projection is not None
        trop_lon = (
            (lon + native_lahiri_ayanamsha(julian_day_tt=jd_tt)) % 360.0
            if sidereal
            else lon
        )
        return int(house_projection.position(trop_lon))

    ingresses: list[dict[str, Any]] = []
    aspect_events: list[dict[str, Any]] = []
    grazing_events: list[dict[str, Any]] = []

    span_days = max(jd_end - jd_start, 1e-6)
    for body in scan_bodies:
        if body not in ingress_bodies and body not in aspect_bodies:
            continue
        step = _SCAN_STEP_DAYS[body]
        steps = max(1, int(math.ceil(span_days / step)))
        ts = [jd_start + span_days * i / steps for i in range(steps + 1)]
        states = [_body_lon_speed_tt(body, t, sidereal=sidereal) for t in ts]

        if body in ingress_bodies:
            for i in range(steps):
                lon0, _ = states[i]
                lon1, _ = states[i + 1]
                s0 = int(lon0 // 30.0) % 12
                s1 = int(lon1 // 30.0) % 12
                if s0 != s1:
                    if (s1 - s0) % 12 == 1:
                        boundary = float(s1 * 30.0)
                    elif (s0 - s1) % 12 == 1:
                        boundary = float(s0 * 30.0)
                    else:
                        boundary = float(s1 * 30.0)
                    t_cross = _bisect_target_crossing(
                        body, boundary, ts[i], ts[i + 1], sidereal=sidereal
                    )
                    _, spd_cross = _body_lon_speed_tt(body, t_cross, sidereal=sidereal)
                    ingresses.append(
                        {
                            "kind": "sign",
                            "id": body,
                            "from_sign": SIGNS[s0],
                            "to_sign": SIGNS[s1],
                            "at": _format_tt_utc(t_cross),
                            "retrograde": spd_cross < 0.0,
                        }
                    )

                if houses_resolved:
                    h0 = _house_at(lon0, ts[i])
                    h1 = _house_at(lon1, ts[i + 1])
                    if h0 != h1:
                        if is_prograde and ((h1 - h0) % 12 == 1 or (h0 - h1) % 12 == 1):
                            cusp_idx = (h1 - 1) if (h1 - h0) % 12 == 1 else (h0 - 1)
                            t_cross = _bisect_target_crossing(
                                body,
                                natal_cusps[cusp_idx],
                                ts[i],
                                ts[i + 1],
                                sidereal=sidereal,
                            )
                        else:
                            lo, hi = ts[i], ts[i + 1]
                            for _ in range(32):
                                mid = 0.5 * (lo + hi)
                                if (
                                    _house_at(
                                        _body_lon_speed_tt(
                                            body, mid, sidereal=sidereal
                                        )[0],
                                        mid,
                                    )
                                    == h0
                                ):
                                    lo = mid
                                else:
                                    hi = mid
                            t_cross = 0.5 * (lo + hi)
                        _, spd_cross = _body_lon_speed_tt(
                            body, t_cross, sidereal=sidereal
                        )
                        ingresses.append(
                            {
                                "kind": "house",
                                "id": body,
                                "from_house": h0,
                                "to_house": h1,
                                "at": _format_tt_utc(t_cross),
                                "retrograde": spd_cross < 0.0,
                            }
                        )

        if body not in aspect_bodies:
            continue

        for target_name, target_lon in target_longitudes.items():
            for aspect_key, _, aspect_deg in ASPECT_DEGREES:
                angles = (
                    [(target_lon + aspect_deg) % 360.0]
                    if aspect_deg in (0.0, 180.0)
                    else [
                        (target_lon + aspect_deg) % 360.0,
                        (target_lon - aspect_deg) % 360.0,
                    ]
                )
                for tgt in angles:
                    res = [math.remainder(lon - tgt, 360.0) for lon, _ in states]
                    exact_peaks: list[float] = []
                    for i in range(steps):
                        r0, r1 = res[i], res[i + 1]
                        if abs(r1 - r0) >= 90.0:
                            continue
                        if (r0 == 0.0 and i == 0) or (r0 * r1 < 0.0) or (r1 == 0.0):
                            t_peak = _bisect_target_crossing(
                                body, tgt, ts[i], ts[i + 1], sidereal=sidereal
                            )
                            if any(abs(t_peak - prev) < 1e-5 for prev in exact_peaks):
                                continue
                            exact_peaks.append(t_peak)
                            _, spd_p = _body_lon_speed_tt(
                                body, t_peak, sidereal=sidereal
                            )
                            entry_at, exit_at = _find_orb_entry_exit(
                                body,
                                tgt,
                                orb_limit,
                                ts,
                                res,
                                i,
                                t_peak,
                                sidereal=sidereal,
                            )
                            ev: dict[str, Any] = {
                                "source": body,
                                "target": target_name,
                                "aspect": aspect_key,
                                "orb": 0.0,
                                "is_exact": True,
                                "retrograde": spd_p < 0.0,
                                "peak_at": _format_tt_utc(t_peak),
                            }
                            if entry_at is not None:
                                ev["entry_at"] = entry_at
                            if exit_at is not None:
                                ev["exit_at"] = exit_at
                            aspect_events.append(ev)

                    for i in range(steps):
                        spd0, spd1 = states[i][1], states[i + 1][1]
                        if (
                            spd0 * spd1 <= 0.0
                            and min(abs(res[i]), abs(res[i + 1])) <= orb_limit + 1.0
                        ):
                            t_stat = _bisect_station(
                                body, ts[i], ts[i + 1], sidereal=sidereal
                            )
                            if any(
                                abs(t_stat - prev) < 1.0
                                or (
                                    min(ts[min(i, len(ts) - 1)], prev)
                                    <= max(ts[min(i, len(ts) - 1)], prev)
                                    and all(
                                        abs(res[k]) <= orb_limit
                                        for k in range(len(ts))
                                        if min(t_stat, prev)
                                        <= ts[k]
                                        <= max(t_stat, prev)
                                    )
                                )
                                for prev in exact_peaks
                            ):
                                continue
                            lon_stat, _ = _body_lon_speed_tt(
                                body, t_stat, sidereal=sidereal
                            )
                            orb_stat = abs(math.remainder(lon_stat - tgt, 360.0))
                            if orb_stat <= orb_limit:
                                entry_at, exit_at = _find_orb_entry_exit(
                                    body,
                                    tgt,
                                    orb_limit,
                                    ts,
                                    res,
                                    i,
                                    t_stat,
                                    sidereal=sidereal,
                                )
                                ev = {
                                    "source": body,
                                    "target": target_name,
                                    "aspect": aspect_key,
                                    "orb": round(orb_stat, 4),
                                    "is_exact": orb_stat <= 0.01,
                                    "retrograde": spd1 < 0.0,
                                    "peak_at": _format_tt_utc(t_stat),
                                }
                                if entry_at is not None:
                                    ev["entry_at"] = entry_at
                                if exit_at is not None:
                                    ev["exit_at"] = exit_at
                                if orb_stat <= 0.05:
                                    aspect_events.append(ev)
                                else:
                                    grazing_events.append(ev)

    ingresses.sort(key=lambda item: item["at"])
    aspect_events.sort(key=lambda item: item["peak_at"])
    grazing_events.sort(key=lambda item: item["peak_at"])
    selected_events = (
        aspect_events[:max_hits] if max_hits is not None else aspect_events
    )
    basis_src = natal_subject.calculation_basis
    payload: dict[str, Any] = {
        "calculation_basis": {
            "engine_backend": basis_src.get("engine_backend", "fatebridge-offline"),
            "ephemeris_model": basis_src.get("ephemeris_model", "swisseph"),
            "time_scale": "TT",
            "zodiac_type": str(normalize_zodiac_type(zodiac_type)),
        },
        "window_start": ws_label,
        "window_end": we_label,
        "location": {
            "longitude": transit_longitude,
            "latitude": transit_latitude,
            "timezone": transit_timezone,
        },
        "orb_limit": orb_limit,
        "lunar_ingresses_included": "moon" in ingress_bodies,
        "lunar_aspects_included": "moon" in aspect_bodies,
        "ingresses": ingresses,
        "ingresses_total_count": len(ingresses),
        "aspect_events": selected_events,
        "aspect_events_total_count": len(aspect_events),
    }
    if scan_days is not None:
        payload["scan_days"] = scan_days
    if max_hits is not None and len(aspect_events) > max_hits:
        payload["aspect_events_truncated"] = True
    if grazing_events:
        payload["grazing_events"] = grazing_events
    return payload


def build_transit_analysis(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    analysis_longitude: float,
    analysis_latitude: float,
    analysis_timezone: str,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    transit_subject: NativeSubject | None = None,
    include_natal_reference: bool = True,
    scan_days: int | None = None,
    high_latitude_fallback: str = "error",
    window_start: str | None = None,
    window_end: str | None = None,
    include_lunar_aspects: bool = False,
    include_lunar_ingresses: bool = False,
    transit_bodies: Sequence[str] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if scan_days is not None or window_start is not None or window_end is not None:
        return (
            _build_transit_range_scan(
                birth_info,
                natal_subject,
                transit_longitude=analysis_longitude,
                transit_latitude=analysis_latitude,
                transit_timezone=analysis_timezone,
                house_system=house_system,
                zodiac_type=zodiac_type,
                orb_limit=orb_limit,
                max_hits=max_hits,
                window_start=window_start,
                window_end=window_end,
                scan_days=scan_days,
                analysis_datetime=analysis_datetime,
                include_lunar_aspects=include_lunar_aspects,
                include_lunar_ingresses=include_lunar_ingresses,
                transit_bodies=transit_bodies,
            ),
            [],
        )
    transit_zone = parse_timezone_name(analysis_timezone)
    analysis_utc = utc_calendar(analysis_datetime)
    analysis_local = ZonedCalendar(analysis_utc, transit_zone).require_datetime()
    subject = transit_subject or build_subject(
        name=f"{birth_info.name}-transit",
        local_datetime=analysis_local,
        longitude=analysis_longitude,
        latitude=analysis_latitude,
        timezone_name=analysis_timezone,
        house_system=house_system,
        zodiac_type=zodiac_type,
        high_latitude_fallback=high_latitude_fallback,
    )
    transit_reference = extract_named_points(subject, TRANSIT_POINT_NAMES)
    source_names: list[str] = (
        [
            canonical_body_id(name)
            for name in transit_bodies
            if canonical_body_id(name) in TRANSIT_POINT_NAMES
        ]
        if transit_bodies is not None
        else TRANSIT_POINT_NAMES
    )
    source_longitudes = extract_named_longitudes(subject, source_names)
    target_longitudes = extract_named_longitudes(natal_subject, TRANSIT_POINT_NAMES)
    hits = collect_aspect_hits(
        source_longitudes=source_longitudes,
        target_longitudes=target_longitudes,
        orb_limit=orb_limit,
    )
    house_counter = Counter(
        point["house"]
        for key, point in transit_reference.items()
        if key not in {"ascendant", "midheaven"} and point.get("house") is not None
    )
    house_emphasis = [
        {
            "house": house,
            "house_label": f"第{house}宫",
            "count": count,
        }
        for house, count in sorted(
            house_counter.items(), key=lambda item: (-item[1], item[0])
        )
    ]
    exact_orb_limit = min(orb_limit, 0.3)
    all_exact_hits = [hit for hit in hits if hit["orb"] <= exact_orb_limit]
    selected_hits = hits[:max_hits] if max_hits is not None else hits
    selected_exact_hits = (
        all_exact_hits[:max_hits] if max_hits is not None else all_exact_hits
    )
    payload: dict[str, Any] = {
        "calculation_basis": subject.calculation_basis,
        "analysis_datetime": format_local_time_or_utc(analysis_local),
        "location": {
            "longitude": analysis_longitude,
            "latitude": analysis_latitude,
            "timezone": analysis_timezone,
        },
        "orb_limit": orb_limit,
        "exact_orb_limit": exact_orb_limit,
        "sun": transit_reference["sun"],
        "moon": transit_reference["moon"],
        "ascendant": transit_reference["ascendant"],
        "midheaven": transit_reference["midheaven"],
        "transit_reference": transit_reference,
        "house_emphasis": house_emphasis,
        "aspects": selected_hits,
        "aspects_total_count": len(hits),
        "exact_aspects": selected_exact_hits,
        "exact_aspects_total_count": len(all_exact_hits),
    }
    if max_hits is not None and len(hits) > max_hits:
        payload["aspects_truncated"] = True
    if include_natal_reference:
        payload["natal_reference"] = extract_named_points(
            natal_subject, TRANSIT_POINT_NAMES
        )
    return payload, hits


def build_transit_payload(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    analysis_longitude: float,
    analysis_latitude: float,
    analysis_timezone: str,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    transit_subject: NativeSubject | None = None,
    include_natal_reference: bool = True,
    scan_days: int | None = None,
    high_latitude_fallback: str = "error",
    window_start: str | None = None,
    window_end: str | None = None,
    include_lunar_aspects: bool = False,
    include_lunar_ingresses: bool = False,
    transit_bodies: Sequence[str] | None = None,
) -> dict[str, Any]:
    payload, _ = build_transit_analysis(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        analysis_longitude=analysis_longitude,
        analysis_latitude=analysis_latitude,
        analysis_timezone=analysis_timezone,
        house_system=house_system,
        zodiac_type=zodiac_type,
        orb_limit=orb_limit,
        max_hits=max_hits,
        transit_subject=transit_subject,
        include_natal_reference=include_natal_reference,
        scan_days=scan_days,
        high_latitude_fallback=high_latitude_fallback,
        window_start=window_start,
        window_end=window_end,
        include_lunar_aspects=include_lunar_aspects,
        include_lunar_ingresses=include_lunar_ingresses,
        transit_bodies=transit_bodies,
    )
    return payload
