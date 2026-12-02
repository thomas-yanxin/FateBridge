"""Cached Swiss Ephemeris positions, 28-mansion frames (今度/古度), and fast LiChun lookup."""

from __future__ import annotations

from datetime import datetime
from fractions import Fraction
from typing import Any

from fatebridge.core.almanac import _solar_terms_for_context_year, get_bazi_year
from fatebridge.core.astro import runtime
from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.lunar_mansions import (
    DATA,
    MansionFrame,
    _cached_sources_and_stars,
    is_zi_shen_precession_inverted,
    mansion_at,
    reference_geometry,
    seven_luminary_mansion_positions,
)
from fatebridge.core.astro.native_coordinates import require_spherical_coordinates
from fatebridge.core.astro.native_motion import require_longitude_speed
from fatebridge.core.ephemeris_runtime import configured_ephemeris_path
from fatebridge.core.guolao.moira import (
    PURPLE_CLOUDS_MODEL_ID,
    PURPLE_CLOUDS_RATE_DEG_PER_DAY,
    purple_clouds_longitude,
)
from fatebridge.utils.astro_vocab import canonical_body_id

__all__ = [
    "DATA",
    "MansionFrame",
    "_cached_sources_and_stars",
    "_lichun_jd_tt",
    "fast_lichun_year",
    "is_zi_shen_precession_inverted",
    "mansion_at",
    "positions",
    "reference_geometry",
]


def _lichun_jd_tt(year: int) -> float:
    """Shared almanac Sun = 315° LiChun TT instant, cache-keyed on ephemeris config."""
    term = _solar_terms_for_context_year(year, "UTC", year, term_index=2)[0]
    if term.tt_instant is not None:
        return term.tt_instant.as_float()
    if term.point is not None:
        from fatebridge.core.astro.time_scales import ephemeris_time

        times = ephemeris_time(term.point.as_calendar())
        if times.tt is not None:
            return times.tt.as_float()
    raise RuntimeError("无法解析该年份的立春星历 TT 时刻")


def fast_lichun_year(local_dt: datetime, jd_tt: float) -> int:
    """Determine the LiChun-anchored year using shared almanac solar term boundaries."""
    year = local_dt.year
    if runtime.swe is not None:
        lichun_tt = _lichun_jd_tt(year)
        return year if jd_tt >= lichun_tt else year - 1
    return get_bazi_year(local_dt, "UTC")


def positions(
    birth: AstroBirthInfo,
    *,
    hsys: str | None = None,
    zodiacal: int | str | None = None,
    observer_geometry: bool = True,
    mansion_frame: MansionFrame = "modern_equatorial",
) -> dict[str, Any]:
    """Compute Guolao 7 luminaries, 4 extras (罗计孛炁), and 28-mansion boundaries (<3 ms)."""
    base = seven_luminary_mansion_positions(
        birth,
        hsys=hsys,
        zodiacal=zodiacal,
        observer_geometry=observer_geometry,
        mansion_frame=mansion_frame,
        chart_variant="guolao_chart",
    )
    swe = runtime.swe
    if swe is None:
        raise ValueError("果老研究盘需要 Swiss Ephemeris")
    times = birth.time_scales
    if times.tt is None:
        raise ValueError("果老研究盘需要可用的 TT/UT1 转换")
    jd_tt = times.tt.as_float()
    ut = times.ut1
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    states = {canonical_body_id(name): state for name, state in base["states"].items()}
    ephemeris_provenance = base.get("ephemeris_provenance")
    if isinstance(ephemeris_provenance, dict) and isinstance(
        ephemeris_provenance.get("by_body"), dict
    ):
        ephemeris_provenance = {
            **ephemeris_provenance,
            "by_body": {
                canonical_body_id(k): v
                for k, v in ephemeris_provenance["by_body"].items()
            },
        }
    extra: dict[str, Any] = {}
    with runtime.preserve_ephemeris_path():
        swe.set_ephe_path(configured_ephemeris_path() or "")
        for name, body in [("luo_hou", swe.MEAN_NODE), ("yue_bei", swe.MEAN_APOG)]:
            coords, flag = runtime.ephemeris_call("calc", jd_tt, body, flags)
            lon, lat, _ = require_spherical_coordinates(coords, flag, native=swe)
            speed = require_longitude_speed(coords, flag, swe.FLG_SPEED)
            eq, eq_flag = runtime.ephemeris_call(
                "calc", jd_tt, body, flags | swe.FLG_EQUATORIAL
            )
            ra, _, _ = require_spherical_coordinates(
                eq, eq_flag, native=swe, equatorial=True
            )
            extra[name] = {
                "longitude": lon % 360.0,
                "latitude": lat,
                "right_ascension": ra % 360.0,
                "longitude_speed": float(speed),
                "retrograde": float(speed) < 0,
                "model": (
                    "mean_lunar_node" if name == "luo_hou" else "mean_lunar_apogee"
                ),
            }
        extra["ji_du"] = {
            **extra["luo_hou"],
            "longitude": float((Fraction(extra["luo_hou"]["longitude"]) + 180) % 360)
            % 360.0,
            "right_ascension": float(
                (Fraction(extra["luo_hou"]["right_ascension"]) + 180) % 360
            )
            % 360.0,
            "latitude": -extra["luo_hou"]["latitude"],
            "model": "opposite_mean_lunar_node",
            "derived_from": "luo_hou",
            "derivation_source_longitude": extra["luo_hou"]["longitude"],
            "derivation_source_right_ascension": extra["luo_hou"]["right_ascension"],
        }
        purple = purple_clouds_longitude(ut.as_float())
        purple_ra, _, _ = swe.cotrans((purple, 0, 1), -base["obliquity"])
        extra["zi_qi"] = {
            "longitude": purple,
            "latitude": 0.0,
            "right_ascension": purple_ra % 360.0,
            "longitude_speed": PURPLE_CLOUDS_RATE_DEG_PER_DAY,
            "retrograde": False,
            "model": PURPLE_CLOUDS_MODEL_ID,
        }
    return {
        **base,
        "states": states,
        "ephemeris_provenance": ephemeris_provenance,
        "extra": extra,
    }
