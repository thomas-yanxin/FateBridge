"""Pure astronomical sky calendar event scanner (ingresses, stations, lunations, eclipses, mundane aspects)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Literal

import astronomy

from fatebridge.core.astro.astrology_tables import SIGN_LABELS_ZH, SIGNS
from fatebridge.core.astro.ephemeris import astro_scan_ephemeris_scope
from fatebridge.core.astro.profiles import summarize_observed_models
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.predictive.transit import (
    _SCAN_STEP_DAYS,
    _bisect_station,
    _bisect_target_crossing,
    _body_lon_speed_tt,
    _brent_root,
    _format_tt_utc,
)
from fatebridge.core.solar_model_policy import is_downgraded_ephemeris_model
from fatebridge.utils.civil_clock import local_interval_preimages
from fatebridge.utils.civil_time import NominalClockLabel, ZonedCalendar, utc_calendar
from fatebridge.utils.timezones import parse_timezone_name

SkyEventType = Literal["ingress", "station", "lunation", "eclipse", "mundane_aspect"]

ALL_SKY_EVENT_TYPES: tuple[SkyEventType, ...] = (
    "ingress",
    "station",
    "lunation",
    "eclipse",
    "mundane_aspect",
)

ALL_SKY_BODIES: tuple[str, ...] = (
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

MAX_SKY_CALENDAR_SPAN_DAYS = 366
DEFAULT_SKY_CALENDAR_DAYS = 30

_LUNATION_MAP: dict[int, tuple[str, str]] = {
    0: ("new_moon", "新月"),
    1: ("first_quarter", "上弦月"),
    2: ("full_moon", "满月"),
    3: ("last_quarter", "下弦月"),
}

_MUNDANE_TARGETS: tuple[tuple[int, str, str], ...] = (
    (0, "conjunction", "合"),
    (60, "sextile", "六合"),
    (90, "square", "刑"),
    (120, "trine", "拱"),
    (180, "opposition", "冲"),
    (240, "trine", "拱"),
    (270, "square", "刑"),
    (300, "sextile", "六合"),
)

_ECLIPSE_KIND_MAP: dict[str, tuple[str, str]] = {
    "Total": ("total", "全食"),
    "Annular": ("annular", "环食"),
    "Partial": ("partial", "偏食"),
    "Penumbral": ("penumbral", "半影食"),
}


def _sign_fields(longitude: float) -> tuple[str, str, float]:
    norm = longitude % 360.0
    idx = int(norm // 30.0) % 12
    sign = SIGNS[idx]
    return sign, SIGN_LABELS_ZH[sign], round(norm, 4)


def _format_local_from_utc(at_utc_iso: str, tz_name: str) -> str:
    dt_utc = datetime.fromisoformat(at_utc_iso.replace("Z", "+00:00"))
    return (
        ZonedCalendar(utc_calendar(dt_utc), parse_timezone_name(tz_name))
        .require_datetime()
        .replace(microsecond=0)
        .isoformat()
    )


def _window_utc_bounds(
    start_date: str, end_date: str, tz_name: str
) -> tuple[datetime, datetime, float, float]:
    zone = parse_timezone_name(tz_name)
    start_d = datetime.strptime(start_date, "%Y-%m-%d")
    end_d = datetime.strptime(end_date, "%Y-%m-%d")
    start_wall = datetime(start_d.year, start_d.month, start_d.day, 0, 0, 0)
    end_excl_wall = NominalClockLabel.from_local_datetime(
        datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59)
    ).shifted(timedelta(seconds=1))
    start_intervals = local_interval_preimages(start_wall, end_excl_wall, zone)
    if not start_intervals:
        raise ValueError("日期窗口在目标时区下没有可解析的民用时刻")
    start_utc = start_intervals[0][0].as_datetime()
    end_utc = start_intervals[-1][1].as_datetime()
    if start_utc is None or end_utc is None:
        raise ValueError("日期窗口超出 Python datetime 范围")
    start_tt = ephemeris_time(start_utc).jd_tt
    end_tt = ephemeris_time(end_utc).jd_tt
    if start_tt is None or end_tt is None:
        raise ValueError("无法解析日期窗口的力学时 TT")
    return start_utc, end_utc, float(start_tt), float(end_tt)


def _make_astro_time(dt_utc: datetime) -> astronomy.Time:
    return astronomy.Time.Make(
        dt_utc.year,
        dt_utc.month,
        dt_utc.day,
        dt_utc.hour,
        dt_utc.minute,
        dt_utc.second + dt_utc.microsecond / 1_000_000.0,
    )


def _astro_time_to_utc(astro_time: astronomy.Time) -> datetime:
    naive = astro_time.Utc()
    return naive.replace(tzinfo=timezone.utc)


def _scan_ingresses(
    body: str,
    jd_start: float,
    jd_end: float,
    *,
    sidereal: bool,
    tz_name: str,
    observed_models: set[str],
) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    step = _SCAN_STEP_DAYS[body]
    t = jd_start
    prev_lon, prev_spd = _body_lon_speed_tt(
        body, t, sidereal=sidereal, observed_models=observed_models
    )
    prev_sign_idx = int(prev_lon // 30.0) % 12
    while t < jd_end:
        t_next = min(t + step, jd_end)
        next_lon, next_spd = _body_lon_speed_tt(
            body, t_next, sidereal=sidereal, observed_models=observed_models
        )
        next_sign_idx = int(next_lon // 30.0) % 12
        if next_sign_idx != prev_sign_idx:
            # Handle wrap-around cleanly (Pisces 11 <-> Aries 0).
            diff = math.remainder(next_lon - prev_lon, 360.0)
            if diff >= 0.0:
                target_idx = (prev_sign_idx + 1) % 12
                boundary_lon = float(target_idx * 30)
            else:
                target_idx = (prev_sign_idx - 1) % 12
                boundary_lon = float(prev_sign_idx * 30) % 360.0
            exact_tt = _bisect_target_crossing(
                body,
                boundary_lon,
                t,
                t_next,
                sidereal=sidereal,
                observed_models=observed_models,
            )
            exact_lon, exact_spd = _body_lon_speed_tt(
                body, exact_tt, sidereal=sidereal, observed_models=observed_models
            )
            at_utc = _format_tt_utc(exact_tt)
            from_sign = SIGNS[prev_sign_idx]
            to_sign = SIGNS[target_idx]
            events.append(
                {
                    "event_type": "ingress",
                    "at_utc": at_utc,
                    "at_local": _format_local_from_utc(at_utc, tz_name),
                    "body": body,
                    "from_sign": from_sign,
                    "to_sign": to_sign,
                    "sign_zh": SIGN_LABELS_ZH[to_sign],
                    **({"retrograde": True} if exact_spd < 0.0 else {}),
                }
            )
        t, prev_lon, prev_spd, prev_sign_idx = (
            t_next,
            next_lon,
            next_spd,
            next_sign_idx,
        )
    return events


def _scan_stations(
    body: str,
    jd_start: float,
    jd_end: float,
    *,
    sidereal: bool,
    tz_name: str,
    observed_models: set[str],
) -> list[dict[str, object]]:
    if body in {"sun", "moon"}:
        return []
    events: list[dict[str, object]] = []
    step = _SCAN_STEP_DAYS[body]
    t = jd_start
    _, prev_spd = _body_lon_speed_tt(
        body, t, sidereal=sidereal, observed_models=observed_models
    )
    while t < jd_end:
        t_next = min(t + step, jd_end)
        _, next_spd = _body_lon_speed_tt(
            body, t_next, sidereal=sidereal, observed_models=observed_models
        )
        if prev_spd != 0.0 and (prev_spd > 0.0) != (next_spd > 0.0):
            exact_tt = _bisect_station(
                body,
                t,
                t_next,
                sidereal=sidereal,
                observed_models=observed_models,
            )
            exact_lon, _ = _body_lon_speed_tt(
                body, exact_tt, sidereal=sidereal, observed_models=observed_models
            )
            sign, sign_zh, lon_r = _sign_fields(exact_lon)
            at_utc = _format_tt_utc(exact_tt)
            station_type = "station_retrograde" if prev_spd > 0.0 else "station_direct"
            events.append(
                {
                    "event_type": "station",
                    "at_utc": at_utc,
                    "at_local": _format_local_from_utc(at_utc, tz_name),
                    "body": body,
                    "station_type": station_type,
                    "sign": sign,
                    "sign_zh": sign_zh,
                    "longitude": lon_r,
                }
            )
        t, prev_spd = t_next, next_spd
    return events


def _refine_lunation_tt(
    seed_utc: datetime,
    target_angle: float,
    observed_models: set[str],
) -> datetime:
    """Refine astronomy-engine lunation seed using Swiss Ephemeris apparent elongation."""
    seed_tt = ephemeris_time(seed_utc).jd_tt
    if seed_tt is None:
        return seed_utc
    bracket_days = 10.0 / 1440.0  # +/- 10 minutes
    lo = float(seed_tt) - bracket_days
    hi = float(seed_tt) + bracket_days

    def diff(jd: float) -> float:
        sun_lon, _ = _body_lon_speed_tt(
            "sun", jd, sidereal=False, observed_models=observed_models
        )
        moon_lon, _ = _body_lon_speed_tt(
            "moon", jd, sidereal=False, observed_models=observed_models
        )
        return math.remainder((moon_lon - sun_lon) - target_angle, 360.0)

    f_lo = diff(lo)
    f_hi = diff(hi)
    if f_lo * f_hi > 0:
        return seed_utc
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if (hi - lo) * 86400.0 < 0.05:
            break
        f_mid = diff(mid)
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    refined_tt = 0.5 * (lo + hi)
    return seed_utc + timedelta(days=refined_tt - float(seed_tt))


def _scan_lunations(
    start_utc: datetime,
    end_utc: datetime,
    *,
    sidereal: bool,
    tz_name: str,
    observed_models: set[str],
) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    mq = astronomy.SearchMoonQuarter(_make_astro_time(start_utc))
    for _ in range(80):
        seed_utc = _astro_time_to_utc(mq.time)
        quarter = int(mq.quarter)
        peak_utc = _refine_lunation_tt(seed_utc, quarter * 90.0, observed_models)
        if peak_utc >= end_utc:
            break
        if peak_utc >= start_utc:
            phase_slug, phase_zh = _LUNATION_MAP[quarter]
            peak_tt = ephemeris_time(peak_utc).jd_tt
            assert peak_tt is not None
            moon_lon, _ = _body_lon_speed_tt(
                "moon",
                float(peak_tt),
                sidereal=sidereal,
                observed_models=observed_models,
            )
            sign, sign_zh, lon_r = _sign_fields(moon_lon)
            at_utc = (
                (peak_utc + timedelta(microseconds=500_000))
                .replace(microsecond=0)
                .strftime("%Y-%m-%dT%H:%M:%SZ")
            )
            events.append(
                {
                    "event_type": "lunation",
                    "at_utc": at_utc,
                    "at_local": _format_local_from_utc(at_utc, tz_name),
                    "body": "moon",
                    "phase": phase_slug,
                    "phase_zh": phase_zh,
                    "sign": sign,
                    "sign_zh": sign_zh,
                    "longitude": lon_r,
                }
            )
        mq = astronomy.NextMoonQuarter(mq)
    return events


def _scan_eclipses(
    start_utc: datetime,
    end_utc: datetime,
    *,
    sidereal: bool,
    tz_name: str,
    observed_models: set[str],
) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    search_start_utc = start_utc - timedelta(days=1)
    se = astronomy.SearchGlobalSolarEclipse(_make_astro_time(search_start_utc))
    for _ in range(12):
        peak_utc = _astro_time_to_utc(se.peak)
        if peak_utc >= end_utc:
            break
        if peak_utc >= start_utc:
            peak_tt = ephemeris_time(peak_utc).jd_tt
            assert peak_tt is not None
            sun_lon, _ = _body_lon_speed_tt(
                "sun",
                float(peak_tt),
                sidereal=sidereal,
                observed_models=observed_models,
            )
            sign, sign_zh, lon_r = _sign_fields(sun_lon)
            kind_slug, kind_zh = _ECLIPSE_KIND_MAP.get(
                se.kind.name, (se.kind.name.lower(), se.kind.name)
            )
            at_utc = peak_utc.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
            events.append(
                {
                    "event_type": "eclipse",
                    "at_utc": at_utc,
                    "at_local": _format_local_from_utc(at_utc, tz_name),
                    "eclipse_body": "solar",
                    "eclipse_kind": kind_slug,
                    "eclipse_kind_zh": f"日{kind_zh}",
                    "obscuration": (
                        round(float(se.obscuration), 4)
                        if se.obscuration is not None
                        else None
                    ),
                    "sign": sign,
                    "sign_zh": sign_zh,
                    "longitude": lon_r,
                }
            )
        se = astronomy.NextGlobalSolarEclipse(se.peak)

    le = astronomy.SearchLunarEclipse(_make_astro_time(search_start_utc))
    for _ in range(12):
        peak_utc = _astro_time_to_utc(le.peak)
        if peak_utc >= end_utc:
            break
        if peak_utc >= start_utc:
            peak_tt = ephemeris_time(peak_utc).jd_tt
            assert peak_tt is not None
            moon_lon, _ = _body_lon_speed_tt(
                "moon",
                float(peak_tt),
                sidereal=sidereal,
                observed_models=observed_models,
            )
            sign, sign_zh, lon_r = _sign_fields(moon_lon)
            kind_slug, kind_zh = _ECLIPSE_KIND_MAP.get(
                le.kind.name, (le.kind.name.lower(), le.kind.name)
            )
            at_utc = peak_utc.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
            events.append(
                {
                    "event_type": "eclipse",
                    "at_utc": at_utc,
                    "at_local": _format_local_from_utc(at_utc, tz_name),
                    "eclipse_body": "lunar",
                    "eclipse_kind": kind_slug,
                    "eclipse_kind_zh": f"月{kind_zh}",
                    "obscuration": (
                        round(float(le.obscuration), 4)
                        if le.obscuration is not None
                        else None
                    ),
                    "sign": sign,
                    "sign_zh": sign_zh,
                    "longitude": lon_r,
                }
            )
        le = astronomy.NextLunarEclipse(le.peak)
    return events


def _scan_mundane_aspects(
    bodies: Sequence[str],
    jd_start: float,
    jd_end: float,
    *,
    sidereal: bool,
    tz_name: str,
    include_lunar_aspects: bool,
    observed_models: set[str],
) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    pair_list: list[tuple[str, str]] = []
    for i, body_a in enumerate(bodies):
        for body_b in bodies[i + 1 :]:
            pair = {body_a, body_b}
            if pair == {"sun", "moon"}:
                # Covered by lunation events (new/quarter/full moon).
                continue
            if "moon" in pair and not include_lunar_aspects:
                continue
            pair_list.append((body_a, body_b))

    for body_a, body_b in pair_list:
        step = min(_SCAN_STEP_DAYS[body_a], _SCAN_STEP_DAYS[body_b])
        t = jd_start
        lon_a0, _ = _body_lon_speed_tt(
            body_a, t, sidereal=sidereal, observed_models=observed_models
        )
        lon_b0, _ = _body_lon_speed_tt(
            body_b, t, sidereal=sidereal, observed_models=observed_models
        )
        while t < jd_end:
            t_next = min(t + step, jd_end)
            lon_a1, _ = _body_lon_speed_tt(
                body_a, t_next, sidereal=sidereal, observed_models=observed_models
            )
            lon_b1, _ = _body_lon_speed_tt(
                body_b, t_next, sidereal=sidereal, observed_models=observed_models
            )
            for target_deg, aspect_slug, aspect_zh in _MUNDANE_TARGETS:
                d0 = math.remainder((lon_a0 - lon_b0) - target_deg, 360.0)
                d1 = math.remainder((lon_a1 - lon_b1) - target_deg, 360.0)
                if d0 != 0.0 and (d0 > 0.0) != (d1 > 0.0) and abs(d1 - d0) < 90.0:

                    def _diff(tt_val: float, target: int = target_deg) -> float:
                        la, _ = _body_lon_speed_tt(
                            body_a,
                            tt_val,
                            sidereal=sidereal,
                            observed_models=observed_models,
                        )
                        lb, _ = _body_lon_speed_tt(
                            body_b,
                            tt_val,
                            sidereal=sidereal,
                            observed_models=observed_models,
                        )
                        return math.remainder((la - lb) - target, 360.0)

                    exact_tt = _brent_root(_diff, t, t_next)
                    ea, sa = _body_lon_speed_tt(
                        body_a,
                        exact_tt,
                        sidereal=sidereal,
                        observed_models=observed_models,
                    )
                    eb, sb = _body_lon_speed_tt(
                        body_b,
                        exact_tt,
                        sidereal=sidereal,
                        observed_models=observed_models,
                    )
                    sign_a, _, lon_a_r = _sign_fields(ea)
                    sign_b, _, lon_b_r = _sign_fields(eb)
                    at_utc = _format_tt_utc(exact_tt)
                    events.append(
                        {
                            "event_type": "mundane_aspect",
                            "at_utc": at_utc,
                            "at_local": _format_local_from_utc(at_utc, tz_name),
                            "body_a": body_a,
                            "body_b": body_b,
                            "aspect": aspect_slug,
                            "aspect_zh": aspect_zh,
                            "body_a_longitude": lon_a_r,
                            "body_a_sign": sign_a,
                            "body_b_longitude": lon_b_r,
                            "body_b_sign": sign_b,
                            **({"body_a_retrograde": True} if sa < 0.0 else {}),
                            **({"body_b_retrograde": True} if sb < 0.0 else {}),
                        }
                    )
            t, lon_a0, lon_b0 = t_next, lon_a1, lon_b1
    return events


def build_sky_calendar(
    *,
    start_date: str,
    end_date: str | None = None,
    timezone_name: str = "Asia/Shanghai",
    zodiac_type: Literal["tropical", "sidereal"] = "tropical",
    bodies: Sequence[str] | None = None,
    event_types: Sequence[SkyEventType] | None = None,
    include_lunar_aspects: bool = False,
    max_events: int | None = None,
) -> dict[str, object]:
    """Scan pure astronomical sky events over [start_date, end_date]."""
    start_d = datetime.strptime(start_date, "%Y-%m-%d").date()
    effective_end_date = (
        end_date
        if end_date is not None
        else (start_d + timedelta(days=DEFAULT_SKY_CALENDAR_DAYS - 1)).isoformat()
    )
    selected_bodies = (
        tuple(dict.fromkeys(bodies)) if bodies is not None else ALL_SKY_BODIES
    )
    selected_types = (
        tuple(dict.fromkeys(event_types))
        if event_types is not None
        else ALL_SKY_EVENT_TYPES
    )
    sidereal = zodiac_type == "sidereal"
    start_utc, end_utc, jd_start, jd_end = _window_utc_bounds(
        start_date, effective_end_date, timezone_name
    )

    observed_models: set[str] = set()
    all_events: list[dict[str, object]] = []
    active_retrogrades: list[str] = []

    with astro_scan_ephemeris_scope():
        for body in selected_bodies:
            if body in {"sun", "moon"}:
                continue
            _, spd0 = _body_lon_speed_tt(
                body, jd_start, sidereal=sidereal, observed_models=observed_models
            )
            if spd0 < 0.0:
                active_retrogrades.append(body)

        if "ingress" in selected_types:
            for body in selected_bodies:
                all_events.extend(
                    _scan_ingresses(
                        body,
                        jd_start,
                        jd_end,
                        sidereal=sidereal,
                        tz_name=timezone_name,
                        observed_models=observed_models,
                    )
                )
        if "station" in selected_types:
            for body in selected_bodies:
                all_events.extend(
                    _scan_stations(
                        body,
                        jd_start,
                        jd_end,
                        sidereal=sidereal,
                        tz_name=timezone_name,
                        observed_models=observed_models,
                    )
                )
        if "lunation" in selected_types:
            all_events.extend(
                _scan_lunations(
                    start_utc,
                    end_utc,
                    sidereal=sidereal,
                    tz_name=timezone_name,
                    observed_models=observed_models,
                )
            )
        if "eclipse" in selected_types:
            all_events.extend(
                _scan_eclipses(
                    start_utc,
                    end_utc,
                    sidereal=sidereal,
                    tz_name=timezone_name,
                    observed_models=observed_models,
                )
            )
        if "mundane_aspect" in selected_types:
            all_events.extend(
                _scan_mundane_aspects(
                    selected_bodies,
                    jd_start,
                    jd_end,
                    sidereal=sidereal,
                    tz_name=timezone_name,
                    include_lunar_aspects=include_lunar_aspects,
                    observed_models=observed_models,
                )
            )

    all_events.sort(
        key=lambda ev: (
            str(ev["at_utc"]),
            str(ev["event_type"]),
            str(ev.get("body") or ev.get("eclipse_body") or ev.get("body_a") or ""),
        )
    )
    counts: dict[str, int] = {key: 0 for key in ALL_SKY_EVENT_TYPES}
    for ev in all_events:
        etype = str(ev["event_type"])
        counts[etype] = counts.get(etype, 0) + 1

    total_count = len(all_events)
    truncated = False
    delivered_events = all_events
    if max_events is not None and total_count > max_events:
        delivered_events = all_events[:max_events]
        truncated = True

    primary_model, model_list = summarize_observed_models(observed_models)
    return {
        "analysis_type": "sky_calendar",
        "analysis_context": {
            "start_date": start_date,
            "end_date": effective_end_date,
            "timezone": timezone_name,
            "zodiac_type": zodiac_type,
            "bodies": list(selected_bodies),
            "event_types": list(selected_types),
            "include_lunar_aspects": include_lunar_aspects,
            "mundane_aspect_policy": "sun_moon_excluded_covered_by_lunations",
        },
        "active_retrogrades_at_start": active_retrogrades,
        "event_counts": counts,
        "events_total_count": total_count,
        "events_truncated": truncated,
        "events": delivered_events,
        "calculation_basis": {
            "ephemeris_models": model_list,
            "ephemeris_summary": primary_model,
            "eclipse_and_lunation_engine": "astronomy-engine",
            "downgraded_ephemeris": any(
                is_downgraded_ephemeris_model(m) for m in observed_models
            ),
        },
    }
