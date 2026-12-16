"""Shared equatorial context, time-key rates, and ARMC house primitives."""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, cos, degrees, radians, sin

from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.cartesian import Matrix
from fatebridge.core.astro.earth_attitude import earth_attitude
from fatebridge.core.astro.geometry import normalize_angle
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.ut1_epoch import UT1Instant
from fatebridge.core.ephemeris_runtime import (
    EPHEMERIS_LOCK,
    _ensure_thread_ephemeris_path,
    native_ephemeris_errors,
    swe,
)

PRIMARY_DIRECTION_TIME_KEY_RATES: dict[str, float] = {
    "ptolemy": 1.0,
    "naibod": 0.98564733,
    "cardan": 0.98666667,
    "solar_arc": 0.98564733,
    "van_dam": 0.98564733,
}


@dataclass(frozen=True)
class PrimaryDirectionEquatorialContext:
    ut1: UT1Instant
    tt: TTInstant
    obliquity: float
    longitude_origin: float
    armc: float
    native_to_house: Matrix | None = None

    @property
    def julian_day(self) -> float:
        return self.ut1.as_float()


def build_primary_direction_equatorial_context(
    birth_info: AstroBirthInfo,
) -> PrimaryDirectionEquatorialContext:
    times = birth_info.time_scales
    if times.tt is None:
        raise ModuleNotFoundError("Swiss Ephemeris is required for primary directions")
    attitude = earth_attitude(swe, times.ut1, julian_day_tt=times.tt)
    armc = (attitude.house_sidereal_degrees + birth_info.longitude) % 360
    return PrimaryDirectionEquatorialContext(
        times.ut1,
        times.tt,
        attitude.reduction.house_obliquity,
        attitude.reduction.house_longitude_origin,
        float(armc),
        attitude.reduction.native_to_house,
    )


def directed_midheaven_longitude(
    *,
    armc: float,
    obliquity: float,
    longitude_origin: float = 0.0,
    zodiac_offset: float = 0.0,
) -> float:
    """Return the ecliptic longitude whose right ascension is the directed ARMC."""
    theta, epsilon = radians(armc % 360.0), radians(obliquity)
    longitude = degrees(atan2(sin(theta), cos(theta) * cos(epsilon)))
    return normalize_angle(longitude + longitude_origin - zodiac_offset)


def primary_direction_houses_armc(
    *,
    armc: float,
    latitude: float,
    obliquity: float,
    house_code: bytes = b"P",
    longitude_origin: float = 0.0,
    zodiac_offset: float = 0.0,
    high_latitude_fallback: str = "error",
) -> tuple[float, float, list[float]]:
    """Compute (ascendant, midheaven, 12 house cusps) at a directed ARMC via swe.houses_armc."""
    if swe is None:
        raise ModuleNotFoundError(
            "Swiss Ephemeris is required for primary direction houses"
        )
    code = house_code.upper()
    query_code = b"E" if code == b"W" else house_code
    with EPHEMERIS_LOCK:
        _ensure_thread_ephemeris_path()
        try:
            cusp_values, angle_values = swe.houses_armc(
                armc % 360.0,
                latitude,
                obliquity,
                query_code,
                0.0,
            )
        except native_ephemeris_errors(swe) as err:
            if high_latitude_fallback not in {"porphyry", "whole_sign"}:
                raise ValueError(
                    f"当前高纬度 ({latitude}°) 下主限法宫头无法解析；请改用 porphyry / whole_sign 回退。"
                ) from err
            fb_code = b"W" if high_latitude_fallback == "whole_sign" else b"O"
            cusp_values, angle_values = swe.houses_armc(
                armc % 360.0,
                latitude,
                obliquity,
                fb_code,
                0.0,
            )
            if fb_code == b"W":
                code = b"W"
        if query_code != b"E" and abs(latitude) >= 90.0 - obliquity:
            _, angle_values = swe.houses_armc(
                armc % 360.0,
                latitude,
                obliquity,
                b"E",
                0.0,
            )
    asc_lon = normalize_angle(float(angle_values[0]) + longitude_origin - zodiac_offset)
    mc_lon = directed_midheaven_longitude(
        armc=armc,
        obliquity=obliquity,
        longitude_origin=longitude_origin,
        zodiac_offset=zodiac_offset,
    )
    if code == b"W":
        first_cusp = float((int(asc_lon // 30.0) % 12) * 30.0)
        cusps = [normalize_angle(first_cusp + i * 30.0) for i in range(12)]
    else:
        cusps = [
            normalize_angle(float(c) + longitude_origin - zodiac_offset)
            for c in cusp_values[:12]
        ]
    return asc_lon, mc_lon, cusps
