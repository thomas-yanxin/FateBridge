"""Diurnal/nocturnal noble selection: fixed branch convention or sunrise/sunset."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

import swisseph as swe

from fatebridge.core.ephemeris_runtime import ephemeris_call, native_ephemeris_errors
from fatebridge.utils.civil_time import utc_calendar
from fatebridge.utils.data import EARTHLY_BRANCHES
from fatebridge.utils.errors import EphemerisSourceError

DAY_BRANCHES = "卯辰巳午未申"
DiurnalMode = Literal["clock", "sunrise_sunset"]


def _latest_solar_event(
    jd_ut: float, flag: int, lon: float, lat: float
) -> float | None:
    """Return the most recent sunrise/sunset JD(UT) <= jd_ut within ~26.4h."""
    geopos = (lon, lat, 0.0)
    for ephe_flag in (swe.FLG_SWIEPH, swe.FLG_MOSEPH):
        try:
            rc, tret = ephemeris_call(
                "rise_trans", jd_ut - 1.1, swe.SUN, flag, geopos, 0.0, 0.0, ephe_flag
            )
            if rc != 0:
                return None
            t1 = float(tret[0])
            if t1 > jd_ut:
                return None
            latest = t1
            for _ in range(4):
                rc2, tret2 = ephemeris_call(
                    "rise_trans",
                    latest + 1e-4,
                    swe.SUN,
                    flag,
                    geopos,
                    0.0,
                    0.0,
                    ephe_flag,
                )
                if rc2 != 0 or float(tret2[0]) > jd_ut:
                    break
                latest = float(tret2[0])
            return latest
        except EphemerisSourceError:
            raise
        except native_ephemeris_errors(swe):
            continue
    return None


def _solar_altitude_degrees(jd_ut: float, lon: float, lat: float) -> float | None:
    geopos = (lon, lat, 0.0)
    for ephe_flag in (swe.FLG_SWIEPH, swe.FLG_MOSEPH):
        try:
            xx, _ = ephemeris_call(
                "calc_ut",
                jd_ut,
                swe.SUN,
                ephe_flag | swe.FLG_EQUATORIAL,
            )
            azalt_res = ephemeris_call(
                "azalt",
                jd_ut,
                swe.EQU2HOR,
                geopos,
                0.0,
                0.0,
                (float(xx[0]), float(xx[1]), float(xx[2])),
            )
            return float(azalt_res[1])
        except EphemerisSourceError:
            raise
        except native_ephemeris_errors(swe):
            continue
    return None


def _sunrise_sunset_diurnal(
    instant: datetime, latitude: float, longitude: float
) -> tuple[bool, float | None, float | None, float | None] | None:
    utc = utc_calendar(instant)
    y, m, d = utc.date_parts
    hh, mm, ss, us = utc.time_parts
    jd_ut = swe.julday(y, m, d, hh + mm / 60.0 + (ss + us / 1_000_000.0) / 3600.0)
    rise_jd = _latest_solar_event(
        jd_ut, swe.CALC_RISE | swe.BIT_DISC_CENTER, longitude, latitude
    )
    set_jd = _latest_solar_event(
        jd_ut, swe.CALC_SET | swe.BIT_DISC_CENTER, longitude, latitude
    )
    if rise_jd is not None and set_jd is not None:
        return (rise_jd > set_jd), rise_jd, set_jd, None
    alt = _solar_altitude_degrees(jd_ut, longitude, latitude)
    if alt is not None:
        return (alt >= -0.25), None, None, alt
    return None


def resolve_diurnal(
    hour_branch: str,
    explicit: bool | None = None,
    *,
    diurnal_mode: DiurnalMode = "clock",
    instant: datetime | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> dict[str, Any]:
    if hour_branch not in EARTHLY_BRANCHES:
        raise ValueError("昼夜选择需要有效占时时支")
    if explicit is not None and type(explicit) is not bool:
        raise ValueError("is_diurnal 必须是布尔选择或省略")
    if diurnal_mode not in ("clock", "sunrise_sunset"):
        raise ValueError("diurnal_mode 仅支持 clock 或 sunrise_sunset")

    astronomical = False
    rise_jd: float | None = None
    set_jd: float | None = None
    solar_alt: float | None = None
    if explicit is not None:
        selected = explicit
        source = "explicit_parameter"
        basis = f"显式选择{'昼贵' if selected else '夜贵'}（is_diurnal={'true' if selected else 'false'}），占时时支{hour_branch}。"
    elif diurnal_mode == "sunrise_sunset":
        if instant is None or latitude is None or longitude is None:
            raise ValueError(
                "diurnal_mode='sunrise_sunset' 需要提供瞬间时刻、纬度(latitude)与经度(longitude)"
            )
        astro = _sunrise_sunset_diurnal(instant, float(latitude), float(longitude))
        if astro is not None:
            selected, rise_jd, set_jd, solar_alt = astro
            astronomical = True
            if rise_jd is not None and set_jd is not None:
                source = "sunrise_sunset_ephemeris"
                basis = f"按经纬度({longitude:.2f},{latitude:.2f})日出日落界定：{'昼贵' if selected else '夜贵'}。"
            else:
                source = (
                    "polar_day_solar_altitude"
                    if selected
                    else "polar_night_solar_altitude"
                )
                basis = f"极区当前24小时无日出/日落（太阳高度={solar_alt:.2f}°），按实测{'极昼取昼贵' if selected else '极夜取夜贵'}。"
        else:
            selected = hour_branch in DAY_BRANCHES
            source = "hour_branch_convention_fallback"
            basis = f"极昼/极夜无法求得日出日落，回退按时支{hour_branch}取{'昼贵' if selected else '夜贵'}。"
    else:
        selected = hour_branch in DAY_BRANCHES
        source = "hour_branch_convention"
        basis = f"按占时时支{hour_branch}（卯至申昼、酉至寅夜）选择{'昼贵' if selected else '夜贵'}。"

    result: dict[str, Any] = {
        "method_id": "ren_diurnal_selection_provenance_v1",
        "diurnal_mode": diurnal_mode,
        "hour_branch": hour_branch,
        "explicit_choice": explicit,
        "is_diurnal": selected,
        "selection_source": source,
        "fixed_day_branches": list(DAY_BRANCHES),
        "astronomical_boundary_computed": astronomical,
        "basis": basis,
    }
    if astronomical and rise_jd is not None and set_jd is not None:
        result["sunrise_jd_ut"] = rise_jd
        result["sunset_jd_ut"] = set_jd
    elif astronomical and solar_alt is not None:
        result["solar_altitude_deg"] = round(solar_alt, 4)
    return result
