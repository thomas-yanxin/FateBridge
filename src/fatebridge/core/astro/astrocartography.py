"""Astronomical Astrocartography (ACG), Local Space, Parans, and Relocated Charts."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.core.astro.angle_definitions import (
    geographic_pole_angle_definition,
    is_ascendant_resolved,
)
from fatebridge.core.astro.astrology_tables import SIGN_LABELS_ZH
from fatebridge.core.astro.birth import AstroBirthInfo, require_resolved_birth_timezone
from fatebridge.core.astro.earth_attitude import (
    analytic_earth_attitude,
    physical_equator,
)
from fatebridge.core.astro.ephemeris import (
    _build_planet_states,
    _swisseph_angles,
    fast_swe_call,
)
from fatebridge.core.astro.geometry import (
    _angles,
    _ayanamsha,
    _degree_in_sign,
    _house_for_longitude,
    _sign_name,
    combine_longitudes,
    is_prograde_house_partition,
    normalize_angle,
)
from fatebridge.core.astro.house_positions import build_ecliptic_house_projection
from fatebridge.core.astro.iers_ut1 import active_ut1
from fatebridge.core.astro.layout import _relative_house_layout
from fatebridge.core.astro.orbits import FALLBACK_MODELS
from fatebridge.core.astro.parts import _build_houses
from fatebridge.core.astro.physical_sources import (
    PhysicalEphemerisTrace,
    assert_physical_configuration,
)
from fatebridge.core.astro.profiles import (
    _resolve_core_chart_house_system,
    _resolve_core_chart_zodiacal_mode,
)
from fatebridge.core.astro.reference import RELATIVE_HOUSE_SYSTEM_SPECS
from fatebridge.core.astro.reference_frames import analytic_ecliptic_frame
from fatebridge.core.astro.terrestrial_observer import terrestrial_frame
from fatebridge.core.astro.time_scales import fallback_julian_day_tt
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.ut1_epoch import UT1Instant
from fatebridge.core.astro.zodiac import native_lahiri_positions
from fatebridge.core.ephemeris_runtime import configured_ephemeris_path
from fatebridge.core.jpl_ephemeris import configured_jpl_file
from fatebridge.utils.astro_vocab import to_snake_key
from fatebridge.utils.errors import EphemerisSourceError, ParameterError
from fatebridge.utils.place_catalog import get_place_index
from fatebridge.utils.places import resolve_place_location
from fatebridge.utils.timezones import format_local_time_or_utc

EARTH_MEAN_RADIUS_KM = 6371.0088
ACG_CURVE_LAT_MIN = -66
ACG_CURVE_LAT_MAX = 66
ACG_CURVE_LAT_STEP = 2
PARAN_LATITUDE_ORB_DEG = 1.0
DEFAULT_EXTRA_ACG_BODIES: tuple[str, ...] = ("chiron",)
_ANGLE_MAJOR_ASPECTS: tuple[tuple[float, str], ...] = (
    (60.0, "sextile"),
    (90.0, "square"),
    (120.0, "trine"),
)
_DEGENERATE_CROSS_NORM = 1e-12
_POLE_LAT_LIMIT = 90.0 - 1e-9


def _wrap_lon_180(angle_deg: float) -> float:
    """Wrap an angle in degrees to [-180.0, 180.0) without signed negative zero."""
    wrapped = ((angle_deg + 180.0) % 360.0) - 180.0
    if wrapped >= 180.0:
        wrapped -= 360.0
    return 0.0 if wrapped == 0.0 else float(wrapped)


def _wrap_signed_deg(angle_deg: float) -> float:
    """Wrap an angular offset in degrees to (-180.0, 180.0]."""
    wrapped = ((angle_deg + 180.0) % 360.0) - 180.0
    if wrapped == -180.0 and angle_deg > 0.0:
        wrapped = 180.0
    return 0.0 if wrapped == 0.0 else float(wrapped)


def _clamp_unit(value: float) -> float:
    return max(-1.0, min(1.0, value))


def _angular_separation_deg(lon_a_deg: float, lon_b_deg: float) -> float:
    """Shortest ecliptic angular separation in [0.0, 180.0] degrees."""
    return abs(_wrap_signed_deg(lon_a_deg - lon_b_deg))


def _spherical_distance_km(
    lat1_deg: float, lon1_deg: float, lat2_deg: float, lon2_deg: float
) -> float:
    """Great-circle Haversine surface distance in kilometres on mean Earth sphere."""
    phi1 = math.radians(lat1_deg)
    phi2 = math.radians(lat2_deg)
    dphi = phi2 - phi1
    dlam = math.radians(_wrap_signed_deg(lon2_deg - lon1_deg))
    sin_half_dphi = math.sin(dphi * 0.5)
    sin_half_dlam = math.sin(dlam * 0.5)
    a = (
        sin_half_dphi * sin_half_dphi
        + math.cos(phi1) * math.cos(phi2) * sin_half_dlam * sin_half_dlam
    )
    c = 2.0 * math.atan2(math.sqrt(_clamp_unit(a)), math.sqrt(max(0.0, 1.0 - a)))
    return float(EARTH_MEAN_RADIUS_KM * c)


def _ecliptic_to_equatorial(
    ecliptic_lon_deg: float, ecliptic_lat_deg: float, true_obliquity_deg: float
) -> tuple[float, float]:
    """Convert true ecliptic spherical coordinates (deg) to equatorial (ra_deg, dec_deg)."""
    lam = math.radians(ecliptic_lon_deg)
    beta = math.radians(ecliptic_lat_deg)
    eps = math.radians(true_obliquity_deg)
    cos_beta = math.cos(beta)
    sin_beta = math.sin(beta)
    cos_eps = math.cos(eps)
    sin_eps = math.sin(eps)
    x = cos_beta * math.cos(lam)
    y = cos_beta * math.sin(lam) * cos_eps - sin_beta * sin_eps
    z = cos_beta * math.sin(lam) * sin_eps + sin_beta * cos_eps
    ra_deg = normalize_angle(math.degrees(math.atan2(y, x)))
    dec_deg = math.degrees(math.atan2(z, math.hypot(x, y)))
    return float(ra_deg), float(dec_deg)


def _true_obliquity_and_gast(
    julian_day_ut1: UT1Instant,
    julian_day_tt: TTInstant | None,
) -> tuple[float, float]:
    """Resolve true obliquity and GAST (deg) matching astrology_chart and horizon.py."""
    obliquity: float | None = None
    gast_deg: float | None = None
    frame_tt = fallback_julian_day_tt(julian_day_ut1.as_float(), julian_day_tt)
    if runtime.swe is not None:
        native_errors: tuple[type[BaseException], ...] = (
            *runtime.native_ephemeris_errors(),
            TypeError,
            ValueError,
        )
        try:
            ecl_angles, ecl_flag = fast_swe_call(
                "calc",
                (
                    julian_day_tt.as_float()
                    if julian_day_tt is not None
                    else julian_day_ut1.as_float()
                ),
                runtime.swe.ECL_NUT,
            )
            if ecl_flag >= 0 and math.isfinite(float(ecl_angles[0])):
                obliquity = float(ecl_angles[0])
        except EphemerisSourceError:
            raise
        except native_errors as error:
            runtime._log_swe_runtime_failure("calc(ECL_NUT)", error)
            obliquity = None

        try:
            equator = physical_equator(
                runtime.swe, julian_day_ut1, julian_day_tt=julian_day_tt
            )
            gast_deg = float(equator.greenwich_sidereal_degrees)
        except EphemerisSourceError:
            raise
        except native_errors as error:
            runtime._log_swe_runtime_failure("physical_equator", error)
            gast_deg = None

    if obliquity is None or gast_deg is None:
        if obliquity is None:
            obliquity = float(analytic_ecliptic_frame(frame_tt).true_obliquity)
        if gast_deg is None:
            attitude = analytic_earth_attitude(julian_day_ut1, frame_tt)
            gast_deg = float(attitude.equator.greenwich_sidereal_degrees)
    return float(obliquity), float(gast_deg)


def _sample_horizon_curves(
    ra_deg: float, dec_deg: float, gast_deg: float
) -> tuple[list[dict[str, float]], list[dict[str, float]]]:
    """Sample ASC/DSC horizon curves every 2 deg in [-66, +66] clipped to +-(90 - |dec|)."""
    mc_lon = ra_deg - gast_deg
    max_lat = max(0.0, 90.0 - abs(dec_deg))
    lower_bound = max(float(ACG_CURVE_LAT_MIN), -max_lat)
    upper_bound = min(float(ACG_CURVE_LAT_MAX), max_lat)
    latitudes: list[float] = [
        float(lat)
        for lat in range(ACG_CURVE_LAT_MIN, ACG_CURVE_LAT_MAX + 1, ACG_CURVE_LAT_STEP)
        if lower_bound - 1e-12 <= float(lat) <= upper_bound + 1e-12
    ]
    if max_lat < float(ACG_CURVE_LAT_MAX):
        if not latitudes or latitudes[0] > lower_bound + 1e-9:
            latitudes.insert(0, float(lower_bound))
        if latitudes[-1] < upper_bound - 1e-9:
            latitudes.append(float(upper_bound))

    tan_dec = math.tan(math.radians(dec_deg))
    asc_curve: list[dict[str, float]] = []
    dsc_curve: list[dict[str, float]] = []
    for lat in latitudes:
        if abs(lat) >= _POLE_LAT_LIMIT:
            continue
        cos_h = _clamp_unit(-math.tan(math.radians(lat)) * tan_dec)
        h_deg = math.degrees(math.acos(cos_h))
        asc_curve.append(
            {"latitude": float(lat), "longitude": _wrap_lon_180(mc_lon - h_deg)}
        )
        dsc_curve.append(
            {"latitude": float(lat), "longitude": _wrap_lon_180(mc_lon + h_deg)}
        )
    return asc_curve, dsc_curve


def _meridian_half_circle_orb_deg(site_lat_deg: float, delta_lon_deg: float) -> float:
    """Exact great-circle angular distance (deg) from site to a meridian half-circle."""
    phi = math.radians(site_lat_deg)
    dl = math.radians(delta_lon_deg)
    if math.cos(dl) >= 0.0:
        sin_d = _clamp_unit(math.cos(phi) * abs(math.sin(dl)))
        return float(math.degrees(math.asin(sin_d)))
    return float(max(0.0, 90.0 - abs(site_lat_deg)))


def _horizon_half_circle_orbs_deg(
    site_lat_deg: float,
    hour_angle_deg: float,
    dec_deg: float,
    altitude_deg: float,
) -> tuple[float, float]:
    """Exact spherical angular distance (deg) to ASC (east) and DSC (west) horizon half-circles."""
    phi = math.radians(site_lat_deg)
    dec = math.radians(dec_deg)
    h_rad = math.radians(hour_angle_deg)
    p_u = -math.cos(phi) * math.cos(h_rad) * math.sin(dec) + math.sin(phi) * math.cos(
        dec
    )
    p_v = math.cos(phi) * math.sin(h_rad)
    abs_alt = abs(float(altitude_deg))
    endpoint_orb = math.degrees(math.acos(_clamp_unit(abs(p_u))))
    asc_orb = abs_alt if p_v <= 0.0 else endpoint_orb
    dsc_orb = abs_alt if p_v >= 0.0 else endpoint_orb
    return float(asc_orb), float(dsc_orb)


def _signed_horizon_lon_deltas(
    site_lat_deg: float,
    site_lon_deg: float,
    mc_longitude: float,
    dec_deg: float,
) -> tuple[float | None, float | None]:
    """Signed longitude deltas to ASC and DSC curves at site_lat_deg when defined."""
    if abs(site_lat_deg) >= _POLE_LAT_LIMIT or abs(site_lat_deg) > (
        90.0 - abs(dec_deg) + 1e-12
    ):
        return None, None
    raw_cos_h = -math.tan(math.radians(site_lat_deg)) * math.tan(math.radians(dec_deg))
    if abs(raw_cos_h) > 1.0 + 1e-12:
        return None, None
    h_deg = math.degrees(math.acos(_clamp_unit(raw_cos_h)))
    asc_lon = _wrap_lon_180(mc_longitude - h_deg)
    dsc_lon = _wrap_lon_180(mc_longitude + h_deg)
    return (
        _wrap_signed_deg(site_lon_deg - asc_lon),
        _wrap_signed_deg(site_lon_deg - dsc_lon),
    )


def _spherical_local_space(
    site_lat_deg: float,
    hour_angle_deg: float,
    dec_deg: float,
) -> tuple[float, float]:
    """Return (azimuth_deg [0=N,90=E,180=S,270=W], altitude_deg) analytically."""
    phi = math.radians(site_lat_deg)
    dec = math.radians(dec_deg)
    h_rad = math.radians(hour_angle_deg)
    sin_alt = math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(
        h_rad
    )
    alt_deg = math.degrees(math.asin(_clamp_unit(sin_alt)))
    east = -math.cos(dec) * math.sin(h_rad)
    north = math.sin(dec) * math.cos(phi) - math.cos(dec) * math.sin(phi) * math.cos(
        h_rad
    )
    az_deg = normalize_angle(math.degrees(math.atan2(east, north)))
    return float(az_deg), float(alt_deg)


def _local_space_az_alt(
    julian_day_ut1: UT1Instant,
    julian_day_tt: TTInstant,
    site_lat_deg: float,
    site_lon_deg: float,
    ecl_lon_deg: float,
    ecl_lat_deg: float,
    hour_angle_deg: float,
    dec_deg: float,
) -> tuple[float, float, str]:
    """Return (azimuth_deg [0=N,90=E,180=S,270=W], altitude_deg, horizon_method)."""
    if runtime.swe is not None:
        try:
            with runtime.preserve_ephemeris_path():
                azalt = fast_swe_call(
                    "azalt",
                    julian_day_ut1,
                    runtime.swe.ECL2HOR,
                    (site_lon_deg, site_lat_deg, 0.0),
                    0.0,
                    0.0,
                    (ecl_lon_deg, ecl_lat_deg, 1.0),
                    _julian_day_tt=julian_day_tt,
                )
            swe_az = float(azalt[0])
            swe_alt = float(azalt[1])
            if math.isfinite(swe_az) and math.isfinite(swe_alt):
                return (
                    normalize_angle(swe_az + 180.0),
                    swe_alt,
                    "swisseph_true_altitude",
                )
        except EphemerisSourceError:
            raise
        except runtime.native_ephemeris_errors() as error:
            runtime._log_swe_runtime_failure("azalt", error)
    az_deg, alt_deg = _spherical_local_space(site_lat_deg, hour_angle_deg, dec_deg)
    return az_deg, alt_deg, "approximate_geometric_altitude"


def _evaluate_body_at_site(
    body_line: dict[str, Any],
    site_lat_deg: float,
    site_lon_deg: float,
    gast_deg: float,
    *,
    julian_day_ut1: UT1Instant | None = None,
    julian_day_tt: TTInstant | None = None,
    use_native_azalt: bool = True,
    relocated_display_lon_deg: float | None = None,
    relocated_mc_deg: float | None = None,
    relocated_asc_deg: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute exact spherical line orbs, distance_km, signed deltas, and Local Space."""
    ra_deg = float(body_line["ra_deg"])
    dec_deg = float(body_line["dec_deg"])
    mc_lon = float(body_line["mc_longitude"])
    ic_lon = float(body_line["ic_longitude"])
    hour_angle_deg = _wrap_signed_deg(gast_deg + site_lon_deg - ra_deg)

    if use_native_azalt and julian_day_ut1 is not None and julian_day_tt is not None:
        az_deg, alt_deg, h_method = _local_space_az_alt(
            julian_day_ut1,
            julian_day_tt,
            site_lat_deg,
            site_lon_deg,
            float(body_line["ecliptic_longitude"]),
            float(body_line["ecliptic_latitude"]),
            hour_angle_deg,
            dec_deg,
        )
    else:
        az_deg, alt_deg = _spherical_local_space(site_lat_deg, hour_angle_deg, dec_deg)
        h_method = "approximate_geometric_altitude"

    mc_delta = _wrap_signed_deg(site_lon_deg - mc_lon)
    ic_delta = _wrap_signed_deg(site_lon_deg - ic_lon)
    mc_orb = _meridian_half_circle_orb_deg(site_lat_deg, mc_delta)
    ic_orb = _meridian_half_circle_orb_deg(site_lat_deg, ic_delta)
    asc_orb, dsc_orb = _horizon_half_circle_orbs_deg(
        site_lat_deg, hour_angle_deg, dec_deg, alt_deg
    )
    asc_delta, dsc_delta = _signed_horizon_lon_deltas(
        site_lat_deg, site_lon_deg, mc_lon, dec_deg
    )

    deg_to_km = math.radians(1.0) * EARTH_MEAN_RADIUS_KM
    angle_orbs = (
        ("mc", mc_orb),
        ("ic", ic_orb),
        ("asc", asc_orb),
        ("dsc", dsc_orb),
    )
    nearest_angle, min_orb = min(angle_orbs, key=lambda pair: pair[1])
    zodiacal_mc_orb = (
        _angular_separation_deg(relocated_display_lon_deg, relocated_mc_deg)
        if relocated_display_lon_deg is not None and relocated_mc_deg is not None
        else None
    )
    zodiacal_ic_orb = (
        _angular_separation_deg(
            relocated_display_lon_deg, normalize_angle(relocated_mc_deg + 180.0)
        )
        if relocated_display_lon_deg is not None and relocated_mc_deg is not None
        else None
    )
    zodiacal_asc_orb = (
        _angular_separation_deg(relocated_display_lon_deg, relocated_asc_deg)
        if relocated_display_lon_deg is not None and relocated_asc_deg is not None
        else None
    )
    zodiacal_dsc_orb = (
        _angular_separation_deg(
            relocated_display_lon_deg, normalize_angle(relocated_asc_deg + 180.0)
        )
        if relocated_display_lon_deg is not None and relocated_asc_deg is not None
        else None
    )
    proximity = {
        "body": body_line["id"],
        "hour_angle_deg": float(hour_angle_deg),
        "mc_orb_deg": float(mc_orb),
        "mc_distance_km": float(mc_orb * deg_to_km),
        "mc_signed_lon_delta_deg": float(mc_delta),
        "ic_orb_deg": float(ic_orb),
        "ic_distance_km": float(ic_orb * deg_to_km),
        "ic_signed_lon_delta_deg": float(ic_delta),
        "asc_orb_deg": float(asc_orb),
        "asc_distance_km": float(asc_orb * deg_to_km),
        "asc_signed_lon_delta_deg": asc_delta,
        "dsc_orb_deg": float(dsc_orb),
        "dsc_distance_km": float(dsc_orb * deg_to_km),
        "dsc_signed_lon_delta_deg": dsc_delta,
        "zodiacal_mc_orb_deg": zodiacal_mc_orb,
        "zodiacal_ic_orb_deg": zodiacal_ic_orb,
        "zodiacal_asc_orb_deg": zodiacal_asc_orb,
        "zodiacal_dsc_orb_deg": zodiacal_dsc_orb,
        "nearest_angle": nearest_angle,
        "min_orb_deg": float(min_orb),
    }
    local_space = {
        "body": body_line["id"],
        "azimuth_deg": float(az_deg),
        "altitude_deg": float(alt_deg),
        "horizon_method": h_method,
    }
    return proximity, local_space


def _line_hits_for_proximities(
    proximities: Sequence[dict[str, Any]],
    orb_degrees: float,
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for item in proximities:
        for angle in ("mc", "ic", "asc", "dsc"):
            orb = float(item[f"{angle}_orb_deg"])
            if orb <= orb_degrees:
                hits.append(
                    {
                        "body": item["body"],
                        "angle": angle,
                        "angular_orb_deg": orb,
                        "distance_km": float(item[f"{angle}_distance_km"]),
                        "signed_lon_delta_deg": item[f"{angle}_signed_lon_delta_deg"],
                    }
                )
    hits.sort(key=lambda h: (h["angular_orb_deg"], h["body"], h["angle"]))
    return hits


def _substellar_unit_vector(
    dec_deg: float, mc_longitude: float
) -> tuple[float, float, float]:
    dec = math.radians(dec_deg)
    lon = math.radians(mc_longitude)
    cos_dec = math.cos(dec)
    return (
        cos_dec * math.cos(lon),
        cos_dec * math.sin(lon),
        math.sin(dec),
    )


def _meridian_horizon_paran(
    meridian_body: dict[str, Any],
    meridian_angle: str,
    horizon_body: dict[str, Any],
    gast_deg: float,
) -> dict[str, Any] | None:
    """Closed-form MC/IC x ASC/DSC paran via tan(phi) = -cos(dec_b)*cos(H_b)/sin(dec_b)."""
    lon_deg = float(meridian_body[f"{meridian_angle}_longitude"])
    ra_h = float(horizon_body["ra_deg"])
    dec_h_deg = float(horizon_body["dec_deg"])
    h_deg = _wrap_signed_deg(gast_deg + lon_deg - ra_h)
    h_rad = math.radians(h_deg)
    dec_h_rad = math.radians(dec_h_deg)
    sin_dec = math.sin(dec_h_rad)
    cos_dec_cos_h = math.cos(dec_h_rad) * math.cos(h_rad)
    if abs(sin_dec) < _DEGENERATE_CROSS_NORM:
        return None
    lat_deg = math.degrees(math.atan(-cos_dec_cos_h / sin_dec))
    if abs(lat_deg) >= _POLE_LAT_LIMIT:
        return None
    sin_h = math.sin(h_rad)
    horizon_angle = "asc" if sin_h <= 0.0 else "dsc"
    return {
        "meridian_angle": meridian_angle,
        "horizon_angle": horizon_angle,
        "latitude": float(lat_deg),
        "longitude": float(lon_deg),
    }


def _compute_parans(
    planetary_lines: Sequence[dict[str, Any]],
    gast_deg: float,
) -> list[dict[str, Any]]:
    """Compute exact closed-form Parans across all distinct body pairs."""
    parans: list[dict[str, Any]] = []
    count = len(planetary_lines)
    unit_vectors = [
        _substellar_unit_vector(float(line["dec_deg"]), float(line["mc_longitude"]))
        for line in planetary_lines
    ]
    for i in range(count):
        body_a = planetary_lines[i]
        pa = unit_vectors[i]
        ra_a = float(body_a["ra_deg"])
        for j in range(i + 1, count):
            body_b = planetary_lines[j]
            pb = unit_vectors[j]
            ra_b = float(body_b["ra_deg"])

            for m_angle in ("mc", "ic"):
                hit_ab = _meridian_horizon_paran(body_a, m_angle, body_b, gast_deg)
                if hit_ab is not None:
                    parans.append(
                        {
                            "body_a": body_a["id"],
                            "angle_a": m_angle,
                            "body_b": body_b["id"],
                            "angle_b": hit_ab["horizon_angle"],
                            "latitude": hit_ab["latitude"],
                            "longitude": hit_ab["longitude"],
                            "crossing_type": "meridian_horizon",
                        }
                    )
                hit_ba = _meridian_horizon_paran(body_b, m_angle, body_a, gast_deg)
                if hit_ba is not None:
                    parans.append(
                        {
                            "body_a": body_a["id"],
                            "angle_a": hit_ba["horizon_angle"],
                            "body_b": body_b["id"],
                            "angle_b": m_angle,
                            "latitude": hit_ba["latitude"],
                            "longitude": hit_ba["longitude"],
                            "crossing_type": "meridian_horizon",
                        }
                    )

            cx = pa[1] * pb[2] - pa[2] * pb[1]
            cy = pa[2] * pb[0] - pa[0] * pb[2]
            cz = pa[0] * pb[1] - pa[1] * pb[0]
            norm = math.sqrt(cx * cx + cy * cy + cz * cz)
            if norm < _DEGENERATE_CROSS_NORM:
                continue
            for sign in (1.0, -1.0):
                qx = sign * cx / norm
                qy = sign * cy / norm
                qz = sign * cz / norm
                lat_deg = math.degrees(math.atan2(qz, math.hypot(qx, qy)))
                if abs(lat_deg) >= _POLE_LAT_LIMIT:
                    continue
                lon_deg = _wrap_lon_180(math.degrees(math.atan2(qy, qx)))
                ha_a = _wrap_signed_deg(gast_deg + lon_deg - ra_a)
                ha_b = _wrap_signed_deg(gast_deg + lon_deg - ra_b)
                ang_a = "asc" if math.sin(math.radians(ha_a)) <= 0.0 else "dsc"
                ang_b = "asc" if math.sin(math.radians(ha_b)) <= 0.0 else "dsc"
                parans.append(
                    {
                        "body_a": body_a["id"],
                        "angle_a": ang_a,
                        "body_b": body_b["id"],
                        "angle_b": ang_b,
                        "latitude": float(lat_deg),
                        "longitude": float(lon_deg),
                        "crossing_type": "horizon_horizon",
                    }
                )

    parans.sort(
        key=lambda item: (
            item["latitude"],
            item["longitude"],
            item["body_a"],
            item["angle_a"],
            item["body_b"],
            item["angle_b"],
        )
    )
    return parans


def _active_parans_for_site(
    site_lat_deg: float,
    site_lon_deg: float,
    parans: Sequence[dict[str, Any]],
    *,
    latitude_orb_deg: float = PARAN_LATITUDE_ORB_DEG,
) -> list[dict[str, Any]]:
    """Filter global parans falling within latitude_orb_deg of site_lat_deg."""
    active: list[dict[str, Any]] = []
    for paran in parans:
        p_lat = float(paran["latitude"])
        lat_orb = abs(float(site_lat_deg) - p_lat)
        if lat_orb > latitude_orb_deg:
            continue
        p_lon = float(paran["longitude"])
        active.append(
            {
                "body_a": paran["body_a"],
                "angle_a": paran["angle_a"],
                "body_b": paran["body_b"],
                "angle_b": paran["angle_b"],
                "paran_latitude": p_lat,
                "crossing_longitude": p_lon,
                "latitude_orb_deg": float(lat_orb),
                "crossing_distance_km": _spherical_distance_km(
                    site_lat_deg, site_lon_deg, p_lat, p_lon
                ),
                "crossing_type": paran["crossing_type"],
            }
        )
    active.sort(
        key=lambda item: (
            item["latitude_orb_deg"],
            item["crossing_distance_km"],
            item["body_a"],
            item["angle_a"],
            item["body_b"],
            item["angle_b"],
        )
    )
    return active


def _angle_aspect_hits(
    relocated_planets: Sequence[dict[str, Any]],
    *,
    effective_midheaven: float,
    reference_ascendant: float | None,
    orb_degrees: float,
) -> list[dict[str, Any]]:
    """Compute exact zodiacal sextile/square/trine hits from bodies to relocated MC and ASC."""
    angle_targets: list[tuple[str, float]] = [("midheaven", effective_midheaven)]
    if reference_ascendant is not None:
        angle_targets.append(("ascendant", reference_ascendant))
    hits: list[dict[str, Any]] = []
    for planet in relocated_planets:
        body_id = str(planet["id"])
        body_lon = float(planet["longitude"])
        for angle_name, angle_lon in angle_targets:
            sep_deg = _angular_separation_deg(body_lon, angle_lon)
            for exact_deg, aspect_name in _ANGLE_MAJOR_ASPECTS:
                orb_deg = abs(sep_deg - exact_deg)
                if orb_deg <= orb_degrees:
                    hits.append(
                        {
                            "body": body_id,
                            "angle": angle_name,
                            "aspect": aspect_name,
                            "exact_angle_deg": exact_deg,
                            "separation_deg": float(sep_deg),
                            "orb_deg": float(orb_deg),
                        }
                    )
    hits.sort(
        key=lambda item: (
            item["orb_deg"],
            item["body"],
            item["angle"],
            item["aspect"],
        )
    )
    return hits


def _format_angle_point(longitude: float | None) -> dict[str, Any]:
    if longitude is None:
        return {
            "longitude": None,
            "sign": None,
            "sign_zh": None,
            "status": "underdetermined_ascendant",
        }
    normalized = normalize_angle(longitude)
    sign = _sign_name(normalized)
    return {
        "longitude": normalized,
        "sign": sign,
        "sign_zh": SIGN_LABELS_ZH[sign],
    }


def _apply_high_lat_fallback(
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


def _resolve_site_ascendant(
    site_lat_deg: float,
    site_lon_deg: float,
    angle_method: str,
    times: Any,
    raw_angle_definition: Any,
) -> bool:
    pole_frame = None
    if (
        abs(site_lat_deg) == 90.0
        and angle_method == "swisseph"
        and active_ut1.get() is not None
        and runtime.swe is not None
    ):
        pole_frame = terrestrial_frame(
            physical_equator(runtime.swe, times.ut1, julian_day_tt=times.tt),
            longitude=site_lon_deg,
            latitude=site_lat_deg,
        )
    angle_definition = (
        geographic_pole_angle_definition(site_lat_deg, frame=pole_frame)
        or raw_angle_definition
    )
    return is_ascendant_resolved(angle_definition) and abs(site_lat_deg) != 90.0


def _relocated_angles_only(
    birth_info: AstroBirthInfo,
    site_lat_deg: float,
    site_lon_deg: float,
    *,
    sidereal: bool,
) -> dict[str, Any]:
    """Compute relocated ASC/MC/DSC/IC matching astrology_chart without full cusp division."""
    times = birth_info.time_scales
    native_angles = _swisseph_angles(
        times.ut1,
        site_lon_deg,
        site_lat_deg,
        julian_day_tt=times.tt,
    )
    if native_angles is not None:
        angle_state = native_angles
        angle_method = "swisseph"
    else:
        angle_state = _angles(
            times.ut1,
            site_lon_deg,
            site_lat_deg,
            julian_day_tt=times.tt,
        )
        angle_method = "approximate_angles"

    asc = float(angle_state["ascendant"])
    mc = float(angle_state["midheaven"])
    if sidereal:
        ayan = _ayanamsha(times.jd_ut1, julian_day_tt=times.tt)
        asc = normalize_angle(asc - ayan)
        mc = normalize_angle(mc - ayan)

    asc_resolved = _resolve_site_ascendant(
        site_lat_deg,
        site_lon_deg,
        angle_method,
        times,
        angle_state.get("angle_definition"),
    )
    ref_asc = asc if asc_resolved else None
    dsc = normalize_angle(ref_asc + 180.0) if ref_asc is not None else None
    ic = normalize_angle(mc + 180.0)
    return {
        "ascendant": _format_angle_point(ref_asc),
        "descendant": _format_angle_point(dsc),
        "midheaven": _format_angle_point(mc),
        "imum_coeli": _format_angle_point(ic),
        "angle_method": angle_method,
    }


def _build_relocated_planets(
    planet_names: Sequence[str],
    planet_states: Mapping[str, dict[str, float]],
    zodiac_states: Mapping[str, dict[str, float]] | None,
    projected_coordinates: Mapping[str, Any],
    *,
    sidereal: bool,
    ayanamsha: float,
    houses_resolved: bool,
    reference_ascendant: float | None,
    house_system_key: str,
    house_cusps: Any,
) -> list[dict[str, Any]]:
    relocated_planets: list[dict[str, Any]] = []
    for planet in planet_names:
        if planet not in planet_states:
            continue
        lon = float(planet_states[planet]["longitude"])
        effective_lon = (
            normalize_angle(zodiac_states[planet]["longitude"])
            if zodiac_states is not None
            else (
                normalize_angle(lon - ayanamsha) if sidereal else normalize_angle(lon)
            )
        )
        proj = projected_coordinates.get(planet)
        if not houses_resolved or (
            proj is None and reference_ascendant is None and not house_cusps
        ):
            house_num: int | None = None
        elif proj is not None:
            house_num = int(proj.position)
        else:
            house_num = _house_for_longitude(
                effective_lon,
                reference_ascendant if reference_ascendant is not None else 0.0,
                house_system_key,
                house_cusps=house_cusps,
            )
        sign = _sign_name(effective_lon)
        rec: dict[str, Any] = {
            "id": planet,
            "longitude": effective_lon,
            "sign": sign,
            "sign_zh": SIGN_LABELS_ZH[sign],
            "degree_in_sign": _degree_in_sign(effective_lon),
            "house": house_num,
        }
        if proj is not None:
            rec["ecliptic_house_position"] = float(proj.position)
        relocated_planets.append(rec)
    return relocated_planets


def _evaluate_relocated_site(
    birth_info: AstroBirthInfo,
    *,
    site_lat_deg: float,
    site_lon_deg: float,
    source: str,
    label: str | None,
    query: str | None,
    canonical_name: str | None,
    timezone_name: str | None,
    planetary_lines: Sequence[dict[str, Any]],
    parans: Sequence[dict[str, Any]],
    planet_names: Sequence[str],
    planet_states: Mapping[str, dict[str, float]],
    zodiac_states: Mapping[str, dict[str, float]] | None,
    gast_deg: float,
    orb_degrees: float,
    house_system_info: dict[str, Any],
    zodiacal_info: dict[str, Any],
    high_latitude_fallback: str,
) -> dict[str, Any]:
    """Evaluate ACG line orbs, Local Space directions, and full relocated chart at a site."""
    times = birth_info.time_scales
    site_birth_info = replace(birth_info, longitude=site_lon_deg, latitude=site_lat_deg)
    layout = _relative_house_layout(
        site_birth_info,
        house_system_info=dict(house_system_info),
        zodiacal_info=zodiacal_info,
        high_latitude_fallback=high_latitude_fallback,
    )
    fallback_system = layout.get("fallback_house_system")
    site_house_info = _apply_high_lat_fallback(dict(house_system_info), fallback_system)
    effective_ascendant = float(layout["ascendant"])
    effective_midheaven = float(layout["midheaven"])
    ayanamsha = float(layout["ayanamsa_degrees"] or 0.0)
    sidereal = bool(zodiacal_info["sidereal"])
    house_cusps = (
        None if site_house_info["key"] == "whole_sign" else layout["house_cusps"]
    )
    ascendant_resolved = _resolve_site_ascendant(
        site_lat_deg,
        site_lon_deg,
        layout["angle_method"],
        times,
        layout.get("angle_definition"),
    )
    reference_ascendant = effective_ascendant if ascendant_resolved else None
    houses_resolved = ascendant_resolved or site_house_info["key"] == "equal_mc"

    house_projection = (
        build_ecliptic_house_projection(
            julian_day_ut1=times.ut1,
            julian_day_tt=times.tt,
            geographic_latitude=site_lat_deg,
            geographic_longitude=site_lon_deg,
            house_code=site_house_info["swisseph_code"],
        )
        if houses_resolved
        and site_house_info.get("swisseph_code") is not None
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
    relocated_houses = (
        _build_houses(
            reference_ascendant,
            site_house_info["key"],
            house_cusps=house_cusps,
            midheaven=effective_midheaven,
        )
        if houses_resolved
        else []
    )
    relocated_planets = _build_relocated_planets(
        planet_names,
        planet_states,
        zodiac_states,
        projected_coordinates,
        sidereal=sidereal,
        ayanamsha=ayanamsha,
        houses_resolved=houses_resolved,
        reference_ascendant=reference_ascendant,
        house_system_key=site_house_info["key"],
        house_cusps=house_cusps,
    )
    display_lon_by_body = {
        str(rec["id"]): float(rec["longitude"]) for rec in relocated_planets
    }
    proximities: list[dict[str, Any]] = []
    local_space: list[dict[str, Any]] = []
    for line in planetary_lines:
        prox, ls = _evaluate_body_at_site(
            line,
            site_lat_deg,
            site_lon_deg,
            gast_deg,
            julian_day_ut1=times.ut1,
            julian_day_tt=times.tt,
            use_native_azalt=True,
            relocated_display_lon_deg=display_lon_by_body.get(str(line["id"])),
            relocated_mc_deg=effective_midheaven,
            relocated_asc_deg=reference_ascendant,
        )
        proximities.append(prox)
        local_space.append(ls)

    min_orb = min(item["min_orb_deg"] for item in proximities) if proximities else 0.0
    relocated_angles: dict[str, Any] = {
        "ascendant": _format_angle_point(reference_ascendant),
        "descendant": _format_angle_point(
            normalize_angle(reference_ascendant + 180.0)
            if reference_ascendant is not None
            else None
        ),
        "midheaven": _format_angle_point(effective_midheaven),
        "imum_coeli": _format_angle_point(normalize_angle(effective_midheaven + 180.0)),
        "angle_method": layout["angle_method"],
        "house_system": site_house_info["key"],
    }
    if fallback_system:
        relocated_angles["fallback_house_system"] = fallback_system

    return {
        "label": label,
        "query": query,
        "canonical_name": canonical_name,
        "source": source,
        "timezone": timezone_name,
        "latitude": float(site_lat_deg),
        "longitude": float(site_lon_deg),
        "min_angular_orb_deg": float(min_orb),
        "min_distance_km": float(min_orb * math.radians(1.0) * EARTH_MEAN_RADIUS_KM),
        "line_hits": _line_hits_for_proximities(proximities, orb_degrees),
        "active_parans": _active_parans_for_site(site_lat_deg, site_lon_deg, parans),
        "angle_aspect_hits": _angle_aspect_hits(
            relocated_planets,
            effective_midheaven=effective_midheaven,
            reference_ascendant=reference_ascendant,
            orb_degrees=orb_degrees,
        ),
        "body_line_proximities": proximities,
        "local_space": local_space,
        "relocated_angles": relocated_angles,
        "relocated_houses": relocated_houses,
        "relocated_planets": relocated_planets,
    }


def _scan_major_cities(
    birth_info: AstroBirthInfo,
    *,
    planetary_lines: Sequence[dict[str, Any]],
    parans: Sequence[dict[str, Any]],
    gast_deg: float,
    orb_degrees: float,
    country: str | None,
    continent: str | None,
    max_cities: int,
    sidereal: bool,
) -> tuple[list[dict[str, Any]], int]:
    """Scan SqlitePlaceIndex.iter_major_places and evaluate matched cities."""
    index = get_place_index()
    entries = index.iter_major_places(country=country, continent=continent)
    times = birth_info.time_scales
    deg_to_km = math.radians(1.0) * EARTH_MEAN_RADIUS_KM

    candidates: list[
        tuple[float, str, Any, list[dict[str, Any]], list[dict[str, Any]]]
    ] = []
    for entry in entries:
        lat = float(entry["latitude"])
        lon = float(entry["longitude"])
        proximities: list[dict[str, Any]] = []
        for line in planetary_lines:
            prox, _ = _evaluate_body_at_site(
                line,
                lat,
                lon,
                gast_deg,
                use_native_azalt=False,
            )
            proximities.append(prox)
        hits = _line_hits_for_proximities(proximities, orb_degrees)
        if not hits:
            continue
        min_orb = float(hits[0]["angular_orb_deg"])
        candidates.append((min_orb, entry["id"], entry, proximities, hits))

    candidates.sort(key=lambda item: (item[0], item[1]))
    total_matched = len(candidates)
    matched_cities: list[dict[str, Any]] = []
    for _, _, entry, _, _ in candidates[:max_cities]:
        lat = float(entry["latitude"])
        lon = float(entry["longitude"])
        proximities = []
        local_space = []
        for line in planetary_lines:
            prox, ls = _evaluate_body_at_site(
                line,
                lat,
                lon,
                gast_deg,
                julian_day_ut1=times.ut1,
                julian_day_tt=times.tt,
                use_native_azalt=True,
            )
            proximities.append(prox)
            local_space.append(ls)
        hits = _line_hits_for_proximities(proximities, orb_degrees)
        min_orb = (
            float(hits[0]["angular_orb_deg"])
            if hits
            else min(item["min_orb_deg"] for item in proximities)
        )
        matched_cities.append(
            {
                "id": entry["id"],
                "canonical_name": entry["canonical_name"],
                "full_name": entry["full_name"],
                "country": entry["country"],
                "continent": entry["continent"],
                "timezone": entry["timezone"],
                "latitude": lat,
                "longitude": lon,
                "population": entry.get("population"),
                "min_angular_orb_deg": min_orb,
                "min_distance_km": float(min_orb * deg_to_km),
                "line_hits": hits,
                "active_parans": _active_parans_for_site(lat, lon, parans),
                "local_space": local_space,
                "relocated_angles": _relocated_angles_only(
                    birth_info,
                    lat,
                    lon,
                    sidereal=sidereal,
                ),
            }
        )
    return matched_cities, total_matched


def _normalize_target_coordinates(
    target_coordinates: Sequence[Any] | None,
) -> list[tuple[str | None, float, float]]:
    if not target_coordinates:
        return []
    normalized: list[tuple[str | None, float, float]] = []
    for idx, item in enumerate(target_coordinates):
        if isinstance(item, Mapping):
            raw_label = item.get("label")
            raw_lat = item.get("latitude")
            raw_lon = item.get("longitude")
        else:
            raw_label = getattr(item, "label", None)
            raw_lat = getattr(item, "latitude", None)
            raw_lon = getattr(item, "longitude", None)
        if (
            not isinstance(raw_lat, (int, float))
            or isinstance(raw_lat, bool)
            or not math.isfinite(float(raw_lat))
            or not -90.0 <= float(raw_lat) <= 90.0
        ):
            raise ParameterError(
                f"target_coordinates[{idx}].latitude 必须位于 [-90, 90]",
                [
                    {
                        "path": f"target_coordinates[{idx}].latitude",
                        "code": "invalid_coordinate",
                    }
                ],
            )
        if (
            not isinstance(raw_lon, (int, float))
            or isinstance(raw_lon, bool)
            or not math.isfinite(float(raw_lon))
            or not -180.0 <= float(raw_lon) <= 180.0
        ):
            raise ParameterError(
                f"target_coordinates[{idx}].longitude 必须位于 [-180, 180]",
                [
                    {
                        "path": f"target_coordinates[{idx}].longitude",
                        "code": "invalid_coordinate",
                    }
                ],
            )
        label = str(raw_label).strip() if raw_label is not None else None
        normalized.append((label or None, float(raw_lat), float(raw_lon)))
    return normalized


def build_astrocartography_payload(
    birth_info: AstroBirthInfo,
    *,
    hsys: Any = None,
    zodiacal: Any = None,
    node_mode: str = "mean",
    high_latitude_fallback: str = "error",
    orb_degrees: float = 2.0,
    target_places: Sequence[str] = (),
    target_coordinates: Sequence[Any] = (),
    country: str | None = None,
    continent: str | None = None,
    max_cities: int = 25,
    extra_bodies: Sequence[str] = (),
) -> dict[str, Any]:
    """Build deterministic Astrocartography, Local Space, Parans, and Relocated Chart facts."""
    require_resolved_birth_timezone(birth_info.timezone_source)
    if not math.isfinite(orb_degrees) or not 0.0 < orb_degrees <= 10.0:
        raise ParameterError(
            "orb_degrees 必须位于 (0, 10]",
            [{"path": "orb_degrees", "code": "invalid_parameter"}],
        )
    if not 1 <= max_cities <= 100:
        raise ParameterError(
            "max_cities 必须位于 [1, 100]",
            [{"path": "max_cities", "code": "invalid_parameter"}],
        )

    requested_extra = list(dict.fromkeys([*DEFAULT_EXTRA_ACG_BODIES, *extra_bodies]))
    resolved_places = [
        (
            place_text,
            resolve_place_location(place_text, place_field=f"target_places[{idx}]"),
        )
        for idx, place_text in enumerate(target_places)
    ]
    resolved_coords = _normalize_target_coordinates(target_coordinates)

    with runtime.preserve_ephemeris_path():
        selected = configured_ephemeris_path()
        result = _build_astrocartography_payload(
            birth_info,
            hsys=hsys,
            zodiacal=zodiacal,
            node_mode=node_mode,
            high_latitude_fallback=high_latitude_fallback,
            orb_degrees=float(orb_degrees),
            resolved_places=resolved_places,
            resolved_coords=resolved_coords,
            country=country,
            continent=continent,
            max_cities=int(max_cities),
            requested_extra=requested_extra,
        )
        assert_physical_configuration(selected)
        return result


def _prepare_acg_states_and_lines(
    times: Any,
    *,
    node_mode: str,
    requested_extra: Sequence[str],
    sidereal: bool,
    physical_trace: PhysicalEphemerisTrace,
) -> tuple[
    Any,
    dict[str, dict[str, float]],
    dict[str, str],
    list[str],
    list[str],
    list[str],
    float,
    float,
    float,
    dict[str, dict[str, float]] | None,
    list[dict[str, Any]],
]:
    batch = _build_planet_states(
        "chart",
        times.jd_ut1,
        julian_day_tt=times.tt,
        source_trace=physical_trace,
        node_mode=node_mode,
        extra_bodies=list(requested_extra),
    )
    planet_states = dict(batch.states)
    planetary_models = dict(batch.models)
    if "north_node" in planet_states and "south_node" not in planet_states:
        nn = planet_states["north_node"]
        nn_lat = float(nn["latitude"])
        sn_speed = nn.get("longitude_speed")
        planet_states["south_node"] = {
            "longitude": normalize_angle(float(nn["longitude"]) + 180.0),
            "latitude": float(-nn_lat if nn_lat != 0.0 else 0.0),
            **(
                {"longitude_speed": float(sn_speed)}
                if sn_speed is not None and math.isfinite(float(sn_speed))
                else {}
            ),
        }
        planetary_models["south_node"] = f"{planetary_models['north_node']}_antipode"
    included_bodies = list(planet_states.keys())
    redundant_node_alias = "true_node" if node_mode == "true" else "mean_node"
    unavailable_bodies = [
        b
        for b in requested_extra
        if b not in planet_states
        and not (b == redundant_node_alias and "north_node" in planet_states)
    ]
    true_obliquity, gast_deg = _true_obliquity_and_gast(times.ut1, times.tt)
    native_planets = [
        name
        for name, model in planetary_models.items()
        if model not in FALLBACK_MODELS and name != "south_node"
    ]
    approximate_planets = [
        name
        for name in planetary_models
        if name not in native_planets and name != "south_node"
    ]
    ayanamsha = (
        float(_ayanamsha(times.jd_ut1, julian_day_tt=times.tt)) if sidereal else 0.0
    )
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
        if "north_node" in zodiac_states and "south_node" in planet_states:
            zodiac_states["south_node"] = {
                **planet_states["south_node"],
                "longitude": normalize_angle(
                    float(zodiac_states["north_node"]["longitude"]) + 180.0
                ),
            }
    planetary_lines: list[dict[str, Any]] = []
    for body_id in included_bodies:
        state = planet_states[body_id]
        ecl_lon = float(state["longitude"])
        ecl_lat = float(state["latitude"])
        ra_deg, dec_deg = _ecliptic_to_equatorial(ecl_lon, ecl_lat, true_obliquity)
        mc_lon = _wrap_lon_180(ra_deg - gast_deg)
        z_ra_deg, _ = _ecliptic_to_equatorial(ecl_lon, 0.0, true_obliquity)
        z_mc_lon = _wrap_lon_180(z_ra_deg - gast_deg)
        asc_curve, dsc_curve = _sample_horizon_curves(ra_deg, dec_deg, gast_deg)
        display_lon = (
            normalize_angle(zodiac_states[body_id]["longitude"])
            if zodiac_states is not None
            else (
                normalize_angle(ecl_lon - ayanamsha)
                if sidereal
                else normalize_angle(ecl_lon)
            )
        )
        speed_val = state.get("longitude_speed")
        speed_float = (
            float(speed_val)
            if speed_val is not None and math.isfinite(float(speed_val))
            else None
        )
        planetary_lines.append(
            {
                "id": body_id,
                "ecliptic_longitude": ecl_lon,
                "ecliptic_latitude": ecl_lat,
                "longitude_speed": speed_float,
                "retrograde": bool(speed_float is not None and speed_float < 0.0),
                "sign": _sign_name(display_lon),
                "degree_in_sign": _degree_in_sign(display_lon),
                "ra_deg": ra_deg,
                "dec_deg": dec_deg,
                "mc_longitude": mc_lon,
                "ic_longitude": _wrap_lon_180(mc_lon + 180.0),
                "zodiacal_mc_longitude": z_mc_lon,
                "zodiacal_ic_longitude": _wrap_lon_180(z_mc_lon + 180.0),
                "in_mundo_mc_shift_deg": _wrap_signed_deg(mc_lon - z_mc_lon),
                "zenith_latitude": dec_deg,
                "nadir_latitude": float(-dec_deg if dec_deg != 0.0 else 0.0),
                "horizon_max_latitude": float(max(0.0, 90.0 - abs(dec_deg))),
                "line_samples": {"asc_curve": asc_curve, "dsc_curve": dsc_curve},
            }
        )
    return (
        batch,
        planet_states,
        planetary_models,
        included_bodies,
        approximate_planets,
        unavailable_bodies,
        true_obliquity,
        gast_deg,
        ayanamsha,
        zodiac_states,
        planetary_lines,
    )


def _build_acg_provenance(
    *,
    batch: Any,
    times: Any,
    engine_precision: str,
    engine_backend: str,
    horizon_method: str,
    angle_method: str,
    gast_deg: float,
    true_obliquity: float,
    planetary_models: dict[str, str],
    unavailable_bodies: list[str],
    approximate_planets: list[str],
    physical_trace: PhysicalEphemerisTrace,
) -> dict[str, Any]:
    source = physical_trace.finish()
    provenance: dict[str, Any] = {
        "method_id": "fatebridge.astrocartography.spherical_horizon_meridian_paran.v1",
        "coordinate_frame": "true_equator_and_ecliptic_of_date",
        "horizon_convention": "geocentric_disc_centre_unrefracted_true_altitude_eq_0",
        "azimuth_convention": "north_0_east_90_south_180_west_270",
        "earth_radius_km": EARTH_MEAN_RADIUS_KM,
        "curve_latitude_step_deg": float(ACG_CURVE_LAT_STEP),
        "curve_latitude_bounds_deg": [
            float(ACG_CURVE_LAT_MIN),
            float(ACG_CURVE_LAT_MAX),
        ],
        "engine_precision": engine_precision,
        "engine_backend": engine_backend,
        "ephemeris_model": batch.physical_model,
        "horizon_method": horizon_method,
        "angle_method": angle_method,
        "time_scale": times.method,
        "julian_day_tt": times.jd_tt,
        "julian_day_ut1": times.jd_ut1,
        "gast_degrees": gast_deg,
        "true_obliquity_degrees": true_obliquity,
        "planetary_models": planetary_models,
        "unavailable_bodies": unavailable_bodies,
    }
    if configured_jpl_file() is not None or source:
        provenance["physical_ephemeris_source"] = source
    if approximate_planets and batch.fallback is not None:
        fallback_prov: dict[str, Any] = dict(
            batch.fallback.provenance(approximate_planets)
        )
        raw_deps = fallback_prov.get("dependency_versions")
        if isinstance(raw_deps, dict):
            fallback_prov["dependency_versions"] = {
                to_snake_key(str(dep_name)): dep_ver
                for dep_name, dep_ver in raw_deps.items()
            }
        provenance["orbital_fallback"] = {
            **fallback_prov,
            "approximate_planets": approximate_planets,
        }
    return provenance


def _build_acg_person_info(birth_info: AstroBirthInfo) -> dict[str, Any]:
    return {
        "name": birth_info.name,
        "birth_place": birth_info.birth_place,
        "birth_timezone": birth_info.timezone,
        "timezone_source": birth_info.timezone_source,
        "birth_longitude": birth_info.longitude,
        "birth_latitude": birth_info.latitude,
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


def _build_acg_chart_profile(
    *,
    zodiacal_info: dict[str, Any],
    house_system_info: dict[str, Any],
    ayanamsha: float,
    house_system_key: str,
    node_mode: str,
    high_latitude_fallback: str,
    orb_degrees: float,
    max_cities: int,
    country: str | None,
    continent: str | None,
    included_bodies: list[str],
    unavailable_bodies: list[str],
    gast_deg: float,
    true_obliquity: float,
    engine_precision: str,
    engine_backend: str,
    ephemeris_model: Any,
    times: Any,
) -> dict[str, Any]:
    return {
        "chart_type": "astrocartography",
        "zodiac": zodiacal_info["zodiac"],
        "zodiac_label_zh": zodiacal_info["label_zh"],
        "ayanamsa_degrees": ayanamsha,
        "house_system": house_system_key,
        "house_system_label_zh": house_system_info["label_zh"],
        "node_mode": node_mode,
        "high_latitude_fallback": high_latitude_fallback,
        "orb_degrees": float(orb_degrees),
        "paran_latitude_orb_deg": PARAN_LATITUDE_ORB_DEG,
        "max_cities": int(max_cities),
        "country": country.strip().upper() if country else None,
        "continent": continent.strip().upper() if continent else None,
        "body_count": len(included_bodies),
        "included_bodies": included_bodies,
        "unavailable_bodies": unavailable_bodies,
        "gast_degrees": gast_deg,
        "true_obliquity_degrees": true_obliquity,
        "engine_precision": engine_precision,
        "engine_backend": engine_backend,
        "ephemeris_model": ephemeris_model,
        "julian_day_tt": times.jd_tt,
        "julian_day_ut1": times.jd_ut1,
    }


def _build_astrocartography_payload(
    birth_info: AstroBirthInfo,
    *,
    hsys: Any,
    zodiacal: Any,
    node_mode: str,
    high_latitude_fallback: str,
    orb_degrees: float,
    resolved_places: Sequence[tuple[str, Any]],
    resolved_coords: Sequence[tuple[str | None, float, float]],
    country: str | None,
    continent: str | None,
    max_cities: int,
    requested_extra: Sequence[str],
) -> dict[str, Any]:
    times = birth_info.time_scales
    house_system_info = _resolve_core_chart_house_system(hsys, chart_variant="chart")
    zodiacal_info = _resolve_core_chart_zodiacal_mode(zodiacal, chart_variant="chart")
    sidereal = bool(zodiacal_info["sidereal"])
    physical_trace = PhysicalEphemerisTrace()
    (
        batch,
        planet_states,
        planetary_models,
        included_bodies,
        approximate_planets,
        unavailable_bodies,
        true_obliquity,
        gast_deg,
        ayanamsha,
        zodiac_states,
        planetary_lines,
    ) = _prepare_acg_states_and_lines(
        times,
        node_mode=node_mode,
        requested_extra=requested_extra,
        sidereal=sidereal,
        physical_trace=physical_trace,
    )
    parans = _compute_parans(planetary_lines, gast_deg)

    def _eval_site(
        lat: float,
        lon: float,
        *,
        source: str,
        label: str | None,
        query: str | None,
        canonical_name: str | None,
        timezone_name: str | None,
    ) -> dict[str, Any]:
        return _evaluate_relocated_site(
            birth_info,
            site_lat_deg=lat,
            site_lon_deg=lon,
            source=source,
            label=label,
            query=query,
            canonical_name=canonical_name,
            timezone_name=timezone_name,
            planetary_lines=planetary_lines,
            parans=parans,
            planet_names=included_bodies,
            planet_states=planet_states,
            zodiac_states=zodiac_states,
            gast_deg=gast_deg,
            orb_degrees=orb_degrees,
            house_system_info=house_system_info,
            zodiacal_info=zodiacal_info,
            high_latitude_fallback=high_latitude_fallback,
        )

    birth_location = _eval_site(
        float(birth_info.latitude),
        float(birth_info.longitude),
        source="birth_location",
        label=birth_info.birth_place,
        query=birth_info.birth_place,
        canonical_name=birth_info.birth_place,
        timezone_name=birth_info.timezone,
    )
    target_locations: list[dict[str, Any]] = []
    for place_query, resolved in resolved_places:
        assert resolved.latitude is not None and resolved.longitude is not None
        target_locations.append(
            _eval_site(
                float(resolved.latitude),
                float(resolved.longitude),
                source="target_place",
                label=resolved.canonical_name or place_query,
                query=place_query,
                canonical_name=resolved.canonical_name,
                timezone_name=resolved.timezone,
            )
        )
    for label, lat_deg, lon_deg in resolved_coords:
        target_locations.append(
            _eval_site(
                lat_deg,
                lon_deg,
                source="target_coordinate",
                label=label,
                query=None,
                canonical_name=label,
                timezone_name=None,
            )
        )

    should_scan_cities = (
        (not resolved_places and not resolved_coords)
        or country is not None
        or continent is not None
    )
    if should_scan_cities:
        matched_cities, total_matched_cities = _scan_major_cities(
            birth_info,
            planetary_lines=planetary_lines,
            parans=parans,
            gast_deg=gast_deg,
            orb_degrees=orb_degrees,
            country=country,
            continent=continent,
            max_cities=max_cities,
            sidereal=sidereal,
        )
    else:
        matched_cities, total_matched_cities = [], 0

    horizon_method = (
        birth_location["local_space"][0]["horizon_method"]
        if birth_location["local_space"]
        else (
            "swisseph_true_altitude"
            if runtime.swe is not None
            else "approximate_geometric_altitude"
        )
    )
    angle_method = birth_location["relocated_angles"]["angle_method"]
    engine_precision, engine_backend = batch.precision, batch.backend
    if engine_precision == "ephemeris_runtime_model" and (
        horizon_method != "swisseph_true_altitude" or angle_method != "swisseph"
    ):
        engine_precision = "mixed_precision_runtime_model"
        engine_backend = "swisseph_api_with_approximate_geometry"

    provenance = _build_acg_provenance(
        batch=batch,
        times=times,
        engine_precision=engine_precision,
        engine_backend=engine_backend,
        horizon_method=horizon_method,
        angle_method=angle_method,
        gast_deg=gast_deg,
        true_obliquity=true_obliquity,
        planetary_models=planetary_models,
        unavailable_bodies=unavailable_bodies,
        approximate_planets=approximate_planets,
        physical_trace=physical_trace,
    )
    return {
        "person_info": _build_acg_person_info(birth_info),
        "chart_profile": _build_acg_chart_profile(
            zodiacal_info=zodiacal_info,
            house_system_info=house_system_info,
            ayanamsha=ayanamsha,
            house_system_key=birth_location["relocated_angles"]["house_system"],
            node_mode=node_mode,
            high_latitude_fallback=high_latitude_fallback,
            orb_degrees=orb_degrees,
            max_cities=max_cities,
            country=country,
            continent=continent,
            included_bodies=included_bodies,
            unavailable_bodies=unavailable_bodies,
            gast_deg=gast_deg,
            true_obliquity=true_obliquity,
            engine_precision=engine_precision,
            engine_backend=engine_backend,
            ephemeris_model=batch.physical_model,
            times=times,
        ),
        "planetary_lines": planetary_lines,
        "parans": parans,
        "birth_location": birth_location,
        "target_locations": target_locations,
        "matched_cities": matched_cities,
        "total_matched_cities": int(total_matched_cities),
        "calculation_basis": provenance,
    }
