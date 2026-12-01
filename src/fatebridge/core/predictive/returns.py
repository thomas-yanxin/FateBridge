"""Bracketed solar/lunar returns in TT; governing event never lies in future."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.core.astro.ephemeris import _swisseph_planet_state, fast_swe_call
from fatebridge.core.astro.geometry import native_lahiri_ayanamsha
from fatebridge.core.astro.native_chart import NativeSubject
from fatebridge.core.astro.physical_epoch import PhysicalEpoch
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.astro.western_points import point_to_dict, swe_body_key
from fatebridge.core.ephemeris_runtime import ephemeris_call as _ORIG_EPHEMERIS_CALL
from fatebridge.core.ephemeris_runtime import preserve_ephemeris_path, swe
from fatebridge.core.jpl_ephemeris import configured_jpl_file
from fatebridge.core.predictive._common import build_subject
from fatebridge.core.time_window import parse_window_bound
from fatebridge.utils.civil_time import utc_calendar
from fatebridge.utils.house_systems import house_system_name_for_letter


def _longitude_tt(
    body_id: int, julian_day_tt: float, *, sidereal: bool = False
) -> float:
    if (
        runtime.ephemeris_call is _ORIG_EPHEMERIS_CALL
        and configured_jpl_file() is None
        and swe is not None
    ):
        coords, flag = fast_swe_call("calc", julian_day_tt, body_id, swe.FLG_SWIEPH)
        if flag < 0:
            raise ValueError("Return search ephemeris failed")
        longitude = float(coords[0]) % 360.0
    else:
        state = _swisseph_planet_state(
            swe_body_key("sun" if body_id == swe.SUN else "moon"),
            julian_day_tt=julian_day_tt,
            include_declination=False,
        )
        if state is None:
            raise ValueError("Return search ephemeris failed")
        longitude = state[0]["longitude"]
    if sidereal:
        longitude -= native_lahiri_ayanamsha(julian_day_tt=julian_day_tt)
    return longitude % 360


def _signed_offset(longitude: float, target: float) -> float:
    offset = math.remainder(longitude - target, 360.0)
    return offset - 360.0 if offset == 180.0 else offset


def governing_return_tt(
    body_id: int, target_longitude: float, analysis_tt: float, *, sidereal: bool = False
) -> float:
    """Latest positive-motion zero crossing at or before analysis_tt.

    Solar 10-day / lunar 1-day steps remain below half a revolution; reject the
    antipodal discontinuity. An exact source match at the inclusive cutoff
    takes precedence over refining an earlier bracket. The wider windows
    include at least one complete solar or lunar revolution.
    """
    if body_id not in {swe.SUN, swe.MOON}:
        raise ValueError("This return solver supports Sun and Moon only")
    lookback, step = (370.0, 10.0) if body_id == swe.SUN else (32.0, 1.0)
    left = analysis_tt - lookback
    previous = _signed_offset(
        _longitude_tt(body_id, left, sidereal=sidereal), target_longitude
    )
    bracket = None
    while left < analysis_tt:
        right = min(left + step, analysis_tt)
        current = _signed_offset(
            _longitude_tt(body_id, right, sidereal=sidereal), target_longitude
        )
        if previous <= 0 <= current and current - previous < 180:
            bracket = (left, right)
        left, previous = right, current
    if previous == 0:
        # A locally nonmonotone native longitude can make refinement discard
        # the exact zero already observed at the analysis point.
        return analysis_tt
    if bracket is None:
        raise ValueError(
            "No governing return was bracketed before the analysis instant"
        )
    low, high = bracket
    for _ in range(64):
        middle = (low + high) / 2
        if middle in {low, high}:
            break
        value = _signed_offset(
            _longitude_tt(body_id, middle, sidereal=sidereal), target_longitude
        )
        if value < 0:
            low = middle
        else:
            high = middle
    return min(
        (low, high),
        key=lambda jd: abs(
            _signed_offset(
                _longitude_tt(body_id, jd, sidereal=sidereal), target_longitude
            )
        ),
    )


@preserve_ephemeris_path()
def build_return_payload(
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    analysis_longitude: float,
    analysis_latitude: float,
    analysis_timezone: str,
    include: list[str] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    calendar = utc_calendar(analysis_datetime)
    times = ephemeris_time(calendar)
    if times.jd_tt is None:
        raise ModuleNotFoundError("Swiss Ephemeris is required for planetary returns")
    is_windowed = window_start is not None or window_end is not None
    payload: dict[str, Any] = {}
    for key, planet, body_id in [
        ("solar_return", "sun", swe.SUN),
        ("lunar_return", "moon", swe.MOON),
    ]:
        if key not in (include or ["solar_return", "lunar_return"]):
            continue
        target = float(getattr(natal_subject, planet).abs_pos)
        sidereal = str(natal_subject.zodiac_type).casefold() == "sidereal"
        solved = governing_return_tt(body_id, target, times.jd_tt, sidereal=sidereal)
        if solved == times.jd_tt:
            # This civil input witnesses the same native scalar query, not
            # equality of the exact TT points or a continuous physical root.
            # Preserve its known label instead of inverting the rounded JD.
            epoch = PhysicalEpoch(
                times, calendar.isoformat(), calendar.as_datetime(), False
            )
        else:
            epoch = PhysicalEpoch.from_tt(solved)
        chart = build_subject(
            name=f"{natal_subject.name}-{key}",
            physical_epoch=epoch,
            longitude=analysis_longitude,
            latitude=analysis_latitude,
            timezone_name=analysis_timezone,
            house_system=house_system_name_for_letter(
                natal_subject.houses_system_identifier
            ),
            zodiac_type=natal_subject.zodiac_type,
        )
        actual = float(getattr(chart, planet).abs_pos)
        entry: dict[str, Any] = {
            "return_datetime": chart.iso_formatted_local_datetime,
            "return_datetime_utc": epoch.utc_label,
            "sun": point_to_dict("sun", chart.sun),
            "moon": point_to_dict("moon", chart.moon),
            "ascendant": point_to_dict("ascendant", chart.ascendant),
            "midheaven": point_to_dict("midheaven", chart.medium_coeli),
            "solver": {
                "method_id": "bracketed_tt_longitude_return_v1",
                "julian_day_tt": solved,
                "target_longitude": target,
                "solved_longitude": actual,
                "residual_arcseconds": abs(_signed_offset(actual, target)) * 3600,
                "event_not_after_analysis": solved <= times.jd_tt,
            },
            "calculation_basis": chart.calculation_basis,
        }
        if is_windowed:
            default_days = 366 if body_id == swe.SUN else 60
            max_returns = 15 if body_id == swe.SUN else 24
            if window_start is not None and window_end is not None:
                ws_utc = parse_window_bound(window_start, is_end=False)
                we_utc = parse_window_bound(window_end, is_end=True)
            elif window_start is not None:
                ws_utc = parse_window_bound(window_start, is_end=False)
                we_utc = (
                    ws_utc + timedelta(days=default_days) - timedelta(microseconds=1)
                )
            else:
                assert window_end is not None
                we_utc = parse_window_bound(window_end, is_end=True)
                ws_utc = (
                    we_utc - timedelta(days=default_days) + timedelta(microseconds=1)
                )
            ws_tt = ephemeris_time(utc_calendar(ws_utc)).jd_tt
            we_tt = ephemeris_time(utc_calendar(we_utc)).jd_tt
            assert ws_tt is not None and we_tt is not None
            returns_in_window: list[dict[str, Any]] = []
            cursor_tt = we_tt
            for _ in range(max_returns):
                r_tt = governing_return_tt(
                    body_id, target, cursor_tt, sidereal=sidereal
                )
                if r_tt < ws_tt:
                    break
                r_epoch = PhysicalEpoch.from_tt(r_tt)
                r_chart = build_subject(
                    name=f"{natal_subject.name}-{key}-win",
                    physical_epoch=r_epoch,
                    longitude=analysis_longitude,
                    latitude=analysis_latitude,
                    timezone_name=analysis_timezone,
                    house_system=house_system_name_for_letter(
                        natal_subject.houses_system_identifier
                    ),
                    zodiac_type=natal_subject.zodiac_type,
                )
                r_actual = float(getattr(r_chart, planet).abs_pos)
                returns_in_window.append(
                    {
                        "return_datetime": r_chart.iso_formatted_local_datetime,
                        "return_datetime_utc": r_epoch.utc_label,
                        "sun": point_to_dict("sun", r_chart.sun),
                        "moon": point_to_dict("moon", r_chart.moon),
                        "ascendant": point_to_dict("ascendant", r_chart.ascendant),
                        "midheaven": point_to_dict("midheaven", r_chart.medium_coeli),
                        "solver": {
                            "method_id": "bracketed_tt_longitude_return_v1",
                            "julian_day_tt": r_tt,
                            "target_longitude": target,
                            "solved_longitude": r_actual,
                            "residual_arcseconds": abs(_signed_offset(r_actual, target))
                            * 3600,
                            "event_not_after_analysis": r_tt <= times.jd_tt,
                        },
                    }
                )
                cursor_tt = r_tt - 1.0
            returns_in_window.reverse()
            entry["returns_in_window"] = returns_in_window
            if window_start is not None:
                entry["window_start"] = window_start
            if window_end is not None:
                entry["window_end"] = window_end
        payload[key] = entry
    return payload
