"""Angular, zodiacal and calendar geometry shared by chart families."""

from __future__ import annotations

import math
from bisect import bisect_right
from datetime import datetime
from fractions import Fraction
from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.core.astro.angle_definitions import ecliptic_horizon_angle_definition
from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.core.astro.continuous_lahiri import apparent_lahiri_origin
from fatebridge.core.astro.earth_attitude import analytic_earth_attitude
from fatebridge.core.astro.iers_ut1 import active_ut1
from fatebridge.core.astro.reference import NAKSHATRAS, SU28
from fatebridge.core.astro.time_scales import fallback_julian_day_tt
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.ut1_epoch import UT1Instant
from fatebridge.utils.errors import EphemerisSourceError

Angle = float | Fraction


def angle_fraction(value: Angle) -> Fraction:
    """Exact value of a supplied finite double, or an intermediate rational.

    This preserves numerical distinctions already present in the inputs. It
    does not reconstruct a decimal intention or add observational precision.
    """
    if isinstance(value, Fraction):
        return value
    if not math.isfinite(value):
        raise ValueError("Angle must be finite")
    return Fraction(value)


def angular_separation_fraction(first: Angle, second: Angle) -> Fraction:
    """Unsigned circular separation, before any rounding for delivery."""
    difference = (angle_fraction(first) - angle_fraction(second)) % 360
    return min(difference, 360 - difference)


def longitude_float(value: Fraction) -> float:
    """Nearest float on the same side of a 30/360-degree partition."""
    reduced = value % 360
    result = float(reduced)
    if result // 30 != reduced // 30:
        result = math.nextafter(result, -math.inf)
    return result


def normalize_angle(angle: float) -> float:
    if not math.isfinite(angle):
        raise ValueError("Angle must be finite")
    wrapped = angle % 360.0
    # A tiny negative double can round its modulo to 360.0. Keep the
    # representable result on the original side of the half-open boundary.
    return math.nextafter(360.0, 0.0) if wrapped == 360.0 else wrapped


def combine_longitudes_exact(*terms: Angle) -> Fraction:
    """Reduce a linear angle formula without rounding its working result.

    Exact arithmetic over the supplied doubles avoids losing a small residual
    at cancellation or while adding an unnecessary 360 degrees to a modulo.
    It adds no astronomical information beyond those supplied coordinates.
    """
    return sum((angle_fraction(term) for term in terms), Fraction()) % 360


def combine_longitudes(*terms: float) -> float:
    """Deliver a linear angle formula as a sign-preserving float."""
    return longitude_float(combine_longitudes_exact(*terms))


def _sin_deg(value: float) -> float:
    return math.sin(math.radians(value))


def _cos_deg(value: float) -> float:
    return math.cos(math.radians(value))


def _sign_name(longitude: float) -> str:
    return SIGNS[int(normalize_angle(longitude) // 30)]


def _degree_in_sign(longitude: float) -> float:
    return normalize_angle(longitude) % 30


def is_prograde_house_partition(house_cusps: list[float]) -> bool:
    """Whether labelled cusps form twelve disjoint forward zodiac intervals.

    Polar Regiomontanus/Polich-Page cusps can reverse or fold. Unwrapping
    those labels over multiple turns does not produce a house partition.
    """
    if len(house_cusps) != 12:
        raise ValueError("House placement requires twelve labelled cusps")
    if not all(math.isfinite(cusp) for cusp in house_cusps):
        raise ValueError("Angle must be finite")
    f_cusps = [cusp % 360.0 for cusp in house_cusps]
    safe = True
    wraps = 0
    for index in range(12):
        a = f_cusps[index]
        b = f_cusps[(index + 1) % 12]
        if a < 1e-9 or a > 360.0 - 1e-9 or abs(a - b) <= 1e-9:
            safe = False
            break
        if a >= b:
            wraps += 1
    if safe:
        return wraps == 1 and len(set(f_cusps)) == 12
    cusps = [Fraction(cusp) % 360 for cusp in house_cusps]
    return (
        len(set(cusps)) == 12
        and sum(cusps[index] >= cusps[(index + 1) % 12] for index in range(12)) == 1
    )


def _away_from_30_boundary(angle_mod_360: float) -> bool:
    rem = angle_mod_360 % 30.0
    return 1e-9 < rem < 30.0 - 1e-9 and angle_mod_360 < 360.0 - 1e-9


def _house_for_longitude(
    longitude: Angle,
    ascendant: float,
    house_system: str,
    house_cusps: list[float] | None = None,
    *,
    _cusps_validated: bool = False,
) -> int:
    if not math.isfinite(longitude) or not math.isfinite(ascendant):
        raise ValueError("Angle must be finite")
    is_float_lon = not isinstance(longitude, Fraction)
    if house_cusps:
        if not _cusps_validated and not is_prograde_house_partition(house_cusps):
            raise ValueError(
                "宫头不构成单圈顺行黄经区间，须使用声明的原生宫位投影，不能展开多圈或默认第十二宫"
            )
        if is_float_lon:
            lon_mod = float(longitude) % 360.0
            if 1e-9 < lon_mod < 360.0 - 1e-9:
                f_cusps = [cusp % 360.0 for cusp in house_cusps]
                if all(1e-9 < c < 360.0 - 1e-9 for c in f_cusps):
                    for index in range(1, 12):
                        if f_cusps[index] <= f_cusps[index - 1]:
                            f_cusps[index] += 360.0
                    lon_u = lon_mod + 360.0 if lon_mod < f_cusps[0] else lon_mod
                    if all(abs(lon_u - c) > 1e-9 for c in f_cusps):
                        return bisect_right(f_cusps, lon_u)
        continuous_cusps = [Fraction(cusp) % 360 for cusp in house_cusps]
        for index in range(1, 12):
            if continuous_cusps[index] <= continuous_cusps[index - 1]:
                continuous_cusps[index] += 360
        # Adding 360 to nextafter(60, -inf) can round it onto 420 and
        # promote house 12 to house 1. Compare the input doubles exactly.
        continuous_longitude = Fraction(longitude) % 360
        if continuous_longitude < continuous_cusps[0]:
            continuous_longitude += 360
        return bisect_right(continuous_cusps, continuous_longitude)
    if house_system == "whole_sign":
        if is_float_lon:
            asc_mod = ascendant % 360.0
            lon_mod = float(longitude) % 360.0
            if _away_from_30_boundary(asc_mod) and _away_from_30_boundary(lon_mod):
                return ((int(lon_mod // 30.0) - int(asc_mod // 30.0)) % 12) + 1
        asc_sign_index = int((Fraction(ascendant) % 360) // 30)
        sign_index = int((Fraction(longitude) % 360) // 30)
        return ((sign_index - asc_sign_index) % 12) + 1
    if is_float_lon:
        diff = (float(longitude) - ascendant) % 360.0
        if _away_from_30_boundary(diff):
            return int(diff // 30.0) + 1
    return int(((Fraction(longitude) - Fraction(ascendant)) % 360) // 30) + 1


def _sector13_for_longitude(longitude: float, ascendant: float) -> int:
    # Float subtraction/division can promote a point just below a cusp, and
    # rounding a negative tiny angle modulo 360 can even produce sector 14.
    relative = (Fraction(longitude) - Fraction(ascendant)) % 360
    return int(relative * 13 // 360) + 1


def native_lahiri_ayanamsha(
    julian_day_ut1: float | None = None,
    *,
    julian_day_tt: float | TTInstant | None = None,
) -> float:
    """Native apparent Lahiri offset; explicit TT is independent of UT1."""
    if julian_day_ut1 is not None and not math.isfinite(julian_day_ut1):
        raise ValueError("Finite UT1 Julian day required")
    if julian_day_tt is None and julian_day_ut1 is None:
        raise ValueError("A TT or UT1 Julian day is required")
    if runtime.swe is None:
        raise ModuleNotFoundError(
            "Swiss Ephemeris is required for native Lahiri coordinates"
        )
    selected = active_ut1.get()
    if julian_day_tt is None and selected is not None and julian_day_ut1 is not None:
        julian_day_tt = selected.tt_from_ut1(julian_day_ut1)
    if julian_day_tt is not None:
        julian_day_tt = TTInstant.from_value(julian_day_tt).as_float()
    try:
        with runtime.preserve_ephemeris_path():
            runtime.swe.set_sid_mode(runtime.swe.SIDM_LAHIRI, 0, 0)
            flags, value = (
                runtime.ephemeris_call(
                    "get_ayanamsa_ex", julian_day_tt, runtime.swe.FLG_SWIEPH
                )
                if julian_day_tt is not None
                else runtime.ephemeris_call(
                    "get_ayanamsa_ex_ut", julian_day_ut1, runtime.swe.FLG_SWIEPH
                )
            )
        if flags < 0 or not math.isfinite(value):
            raise RuntimeError("Native Lahiri ayanamsha unavailable")
        return float(value)
    except EphemerisSourceError:
        raise
    except runtime.native_ephemeris_errors() as error:
        raise RuntimeError("Native Lahiri ayanamsha unavailable") from error


def _ayanamsha(
    julian_day: float, *, julian_day_tt: float | TTInstant | None = None
) -> float:
    """Lahiri offset including nutation, for apparent tropical coordinates.

    New chart positions use native FLG_SIDEREAL. Legacy offset-based callers
    must also remove nutation rather than subtract the mean precession alone.
    The fallback uses the same complete mean-origin model as the continuous
    frame plus nutation, evaluated on the orbital provider's TT clock.
    """
    if runtime.swe is not None:
        try:
            return native_lahiri_ayanamsha(julian_day, julian_day_tt=julian_day_tt)
        except EphemerisSourceError:
            raise
        except (
            runtime.native_ephemeris_errors()
        ) as exc:  # pragma: no cover - swisseph runtime guard
            runtime._log_swe_runtime_failure("get_ayanamsa_ex_ut", exc)
    else:
        runtime._log_swe_runtime_failure(
            "get_ayanamsa_ex_ut",
            RuntimeError("swisseph unavailable; using sourced complete Lahiri origin"),
        )
    return apparent_lahiri_origin(fallback_julian_day_tt(julian_day, julian_day_tt))[0]


def _nakshatra(longitude: float) -> str:
    index = int((angle_fraction(longitude) % 360) * 27 // 360)
    return NAKSHATRAS[index]


def _su28(longitude: float) -> str:
    index = int((angle_fraction(longitude) % 360) * 28 // 360)
    return SU28[index]


def _week_ruler(target: datetime) -> str:
    weekday_index = target.weekday()
    return [
        "moon",
        "mars",
        "mercury",
        "jupiter",
        "venus",
        "saturn",
        "sun",
    ][weekday_index]


def _angles(
    julian_day: float | UT1Instant,
    longitude: float,
    latitude: float,
    *,
    julian_day_tt: float | TTInstant | None = None,
) -> dict[str, Any]:
    attitude = analytic_earth_attitude(
        julian_day, fallback_julian_day_tt(julian_day, julian_day_tt)
    )
    armc = combine_longitudes(attitude.equator.greenwich_sidereal_degrees, longitude)
    epsilon = attitude.true_obliquity
    ascendant = math.degrees(
        math.atan2(
            _cos_deg(armc),
            -(
                _sin_deg(armc) * _cos_deg(epsilon)
                + math.tan(math.radians(latitude)) * _sin_deg(epsilon)
            ),
        )
    )
    ascendant = normalize_angle(ascendant)
    # atan2 selects one of two antipodal horizon/ecliptic intersections. In
    # polar regions that branch can lie west of the supplied meridian. The
    # east projection of that candidate has the sign of this expression
    # (cos(latitude) is non-negative in the geographic latitude domain).
    # Select the eastern intersection, as in Swiss Ephemeris §6.4. This is a
    # geometric convention; at a geographic pole it is not a daily rising.
    east_orientation = _cos_deg(epsilon) + (
        math.tan(math.radians(latitude)) * _sin_deg(epsilon) * _sin_deg(armc)
    )
    if east_orientation < 0:
        ascendant = combine_longitudes(ascendant, 180.0)
    midheaven = math.degrees(
        math.atan2(
            _sin_deg(armc),
            _cos_deg(armc) * _cos_deg(epsilon),
        )
    )
    midheaven = normalize_angle(midheaven)
    result: dict[str, Any] = {"ascendant": ascendant, "midheaven": midheaven}
    definition = ecliptic_horizon_angle_definition(
        latitude=latitude,
        armc=armc,
        obliquity=epsilon,
        angle_method="approximate_angles",
    )
    if definition is not None:
        result["angle_definition"] = definition
    return result


def _cotrans_degrees(
    coords: tuple[float, float, float], obliquity_degrees: float
) -> tuple[float, float]:
    if runtime.swe is None:
        raise ModuleNotFoundError(
            "Swiss Ephemeris is required for ecliptic/equatorial coordinate transforms"
        )
    lon_or_ra, lat_or_dec, _ = runtime.swe.cotrans(coords, obliquity_degrees)
    return float(lon_or_ra), float(lat_or_dec)


def project_absolute_degree_to_equatorial(
    absolute_degree: float,
    *,
    obliquity: float,
    longitude_origin: float = 0.0,
    ecliptic_latitude: float = 0.0,
) -> tuple[float, float]:
    """Project an ecliptic longitude onto equatorial (right_ascension, declination)."""
    right_ascension, declination = _cotrans_degrees(
        (normalize_angle(absolute_degree - longitude_origin), ecliptic_latitude, 1.0),
        -obliquity,
    )
    return right_ascension % 360.0, declination


def project_equatorial_to_ecliptic(
    right_ascension: float,
    declination: float,
    *,
    obliquity: float,
    zodiac_offset: float = 0.0,
    longitude_origin: float = 0.0,
) -> tuple[float, float]:
    """Project equatorial (RA, dec) back onto ecliptic (longitude, latitude)."""
    longitude, latitude = _cotrans_degrees(
        (normalize_angle(right_ascension), declination, 1.0),
        obliquity,
    )
    return normalize_angle(longitude + longitude_origin - zodiac_offset), latitude


def oblique_ascension_for_declination(
    right_ascension: float,
    declination: float,
    latitude: float,
) -> float | None:
    """Return Oblique Ascension [0, 360) for equatorial (RA, dec) at latitude, or None if circumpolar."""
    term = math.tan(math.radians(latitude)) * math.tan(math.radians(declination))
    if abs(term) >= 1.0:
        return None
    return (right_ascension - math.degrees(math.asin(term))) % 360.0


def oblique_ascension_for_longitude(
    absolute_degree: float,
    *,
    latitude: float,
    obliquity: float,
    longitude_origin: float = 0.0,
    zodiac_offset: float = 0.0,
    ecliptic_latitude: float = 0.0,
) -> float | None:
    """Return Oblique Ascension [0, 360) for an ecliptic longitude at birth latitude."""
    ra, dec = project_absolute_degree_to_equatorial(
        absolute_degree + zodiac_offset,
        obliquity=obliquity,
        longitude_origin=longitude_origin,
        ecliptic_latitude=ecliptic_latitude,
    )
    return oblique_ascension_for_declination(ra, dec, latitude)
