"""Authentic spherical Primary Directions (Placidus, Regiomontanus, Campanus, Alcabitius, Equatorial)."""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal, SupportsAbs

from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.astrology_tables import CHALDEAN_ORDER
from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.cartesian import Matrix
from fatebridge.core.astro.earth_attitude import earth_attitude
from fatebridge.core.astro.ephemeris import fast_swe_call
from fatebridge.core.astro.equatorial_directions import (
    PRIMARY_DIRECTION_TIME_KEY_RATES,
    PrimaryDirectionEquatorialContext,
    build_primary_direction_equatorial_context,
    directed_midheaven_longitude,
    primary_direction_houses_armc,
)
from fatebridge.core.astro.geometry import (
    Angle,
    native_lahiri_ayanamsha,
    normalize_angle,
    project_absolute_degree_to_equatorial,
    project_equatorial_to_ecliptic,
)
from fatebridge.core.astro.reference_frames import rotate_spherical
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.ut1_epoch import UT1Instant
from fatebridge.core.astro.western_points import (
    ASPECT_DEGREE_TO_META,
    HOUSE_NAME_TO_NUMBER,
    SWISSEPH_PLANET_IDS,
    TIMING_POINT_NAMES,
    longitude_to_point_dict,
    normalize_sign_name,
    planet_label,
    point_absolute_position,
    point_attribute_name,
    resolve_egyptian_bound,
)
from fatebridge.core.ephemeris_runtime import native_ephemeris_errors, swe
from fatebridge.core.execution_context import active_default_omit_paths
from fatebridge.core.predictive._common import (
    LOT_KEY_BY_POINT_NAME,
    LOT_LABELS,
    LOT_POINT_NAMES,
    TROPICAL_YEAR_DAYS,
    build_lot_payloads,
    calculate_age_years,
    extract_reference_longitudes,
    extract_reference_points,
    normalize_signed_angle,
)
from fatebridge.core.time_window import overlaps_window
from fatebridge.utils.civil_time import ZonedCalendar
from fatebridge.utils.timezones import format_local_time_or_utc

PRIMARY_DIRECTION_METHODS = (
    "placidus",
    "regiomontanus",
    "campanus",
    "alcabitius",
    "equatorial",
)

PRIMARY_DIRECTION_METHOD_LABELS = {
    "placidus": "Placidus 半弧主限",
    "regiomontanus": "Regiomontanus 位置圈主限",
    "campanus": "Campanus 主垂圈主限",
    "alcabitius": "Alcabitius 时辰弧主限",
    "equatorial": "赤道赤经主限",
}

PRIMARY_DIRECTION_METHOD_COORDINATES = {
    "placidus": ("mundane_semiarc", "半弧度"),
    "regiomontanus": ("circle_of_position", "位置圈赤经"),
    "campanus": ("prime_vertical", "主垂圈度"),
    "alcabitius": ("alcabitius_pole", "斜升度"),
    "equatorial": ("right_ascension", "赤经"),
}

PRIMARY_DIRECTION_BOUNDS_SYSTEM = "egyptian_bounds"
PRIMARY_DIRECTION_BOUNDS_LABEL = "埃及界限"
PRIMARY_DIRECTION_DEFAULT_ASPECTS = [0, 60, 90, 120, 180]
PRIMARY_DIRECTION_PROMISSORS = [
    *CHALDEAN_ORDER,
    "ascendant",
    "midheaven",
    "fortune",
]
PRIMARY_DIRECTION_SIGNIFICATOR_CUSPS = [
    "house_2",
    "house_3",
    "house_4",
    "house_5",
    "house_6",
    "house_7",
    "house_8",
    "house_9",
    "house_11",
    "house_12",
]
PRIMARY_DIRECTION_MAX_AGE_YEARS = 100.0
PRIMARY_DIRECTION_EXACT_WINDOW_YEARS = 0.01

PRIMARY_DIRECTION_QUADRANT_LABELS = {
    "above_east": "地平上东侧",
    "above_west": "地平上西侧",
    "below_west": "地平下西侧",
    "below_east": "地平下东侧",
    "horizon_east": "东方地平",
    "horizon_west": "西方地平",
    "upper_meridian": "上中天",
    "lower_meridian": "下中天",
}

PRIMARY_DIRECTION_TIMING_PHASE_LABELS = {
    "past": "已发生",
    "future": "即将发生",
    "exact": "当前触发",
}


def primary_direction_method_label(method_name: str) -> str:
    return PRIMARY_DIRECTION_METHOD_LABELS.get(method_name, method_name)


def primary_direction_coordinate_meta(pd_method: str) -> tuple[str, str]:
    if pd_method not in PRIMARY_DIRECTION_METHOD_COORDINATES:
        raise ValueError(
            "未知主限方法，请使用 placidus、regiomontanus、campanus、alcabitius 或 equatorial"
        )
    if swe is None and pd_method != "equatorial":
        return ("ecliptic_longitude", "Arc")
    return PRIMARY_DIRECTION_METHOD_COORDINATES[pd_method]


def primary_direction_approximation_meta(pd_method: str) -> tuple[str, str]:
    return f"spherical_{pd_method}", primary_direction_method_label(pd_method)


def primary_direction_coordinate_runtime_meta(pd_method: str) -> tuple[str, str]:
    if swe is not None:
        return f"spherical_{pd_method}", "swisseph_spherical_pd"
    return "ecliptic_runtime_reference_fallback", "native_ecliptic_reference_fallback"


def point_equatorial_position(
    point_name: str,
    natal_subject: Any,
    *,
    context: PrimaryDirectionEquatorialContext,
) -> tuple[float, float]:
    if point_name in SWISSEPH_PLANET_IDS:
        equatorial, retflag = fast_swe_call(
            "calc",
            context.tt.as_float(),
            SWISSEPH_PLANET_IDS[point_name],
            swe.FLG_SWIEPH | swe.FLG_SPEED | swe.FLG_EQUATORIAL,
        )
        if retflag < 0:
            raise ValueError("Primary direction equatorial ephemeris failed")
        native_to_house = context.native_to_house
        if native_to_house is None:
            native_to_house = earth_attitude(
                swe, context.ut1, julian_day_tt=context.tt
            ).reduction.native_to_house
        return rotate_spherical(
            native_to_house,
            float(equatorial[0]),
            float(equatorial[1]),
        )
    offset = getattr(natal_subject, "calculation_basis", {}).get(
        "ayanamsa_degrees",
        getattr(natal_subject, "calculation_basis", {}).get("ayanamsha_degrees", 0.0),
    )
    return project_absolute_degree_to_equatorial(
        point_absolute_position(natal_subject, point_name) + offset,
        obliquity=context.obliquity,
        longitude_origin=context.longitude_origin,
    )


def semiarc_degrees_for_declination(latitude: float, declination: float) -> float:
    horizon_term = -math.tan(math.radians(latitude)) * math.tan(
        math.radians(declination)
    )
    if horizon_term <= -1.0:
        return 180.0
    if horizon_term >= 1.0:
        return 0.0
    return math.degrees(math.acos(horizon_term))


def mundane_semiarc_position(
    *,
    hour_angle: float,
    semiarc_degrees: float,
) -> tuple[float, str]:
    if not math.isfinite(semiarc_degrees) or not 0 < semiarc_degrees < 180:
        raise ValueError(
            "Mundane semiarc projection is undefined for circumpolar points"
        )
    clamped_semiarc = semiarc_degrees
    nocturnal_semiarc = 180.0 - clamped_semiarc
    if -clamped_semiarc <= hour_angle <= 0.0:
        position = ((hour_angle + clamped_semiarc) / clamped_semiarc) * 90.0
        quadrant = "above_east"
    elif 0.0 < hour_angle <= clamped_semiarc:
        position = 90.0 + (hour_angle / clamped_semiarc) * 90.0
        quadrant = "above_west"
    elif hour_angle > clamped_semiarc:
        position = 180.0 + ((hour_angle - clamped_semiarc) / nocturnal_semiarc) * 90.0
        quadrant = "below_west"
    else:
        position = 270.0 + ((hour_angle + 180.0) / nocturnal_semiarc) * 90.0
        quadrant = "below_east"
    return normalize_angle(position), quadrant


def hour_angle_from_mundane_coordinate(
    coordinate_degrees: float,
    *,
    semiarc_degrees: float,
) -> float:
    normalized_coordinate = normalize_angle(coordinate_degrees)
    if not math.isfinite(semiarc_degrees) or not 0 < semiarc_degrees < 180:
        raise ValueError(
            "Mundane semiarc projection is undefined for circumpolar points"
        )
    clamped_semiarc = semiarc_degrees
    nocturnal_semiarc = 180.0 - clamped_semiarc
    if normalized_coordinate <= 90.0:
        return ((normalized_coordinate / 90.0) * clamped_semiarc) - clamped_semiarc
    if normalized_coordinate <= 180.0:
        return ((normalized_coordinate - 90.0) / 90.0) * clamped_semiarc
    if normalized_coordinate <= 270.0:
        return clamped_semiarc + (
            ((normalized_coordinate - 180.0) / 90.0) * nocturnal_semiarc
        )
    return -180.0 + (((normalized_coordinate - 270.0) / 90.0) * nocturnal_semiarc)


def _solar_time_key_coord(
    pd_time_key: str,
    tt_jd: float,
    *,
    sidereal: bool = False,
) -> float:
    flags = swe.FLG_SWIEPH | (swe.FLG_EQUATORIAL if pd_time_key == "van_dam" else 0)
    coords, retflag = fast_swe_call("calc", tt_jd, swe.SUN, flags)
    if retflag < 0:
        raise ValueError("Primary direction solar time-key ephemeris failed")
    coord = float(coords[0]) % 360.0
    if pd_time_key == "solar_arc" and sidereal:
        coord = (coord - native_lahiri_ayanamsha(julian_day_tt=tt_jd)) % 360.0
    return coord


def _solar_time_key_motion(
    pd_time_key: str,
    tt0: float,
    t_days: float,
    *,
    sidereal: bool = False,
) -> float:
    """Return accumulated solar motion (RA for van_dam, longitude for solar_arc) over t_days."""
    if t_days == 0.0:
        return 0.0
    chunks = max(1, int(math.ceil(abs(t_days) / 90.0)))
    step = t_days / chunks
    total = 0.0
    prev = _solar_time_key_coord(pd_time_key, tt0, sidereal=sidereal)
    for k in range(1, chunks + 1):
        curr = _solar_time_key_coord(pd_time_key, tt0 + step * k, sidereal=sidereal)
        total += normalize_signed_angle(curr - prev)
        prev = curr
    return total


def _build_solar_time_key_solver(
    pd_time_key: str,
    tt0: float,
    max_age_years: float,
    *,
    sidereal: bool = False,
) -> tuple[list[float], list[float]]:
    """Precompute a 5-day monotonic grid of solar motion up to max_age_years."""
    step = 5.0
    n_steps = max(1, int(math.ceil(max_age_years / step)))
    grid_t = [min(max_age_years, i * step) for i in range(n_steps + 1)]
    if grid_t[-1] < max_age_years:
        grid_t.append(max_age_years)
    grid_arc = [0.0]
    prev_coord = _solar_time_key_coord(pd_time_key, tt0, sidereal=sidereal)
    acc = 0.0
    for t in grid_t[1:]:
        curr_coord = _solar_time_key_coord(pd_time_key, tt0 + t, sidereal=sidereal)
        acc += normalize_signed_angle(curr_coord - prev_coord)
        grid_arc.append(acc)
        prev_coord = curr_coord
    return grid_t, grid_arc


def _solve_solar_time_key_age(
    pd_time_key: str,
    tt0: float,
    arc_deg: float,
    grid_t: list[float],
    grid_arc: list[float],
    *,
    sidereal: bool = False,
) -> float:
    """Solve RA/Lon(Sun(birth+t)) - RA/Lon(Sun(birth)) = arc_deg via bracketed bisection."""
    if arc_deg <= 0.0:
        return 0.0
    if arc_deg > grid_arc[-1]:
        return grid_t[-1] + 1.0
    idx = bisect_right(grid_arc, arc_deg)
    if idx <= 0:
        return 0.0
    if idx >= len(grid_t):
        return grid_t[-1]
    lo = grid_t[idx - 1]
    hi = grid_t[idx]
    f_lo = grid_arc[idx - 1] - arc_deg
    base_coord = _solar_time_key_coord(pd_time_key, tt0, sidereal=sidereal)
    # Within [lo, hi] (< 5 days) and cumulative arc <= grid_arc[idx] (well under 360° per lap),
    # track exact continuous motion relative to grid_arc[idx - 1].
    coord_lo = _solar_time_key_coord(pd_time_key, tt0 + lo, sidereal=sidereal)
    arc_at_lo = grid_arc[idx - 1]
    for _ in range(36):
        mid = 0.5 * (lo + hi)
        coord_mid = _solar_time_key_coord(pd_time_key, tt0 + mid, sidereal=sidereal)
        arc_mid = arc_at_lo + normalize_signed_angle(coord_mid - coord_lo)
        f_mid = arc_mid - arc_deg
        if f_mid == 0.0:
            return mid
        if (f_lo < 0.0 and f_mid < 0.0) or (f_lo > 0.0 and f_mid > 0.0):
            lo, f_lo, coord_lo, arc_at_lo = mid, f_mid, coord_mid, arc_mid
        else:
            hi = mid
    _ = base_coord
    return 0.5 * (lo + hi)


def _dynamic_time_key_rate(
    pd_time_key: str,
    context: PrimaryDirectionEquatorialContext,
    natal_subject: Any,
) -> float:
    if pd_time_key not in PRIMARY_DIRECTION_TIME_KEY_RATES:
        raise ValueError(
            "未知时间键，请使用 ptolemy、naibod、cardan、solar_arc 或 van_dam"
        )
    if pd_time_key == "solar_arc":
        sun_point = getattr(natal_subject, "sun", None)
        speed = getattr(sun_point, "speed", None)
        if speed is not None and math.isfinite(speed) and speed > 0:
            return float(speed)
        if swe is not None:
            coords, flag = fast_swe_call(
                "calc", context.tt.as_float(), swe.SUN, swe.FLG_SWIEPH | swe.FLG_SPEED
            )
            if flag >= 0:
                return float(coords[3])
    elif pd_time_key == "van_dam" and swe is not None:
        tt0 = context.tt.as_float()
        c0, f0 = fast_swe_call(
            "calc", tt0, swe.SUN, swe.FLG_SWIEPH | swe.FLG_EQUATORIAL
        )
        c1, f1 = fast_swe_call(
            "calc", tt0 + 1.0, swe.SUN, swe.FLG_SWIEPH | swe.FLG_EQUATORIAL
        )
        if f0 >= 0 and f1 >= 0:
            diff = normalize_signed_angle(float(c1[0]) - float(c0[0]))
            if diff > 0:
                return diff
    return PRIMARY_DIRECTION_TIME_KEY_RATES[pd_time_key]


def _spherical_direct_arc(
    prom_ra: float,
    prom_dec: float,
    sig_ra: float,
    sig_dec: float,
    *,
    method: str,
    armc: float,
    latitude: float,
    sig_name: str,
) -> tuple[float | None, str | None]:
    """Return exact direct RA arc [0, 360) for promissor to reach significator's circle.

    Returns (None, "circumpolar") when a point does not rise/set or reach the target circle.
    """
    canon = method
    if sig_name in {"midheaven", "house_10"}:
        return (prom_ra - armc) % 360.0, None
    if sig_name in {"imum_coeli", "house_4"}:
        return (prom_ra - (armc + 180.0)) % 360.0, None

    phi = math.radians(latitude)
    tan_phi = math.tan(phi)
    dec_p = math.radians(prom_dec)
    dec_s = math.radians(sig_dec)
    raic = (armc + 180.0) % 360.0

    if canon == "equatorial":
        if sig_name in {"ascendant", "house_1"}:
            term = tan_phi * math.tan(dec_p)
            if abs(term) >= 1.0:
                return None, "circumpolar"
            oa_p = (prom_ra - math.degrees(math.asin(term))) % 360.0
            oa_asc = (armc + 90.0) % 360.0
            return (oa_p - oa_asc) % 360.0, None
        if sig_name in {"descendant", "house_7"}:
            term = tan_phi * math.tan(dec_p)
            if abs(term) >= 1.0:
                return None, "circumpolar"
            od_p = (prom_ra + math.degrees(math.asin(term))) % 360.0
            od_dsc = (armc + 270.0) % 360.0
            return (od_p - od_dsc) % 360.0, None
        return (prom_ra - sig_ra) % 360.0, None

    if canon == "placidus":
        dsa_s = semiarc_degrees_for_declination(latitude, sig_dec)
        dsa_p = semiarc_degrees_for_declination(latitude, prom_dec)
        if sig_name in {"ascendant", "house_1"}:
            if dsa_p <= 0.0 or dsa_p >= 180.0:
                return None, "circumpolar"
            return (prom_ra - dsa_p - armc) % 360.0, None
        if sig_name in {"descendant", "house_7"}:
            if dsa_p <= 0.0 or dsa_p >= 180.0:
                return None, "circumpolar"
            return (prom_ra + dsa_p - armc) % 360.0, None
        e_s = normalize_signed_angle(sig_ra - armc)
        if dsa_s <= 0.0 or dsa_s >= 180.0:
            if abs(e_s) <= 1e-6:
                return (prom_ra - armc) % 360.0, None
            return None, "circumpolar"
        above_horizon = abs(e_s) <= dsa_s + 1e-9
        if above_horizon:
            k_s = e_s / dsa_s
            if abs(k_s) > 1e-9 and (dsa_p <= 0.0 or dsa_p >= 180.0):
                return None, "circumpolar"
            e_target = k_s * dsa_p
            return (prom_ra - e_target - armc) % 360.0, None
        nsa_s = 180.0 - dsa_s
        nsa_p = 180.0 - dsa_p
        e_ic = normalize_signed_angle(sig_ra - raic)
        k_s = e_ic / nsa_s
        if abs(k_s) > 1e-9 and (nsa_p <= 0.0 or nsa_p >= 180.0):
            return None, "circumpolar"
        e_target = k_s * nsa_p
        return (prom_ra - e_target - raic) % 360.0, None

    if canon == "regiomontanus":
        if sig_name in {"ascendant", "house_1"}:
            m_rad = math.pi / 2.0
        elif sig_name in {"descendant", "house_7"}:
            m_rad = -math.pi / 2.0
        else:
            e_s_rad = math.radians(normalize_signed_angle(sig_ra - armc))
            m_rad = math.atan2(
                math.sin(e_s_rad),
                math.cos(e_s_rad) + tan_phi * math.tan(dec_s),
            )
        u_p = tan_phi * math.sin(m_rad) * math.tan(dec_p)
        if abs(u_p) >= 1.0:
            return None, "circumpolar"
        e_p_deg = math.degrees(m_rad + math.asin(u_p))
        return (prom_ra - armc - e_p_deg) % 360.0, None

    if canon == "campanus":
        if sig_name in {"ascendant", "house_1"}:
            c_rad = math.pi / 2.0
        elif sig_name in {"descendant", "house_7"}:
            c_rad = -math.pi / 2.0
        else:
            e_s_rad = math.radians(normalize_signed_angle(sig_ra - armc))
            east_s = math.cos(dec_s) * math.sin(e_s_rad)
            zen_s = math.sin(phi) * math.sin(dec_s) + math.cos(phi) * math.cos(
                dec_s
            ) * math.cos(e_s_rad)
            c_rad = math.atan2(east_s, zen_s)
        cos_c = math.cos(c_rad)
        sin_c = math.sin(c_rad)
        r_den = math.hypot(cos_c, sin_c * math.cos(phi))
        if r_den < 1e-12:
            return None, "circumpolar"
        theta = math.atan2(sin_c * math.cos(phi), cos_c)
        u_p = (sin_c * math.sin(phi) * math.tan(dec_p)) / r_den
        if abs(u_p) >= 1.0:
            return None, "circumpolar"
        e_p_deg = math.degrees(theta + math.asin(u_p))
        return (prom_ra - armc - e_p_deg) % 360.0, None

    # Alcabitius (Gansten Ch. 3): proportional pole on semi-arc + Asc/MC oblique ascension
    if sig_name in {"ascendant", "house_1"}:
        term = tan_phi * math.tan(dec_p)
        if abs(term) >= 1.0:
            return None, "circumpolar"
        oa_p = (prom_ra - math.degrees(math.asin(term))) % 360.0
        oa_asc = (armc + 90.0) % 360.0
        return (oa_p - oa_asc) % 360.0, None
    if sig_name in {"descendant", "house_7"}:
        term = tan_phi * math.tan(dec_p)
        if abs(term) >= 1.0:
            return None, "circumpolar"
        od_p = (prom_ra + math.degrees(math.asin(term))) % 360.0
        od_dsc = (armc + 270.0) % 360.0
        return (od_p - od_dsc) % 360.0, None
    dsa_s = semiarc_degrees_for_declination(latitude, sig_dec)
    if dsa_s <= 0.0 or dsa_s >= 180.0:
        return None, "circumpolar"
    e_s = normalize_signed_angle(sig_ra - armc)
    if abs(e_s) <= dsa_s + 1e-9:
        k_ratio = e_s / dsa_s
        tan_pole = tan_phi * min(1.0, abs(k_ratio))
        hem_sign = 1.0 if e_s >= 0.0 else -1.0
    else:
        nsa_s = 180.0 - dsa_s
        e_ic = normalize_signed_angle(sig_ra - raic)
        k_ratio = e_ic / nsa_s
        tan_pole = tan_phi * min(1.0, abs(k_ratio))
        hem_sign = -1.0 if e_ic >= 0.0 else 1.0
    u_s = hem_sign * tan_pole * math.tan(dec_s)
    u_p = hem_sign * tan_pole * math.tan(dec_p)
    if abs(u_s) >= 1.0 or abs(u_p) >= 1.0:
        return None, "circumpolar"
    oa_s = (sig_ra - math.degrees(math.asin(u_s))) % 360.0
    oa_p = (prom_ra - math.degrees(math.asin(u_p))) % 360.0
    return (oa_p - oa_s) % 360.0, None


def _alcabitius_circle_coordinate(
    ra: float,
    dec: float,
    *,
    armc: float,
    latitude: float,
) -> float | None:
    """Compute Alcabitius 0..360 mundane position via proportional semiarc pole."""
    dsa = semiarc_degrees_for_declination(latitude, dec)
    if dsa <= 0.0 or dsa >= 180.0:
        return None
    tan_phi = math.tan(math.radians(latitude))
    tan_dec = math.tan(math.radians(dec))
    e = normalize_signed_angle(ra - armc)
    if abs(e) <= dsa + 1e-9:
        k = e / dsa
        hem = 1.0 if e >= 0.0 else -1.0
        u = hem * tan_phi * min(1.0, abs(k)) * tan_dec
        if abs(u) >= 1.0:
            return None
        oa_off = normalize_signed_angle((ra - math.degrees(math.asin(u))) - armc)
        return normalize_angle(90.0 - oa_off)
    raic = (armc + 180.0) % 360.0
    nsa = 180.0 - dsa
    e_ic = normalize_signed_angle(ra - raic)
    k = e_ic / nsa
    hem = -1.0 if e_ic >= 0.0 else 1.0
    u = hem * tan_phi * min(1.0, abs(k)) * tan_dec
    if abs(u) >= 1.0:
        return None
    oa_ic_off = normalize_signed_angle((ra - math.degrees(math.asin(u))) - raic)
    return normalize_angle(270.0 - oa_ic_off)


def _mundane_circle_coordinate(
    ra: float,
    dec: float,
    *,
    method: str,
    armc: float,
    latitude: float,
) -> float | None:
    """Compute a 0..360 mundane circle angle (Asc=0, MC=90, Dsc=180, IC=270)."""
    canon = method
    e_deg = normalize_signed_angle(ra - armc)
    if canon == "equatorial":
        return normalize_angle(90.0 - e_deg)
    if canon == "alcabitius":
        return _alcabitius_circle_coordinate(ra, dec, armc=armc, latitude=latitude)
    if canon == "campanus":
        phi = math.radians(latitude)
        dec_r = math.radians(dec)
        e_r = math.radians(e_deg)
        east = math.cos(dec_r) * math.sin(e_r)
        zen = math.sin(phi) * math.sin(dec_r) + math.cos(phi) * math.cos(
            dec_r
        ) * math.cos(e_r)
        return normalize_angle(90.0 - math.degrees(math.atan2(east, zen)))
    if canon == "regiomontanus":
        phi = math.radians(latitude)
        e_r = math.radians(e_deg)
        m_deg = math.degrees(
            math.atan2(
                math.sin(e_r),
                math.cos(e_r) + math.tan(phi) * math.tan(math.radians(dec)),
            )
        )
        return normalize_angle(90.0 - m_deg)
    dsa = semiarc_degrees_for_declination(latitude, dec)
    if dsa <= 0.0 or dsa >= 180.0:
        return None
    hour_angle = normalize_signed_angle(armc - ra)
    pos, _ = mundane_semiarc_position(hour_angle=hour_angle, semiarc_degrees=dsa)
    return pos


def _mundane_direct_arc(
    prom_ra: float,
    prom_dec: float,
    target_c: float,
    *,
    method: str,
    armc: float,
    latitude: float,
) -> float | None:
    """Return exact direct equatorial ΔRAMC [0, 360) for promissor to reach target_c in mundo."""
    canon = method
    if canon == "equatorial":
        return (prom_ra + target_c - 90.0 - armc) % 360.0
    if canon == "alcabitius":
        steps = 24
        step = 360.0 / steps
        for idx in range(steps):
            a0 = (armc + idx * step) % 360.0
            a1 = (armc + (idx + 1) * step) % 360.0
            c0 = _alcabitius_circle_coordinate(
                prom_ra, prom_dec, armc=a0, latitude=latitude
            )
            c1 = _alcabitius_circle_coordinate(
                prom_ra, prom_dec, armc=a1, latitude=latitude
            )
            if c0 is None or c1 is None:
                return None
            d0 = normalize_signed_angle(c0 - target_c)
            d1 = normalize_signed_angle(c1 - target_c)
            if abs(d1 - d0) < 90.0 and (d0 == 0.0 or (d0 <= 0.0 <= d1)):
                lo, hi = idx * step, (idx + 1) * step
                for _ in range(44):
                    mid = 0.5 * (lo + hi)
                    cm = _alcabitius_circle_coordinate(
                        prom_ra, prom_dec, armc=(armc + mid) % 360.0, latitude=latitude
                    )
                    if cm is None:
                        return None
                    dm = normalize_signed_angle(cm - target_c)
                    if dm == 0.0 or (hi - lo) < 1e-11:
                        return mid % 360.0
                    if dm < 0.0:
                        lo = mid
                    else:
                        hi = mid
                return (0.5 * (lo + hi)) % 360.0
        return None
    if canon == "regiomontanus":
        m_rad = math.radians(90.0 - target_c)
        tan_phi = math.tan(math.radians(latitude))
        u_p = tan_phi * math.sin(m_rad) * math.tan(math.radians(prom_dec))
        if abs(u_p) >= 1.0:
            return None
        e_p_deg = math.degrees(m_rad + math.asin(u_p))
        return (prom_ra - armc - e_p_deg) % 360.0
    if canon == "campanus":
        c_rad = math.radians(90.0 - target_c)
        phi = math.radians(latitude)
        cos_c = math.cos(c_rad)
        sin_c = math.sin(c_rad)
        r_den = math.hypot(cos_c, sin_c * math.cos(phi))
        if r_den < 1e-12:
            return None
        theta = math.atan2(sin_c * math.cos(phi), cos_c)
        u_p = (sin_c * math.sin(phi) * math.tan(math.radians(prom_dec))) / r_den
        if abs(u_p) >= 1.0:
            return None
        e_p_deg = math.degrees(theta + math.asin(u_p))
        return (prom_ra - armc - e_p_deg) % 360.0
    dsa_p = semiarc_degrees_for_declination(latitude, prom_dec)
    if dsa_p <= 0.0 or dsa_p >= 180.0:
        return None
    hour_target = hour_angle_from_mundane_coordinate(target_c, semiarc_degrees=dsa_p)
    return (prom_ra + hour_target - armc) % 360.0


def primary_direction_aspect_meta(aspect_degree: int) -> tuple[str, str]:
    meta = ASPECT_DEGREE_TO_META.get(aspect_degree)
    if meta is not None:
        return meta
    return f"{aspect_degree}deg", f"{aspect_degree}°"


def normalize_primary_direction_aspects(pd_aspects: list[int] | None) -> list[int]:
    if not pd_aspects:
        return PRIMARY_DIRECTION_DEFAULT_ASPECTS.copy()
    normalized: list[int] = []
    for value in pd_aspects:
        try:
            degree = int(float(value)) % 360
        except (TypeError, ValueError):
            continue
        if degree not in normalized:
            normalized.append(degree)
    return normalized or PRIMARY_DIRECTION_DEFAULT_ASPECTS.copy()


def primary_direction_aspect_variants(aspect_degree: int) -> list[float]:
    if aspect_degree in {0, 180}:
        return [float(aspect_degree)]
    return [float(aspect_degree), float((360 - aspect_degree) % 360)]


def build_primary_direction_coordinate_entry(
    *,
    item_key: str,
    item_label: str,
    coordinate_degrees: Angle,
    coordinate_system: str,
    coordinate_label: str,
    arc_applied_degrees: Angle = 0.0,
) -> dict[str, Any]:
    normalized_coordinate = normalize_angle(float(coordinate_degrees))
    return {
        "key": item_key,
        "label": item_label,
        "coordinate_system": coordinate_system,
        "coordinate_label": coordinate_label,
        "coordinate_degrees": normalized_coordinate,
        "arc_applied_degrees": float(arc_applied_degrees),
    }


def _relative_years_distance(relative_years: SupportsAbs[Angle]) -> Angle:
    return abs(relative_years)


def primary_direction_timing_phase(relative_years: Angle) -> tuple[str, str]:
    if _relative_years_distance(relative_years) <= PRIMARY_DIRECTION_EXACT_WINDOW_YEARS:
        phase = "exact"
    elif relative_years < 0:
        phase = "past"
    else:
        phase = "future"
    return phase, PRIMARY_DIRECTION_TIMING_PHASE_LABELS[phase]


def _extract_all_natal_points(
    birth_info: AstroBirthInfo,
    natal_subject: Any,
    context: PrimaryDirectionEquatorialContext | None,
    *,
    natal_lots: Mapping[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, float], dict[str, float], dict[str, tuple[float, float]]]:
    """Return (ecliptic_longitudes, ecliptic_latitudes, ra_dec_pairs) for all PD points."""
    longitudes = extract_reference_longitudes(natal_subject)
    latitudes: dict[str, float] = {}
    for name in TIMING_POINT_NAMES:
        pt = getattr(natal_subject, point_attribute_name(name), None)
        latitudes[name] = float(getattr(pt, "latitude", 0.0) or 0.0)
    if is_ascendant_resolved(natal_subject):
        lots = (
            dict(natal_lots)
            if natal_lots is not None
            else build_lot_payloads(natal_subject)
        )
        for lot_key, payload in lots.items():
            p_name = LOT_POINT_NAMES[lot_key]
            longitudes[p_name] = float(payload["longitude"])
            latitudes[p_name] = 0.0
    for cusp_name in PRIMARY_DIRECTION_SIGNIFICATOR_CUSPS:
        pt = getattr(natal_subject, point_attribute_name(cusp_name), None)
        if pt is not None:
            longitudes[cusp_name] = normalize_angle(float(pt.abs_pos))
            latitudes[cusp_name] = 0.0

    equatorial: dict[str, tuple[float, float]] = {}
    offset = getattr(natal_subject, "calculation_basis", {}).get(
        "ayanamsa_degrees",
        getattr(natal_subject, "calculation_basis", {}).get("ayanamsha_degrees", 0.0),
    )
    if context is not None and swe is not None:
        for name, lon in longitudes.items():
            if name in SWISSEPH_PLANET_IDS:
                equatorial[name] = point_equatorial_position(
                    name, natal_subject, context=context
                )
            elif name == "midheaven":
                equatorial[name] = project_absolute_degree_to_equatorial(
                    lon + offset,
                    obliquity=context.obliquity,
                    longitude_origin=context.longitude_origin,
                )
            else:
                equatorial[name] = project_absolute_degree_to_equatorial(
                    lon + offset,
                    obliquity=context.obliquity,
                    longitude_origin=context.longitude_origin,
                )
    return longitudes, latitudes, equatorial


@dataclass(frozen=True)
class _PrimaryDirectionEvent:
    chronological_key: tuple[float, float, str, str]
    relative_years: float
    payload: dict[str, Any]

    @property
    def proximity_key(self) -> tuple[float, float, float]:
        age_years, arc, _, _ = self.chronological_key
        return abs(self.relative_years), age_years, arc


@dataclass(frozen=True)
class PrimaryDirectionAnalysis:
    payload: dict[str, Any]
    current_arc: float
    context: PrimaryDirectionEquatorialContext | None = None
    equatorial: Mapping[str, tuple[float, float]] | None = None
    natal_lots: Mapping[str, dict[str, Any]] | None = None


def build_primary_directions_payload(
    birth_info: AstroBirthInfo,
    natal_subject: Any,
    *,
    analysis_datetime: datetime,
    pd_method: str = "placidus",
    pd_time_key: str = "ptolemy",
    pd_type: Literal["direct", "converse"] = "direct",
    pd_aspects: list[int] | None = None,
    max_age_years: float = PRIMARY_DIRECTION_MAX_AGE_YEARS,
    current_window_size: int = 6,
    direction_mode: str = "zodiacal",
    natal_lots: Mapping[str, dict[str, Any]] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    return build_primary_direction_analysis(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        pd_method=pd_method,
        pd_time_key=pd_time_key,
        pd_type=pd_type,
        pd_aspects=pd_aspects,
        max_age_years=max_age_years,
        current_window_size=current_window_size,
        direction_mode=direction_mode,
        natal_lots=natal_lots,
        window_start=window_start,
        window_end=window_end,
        lazy_omit=active_default_omit_paths(),
    ).payload


def build_primary_direction_analysis(
    birth_info: AstroBirthInfo,
    natal_subject: Any,
    *,
    analysis_datetime: datetime,
    pd_method: str = "placidus",
    pd_time_key: str = "ptolemy",
    pd_type: Literal["direct", "converse"] = "direct",
    pd_aspects: list[int] | None = None,
    max_age_years: float = PRIMARY_DIRECTION_MAX_AGE_YEARS,
    current_window_size: int = 6,
    direction_mode: str = "zodiacal",
    natal_lots: Mapping[str, dict[str, Any]] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    lazy_omit: frozenset[str] | None = None,
) -> PrimaryDirectionAnalysis:
    coordinate_system, coordinate_label = primary_direction_coordinate_meta(pd_method)
    approximation, approximation_label = primary_direction_approximation_meta(pd_method)
    precision, backend = primary_direction_coordinate_runtime_meta(pd_method)
    birth_utc = birth_info.utc_calendar
    birth_zone = birth_info.local_datetime.tzinfo
    assert birth_zone is not None
    aspects = normalize_primary_direction_aspects(pd_aspects)
    context = (
        build_primary_direction_equatorial_context(birth_info)
        if swe is not None
        else None
    )
    time_key_rate = (
        _dynamic_time_key_rate(pd_time_key, context, natal_subject)
        if context is not None
        else PRIMARY_DIRECTION_TIME_KEY_RATES.get(pd_time_key, 1.0)
    )
    current_age = calculate_age_years(birth_info, analysis_datetime)
    direction_label = "converse" if pd_type == "converse" else "direct"
    direction_label_zh = "逆推" if pd_type == "converse" else "顺推"
    sign_mult = -1.0 if pd_type == "converse" else 1.0
    is_sidereal = (
        str(getattr(natal_subject, "zodiac_type", "tropical")).casefold() == "sidereal"
    )
    uses_solar_bisection = (
        pd_time_key in {"van_dam", "solar_arc"}
        and context is not None
        and swe is not None
    )
    if uses_solar_bisection:
        assert context is not None
        current_arc = (
            _solar_time_key_motion(
                pd_time_key,
                context.tt.as_float(),
                current_age,
                sidereal=is_sidereal,
            )
            * sign_mult
        )
        solar_grid_t, solar_grid_arc = _build_solar_time_key_solver(
            pd_time_key,
            context.tt.as_float(),
            max_age_years,
            sidereal=is_sidereal,
        )
    else:
        current_arc = (current_age * time_key_rate or 0.0) * sign_mult
        solar_grid_t, solar_grid_arc = [], []

    resolved_natal_lots = (
        dict(natal_lots)
        if natal_lots is not None
        else (
            build_lot_payloads(natal_subject)
            if is_ascendant_resolved(natal_subject)
            else {}
        )
    )
    longitudes, latitudes, equatorial = _extract_all_natal_points(
        birth_info, natal_subject, context, natal_lots=resolved_natal_lots
    )
    offset = getattr(natal_subject, "calculation_basis", {}).get(
        "ayanamsa_degrees",
        getattr(natal_subject, "calculation_basis", {}).get("ayanamsha_degrees", 0.0),
    )

    coord_points: dict[str, dict[str, Any]] = {}
    coord_lots: dict[str, dict[str, Any]] = {}
    curr_coord_points: dict[str, dict[str, Any]] = {}
    curr_coord_lots: dict[str, dict[str, Any]] = {}
    diagnostics: dict[str, dict[str, Any]] = {}

    skip_coordinates = bool(
        lazy_omit is not None
        and {
            "coordinate_points",
            "coordinate_lots",
            "current_coordinate_points",
            "current_coordinate_lots",
            "coordinate_diagnostics",
        }.issubset(lazy_omit)
    )
    if skip_coordinates:
        has_coord_points = any(
            name in longitudes and name not in LOT_KEY_BY_POINT_NAME
            for name in [*TIMING_POINT_NAMES, *LOT_POINT_NAMES.values()]
        )
        has_coord_lots = any(
            name in longitudes and name in LOT_KEY_BY_POINT_NAME
            for name in [*TIMING_POINT_NAMES, *LOT_POINT_NAMES.values()]
        )
        has_diag = any(
            name in longitudes and name in equatorial and context is not None
            for name in [*TIMING_POINT_NAMES, *LOT_POINT_NAMES.values()]
        )
        if has_coord_points:
            coord_points = {"_omitted": {"_omitted": True}}
            curr_coord_points = {"_omitted": {"_omitted": True}}
        if has_coord_lots:
            coord_lots = {"_omitted": {"_omitted": True}}
            curr_coord_lots = {"_omitted": {"_omitted": True}}
        if has_diag:
            diagnostics = {"_omitted": {"_omitted": True}}
    else:
        for name in [*TIMING_POINT_NAMES, *LOT_POINT_NAMES.values()]:
            if name not in longitudes:
                continue
            if name in equatorial and context is not None:
                ra, dec = equatorial[name]
                dsa = semiarc_degrees_for_declination(birth_info.latitude, dec)
                diagnostics[name.lower()] = {
                    "right_ascension": round(ra, 4),
                    "declination": round(dec, 4),
                    "semiarc_degrees": round(dsa, 4),
                    "circumpolar": dsa <= 0.0 or dsa >= 180.0,
                }
                base_val = ra
                point_coord_sys, point_coord_lbl = "right_ascension", "赤经"
            else:
                base_val = longitudes[name]
                point_coord_sys, point_coord_lbl = "ecliptic_longitude", "黄经"
            lbl = LOT_LABELS.get(
                LOT_KEY_BY_POINT_NAME.get(name, ""), planet_label(name)
            )
            entry_n = build_primary_direction_coordinate_entry(
                item_key=name,
                item_label=lbl,
                coordinate_degrees=base_val,
                coordinate_system=point_coord_sys,
                coordinate_label=point_coord_lbl,
            )
            entry_c = build_primary_direction_coordinate_entry(
                item_key=name,
                item_label=lbl,
                coordinate_degrees=base_val + current_arc,
                coordinate_system=point_coord_sys,
                coordinate_label=point_coord_lbl,
                arc_applied_degrees=current_arc,
            )
            if name in LOT_KEY_BY_POINT_NAME:
                lk = LOT_KEY_BY_POINT_NAME[name]
                coord_lots[lk] = entry_n
                curr_coord_lots[lk] = entry_c
            else:
                coord_points[name.lower()] = entry_n
                curr_coord_points[name.lower()] = entry_c

    promissors = [p for p in PRIMARY_DIRECTION_PROMISSORS if p in longitudes]
    significators = [
        s
        for s in [*TIMING_POINT_NAMES, "fortune", *PRIMARY_DIRECTION_SIGNIFICATOR_CUSPS]
        if s in longitudes
    ]

    is_windowed = window_start is not None or window_end is not None
    lazy_hits = bool(
        not is_windowed
        and lazy_omit is not None
        and {"timeline", "past_window", "future_window"}.issubset(lazy_omit)
    )
    events: list[_PrimaryDirectionEvent] = []
    lazy_event_rows: list[
        tuple[
            float,
            float,
            str,
            str,
            float,
            str,
            str,
            float,
            bool,
            str,
            str,
            int,
            float,
        ]
    ] = []

    def _materialize_hit(
        age_years_val: float,
        arc_deg_val: float,
        prom_val: str,
        sig_val: str,
        rel_years_val: float,
        phase_val: str,
        phase_lbl_val: str,
        arc_applied_val: float,
        is_cusp_val: bool,
        aspect_key_val: str,
        aspect_lbl_val: str,
        aspect_deg_val: int,
        variant_val: float,
    ) -> dict[str, Any]:
        event_dt = ZonedCalendar(
            birth_utc.shifted(timedelta(days=age_years_val * TROPICAL_YEAR_DAYS)),
            birth_zone,
        ).require_datetime()
        sig_lbl_val = (
            f"第{HOUSE_NAME_TO_NUMBER[sig_val]}宫宫头"
            if is_cusp_val
            else LOT_LABELS.get(
                LOT_KEY_BY_POINT_NAME.get(sig_val, ""), planet_label(sig_val)
            )
        )
        prom_lbl_val = LOT_LABELS.get(
            LOT_KEY_BY_POINT_NAME.get(prom_val, ""), planet_label(prom_val)
        )
        return {
            "arc_degrees": arc_deg_val,
            "arc_applied_degrees": arc_applied_val,
            "promissor": prom_val,
            "promissor_label": prom_lbl_val,
            "significator": sig_val,
            "significator_label": sig_lbl_val,
            "aspect": aspect_key_val,
            "aspect_label": aspect_lbl_val,
            "aspect_degree": aspect_deg_val,
            "aspect_variant_degrees": variant_val,
            "event_age_years": age_years_val,
            "event_datetime": format_local_time_or_utc(event_dt, timespec="seconds"),
            "direction_mode": direction_label,
            "direction_mode_label": direction_label_zh,
            "pd_direction_mode": direction_mode,
            "coordinate_system": coordinate_system,
            "coordinate_label": coordinate_label,
            "relative_years_from_current": rel_years_val,
            "relative_arc_from_current": arc_applied_val - current_arc,
            "timing_phase": phase_val,
            "timing_phase_label": phase_lbl_val,
            "distance_from_current_years": abs(rel_years_val),
        }

    skipped_circumpolar: list[dict[str, str]] = []
    seen_hits: set[tuple[str, str, str, float]] = set()
    canon_method = pd_method

    for prom in promissors:
        prom_lon = longitudes[prom]
        prom_lat = latitudes.get(prom, 0.0)
        for sig in significators:
            if prom == sig:
                continue
            is_cusp_sig = sig in HOUSE_NAME_TO_NUMBER
            aspect_list = [0] if is_cusp_sig else aspects
            sig_ra, sig_dec = equatorial.get(sig, (longitudes[sig], 0.0))
            for aspect_deg in aspect_list:
                aspect_key, aspect_label_text = primary_direction_aspect_meta(
                    aspect_deg
                )
                for variant in primary_direction_aspect_variants(aspect_deg):
                    if prom == sig and variant == 0.0:
                        continue
                    arc_deg: float | None = None
                    if context is not None and swe is not None:
                        if direction_mode == "mundane":
                            prom_ra, prom_dec = equatorial[prom]
                            c_prom = _mundane_circle_coordinate(
                                prom_ra,
                                prom_dec,
                                method=canon_method,
                                armc=context.armc,
                                latitude=birth_info.latitude,
                            )
                            c_sig = _mundane_circle_coordinate(
                                sig_ra,
                                sig_dec,
                                method=canon_method,
                                armc=context.armc,
                                latitude=birth_info.latitude,
                            )
                            if c_prom is None or c_sig is None:
                                skipped_circumpolar.append(
                                    {
                                        "promissor": prom,
                                        "significator": sig,
                                        "reason": "circumpolar",
                                    }
                                )
                                continue
                            # In mundane mode, 90° equals 1 quadrant (semi-arc); invert to exact ΔRAMC.
                            # Alcabitius uses Gansten Ch.3 proportional significator pole for conjunctions.
                            if canon_method == "alcabitius" and variant == 0.0:
                                direct_arc, _ = _spherical_direct_arc(
                                    prom_ra,
                                    prom_dec,
                                    sig_ra,
                                    sig_dec,
                                    method=canon_method,
                                    armc=context.armc,
                                    latitude=birth_info.latitude,
                                    sig_name=sig,
                                )
                            else:
                                target_c = (c_sig + variant) % 360.0
                                direct_arc = _mundane_direct_arc(
                                    prom_ra,
                                    prom_dec,
                                    target_c,
                                    method=canon_method,
                                    armc=context.armc,
                                    latitude=birth_info.latitude,
                                )
                            if direct_arc is None:
                                skipped_circumpolar.append(
                                    {
                                        "promissor": prom,
                                        "significator": sig,
                                        "reason": "circumpolar",
                                    }
                                )
                                continue
                            arc_deg = (
                                (-direct_arc) % 360.0
                                if pd_type == "converse"
                                else direct_arc
                            )
                        else:
                            # Zodiacal aspect point on ecliptic (exact latitude on conjunction)
                            target_prom_lon = (prom_lon + variant) % 360.0
                            target_prom_lat = prom_lat if aspect_deg == 0 else 0.0
                            if aspect_deg == 0 and prom in equatorial:
                                p_ra, p_dec = equatorial[prom]
                            else:
                                p_ra, p_dec = project_absolute_degree_to_equatorial(
                                    target_prom_lon + offset,
                                    obliquity=context.obliquity,
                                    longitude_origin=context.longitude_origin,
                                    ecliptic_latitude=target_prom_lat,
                                )
                            spherical_arc, skip_reason = _spherical_direct_arc(
                                p_ra,
                                p_dec,
                                sig_ra,
                                sig_dec,
                                method=canon_method,
                                armc=context.armc,
                                latitude=birth_info.latitude,
                                sig_name=sig,
                            )
                            if spherical_arc is None:
                                if len(skipped_circumpolar) < 50:
                                    skipped_circumpolar.append(
                                        {
                                            "promissor": prom,
                                            "significator": sig,
                                            "reason": skip_reason or "circumpolar",
                                        }
                                    )
                                continue
                            arc_deg = (
                                (-spherical_arc) % 360.0
                                if pd_type == "converse"
                                else spherical_arc
                            )
                    else:
                        target_lon = (longitudes[sig] + variant) % 360.0
                        arc_deg = (
                            (target_lon - prom_lon) % 360.0
                            if pd_type == "converse"
                            else (prom_lon - target_lon) % 360.0
                        )

                    if arc_deg is None:
                        continue
                    if uses_solar_bisection:
                        assert context is not None
                        age_years = _solve_solar_time_key_age(
                            pd_time_key,
                            context.tt.as_float(),
                            arc_deg,
                            solar_grid_t,
                            solar_grid_arc,
                            sidereal=is_sidereal,
                        )
                    else:
                        age_years = arc_deg / time_key_rate
                    if age_years <= 0.05 or age_years > max_age_years:
                        continue
                    dedupe = (prom, sig, aspect_key, round(age_years, 5))
                    if dedupe in seen_hits:
                        continue
                    seen_hits.add(dedupe)
                    rel_years = age_years - current_age
                    phase, phase_lbl = primary_direction_timing_phase(rel_years)
                    arc_applied = -arc_deg if pd_type == "converse" else arc_deg
                    if lazy_hits:
                        lazy_event_rows.append(
                            (
                                age_years,
                                arc_deg,
                                prom,
                                sig,
                                rel_years,
                                phase,
                                phase_lbl,
                                arc_applied,
                                is_cusp_sig,
                                aspect_key,
                                aspect_label_text,
                                aspect_deg,
                                variant,
                            )
                        )
                    else:
                        hit_payload = _materialize_hit(
                            age_years,
                            arc_deg,
                            prom,
                            sig,
                            rel_years,
                            phase,
                            phase_lbl,
                            arc_applied,
                            is_cusp_sig,
                            aspect_key,
                            aspect_label_text,
                            aspect_deg,
                            variant,
                        )
                        events.append(
                            _PrimaryDirectionEvent(
                                (age_years, arc_deg, prom, sig),
                                rel_years,
                                hit_payload,
                            )
                        )

    if lazy_hits:
        lazy_event_rows.sort(key=lambda row: (row[0], row[1], row[2], row[3]))
        total_timeline_count = len(lazy_event_rows)
        all_prox_rows = sorted(
            lazy_event_rows, key=lambda row: (abs(row[4]), row[0], row[1])
        )
        current_window = [
            _materialize_hit(*row) for row in all_prox_rows[:current_window_size]
        ]
        current_window_total_count = total_timeline_count
        past_window_total_count = sum(1 for row in lazy_event_rows if row[5] == "past")
        future_window_total_count = sum(
            1 for row in lazy_event_rows if row[5] in ("future", "exact")
        )
        all_exact_rows = sorted(
            (row for row in lazy_event_rows if row[5] == "exact"),
            key=lambda row: (abs(row[4]), row[0], row[1]),
        )
        exact_window = [
            _materialize_hit(*row) for row in all_exact_rows[:current_window_size]
        ]
        exact_window_total_count = len(all_exact_rows)
        timeline = [{"_omitted": True}] if total_timeline_count else []
        past_window = [{"_omitted": True}] if past_window_total_count else []
        future_window = [{"_omitted": True}] if future_window_total_count else []
    else:
        events.sort(key=lambda item: item.chronological_key)
        full_timeline = [e.payload for e in events]
        total_timeline_count = len(full_timeline)
        if is_windowed:
            timeline = [
                item
                for item in full_timeline
                if overlaps_window(
                    item["event_datetime"],
                    item["event_datetime"],
                    window_start,
                    window_end,
                )
            ]
        else:
            timeline = full_timeline
        all_proximity = sorted(events, key=lambda item: item.proximity_key)
        current_window = [e.payload for e in all_proximity[:current_window_size]]
        current_window_total_count = len(all_proximity)
        phase_size = max(3, current_window_size // 2)
        all_past = sorted(
            (e for e in events if e.payload["timing_phase"] == "past"),
            key=lambda item: item.chronological_key[0],
            reverse=True,
        )
        past_window = [e.payload for e in all_past[:phase_size]]
        past_window_total_count = len(all_past)
        all_future = [
            e for e in events if e.payload["timing_phase"] in ("future", "exact")
        ]
        future_window = [e.payload for e in all_future[:phase_size]]
        future_window_total_count = len(all_future)
        all_exact = sorted(
            (e for e in events if e.payload["timing_phase"] == "exact"),
            key=lambda item: item.proximity_key,
        )
        exact_window = [e.payload for e in all_exact[:current_window_size]]
        exact_window_total_count = len(all_exact)

    payload = {
        "method": pd_method,
        "canonical_method": canon_method,
        "method_label": primary_direction_method_label(pd_method),
        "time_key": pd_time_key,
        "time_key_label": pd_time_key,
        "time_key_rate": time_key_rate,
        "pd_type": pd_type,
        "direction_mode": direction_label,
        "direction_mode_label": direction_label_zh,
        "pd_direction_mode": direction_mode,
        "coordinate_system": coordinate_system,
        "coordinate_label": coordinate_label,
        "approximation": approximation,
        "approximation_label": approximation_label,
        "coordinate_precision": precision,
        "coordinate_backend": backend,
        "coordinate_diagnostics": diagnostics,
        "coordinate_points": coord_points,
        "coordinate_lots": coord_lots,
        "current_coordinate_points": curr_coord_points,
        "current_coordinate_lots": curr_coord_lots,
        "promissors": promissors,
        "significators": significators,
        "aspect_angles": aspects,
        "current_age_years": float(current_age),
        "current_arc_degrees": float(current_arc),
        "current_arc_absolute_degrees": abs(float(current_arc)),
        "current_window": current_window,
        "current_window_total_count": current_window_total_count,
        "past_window": past_window,
        "past_window_total_count": past_window_total_count,
        "future_window": future_window,
        "future_window_total_count": future_window_total_count,
        "exact_window": exact_window,
        "exact_window_total_count": exact_window_total_count,
        "timeline": timeline,
        "total_timeline_count": total_timeline_count,
        "skipped_circumpolar_count": len(skipped_circumpolar),
    }
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return PrimaryDirectionAnalysis(
        payload=payload,
        current_arc=float(current_arc),
        context=context,
        equatorial=equatorial,
        natal_lots=resolved_natal_lots,
    )


def _direct_point_ecliptic_longitude(
    *,
    pt_name: str,
    natal_lon: float,
    natal_lat: float,
    natal_ra: float,
    natal_dec: float,
    arc_float: float,
    canon_method: str,
    context: PrimaryDirectionEquatorialContext,
    latitude: float,
    zodiac_offset: float,
) -> float:
    if abs(arc_float) <= 1e-12:
        return normalize_angle(natal_lon)
    eq_guess, _ = project_equatorial_to_ecliptic(
        natal_ra + arc_float,
        natal_dec,
        obliquity=context.obliquity,
        longitude_origin=context.longitude_origin,
        zodiac_offset=zodiac_offset,
    )
    if canon_method == "equatorial":
        return eq_guess
    arc_target = arc_float % 360.0

    def _residual(test_lon: float) -> float | None:
        p_ra, p_dec = project_absolute_degree_to_equatorial(
            normalize_angle(test_lon) + zodiac_offset,
            obliquity=context.obliquity,
            longitude_origin=context.longitude_origin,
            ecliptic_latitude=natal_lat,
        )
        solved_arc, _ = _spherical_direct_arc(
            p_ra,
            p_dec,
            natal_ra,
            natal_dec,
            method=canon_method,
            armc=context.armc,
            latitude=latitude,
            sig_name=pt_name,
        )
        if solved_arc is None:
            return None
        return normalize_signed_angle(solved_arc - arc_target)

    for half_width in (15.0, 35.0, 75.0):
        lo = eq_guess - half_width
        hi = eq_guess + half_width
        f_lo = _residual(lo)
        f_hi = _residual(hi)
        if f_lo is not None and f_hi is not None and f_lo * f_hi <= 0.0:
            for _ in range(40):
                mid = 0.5 * (lo + hi)
                f_mid = _residual(mid)
                if f_mid is None:
                    break
                if f_mid == 0.0:
                    return normalize_angle(mid)
                if (f_lo < 0.0 and f_mid < 0.0) or (f_lo > 0.0 and f_mid > 0.0):
                    lo, f_lo = mid, f_mid
                else:
                    hi = mid
            return normalize_angle(0.5 * (lo + hi))
    prev_lon = 0.0
    prev_f = _residual(prev_lon)
    for deg in range(10, 361, 10):
        curr_lon = float(deg)
        curr_f = _residual(curr_lon)
        if (
            prev_f is not None
            and curr_f is not None
            and abs(curr_f - prev_f) < 90.0
            and (prev_f == 0.0 or curr_f == 0.0 or prev_f * curr_f < 0.0)
        ):
            lo, hi, f_lo = prev_lon, curr_lon, prev_f
            for _ in range(40):
                mid = 0.5 * (lo + hi)
                f_mid = _residual(mid)
                if f_mid is None:
                    break
                if f_mid == 0.0:
                    return normalize_angle(mid)
                if (f_lo < 0.0 and f_mid < 0.0) or (f_lo > 0.0 and f_mid > 0.0):
                    lo, f_lo = mid, f_mid
                else:
                    hi = mid
            return normalize_angle(0.5 * (lo + hi))
        prev_lon, prev_f = curr_lon, curr_f
    return eq_guess


def build_primary_direction_chart_payload(
    birth_info: AstroBirthInfo,
    natal_subject: Any,
    *,
    analysis_datetime: datetime,
    pd_method: str,
    pd_time_key: str,
    pd_type: Literal["direct", "converse"],
    direction_mode: str = "zodiacal",
    coordinate_system: str,
    coordinate_label: str,
    approximation: str,
    approximation_label: str,
    coordinate_precision: str,
    coordinate_backend: str,
    coordinate_diagnostics: dict[str, dict[str, Any]],
    coordinate_points: dict[str, dict[str, Any]],
    coordinate_lots: dict[str, dict[str, Any]],
    current_coordinate_points: dict[str, dict[str, Any]],
    current_coordinate_lots: dict[str, dict[str, Any]],
    current_arc_degrees: Angle,
    current_hits: list[dict[str, Any]],
    exact_hits: list[dict[str, Any]] | None = None,
    hits_total_count: int | None = None,
    exact_hits_total_count: int | None = None,
    natal_lots: Mapping[str, dict[str, Any]] | None = None,
    context: PrimaryDirectionEquatorialContext | None = None,
    equatorial: Mapping[str, tuple[float, float]] | None = None,
    embedded_in_western_timing: bool = False,
    include_shared_primary_directions: bool = False,
    window_start: str | None = None,
    window_end: str | None = None,
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    natal_points = extract_reference_points(natal_subject)
    resolved_natal_lots = (
        dict(natal_lots)
        if natal_lots is not None
        else (
            build_lot_payloads(natal_subject)
            if is_ascendant_resolved(natal_subject)
            else {}
        )
    )
    arc_float = float(current_arc_degrees)
    asc_sign = (
        normalize_sign_name(natal_subject.ascendant.sign)
        if is_ascendant_resolved(natal_subject)
        else None
    )
    resolved_context = (
        context
        if context is not None
        else (
            build_primary_direction_equatorial_context(birth_info)
            if swe is not None
            else None
        )
    )
    offset = getattr(natal_subject, "calculation_basis", {}).get(
        "ayanamsa_degrees",
        getattr(natal_subject, "calculation_basis", {}).get("ayanamsha_degrees", 0.0),
    )
    canon_method = pd_method
    asc_resolved = is_ascendant_resolved(natal_subject)

    directed_asc_lon: float | None = None
    directed_mc_lon: float | None = None
    directed_houses: list[dict[str, Any]] = []
    if resolved_context is not None and swe is not None:
        directed_armc = (resolved_context.armc + arc_float) % 360.0
        if asc_resolved:
            h_code = getattr(natal_subject, "houses_system_identifier", "P").encode(
                "ascii"
            )
            directed_asc_lon, directed_mc_lon, directed_cusp_lons = (
                primary_direction_houses_armc(
                    armc=directed_armc,
                    latitude=birth_info.latitude,
                    obliquity=resolved_context.obliquity,
                    house_code=h_code,
                    longitude_origin=resolved_context.longitude_origin,
                    zodiac_offset=offset,
                    high_latitude_fallback=high_latitude_fallback,
                )
            )
            for idx, cusp_lon in enumerate(directed_cusp_lons):
                cusp_pt = longitude_to_point_dict(f"house_{idx + 1}", cusp_lon)
                directed_houses.append(
                    {
                        "house": idx + 1,
                        "cusp_longitude": cusp_pt["longitude"],
                        "sign": cusp_pt["sign"],
                        "sign_zh": cusp_pt["sign_zh"],
                    }
                )
        else:
            directed_mc_lon = directed_midheaven_longitude(
                armc=directed_armc,
                obliquity=resolved_context.obliquity,
                longitude_origin=resolved_context.longitude_origin,
                zodiac_offset=offset,
            )

    directed_points: dict[str, dict[str, Any]] = {}
    for pt_name in extract_reference_longitudes(natal_subject):
        if pt_name == "ascendant" and directed_asc_lon is not None:
            lon = directed_asc_lon
        elif pt_name == "midheaven" and directed_mc_lon is not None:
            lon = directed_mc_lon
        elif resolved_context is not None and swe is not None:
            if equatorial is not None and pt_name in equatorial:
                ra, dec = equatorial[pt_name]
            else:
                ra, dec = point_equatorial_position(
                    pt_name, natal_subject, context=resolved_context
                )
            pt_obj = getattr(natal_subject, point_attribute_name(pt_name), None)
            pt_lat = float(getattr(pt_obj, "latitude", 0.0) or 0.0)
            lon = _direct_point_ecliptic_longitude(
                pt_name=pt_name,
                natal_lon=point_absolute_position(natal_subject, pt_name),
                natal_lat=pt_lat,
                natal_ra=ra,
                natal_dec=dec,
                arc_float=arc_float,
                canon_method=canon_method,
                context=resolved_context,
                latitude=birth_info.latitude,
                zodiac_offset=offset,
            )
        else:
            lon = normalize_angle(
                point_absolute_position(natal_subject, pt_name) + arc_float
            )
        directed_points[pt_name.lower()] = longitude_to_point_dict(pt_name, lon)

    directed_lots: dict[str, dict[str, Any]] = {}
    for lot_key, lot_data in resolved_natal_lots.items():
        base_lon = float(lot_data["longitude"])
        lot_point_name = LOT_POINT_NAMES[lot_key]
        if resolved_context is not None and swe is not None:
            if equatorial is not None and lot_point_name in equatorial:
                ra, dec = equatorial[lot_point_name]
            else:
                ra, dec = project_absolute_degree_to_equatorial(
                    base_lon + offset,
                    obliquity=resolved_context.obliquity,
                    longitude_origin=resolved_context.longitude_origin,
                )
            lon = _direct_point_ecliptic_longitude(
                pt_name=lot_point_name,
                natal_lon=base_lon,
                natal_lat=0.0,
                natal_ra=ra,
                natal_dec=dec,
                arc_float=arc_float,
                canon_method=canon_method,
                context=resolved_context,
                latitude=birth_info.latitude,
                zodiac_offset=offset,
            )
        else:
            lon = normalize_angle(base_lon + arc_float)
        directed_lots[lot_key] = {
            **longitude_to_point_dict(lot_point_name, lon),
            "lot": lot_key,
            "lot_label": LOT_LABELS[lot_key],
        }

    sign_changes: list[dict[str, Any]] = []
    for pt_name in TIMING_POINT_NAMES:
        np = natal_points.get(pt_name)
        dp = directed_points.get(pt_name)
        if np and dp and np["sign"] != dp["sign"]:
            sign_changes.append(
                {
                    "id": pt_name,
                    "label_zh": planet_label(pt_name),
                    "from_sign": np["sign"],
                    "from_sign_label": np["sign_zh"],
                    "to_sign": dp["sign"],
                    "to_sign_label": dp["sign_zh"],
                }
            )

    bounds_overlay: dict[str, Any] = {
        "system": PRIMARY_DIRECTION_BOUNDS_SYSTEM,
        "system_label": PRIMARY_DIRECTION_BOUNDS_LABEL,
        "enabled": True,
        "points": {
            name_key: {
                "id": p.get("id", name_key),
                "label_zh": p.get("label_zh"),
                "sign": p["sign"],
                "degree_in_sign": p["degree_in_sign"],
                **resolve_egyptian_bound(p["sign"], p["degree_in_sign"]),
            }
            for name_key, p in directed_points.items()
        },
        "lots": {
            lk: {
                "id": lk,
                "label_zh": lot_entry.get("lot_label"),
                "sign": lot_entry["sign"],
                "degree_in_sign": lot_entry["degree_in_sign"],
                **resolve_egyptian_bound(
                    lot_entry["sign"], lot_entry["degree_in_sign"]
                ),
            }
            for lk, lot_entry in directed_lots.items()
        },
    }

    resolved_exact_hits = (
        list(exact_hits)
        if exact_hits is not None
        else [item for item in current_hits if item.get("timing_phase") == "exact"]
    )
    resolved_hits = list(current_hits)
    if window_start is not None or window_end is not None:
        resolved_hits = [
            item
            for item in resolved_hits
            if overlaps_window(
                item["event_datetime"], item["event_datetime"], window_start, window_end
            )
        ]
        resolved_exact_hits = [
            item
            for item in resolved_exact_hits
            if overlaps_window(
                item["event_datetime"], item["event_datetime"], window_start, window_end
            )
        ]
    payload: dict[str, Any] = {
        "analysis_datetime": analysis_datetime.isoformat(),
        "method": pd_method,
        "method_label": primary_direction_method_label(pd_method),
        "time_key": pd_time_key,
        "time_key_label": pd_time_key,
        "pd_type": pd_type,
        "direction_mode": "converse" if pd_type == "converse" else "direct",
        "direction_mode_label": "逆推" if pd_type == "converse" else "顺推",
        "pd_direction_mode": direction_mode,
        "coordinate_system": coordinate_system,
        "coordinate_label": coordinate_label,
        "current_arc_degrees": arc_float,
        "current_arc_absolute_degrees": abs(arc_float),
        "approximation": approximation,
        "approximation_label": approximation_label,
        "coordinate_precision": coordinate_precision,
        "coordinate_backend": coordinate_backend,
        "exact_aspects": resolved_exact_hits,
        "exact_aspects_total_count": (
            exact_hits_total_count
            if exact_hits_total_count is not None
            else len(resolved_exact_hits)
        ),
        "bounds_overlay": bounds_overlay,
        "directed_points": directed_points,
        "directed_lots": directed_lots,
        "directed_houses": directed_houses,
        "sign_changes": sign_changes,
        "directed_ascendant": directed_points.get("ascendant"),
        "directed_midheaven": directed_points.get("midheaven"),
        "aspects": resolved_hits,
        "aspects_total_count": (
            hits_total_count if hits_total_count is not None else len(resolved_hits)
        ),
        "asc_sign": asc_sign,
    }
    if len(resolved_hits) < payload["aspects_total_count"]:
        payload["aspects_truncated"] = True
    if len(resolved_exact_hits) < payload["exact_aspects_total_count"]:
        payload["exact_aspects_truncated"] = True
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    if not embedded_in_western_timing:
        payload.update(
            {
                "coordinate_diagnostics": coordinate_diagnostics,
                "natal_coordinate_points": coordinate_points,
                "natal_coordinate_lots": coordinate_lots,
                "directed_coordinate_points": current_coordinate_points,
                "directed_coordinate_lots": current_coordinate_lots,
                "coordinate_hits": resolved_hits,
            }
        )
    elif not include_shared_primary_directions:
        payload.update(
            {
                "coordinate_diagnostics": coordinate_diagnostics,
                "directed_coordinate_points": current_coordinate_points,
                "directed_coordinate_lots": current_coordinate_lots,
            }
        )
    return payload
