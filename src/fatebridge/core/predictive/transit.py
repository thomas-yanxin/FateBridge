"""行星过境（Transits）推运法。"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any, NamedTuple

from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.core.astro.birth import AstroBirthInfo, GeocentricBirthInfo
from fatebridge.core.astro.ephemeris import (
    _swisseph_planet_lon_speed_tt,
    astro_scan_ephemeris_scope,
)
from fatebridge.core.astro.geometry import (
    is_prograde_house_partition,
    native_lahiri_ayanamsha,
)
from fatebridge.core.astro.native_chart import (
    HOUSE_ATTRIBUTES,
    NativeSubject,
)
from fatebridge.core.astro.physical_epoch import utc_from_tt
from fatebridge.core.astro.profiles import summarize_observed_models
from fatebridge.core.astro.reference import NON_PHYSICAL_BODIES
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.western_points import (
    ASPECT_DEGREES,
    TRANSIT_POINT_NAMES,
    collect_aspect_hits,
    point_attribute_name,
    swe_body_key,
)
from fatebridge.core.predictive._common import (
    build_natal_house_locator,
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
    "sun": 2.0,
    "mercury": 0.5,
    "venus": 1.0,
    "mars": 1.5,
    "jupiter": 4.0,
    "saturn": 6.0,
    "uranus": 10.0,
    "neptune": 12.0,
    "pluto": 12.0,
}
_MAX_BODY_SPEED_DEG_PER_DAY = {
    "moon": 16.0,
    "sun": 1.1,
    "mercury": 2.3,
    "venus": 1.35,
    "mars": 0.85,
    "jupiter": 0.30,
    "saturn": 0.15,
    "uranus": 0.08,
    "neptune": 0.05,
    "pluto": 0.05,
}


class TransitPassage(NamedTuple):
    branch_degrees: float
    motion_segment: int
    unwrapped_longitude: float


def _body_lon_speed_tt(
    body: str,
    jd_tt: float,
    *,
    sidereal: bool,
    observed_models: set[str] | None = None,
) -> tuple[float, float]:
    result = _swisseph_planet_lon_speed_tt(swe_body_key(body), jd_tt)
    if result is None:
        raise ValueError(f"Native ephemeris failed for transit scan body {body}")
    lon, speed, model = result
    if observed_models is not None and model and body not in NON_PHYSICAL_BODIES:
        observed_models.add(model)
    if sidereal:
        lon = (lon - native_lahiri_ayanamsha(julian_day_tt=jd_tt)) % 360.0
        ayanamsha_rate = native_lahiri_ayanamsha(
            julian_day_tt=jd_tt + 0.5
        ) - native_lahiri_ayanamsha(julian_day_tt=jd_tt - 0.5)
        speed -= ayanamsha_rate
    return lon, speed


def _format_tt_utc(jd_tt: float) -> str:
    label, moment, _ = utc_from_tt(TTInstant.from_float(jd_tt))
    if moment is not None:
        return moment.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (label or "").split(".", 1)[0].removesuffix("+00:00") + "Z"


def _brent_root(
    eval_fn: Callable[[float], float],
    a: float,
    b: float,
    *,
    fa: float | None = None,
    fb: float | None = None,
    tol: float = 1e-8,
    max_iter: int = 32,
) -> float:
    """Solve eval_fn(t) = 0 on [a, b] via Brent's method with bisection fallback."""
    if fa is None:
        fa = eval_fn(a)
    if fa == 0.0:
        return a
    if fb is None:
        fb = eval_fn(b)
    if fb == 0.0 or abs(b - a) <= tol:
        return b if fb == 0.0 else 0.5 * (a + b)
    if (fa < 0.0 and fb < 0.0) or (fa > 0.0 and fb > 0.0):
        for _ in range(max_iter):
            mid = 0.5 * (a + b)
            fm = eval_fn(mid)
            if fm == 0.0 or abs(b - a) <= tol:
                return mid
            if (fa < 0.0 and fm < 0.0) or (fa > 0.0 and fm > 0.0):
                a, fa = mid, fm
            else:
                b, fb = mid, fm
        return 0.5 * (a + b)

    c, fc = a, fa
    d = e = b - a
    for _ in range(max_iter):
        if (fb > 0.0 and fc > 0.0) or (fb < 0.0 and fc < 0.0):
            c, fc = a, fa
            d = e = b - a
        if abs(fc) < abs(fb):
            a, b, c = b, c, b
            fa, fb, fc = fb, fc, fb
        tol1 = 2.0 * 2.220446049250313e-16 * abs(b) + 0.5 * tol
        xm = 0.5 * (c - b)
        if abs(xm) <= tol1 or fb == 0.0:
            return b
        if abs(e) >= tol1 and abs(fa) > abs(fb):
            s = fb / fa
            if a == c:
                p = 2.0 * xm * s
                q = 1.0 - s
            else:
                q = fa / fc
                r = fb / fc
                p = s * (2.0 * xm * q * (q - r) - (b - a) * (r - 1.0))
                q = (q - 1.0) * (r - 1.0) * (s - 1.0)
            if p > 0.0:
                q = -q
            p = abs(p)
            if 2.0 * p < min(3.0 * xm * q - abs(tol1 * q), abs(e * q)):
                e = d
                d = p / q
            else:
                d = xm
                e = d
        else:
            d = xm
            e = d
        a, fa = b, fb
        if abs(d) > tol1:
            b += d
        else:
            b += tol1 if xm > 0.0 else -tol1
        fb = eval_fn(b)
    return b


def _bisect_target_crossing(
    body: str,
    target_lon: float,
    t_low: float,
    t_high: float,
    *,
    sidereal: bool,
    iterations: int = 32,
    observed_models: set[str] | None = None,
    fa: float | None = None,
    fb: float | None = None,
) -> float:
    return _brent_root(
        lambda t: math.remainder(
            _body_lon_speed_tt(
                body, t, sidereal=sidereal, observed_models=observed_models
            )[0]
            - target_lon,
            360.0,
        ),
        t_low,
        t_high,
        fa=fa,
        fb=fb,
        max_iter=iterations,
    )


def _bisect_target_crossing_with_state(
    body: str,
    target_lon: float,
    t_low: float,
    t_high: float,
    *,
    sidereal: bool,
    iterations: int = 32,
    observed_models: set[str] | None = None,
    fa: float | None = None,
    fb: float | None = None,
) -> tuple[float, float]:
    cache: dict[float, float] = {}

    def _eval(t: float) -> float:
        lon, spd = _body_lon_speed_tt(
            body, t, sidereal=sidereal, observed_models=observed_models
        )
        cache[t] = spd
        return math.remainder(lon - target_lon, 360.0)

    t_root = _brent_root(_eval, t_low, t_high, fa=fa, fb=fb, max_iter=iterations)
    spd = cache.get(t_root)
    if spd is None:
        _, spd = _body_lon_speed_tt(
            body, t_root, sidereal=sidereal, observed_models=observed_models
        )
    return t_root, spd


def _bisect_orb_boundary(
    body: str,
    target_lon: float,
    orb_limit: float,
    t_in: float,
    t_out: float,
    *,
    sidereal: bool,
    iterations: int = 24,
    observed_models: set[str] | None = None,
    fa: float | None = None,
    fb: float | None = None,
) -> float:
    def _eval(t: float) -> float:
        lon_m, _ = _body_lon_speed_tt(
            body, t, sidereal=sidereal, observed_models=observed_models
        )
        return abs(math.remainder(lon_m - target_lon, 360.0)) - orb_limit

    return _brent_root(_eval, t_in, t_out, fa=fa, fb=fb, max_iter=iterations)


def _bisect_station_with_state(
    body: str,
    t_low: float,
    t_high: float,
    *,
    sidereal: bool,
    iterations: int = 24,
    observed_models: set[str] | None = None,
    s_low: float | None = None,
) -> tuple[float, float, float]:
    if s_low is None:
        _, s_low = _body_lon_speed_tt(
            body, t_low, sidereal=sidereal, observed_models=observed_models
        )
    for _ in range(iterations):
        mid = 0.5 * (t_low + t_high)
        _, s_mid = _body_lon_speed_tt(
            body, mid, sidereal=sidereal, observed_models=observed_models
        )
        if (s_low < 0.0 and s_mid < 0.0) or (s_low > 0.0 and s_mid > 0.0):
            t_low, s_low = mid, s_mid
        else:
            t_high = mid
    t_stat = 0.5 * (t_low + t_high)
    lon_stat, spd_stat = _body_lon_speed_tt(
        body, t_stat, sidereal=sidereal, observed_models=observed_models
    )
    return t_stat, lon_stat, spd_stat


def _bisect_station(
    body: str,
    t_low: float,
    t_high: float,
    *,
    sidereal: bool,
    iterations: int = 24,
    observed_models: set[str] | None = None,
) -> float:
    return _bisect_station_with_state(
        body,
        t_low,
        t_high,
        sidereal=sidereal,
        iterations=iterations,
        observed_models=observed_models,
    )[0]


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
    observed_models: set[str] | None = None,
    peak_orb: float | None = None,
) -> tuple[str | None, str | None]:
    entry_at: str | None = None
    exit_at: str | None = None
    f_peak = (peak_orb - orb_limit) if peak_orb is not None else None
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
                observed_models=observed_models,
                fa=abs(res[left_idx]) - orb_limit,
                fb=abs(res[left_idx - 1]) - orb_limit,
            )
            entry_at = _format_tt_utc(t_entry)
    else:
        t_entry = _bisect_orb_boundary(
            body,
            target_lon,
            orb_limit,
            t_peak,
            ts[center_idx],
            sidereal=sidereal,
            observed_models=observed_models,
            fa=f_peak,
            fb=abs(res[center_idx]) - orb_limit,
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
                observed_models=observed_models,
                fa=abs(res[right_idx]) - orb_limit,
                fb=abs(res[right_idx + 1]) - orb_limit,
            )
            exit_at = _format_tt_utc(t_exit)
    else:
        t_exit = _bisect_orb_boundary(
            body,
            target_lon,
            orb_limit,
            t_peak,
            ts[right_idx],
            sidereal=sidereal,
            observed_models=observed_models,
            fa=f_peak,
            fb=abs(res[right_idx]) - orb_limit,
        )
        exit_at = _format_tt_utc(t_exit)
    return entry_at, exit_at


def _build_transit_range_scan(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    natal_subject: NativeSubject,
    *,
    transit_longitude: float | None,
    transit_latitude: float | None,
    transit_timezone: str,
    house_system: str,
    zodiac_type: str,
    orb_limit: float,
    max_hits: int | None,
    window_start: str | None,
    window_end: str | None,
    transit_bodies: Sequence[str] | None,
    analysis_datetime: datetime | None = None,
    birth_time_probe: bool = False,
) -> dict[str, Any]:
    with astro_scan_ephemeris_scope():
        return _build_transit_range_scan_impl(
            birth_info,
            natal_subject,
            transit_longitude=transit_longitude,
            transit_latitude=transit_latitude,
            transit_timezone=transit_timezone,
            house_system=house_system,
            zodiac_type=zodiac_type,
            orb_limit=orb_limit,
            max_hits=max_hits,
            window_start=window_start,
            window_end=window_end,
            transit_bodies=transit_bodies,
            analysis_datetime=analysis_datetime,
            birth_time_probe=birth_time_probe,
        )


def _build_transit_range_scan_impl(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    natal_subject: NativeSubject,
    *,
    transit_longitude: float | None,
    transit_latitude: float | None,
    transit_timezone: str,
    house_system: str,
    zodiac_type: str,
    orb_limit: float,
    max_hits: int | None,
    window_start: str | None,
    window_end: str | None,
    transit_bodies: Sequence[str] | None,
    analysis_datetime: datetime | None = None,
    birth_time_probe: bool = False,
) -> dict[str, Any]:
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
    analysis_tt = (
        ephemeris_time(utc_calendar(analysis_datetime)).jd_tt
        if analysis_datetime is not None
        else None
    )

    sidereal = str(zodiac_type).casefold() == "sidereal"
    body_set = (
        {canonical_body_id(b) for b in transit_bodies}
        if transit_bodies is not None
        else None
    )
    if body_set is not None:
        scan_bodies = [b for b in _SCAN_PLANET_SEQUENCE if b in body_set]
    else:
        scan_bodies = [b for b in _SCAN_PLANET_SEQUENCE if b != "moon"]

    target_longitudes = extract_named_longitudes(natal_subject, TRANSIT_POINT_NAMES)
    house_locator = build_natal_house_locator(natal_subject)
    houses_resolved = house_locator is not None
    natal_cusps: list[float] = (
        [float(getattr(natal_subject, attr).abs_pos) for attr in HOUSE_ATTRIBUTES]
        if houses_resolved
        else []
    )
    is_prograde = houses_resolved and is_prograde_house_partition(natal_cusps)
    min_cusp_span = (
        min(
            (natal_cusps[(idx + 1) % 12] - natal_cusps[idx]) % 360.0
            for idx in range(12)
        )
        if is_prograde
        else 360.0
    )

    def _house_at(lon: float) -> int:
        assert house_locator is not None
        return house_locator(lon)

    ingresses: list[dict[str, Any]] = []
    aspect_events: list[dict[str, Any]] = []
    grazing_events: list[dict[str, Any]] = []
    observed_models: set[str] = set()
    _rem = math.remainder
    _abs = abs

    span_days = max(jd_end - jd_start, 0.0)
    for body in scan_bodies:
        if span_days == 0.0:
            steps = 0
            ts = [jd_start]
        else:
            step = _SCAN_STEP_DAYS[body]
            if is_prograde and min_cusp_span > 0.0:
                safe_step = (0.5 * min_cusp_span) / _MAX_BODY_SPEED_DEG_PER_DAY[body]
                if safe_step < step:
                    step = safe_step
            elif houses_resolved and not is_prograde:
                baseline_step = (
                    0.5 if body in {"moon", "sun", "mercury", "venus", "mars"} else 1.0
                )
                if baseline_step < step:
                    step = baseline_step
            steps = max(1, int(math.ceil(span_days / step)))
            ts = [jd_start + span_days * i / steps for i in range(steps + 1)]
            ts[0] = jd_start
            ts[-1] = jd_end
        states = [
            _body_lon_speed_tt(
                body, t, sidereal=sidereal, observed_models=observed_models
            )
            for t in ts
        ]
        stations: dict[int, tuple[float, float, float]] = {}
        for i in range(steps):
            spd0, spd1 = states[i][1], states[i + 1][1]
            if (spd0 > 0.0 and spd1 < 0.0) or (spd0 < 0.0 and spd1 > 0.0):
                t_stat, lon_stat, spd_stat = _bisect_station_with_state(
                    body,
                    ts[i],
                    ts[i + 1],
                    sidereal=sidereal,
                    s_low=spd0,
                )
                if jd_start <= t_stat <= jd_end:
                    stations[i] = (t_stat, lon_stat, spd_stat)

        station_times = [station[0] for station in stations.values()]
        unwrapped = [states[0][0]]
        if birth_time_probe:
            for previous, current in zip(states, states[1:], strict=False):
                unwrapped.append(
                    unwrapped[-1] + math.remainder(current[0] - previous[0], 360.0)
                )

        grid_houses = [_house_at(lon) for lon, _ in states] if houses_resolved else []

        for i in range(steps):
            if i in stations:
                t_stat, lon_stat, _ = stations[i]
                h_stat = _house_at(lon_stat) if houses_resolved else 0
                sub_segs = [
                    (
                        ts[i],
                        states[i][0],
                        grid_houses[i] if houses_resolved else 0,
                        t_stat,
                        lon_stat,
                        h_stat,
                    ),
                    (
                        t_stat,
                        lon_stat,
                        h_stat,
                        ts[i + 1],
                        states[i + 1][0],
                        grid_houses[i + 1] if houses_resolved else 0,
                    ),
                ]
            else:
                sub_segs = [
                    (
                        ts[i],
                        states[i][0],
                        grid_houses[i] if houses_resolved else 0,
                        ts[i + 1],
                        states[i + 1][0],
                        grid_houses[i + 1] if houses_resolved else 0,
                    )
                ]

            for t_a, lon0, h0, t_b, lon1, h1 in sub_segs:
                s0 = int(lon0 // 30.0) % 12
                s1 = int(lon1 // 30.0) % 12
                if s0 != s1 and t_b > t_a:
                    if (s1 - s0) % 12 == 1:
                        boundary = float(s1 * 30.0)
                    elif (s0 - s1) % 12 == 1:
                        boundary = float(s0 * 30.0)
                    else:
                        boundary = float(s1 * 30.0)
                    t_cross, spd_cross = _bisect_target_crossing_with_state(
                        body,
                        boundary,
                        t_a,
                        t_b,
                        sidereal=sidereal,
                        fa=math.remainder(lon0 - boundary, 360.0),
                        fb=math.remainder(lon1 - boundary, 360.0),
                    )
                    if jd_start <= t_cross <= jd_end:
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

                if houses_resolved and t_b > t_a:
                    if h0 != h1:
                        if is_prograde and ((h1 - h0) % 12 == 1 or (h0 - h1) % 12 == 1):
                            cusp_idx = (h1 - 1) if (h1 - h0) % 12 == 1 else (h0 - 1)
                            cusp_lon = natal_cusps[cusp_idx]
                            t_cross, spd_cross_cached = (
                                _bisect_target_crossing_with_state(
                                    body,
                                    cusp_lon,
                                    t_a,
                                    t_b,
                                    sidereal=sidereal,
                                    fa=math.remainder(lon0 - cusp_lon, 360.0),
                                    fb=math.remainder(lon1 - cusp_lon, 360.0),
                                )
                            )
                        else:
                            spd_cross_cached = None
                            lo, hi = t_a, t_b
                            for _ in range(32):
                                mid = 0.5 * (lo + hi)
                                if (
                                    _house_at(
                                        _body_lon_speed_tt(
                                            body,
                                            mid,
                                            sidereal=sidereal,
                                            observed_models=observed_models,
                                        )[0]
                                    )
                                    == h0
                                ):
                                    lo = mid
                                else:
                                    hi = mid
                            t_cross = 0.5 * (lo + hi)
                        if jd_start <= t_cross <= jd_end:
                            spd_cross = (
                                spd_cross_cached
                                if spd_cross_cached is not None
                                else _body_lon_speed_tt(
                                    body,
                                    t_cross,
                                    sidereal=sidereal,
                                    observed_models=observed_models,
                                )[1]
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

        lons = [s[0] for s in states]
        for target_name, target_lon in target_longitudes.items():
            for aspect_key, _, aspect_deg in ASPECT_DEGREES:
                branches = (
                    (aspect_deg,)
                    if aspect_deg in (0.0, 180.0)
                    else (aspect_deg, -aspect_deg)
                )
                for branch in branches:
                    tgt = (target_lon + branch) % 360.0
                    res = [_rem(lon - tgt, 360.0) for lon in lons]
                    exact_peaks: list[float] = []
                    if steps == 0:
                        orb0 = abs(res[0])
                        if orb0 <= 1e-6:
                            ev0: dict[str, Any] = {
                                "source": body,
                                "target": target_name,
                                "aspect": aspect_key,
                                "orb": 0.0,
                                "is_exact": True,
                                "retrograde": states[0][1] < 0.0,
                                "peak_at": _format_tt_utc(jd_start),
                            }
                            if analysis_tt is not None:
                                ev0["applying"] = bool(jd_start >= analysis_tt)
                            if birth_time_probe:
                                ev0["_passage"] = TransitPassage(
                                    branch, 0, unwrapped[0]
                                )
                            aspect_events.append(ev0)
                        continue
                    for i in range(steps):
                        crossed_in_step = False
                        if i in stations:
                            t_stat, lon_stat, _ = stations[i]
                            r_stat = math.remainder(lon_stat - tgt, 360.0)
                            seg_list = [
                                (ts[i], res[i], t_stat, r_stat),
                                (t_stat, r_stat, ts[i + 1], res[i + 1]),
                            ]
                        else:
                            seg_list = [(ts[i], res[i], ts[i + 1], res[i + 1])]

                        for t_a, r_a, t_b, r_b in seg_list:
                            if t_b <= t_a or _abs(r_b - r_a) >= 90.0:
                                continue
                            if (
                                (r_a == 0.0 and i == 0 and t_a == ts[0])
                                or (r_a * r_b < 0.0)
                                or (r_b == 0.0)
                            ):
                                t_peak, spd_p = _bisect_target_crossing_with_state(
                                    body,
                                    tgt,
                                    t_a,
                                    t_b,
                                    sidereal=sidereal,
                                    fa=r_a,
                                    fb=r_b,
                                )
                                if not (jd_start <= t_peak <= jd_end):
                                    continue
                                if any(
                                    abs(t_peak - prev) < 1e-5 for prev in exact_peaks
                                ):
                                    crossed_in_step = True
                                    continue
                                exact_peaks.append(t_peak)
                                crossed_in_step = True
                                if i in stations and (t_a != ts[i] or t_b != ts[i + 1]):
                                    entry_at = (
                                        _format_tt_utc(
                                            _bisect_orb_boundary(
                                                body,
                                                tgt,
                                                orb_limit,
                                                t_peak,
                                                t_a,
                                                sidereal=sidereal,
                                                fa=-orb_limit,
                                                fb=abs(r_a) - orb_limit,
                                            )
                                        )
                                        if abs(r_a) > orb_limit
                                        else _find_orb_entry_exit(
                                            body,
                                            tgt,
                                            orb_limit,
                                            ts,
                                            res,
                                            i,
                                            t_peak,
                                            sidereal=sidereal,
                                            peak_orb=0.0,
                                        )[0]
                                    )
                                    exit_at = (
                                        _format_tt_utc(
                                            _bisect_orb_boundary(
                                                body,
                                                tgt,
                                                orb_limit,
                                                t_peak,
                                                t_b,
                                                sidereal=sidereal,
                                                fa=-orb_limit,
                                                fb=abs(r_b) - orb_limit,
                                            )
                                        )
                                        if abs(r_b) > orb_limit
                                        else _find_orb_entry_exit(
                                            body,
                                            tgt,
                                            orb_limit,
                                            ts,
                                            res,
                                            i,
                                            t_peak,
                                            sidereal=sidereal,
                                            peak_orb=0.0,
                                        )[1]
                                    )
                                else:
                                    entry_at, exit_at = _find_orb_entry_exit(
                                        body,
                                        tgt,
                                        orb_limit,
                                        ts,
                                        res,
                                        i,
                                        t_peak,
                                        sidereal=sidereal,
                                        peak_orb=0.0,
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
                                if analysis_tt is not None:
                                    ev["applying"] = bool(t_peak >= analysis_tt)
                                if entry_at is not None:
                                    ev["entry_at"] = entry_at
                                if exit_at is not None:
                                    ev["exit_at"] = exit_at
                                if birth_time_probe:
                                    ev["_passage"] = TransitPassage(
                                        branch,
                                        bisect_right(station_times, t_peak),
                                        unwrapped[i] - res[i],
                                    )
                                aspect_events.append(ev)

                        if i in stations and not crossed_in_step:
                            t_stat, lon_stat, _ = stations[i]
                            r_stat = math.remainder(lon_stat - tgt, 360.0)
                            orb_stat = abs(r_stat)
                            turning_accel = states[i + 1][1] - states[i][1]
                            is_local_min = orb_stat <= 1e-6 or (
                                r_stat * turning_accel > 0.0
                            )
                            if (
                                is_local_min
                                and orb_stat <= orb_limit
                                and not any(
                                    abs(t_stat - prev) < 1e-5 for prev in exact_peaks
                                )
                            ):
                                entry_at, exit_at = _find_orb_entry_exit(
                                    body,
                                    tgt,
                                    orb_limit,
                                    ts,
                                    res,
                                    i,
                                    t_stat,
                                    sidereal=sidereal,
                                    observed_models=observed_models,
                                    peak_orb=orb_stat,
                                )
                                ev = {
                                    "source": body,
                                    "target": target_name,
                                    "aspect": aspect_key,
                                    "orb": round(orb_stat, 4),
                                    "is_exact": orb_stat <= 1e-6,
                                    "retrograde": states[i + 1][1] < 0.0,
                                    "peak_at": _format_tt_utc(t_stat),
                                }
                                if analysis_tt is not None:
                                    ev["applying"] = bool(t_stat >= analysis_tt)
                                if entry_at is not None:
                                    ev["entry_at"] = entry_at
                                if exit_at is not None:
                                    ev["exit_at"] = exit_at
                                if birth_time_probe:
                                    ev["_passage"] = TransitPassage(
                                        branch,
                                        bisect_right(station_times, t_stat),
                                        unwrapped[i]
                                        + math.remainder(
                                            lon_stat - states[i][0], 360.0
                                        ),
                                    )
                                if orb_stat <= 1e-6:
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
    natal_model = basis_src.get("ephemeris_model")
    summary_model, sorted_models = summarize_observed_models(
        [
            natal_model if isinstance(natal_model, str) else None,
            *observed_models,
        ]
    )
    basis_payload: dict[str, Any] = {
        "engine_backend": basis_src.get("engine_backend", "fatebridge-offline"),
        "ephemeris_model": summary_model or basis_src.get("ephemeris_model", "swieph"),
        "time_scale": "TT",
        "zodiac_type": str(normalize_zodiac_type(zodiac_type)),
    }
    if len(sorted_models) > 1:
        basis_payload["ephemeris_models"] = sorted_models
    payload: dict[str, Any] = {
        "calculation_basis": basis_payload,
        "window_start": ws_label,
        "window_end": we_label,
        "location": {
            "longitude": transit_longitude,
            "latitude": transit_latitude,
            "timezone": transit_timezone,
        },
        "orb_limit": orb_limit,
        "scanned_bodies": scan_bodies,
        "ingresses": ingresses,
        "ingresses_total_count": len(ingresses),
        "aspect_events": selected_events,
        "aspect_events_total_count": len(aspect_events),
    }
    if max_hits is not None and len(aspect_events) > max_hits:
        payload["aspect_events_truncated"] = True
    if grazing_events:
        payload["grazing_events"] = grazing_events
    return payload


def build_transit_analysis(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    analysis_longitude: float | None,
    analysis_latitude: float | None,
    analysis_timezone: str,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    transit_subject: NativeSubject | None = None,
    include_natal_reference: bool = True,
    high_latitude_fallback: str = "error",
    window_start: str | None = None,
    window_end: str | None = None,
    transit_bodies: Sequence[str] | None = None,
    birth_time_probe: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if window_start is not None or window_end is not None:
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
                transit_bodies=transit_bodies,
                analysis_datetime=analysis_datetime,
                birth_time_probe=birth_time_probe,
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
    natal_house_locator = build_natal_house_locator(natal_subject)
    for point in transit_reference.values():
        lon = point.get("longitude")
        if lon is not None and natal_house_locator is not None:
            natal_house = natal_house_locator(float(lon))
            point["house"] = natal_house
            point["house_label"] = f"第{natal_house}宫"
        else:
            point["house"] = None
            point["house_label"] = None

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
    source_speeds = {
        name: float(pt_obj.speed)
        for name in source_longitudes
        if name not in {"ascendant", "midheaven"}
        and (pt_obj := getattr(subject, point_attribute_name(name), None)) is not None
        and getattr(pt_obj, "speed", None) is not None
    }
    target_longitudes = extract_named_longitudes(natal_subject, TRANSIT_POINT_NAMES)
    hits = collect_aspect_hits(
        source_longitudes=source_longitudes,
        target_longitudes=target_longitudes,
        orb_limit=orb_limit,
        source_speeds=source_speeds,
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
    from fatebridge.utils.house_systems import (
        house_system_fields,
        house_system_name_for_letter,
    )

    hs_id = getattr(subject, "houses_system_identifier", None)
    eff_hs = house_system_name_for_letter(hs_id) if isinstance(hs_id, str) else None
    if eff_hs:
        payload.update(house_system_fields(eff_hs))
    if subject.calculation_basis.get("high_latitude_fallback_applied"):
        payload["requested_house_system"] = subject.calculation_basis.get(
            "requested_house_system"
        )
        payload["high_latitude_fallback_applied"] = True
    if include_natal_reference:
        payload["natal_reference"] = extract_named_points(
            natal_subject, TRANSIT_POINT_NAMES
        )
    return payload, hits


def build_transit_payload(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    analysis_longitude: float | None,
    analysis_latitude: float | None,
    analysis_timezone: str,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    transit_subject: NativeSubject | None = None,
    include_natal_reference: bool = True,
    high_latitude_fallback: str = "error",
    window_start: str | None = None,
    window_end: str | None = None,
    transit_bodies: Sequence[str] | None = None,
    birth_time_probe: bool = False,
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
        high_latitude_fallback=high_latitude_fallback,
        window_start=window_start,
        window_end=window_end,
        transit_bodies=transit_bodies,
        birth_time_probe=birth_time_probe,
    )
    return payload
