"""Bracketed solar/lunar returns in TT; governing event never lies in future."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from fatebridge.core.astro import runtime
from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.astrology_tables import RULER_BY_SIGN, SIGNS
from fatebridge.core.astro.ephemeris import _swisseph_planet_state, fast_swe_call
from fatebridge.core.astro.event_reference import ASC_INDEPENDENT_HOUSES
from fatebridge.core.astro.geometry import native_lahiri_ayanamsha, normalize_angle
from fatebridge.core.astro.native_chart import HOUSE_ATTRIBUTES, NativeSubject
from fatebridge.core.astro.physical_epoch import PhysicalEpoch
from fatebridge.core.astro.profiles import summarize_observed_models
from fatebridge.core.astro.reference import PHYSICAL_BODIES
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.astro.western_points import (
    TRANSIT_POINT_NAMES,
    collect_aspect_hits,
    longitude_to_point_dict,
    normalize_sign_name,
    planet_label,
    point_attribute_name,
    point_to_dict,
    sign_label,
    swe_body_key,
)
from fatebridge.core.ephemeris_runtime import ephemeris_call as _ORIG_EPHEMERIS_CALL
from fatebridge.core.ephemeris_runtime import preserve_ephemeris_path, swe
from fatebridge.core.jpl_ephemeris import configured_jpl_file
from fatebridge.core.predictive._common import (
    build_natal_house_locator,
    build_subject,
    extract_named_longitudes,
)
from fatebridge.core.time_window import parse_window_bound
from fatebridge.utils.civil_time import ZonedCalendar, utc_calendar
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.house_systems import house_system_name_for_letter

_RETURN_TROPICAL_YEAR_DAYS = 365.24219
_MAX_WINDOW_RETURN_GUARD = 500


def _longitude_tt(
    body_id: int,
    julian_day_tt: float,
    *,
    sidereal: bool = False,
    observed_models: set[str] | None = None,
) -> float:
    if (
        runtime.ephemeris_call is _ORIG_EPHEMERIS_CALL
        and configured_jpl_file() is None
        and swe is not None
    ):
        coords, flag = fast_swe_call("calc", julian_day_tt, body_id, swe.FLG_SWIEPH)
        if flag < 0:
            raise ValueError("Return search ephemeris failed")
        if observed_models is not None:
            model = runtime.ephemeris_model_from_retflag(flag)
            if model:
                observed_models.add(model)
        longitude = float(coords[0]) % 360.0
    else:
        state = _swisseph_planet_state(
            swe_body_key("sun" if body_id == swe.SUN else "moon"),
            julian_day_tt=julian_day_tt,
            include_declination=False,
        )
        if state is None:
            raise ValueError("Return search ephemeris failed")
        if observed_models is not None and state[1]:
            observed_models.add(state[1])
        longitude = state[0]["longitude"]
    if sidereal:
        longitude -= native_lahiri_ayanamsha(julian_day_tt=julian_day_tt)
    return longitude % 360


def _signed_offset(longitude: float, target: float) -> float:
    offset = math.remainder(longitude - target, 360.0)
    return offset - 360.0 if offset == 180.0 else offset


def governing_return_tt(
    body_id: int,
    target_longitude: float,
    analysis_tt: float,
    *,
    sidereal: bool = False,
    observed_models: set[str] | None = None,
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
        _longitude_tt(
            body_id, left, sidereal=sidereal, observed_models=observed_models
        ),
        target_longitude,
    )
    bracket = None
    while left < analysis_tt:
        right = min(left + step, analysis_tt)
        current = _signed_offset(
            _longitude_tt(
                body_id, right, sidereal=sidereal, observed_models=observed_models
            ),
            target_longitude,
        )
        if previous <= 0 <= current and current - previous < 180:
            bracket = (left, right)
        left, previous = right, current
    if abs(previous) <= 1e-10:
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
            _longitude_tt(
                body_id, middle, sidereal=sidereal, observed_models=observed_models
            ),
            target_longitude,
        )
        if value < 0:
            low = middle
        else:
            high = middle
    return min(
        (low, high),
        key=lambda jd: abs(
            _signed_offset(
                _longitude_tt(
                    body_id, jd, sidereal=sidereal, observed_models=observed_models
                ),
                target_longitude,
            )
        ),
    )


def _record_chart_models(observed_models: set[str], basis: Mapping[str, Any]) -> None:
    model = basis.get("ephemeris_model")
    if isinstance(model, str) and model:
        observed_models.add(model)
    models = basis.get("ephemeris_models")
    if isinstance(models, (list, tuple, set)):
        observed_models.update(m for m in models if isinstance(m, str) and m)


def _resolve_return_window_bounds(
    window_start: str | None,
    window_end: str | None,
    default_days: int,
) -> tuple[datetime, datetime]:
    if window_start is not None and window_end is not None:
        return (
            parse_window_bound(window_start, is_end=False),
            parse_window_bound(window_end, is_end=True),
        )
    if window_start is not None:
        ws_utc = parse_window_bound(window_start, is_end=False)
        return ws_utc, ws_utc + timedelta(days=default_days) - timedelta(microseconds=1)
    assert window_end is not None
    we_utc = parse_window_bound(window_end, is_end=True)
    return we_utc - timedelta(days=default_days) + timedelta(microseconds=1), we_utc


def _extract_return_planets(
    chart: NativeSubject,
    *,
    chart_houses_resolved: bool,
    return_house_locator: Callable[[float], int] | None,
) -> tuple[dict[str, dict[str, Any]], dict[str, float], dict[str, float]]:
    planets: dict[str, dict[str, Any]] = {}
    source_longitudes: dict[str, float] = {}
    source_speeds: dict[str, float] = {}
    for pt_name in (*PHYSICAL_BODIES, "north_node"):
        pt_obj = getattr(chart, point_attribute_name(pt_name))
        pt_dict = point_to_dict(pt_name, pt_obj)
        if not chart_houses_resolved:
            pt_dict["house"] = None
            pt_dict["house_label"] = None
        planets[pt_name] = pt_dict
        source_longitudes[pt_name] = float(pt_obj.abs_pos)
        source_speeds[pt_name] = float(pt_obj.speed)

    nn_obj = chart.mean_north_lunar_node
    sn_lon = normalize_angle(float(nn_obj.abs_pos) + 180.0)
    sn_dict = longitude_to_point_dict("south_node", sn_lon)
    if return_house_locator is not None:
        sn_house = return_house_locator(sn_lon)
        sn_dict["house"] = sn_house
        sn_dict["house_label"] = f"第{sn_house}宫"
    else:
        sn_dict["house"] = None
        sn_dict["house_label"] = None
    sn_dict["retrograde"] = nn_obj.retrograde
    planets["south_node"] = sn_dict
    source_longitudes["south_node"] = sn_lon
    source_speeds["south_node"] = float(nn_obj.speed)
    return planets, source_longitudes, source_speeds


def _build_solar_return_muntha(
    natal_subject: NativeSubject,
    solved: float,
    return_house_locator: Callable[[float], int] | None,
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    if not is_ascendant_resolved(natal_subject):
        return None, None, None
    profected_age = max(
        0,
        int(round((solved - natal_subject.tt.as_float()) / _RETURN_TROPICAL_YEAR_DAYS)),
    )
    natal_asc_sign = normalize_sign_name(natal_subject.ascendant.sign)
    muntha_sign = SIGNS[(SIGNS.index(natal_asc_sign) + profected_age) % 12]
    lord = RULER_BY_SIGN[muntha_sign]
    muntha_return_house = (
        return_house_locator(float(SIGNS.index(muntha_sign) * 30.0 + 15.0))
        if return_house_locator is not None
        else None
    )
    muntha = {
        "sign": muntha_sign,
        "sign_zh": sign_label(muntha_sign),
        "profected_age": profected_age,
        "natal_house": (profected_age % 12) + 1,
        "return_house": muntha_return_house,
        "lord": lord,
        "lord_label": planet_label(lord),
    }
    return muntha, lord, planet_label(lord)


def _build_return_entry(
    *,
    key: str,
    planet: str,
    solved: float,
    target: float,
    analysis_tt: float,
    epoch: PhysicalEpoch,
    chart: NativeSubject,
    natal_subject: NativeSubject,
    natal_longitudes: dict[str, float],
    natal_house_locator: Callable[[float], int] | None,
    orb_limit: float,
    max_hits: int | None,
    include_basis: bool,
) -> dict[str, Any]:
    actual = float(getattr(chart, planet).abs_pos)
    chart_asc_resolved = is_ascendant_resolved(chart)
    chart_houses_resolved = chart_asc_resolved or (
        chart.houses_system_identifier in ASC_INDEPENDENT_HOUSES
    )
    return_house_locator = build_natal_house_locator(chart)
    planets, source_longitudes, source_speeds = _extract_return_planets(
        chart,
        chart_houses_resolved=chart_houses_resolved,
        return_house_locator=return_house_locator,
    )
    houses: list[dict[str, Any]] = []
    if chart_houses_resolved:
        for idx, attr in enumerate(HOUSE_ATTRIBUTES):
            cusp_obj = getattr(chart, attr)
            cusp_sign = normalize_sign_name(cusp_obj.sign)
            houses.append(
                {
                    "house": idx + 1,
                    "cusp_longitude": float(cusp_obj.abs_pos),
                    "sign": cusp_sign,
                    "sign_zh": sign_label(cusp_sign),
                }
            )
    if chart_asc_resolved:
        source_longitudes["ascendant"] = float(chart.ascendant.abs_pos)
    source_longitudes["midheaven"] = float(chart.medium_coeli.abs_pos)

    hits = collect_aspect_hits(
        source_longitudes=source_longitudes,
        target_longitudes=natal_longitudes,
        orb_limit=orb_limit,
        source_speeds=source_speeds,
    )
    selected_hits = hits[:max_hits] if max_hits is not None else hits

    asc_natal_house: int | None = None
    asc_natal_house_label: str | None = None
    if chart_asc_resolved and natal_house_locator is not None:
        asc_natal_house = natal_house_locator(float(chart.ascendant.abs_pos))
        asc_natal_house_label = f"第{asc_natal_house}宫"

    asc_dict = point_to_dict("ascendant", chart.ascendant)
    if not chart_asc_resolved:
        asc_dict = {
            k: v if k in {"id", "label_zh"} else None for k, v in asc_dict.items()
        }
        asc_dict["status"] = "underdetermined_ascendant"

    entry: dict[str, Any] = {
        "return_datetime": chart.iso_formatted_local_datetime,
        "return_datetime_utc": epoch.utc_label,
        "sun": planets["sun"],
        "moon": planets["moon"],
        "ascendant": asc_dict,
        "midheaven": point_to_dict("midheaven", chart.medium_coeli),
        "planets": planets,
        "houses": houses,
        "ascendant_natal_house": asc_natal_house,
        "ascendant_natal_house_label": asc_natal_house_label,
        "aspects": selected_hits,
        "aspects_total_count": len(hits),
        "solver": {
            "method_id": "bracketed_tt_longitude_return_v1",
            "julian_day_tt": solved,
            "target_longitude": target,
            "solved_longitude": actual,
            "residual_arcseconds": abs(_signed_offset(actual, target)) * 3600,
            "event_not_after_analysis": solved <= analysis_tt,
        },
    }
    if len(selected_hits) < len(hits):
        entry["aspects_truncated"] = True
    if key == "solar_return":
        muntha, lord, lord_label = _build_solar_return_muntha(
            natal_subject, solved, return_house_locator
        )
        entry["muntha"] = muntha
        entry["lord_of_year"] = lord
        entry["lord_of_year_label"] = lord_label
    if include_basis:
        entry["calculation_basis"] = chart.calculation_basis
    hs_id = getattr(chart, "houses_system_identifier", None)
    eff_hs = house_system_name_for_letter(hs_id) if isinstance(hs_id, str) else None
    if eff_hs:
        from fatebridge.utils.house_systems import house_system_fields

        entry.update(house_system_fields(eff_hs))
    if chart.calculation_basis.get("high_latitude_fallback_applied"):
        entry["requested_house_system"] = chart.calculation_basis.get(
            "requested_house_system"
        )
        entry["high_latitude_fallback_applied"] = True
    return entry


def _scan_returns_in_window(
    *,
    key: str,
    planet: str,
    body_id: int,
    target: float,
    sidereal: bool,
    natal_subject: NativeSubject,
    natal_utc: Any,
    natal_times: Any,
    natal_longitudes: dict[str, float],
    natal_house_locator: Callable[[float], int] | None,
    analysis_tt: float,
    analysis_longitude: float,
    analysis_latitude: float,
    analysis_timezone: str,
    house_system_name: str,
    orb_limit: float,
    max_hits: int | None,
    max_returns: int | None,
    window_start: str | None,
    window_end: str | None,
    high_latitude_fallback: str,
    observed_models: set[str],
) -> tuple[list[dict[str, Any]], int]:
    default_days = 366 if body_id == swe.SUN else 60
    ws_utc, we_utc = _resolve_return_window_bounds(
        window_start, window_end, default_days
    )
    natal_tt = natal_times.jd_tt
    assert natal_tt is not None
    ws_tt = ephemeris_time(utc_calendar(ws_utc)).jd_tt
    we_tt = ephemeris_time(utc_calendar(we_utc)).jd_tt
    assert ws_tt is not None and we_tt is not None
    ws_cal = utc_calendar(ws_utc)
    if ws_tt < natal_tt:
        ws_tt = natal_tt
    returns_in_window: list[dict[str, Any]] = []
    cursor_tt = we_tt
    for _ in range(_MAX_WINDOW_RETURN_GUARD):
        r_tt = governing_return_tt(
            body_id,
            target,
            cursor_tt,
            sidereal=sidereal,
            observed_models=observed_models,
        )
        if abs(r_tt - natal_tt) <= 1e-10:
            if ws_cal > natal_utc:
                break
            r_epoch = PhysicalEpoch(
                natal_times, natal_utc.isoformat(), natal_utc.as_datetime(), False
            )
        else:
            if r_tt < ws_tt:
                break
            r_epoch = PhysicalEpoch.from_tt(r_tt)
        r_chart = build_subject(
            name=f"{natal_subject.name}-{key}-win",
            physical_epoch=r_epoch,
            longitude=analysis_longitude,
            latitude=analysis_latitude,
            timezone_name=analysis_timezone,
            house_system=house_system_name,
            zodiac_type=natal_subject.zodiac_type,
            high_latitude_fallback=high_latitude_fallback,
        )
        _record_chart_models(observed_models, r_chart.calculation_basis)
        returns_in_window.append(
            _build_return_entry(
                key=key,
                planet=planet,
                solved=r_tt,
                target=target,
                analysis_tt=analysis_tt,
                epoch=r_epoch,
                chart=r_chart,
                natal_subject=natal_subject,
                natal_longitudes=natal_longitudes,
                natal_house_locator=natal_house_locator,
                orb_limit=orb_limit,
                max_hits=max_hits,
                include_basis=False,
            )
        )
        cursor_tt = r_tt - 1.0
    returns_in_window.reverse()
    total_returns = len(returns_in_window)
    selected_returns = (
        returns_in_window[:max_returns]
        if max_returns is not None
        else returns_in_window
    )
    return selected_returns, total_returns


@preserve_ephemeris_path()
def build_return_payload(
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    analysis_longitude: float,
    analysis_latitude: float,
    analysis_timezone: str,
    include: list[str] | None = None,
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    max_returns: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    house_system: str | None = None,
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    calendar = utc_calendar(analysis_datetime)
    iso_utc = natal_subject.iso_formatted_utc_datetime
    if iso_utc is None:
        raise ParameterError(
            "缺少出生 UTC 时刻，无法计算行星返照。",
            [{"path": "birth_year", "code": "missing_birth_utc"}],
        )
    natal_utc = ZonedCalendar.from_isoformat(iso_utc).utc
    if calendar < natal_utc:
        raise ParameterError(
            "分析时刻不能早于出生时刻。",
            [{"path": "analysis_year", "code": "pre_birth_analysis"}],
        )
    if window_end is not None:
        we_check = utc_calendar(parse_window_bound(window_end, is_end=True))
        if we_check < natal_utc:
            raise ParameterError(
                "返照时间窗口结束于出生时刻之前。",
                [{"path": "window_end", "code": "pre_birth_window"}],
            )
    times = ephemeris_time(calendar)
    if times.jd_tt is None:
        raise ModuleNotFoundError("Swiss Ephemeris is required for planetary returns")
    is_windowed = window_start is not None or window_end is not None
    natal_longitudes = extract_named_longitudes(
        natal_subject, [*TRANSIT_POINT_NAMES, "north_node"]
    )
    if hasattr(natal_subject, "mean_north_lunar_node"):
        natal_longitudes["south_node"] = normalize_angle(
            float(natal_subject.mean_north_lunar_node.abs_pos) + 180.0
        )
    natal_house_locator = build_natal_house_locator(natal_subject)
    house_system_name = house_system or house_system_name_for_letter(
        natal_subject.houses_system_identifier
    )
    payload: dict[str, Any] = {}
    natal_times_pre = ephemeris_time(natal_utc)
    for key, planet, body_id in [
        ("solar_return", "sun", swe.SUN),
        ("lunar_return", "moon", swe.MOON),
    ]:
        if key not in (include or ["solar_return", "lunar_return"]):
            continue
        target = float(getattr(natal_subject, planet).abs_pos)
        sidereal = str(natal_subject.zodiac_type).casefold() == "sidereal"
        observed_models: set[str] = set()
        natal_model = natal_subject.calculation_basis.get("ephemeris_model")
        if isinstance(natal_model, str) and natal_model:
            observed_models.add(natal_model)
        if calendar == natal_utc and natal_times_pre.jd_tt is not None:
            solved = natal_times_pre.jd_tt
        else:
            solved = governing_return_tt(
                body_id,
                target,
                times.jd_tt,
                sidereal=sidereal,
                observed_models=observed_models,
            )
        if solved == times.jd_tt:
            epoch = PhysicalEpoch(
                times, calendar.isoformat(), calendar.as_datetime(), False
            )
        elif (
            natal_times_pre.jd_tt is not None
            and abs(solved - natal_times_pre.jd_tt) <= 1e-10
        ):
            epoch = PhysicalEpoch(
                natal_times_pre,
                natal_utc.isoformat(),
                natal_utc.as_datetime(),
                False,
            )
        else:
            epoch = PhysicalEpoch.from_tt(solved)
        chart = build_subject(
            name=f"{natal_subject.name}-{key}",
            physical_epoch=epoch,
            longitude=analysis_longitude,
            latitude=analysis_latitude,
            timezone_name=analysis_timezone,
            house_system=house_system_name,
            zodiac_type=natal_subject.zodiac_type,
            high_latitude_fallback=high_latitude_fallback,
        )
        entry = _build_return_entry(
            key=key,
            planet=planet,
            solved=solved,
            target=target,
            analysis_tt=times.jd_tt,
            epoch=epoch,
            chart=chart,
            natal_subject=natal_subject,
            natal_longitudes=natal_longitudes,
            natal_house_locator=natal_house_locator,
            orb_limit=orb_limit,
            max_hits=max_hits,
            include_basis=True,
        )
        if is_windowed:
            selected_returns, total_returns = _scan_returns_in_window(
                key=key,
                planet=planet,
                body_id=body_id,
                target=target,
                sidereal=sidereal,
                natal_subject=natal_subject,
                natal_utc=natal_utc,
                natal_times=ephemeris_time(natal_utc),
                natal_longitudes=natal_longitudes,
                natal_house_locator=natal_house_locator,
                analysis_tt=times.jd_tt,
                analysis_longitude=analysis_longitude,
                analysis_latitude=analysis_latitude,
                analysis_timezone=analysis_timezone,
                house_system_name=house_system_name,
                orb_limit=orb_limit,
                max_hits=max_hits,
                max_returns=max_returns,
                window_start=window_start,
                window_end=window_end,
                high_latitude_fallback=high_latitude_fallback,
                observed_models=observed_models,
            )
            entry["returns_in_window"] = selected_returns
            entry["returns_total_count"] = total_returns
            if len(selected_returns) < total_returns:
                entry["returns_truncated"] = True
            if window_start is not None:
                entry["window_start"] = window_start
            if window_end is not None:
                entry["window_end"] = window_end
        _record_chart_models(observed_models, chart.calculation_basis)
        summary_model, sorted_models = summarize_observed_models(observed_models)
        basis = dict(entry.get("calculation_basis") or {})
        if summary_model is not None:
            basis["ephemeris_model"] = summary_model
        if sorted_models:
            basis["ephemeris_models"] = sorted_models
        entry["calculation_basis"] = basis
        payload[key] = entry
    return payload
