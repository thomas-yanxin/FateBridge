"""
FateBridge western predictive timing services.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from fatebridge.core.astro.birth import AstroBirthInfo, require_resolved_birth_timezone
from fatebridge.core.predictive._common import (
    build_analysis_datetime,
    build_predictive_birth_info,
)
from fatebridge.core.predictive.firdaria import validate_calendar_firdaria_inputs
from fatebridge.core.predictive.western_timing import (
    build_western_timing_payload,
    build_western_timing_tool_payload,
)
from fatebridge.utils.birth_time_window import sample_window_times
from fatebridge.utils.civil_clock import resolve_civil_day_probes
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.house_systems import canonical_house_system_name
from fatebridge.utils.places import resolve_birth_place_context
from fatebridge.utils.timezones import format_utc_offset


def calculate_western_timing_analysis(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_timezone: str,
    birth_longitude: float,
    birth_latitude: float,
    name: str | None = None,
    birth_minute: int = 0,
    birth_second: int | None = 0,
    birth_utc_offset: str | None = None,
    birth_place: str | None = None,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    analysis_datetime: str | None = None,
    firdaria_night_order: str = "nodes_at_end",
    firdaria_year_basis: str = "fixed_365_2425",
    analysis_longitude: float | None = None,
    analysis_latitude: float | None = None,
    analysis_timezone: str | None = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    pd_method: str = "placidus",
    pd_time_key: str = "ptolemy",
    pd_type: Literal["direct", "converse"] = "direct",
    pd_aspects: list[int] | None = None,
    high_latitude_fallback: str = "error",
    pd_direction_mode: str = "zodiacal",
    pd_max_age_years: float = 100.0,
    pd_window_size: int = 6,
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    max_returns: int | None = None,
    techniques: list[str] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    decennial_start_mode: str = "sect_light",
    decennial_order_type: str = "zodiacal",
    decennial_calendar_type: str = "calendar_360",
) -> dict[str, object]:
    """
    Build a western astrology predictive package with returns, progressions,
    and time-lord systems around a target analysis date.
    """
    house_system = canonical_house_system_name(house_system)
    birth_info = build_predictive_birth_info(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        name=name,
        birth_place=birth_place,
    )
    assert isinstance(birth_info, AstroBirthInfo)
    resolved_analysis_datetime = build_analysis_datetime(
        birth_info,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_datetime=analysis_datetime,
    )
    if (
        techniques is None or "firdaria" in techniques
    ) and firdaria_year_basis == "calendar_anniversary":
        validate_calendar_firdaria_inputs(birth_info, resolved_analysis_datetime)
    return build_western_timing_payload(
        birth_info,
        analysis_datetime=resolved_analysis_datetime,
        firdaria_night_order=firdaria_night_order,
        firdaria_year_basis=firdaria_year_basis,
        analysis_longitude=analysis_longitude,
        analysis_latitude=analysis_latitude,
        analysis_timezone=analysis_timezone,
        house_system=house_system,
        zodiac_type=zodiac_type,
        pd_method=pd_method,
        pd_time_key=pd_time_key,
        pd_type=pd_type,
        pd_aspects=pd_aspects,
        high_latitude_fallback=high_latitude_fallback,
        pd_direction_mode=pd_direction_mode,
        pd_max_age_years=pd_max_age_years,
        pd_window_size=pd_window_size,
        orb_limit=orb_limit,
        max_hits=max_hits,
        max_returns=max_returns,
        techniques=techniques,
        window_start=window_start,
        window_end=window_end,
        decennial_start_mode=decennial_start_mode,
        decennial_order_type=decennial_order_type,
        decennial_calendar_type=decennial_calendar_type,
    )


_NATAL_SLOW_BODIES = frozenset(
    {
        "sun",
        "mercury",
        "venus",
        "mars",
        "jupiter",
        "saturn",
        "uranus",
        "neptune",
        "pluto",
        "north_node",
        "south_node",
        "chiron",
    }
)


def _run_transit_window_tool(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_time_window: list[str] | None,
    birth_time_unknown: bool = False,
    birth_timezone: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
    birth_utc_offset: str | None,
    birth_place: str | None,
    name: str | None,
    common_kwargs: dict[str, Any],
) -> dict[str, object]:
    if birth_time_window is not None:
        pts = sample_window_times(
            birth_time_window[0], birth_time_window[1], step_minutes=30
        )
        if len(pts) == 1 and birth_longitude is not None and birth_latitude is not None:
            single_out = _run_timing_tool(
                "transit_chart",
                birth_year=birth_year,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_hour=pts[0][0],
                birth_minute=pts[0][1],
                birth_second=0,
                birth_timezone=birth_timezone or "",
                birth_longitude=birth_longitude,
                birth_latitude=birth_latitude,
                birth_utc_offset=birth_utc_offset,
                birth_place=birth_place,
                name=name,
                **common_kwargs,
            )
            single_out["status"] = "complete"
            single_out["birth_time_window"] = {
                "window": list(birth_time_window),
                "sample_count": 1,
            }
            single_out["coverage"] = {
                "mode": "birth_time_window",
                "window": list(birth_time_window),
                "sample_count": 1,
            }
            return single_out
        endpoint_pts = (
            ((pts[0][0], pts[0][1], 0), (pts[0][0], pts[0][1], 0))
            if len(pts) == 1
            else ((pts[0][0], pts[0][1], 0), (pts[-1][0], pts[-1][1], 0))
        )
        sample_count = len(pts)
    else:
        endpoint_pts = ((0, 0, 0), (23, 59, 59))
        sample_count = 2

    place_ctx = resolve_birth_place_context(birth_place)
    tz_source = (
        "birth_timezone"
        if birth_timezone
        else ("birth_place" if place_ctx.timezone else "default_timezone")
    )
    require_resolved_birth_timezone(tz_source)
    tz_name = birth_timezone or place_ctx.timezone
    assert isinstance(tz_name, str) and tz_name
    probes = resolve_civil_day_probes(
        birth_year,
        birth_month,
        birth_day,
        tz_name,
        endpoint_pts,
        explicit_offset=birth_utc_offset,
    )
    dt_start, dt_end = probes[0][1], probes[-1][1]
    start_off = dt_start.utcoffset()
    end_off = dt_end.utcoffset()
    r_start = _run_timing_tool(
        "transit_chart",
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=dt_start.hour,
        birth_minute=dt_start.minute,
        birth_second=dt_start.second,
        birth_timezone=tz_name,
        birth_utc_offset=(
            format_utc_offset(start_off) if start_off is not None else birth_utc_offset
        ),
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        birth_place=birth_place,
        name=name,
        **common_kwargs,
    )
    r_end = _run_timing_tool(
        "transit_chart",
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=dt_end.hour,
        birth_minute=dt_end.minute,
        birth_second=dt_end.second,
        birth_timezone=tz_name,
        birth_utc_offset=(
            format_utc_offset(end_off) if end_off is not None else birth_utc_offset
        ),
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        birth_place=birth_place,
        name=name,
        **common_kwargs,
    )

    def _aspect_key(row: dict[str, object]) -> tuple[str, str, str]:
        return (str(row.get("source")), str(row.get("target")), str(row.get("aspect")))

    def _filter_invariant(key: str) -> list[dict[str, object]] | None:
        r_start_list = r_start.get(key)
        if not isinstance(r_start_list, list):
            return None
        r_end_list = r_end.get(key)
        end_by_key = {
            _aspect_key(row): row
            for row in (r_end_list if isinstance(r_end_list, list) else ())
            if isinstance(row, dict) and str(row.get("target")) in _NATAL_SLOW_BODIES
        }
        kept: list[dict[str, object]] = []
        for row in r_start_list:
            if (
                not isinstance(row, dict)
                or str(row.get("target")) not in _NATAL_SLOW_BODIES
            ):
                continue
            akey = _aspect_key(row)
            end_row = end_by_key.get(akey)
            if end_row is None:
                continue
            entry = dict(row)
            if key in {"aspect_events", "grazing_events"}:
                for t_field in ("peak_at", "entry_at", "exit_at"):
                    s_val = entry.get(t_field)
                    e_val = end_row.get(t_field)
                    if (
                        isinstance(s_val, str)
                        and isinstance(e_val, str)
                        and s_val != e_val
                    ):
                        earliest, latest = sorted((s_val, e_val))
                        entry[t_field] = None
                        entry[f"{t_field}_earliest"] = earliest
                        entry[f"{t_field}_latest"] = latest
            kept.append(entry)
        return kept

    out = dict(r_start)
    out["status"] = "partial"
    if birth_time_window is not None:
        out["birth_time_window"] = {
            "window": list(birth_time_window),
            "sample_count": sample_count,
        }
        out["coverage"] = {
            "mode": "birth_time_window",
            "window": list(birth_time_window),
            "sample_count": sample_count,
            "omitted": ["natal_angles", "natal_houses", "natal_moon_aspects"],
        }
    else:
        out["coverage"] = {
            "mode": "birth_time_unknown" if birth_time_unknown else "birth_time_window",
            "sample_count": sample_count,
            "omitted": ["natal_angles", "natal_houses", "natal_moon_aspects"],
        }
    out["unavailable_fields"] = [
        "house_emphasis",
        "natal_angles",
        "natal_moon_aspects",
    ]
    out["house_emphasis"] = None
    transit_ref = out.get("transit_reference")
    if isinstance(transit_ref, dict):
        cleaned_ref = {}
        for k, val in transit_ref.items():
            if isinstance(val, dict):
                entry = dict(val)
                entry["house"] = None
                entry["house_label"] = None
                cleaned_ref[k] = entry
            else:
                cleaned_ref[k] = val
        out["transit_reference"] = cleaned_ref
    for list_key in ("aspects", "exact_aspects", "aspect_events", "grazing_events"):
        filtered = _filter_invariant(list_key)
        if filtered is not None:
            out[list_key] = filtered
            count_key = f"{list_key}_total_count"
            if count_key in out:
                out[count_key] = len(filtered)
    raw_ingresses = out.get("ingresses")
    if isinstance(raw_ingresses, list):
        sign_ingresses = [
            row
            for row in raw_ingresses
            if isinstance(row, dict) and row.get("kind") != "house"
        ]
        out["ingresses"] = sign_ingresses
        out["ingresses_total_count"] = len(sign_ingresses)
    return out


def _run_timing_tool(
    tool_name: str,
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None = None,
    birth_time_unknown: bool = False,
    birth_time_window: list[str] | None = None,
    birth_timezone: str | None = None,
    birth_longitude: float | None = None,
    birth_latitude: float | None = None,
    name: str | None = None,
    birth_minute: int = 0,
    birth_second: int | None = 0,
    birth_utc_offset: str | None = None,
    birth_place: str | None = None,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    analysis_datetime: str | None = None,
    firdaria_night_order: str = "nodes_at_end",
    firdaria_year_basis: str = "fixed_365_2425",
    analysis_longitude: float | None = None,
    analysis_latitude: float | None = None,
    analysis_timezone: str | None = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    pd_method: str = "placidus",
    pd_time_key: str = "ptolemy",
    pd_type: Literal["direct", "converse"] = "direct",
    pd_aspects: list[int] | None = None,
    high_latitude_fallback: str = "error",
    pd_direction_mode: str = "zodiacal",
    pd_max_age_years: float = 100.0,
    pd_window_size: int = 6,
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    max_returns: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    lots: Sequence[str] | None = None,
    max_level: int | None = None,
    transit_bodies: Sequence[str] | None = None,
    decennial_start_mode: str = "sect_light",
    decennial_order_type: str = "zodiacal",
    decennial_calendar_type: str = "calendar_360",
) -> dict[str, object]:
    if tool_name == "transit_chart" and (
        birth_time_window is not None or birth_time_unknown
    ):
        return _run_transit_window_tool(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_time_window=birth_time_window,
            birth_time_unknown=birth_time_unknown,
            birth_timezone=birth_timezone,
            birth_longitude=birth_longitude,
            birth_latitude=birth_latitude,
            birth_utc_offset=birth_utc_offset,
            birth_place=birth_place,
            name=name,
            common_kwargs={
                "analysis_year": analysis_year,
                "analysis_month": analysis_month,
                "analysis_day": analysis_day,
                "analysis_hour": analysis_hour,
                "analysis_minute": analysis_minute,
                "analysis_datetime": analysis_datetime,
                "analysis_longitude": analysis_longitude,
                "analysis_latitude": analysis_latitude,
                "analysis_timezone": analysis_timezone,
                "house_system": house_system,
                "zodiac_type": zodiac_type,
                "high_latitude_fallback": high_latitude_fallback,
                "orb_limit": orb_limit,
                "max_hits": max_hits,
                "window_start": window_start,
                "window_end": window_end,
                "transit_bodies": transit_bodies,
            },
        )
    if birth_hour is None:
        raise ParameterError(
            "缺少出生时辰 birth_hour",
            [{"path": "birth_hour", "code": "missing_birth_hour"}],
        )
    house_system = canonical_house_system_name(house_system)
    birth_info = build_predictive_birth_info(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        name=name,
        birth_place=birth_place,
    )
    resolved_analysis_datetime = build_analysis_datetime(
        birth_info,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_datetime=analysis_datetime,
    )
    if tool_name == "firdaria" and firdaria_year_basis == "calendar_anniversary":
        assert isinstance(birth_info, AstroBirthInfo)
        validate_calendar_firdaria_inputs(birth_info, resolved_analysis_datetime)
    return build_western_timing_tool_payload(
        birth_info,
        tool_name=tool_name,
        analysis_datetime=resolved_analysis_datetime,
        firdaria_night_order=firdaria_night_order,
        firdaria_year_basis=firdaria_year_basis,
        analysis_longitude=analysis_longitude,
        analysis_latitude=analysis_latitude,
        analysis_timezone=analysis_timezone,
        house_system=house_system,
        zodiac_type=zodiac_type,
        pd_method=pd_method,
        pd_time_key=pd_time_key,
        pd_type=pd_type,
        pd_aspects=pd_aspects,
        high_latitude_fallback=high_latitude_fallback,
        pd_direction_mode=pd_direction_mode,
        pd_max_age_years=pd_max_age_years,
        pd_window_size=pd_window_size,
        orb_limit=orb_limit,
        max_hits=max_hits,
        max_returns=max_returns,
        window_start=window_start,
        window_end=window_end,
        lots=lots,
        max_level=max_level,
        transit_bodies=transit_bodies,
        decennial_start_mode=decennial_start_mode,
        decennial_order_type=decennial_order_type,
        decennial_calendar_type=decennial_calendar_type,
    )


def calculate_timing_tool(
    tool_name: str,
    **kwargs: Any,
) -> dict[str, object]:
    return _run_timing_tool(tool_name, **kwargs)


def calculate_western_return(
    *,
    return_type: Literal["solar", "lunar", "planetary"],
    **kwargs: Any,
) -> dict[str, object]:
    if return_type == "planetary":
        from fatebridge.services.western_events import calculate_extrareturns

        allowed_birth = {
            "birth_year",
            "birth_month",
            "birth_day",
            "birth_hour",
            "birth_minute",
            "birth_second",
            "birth_timezone",
            "birth_utc_offset",
            "birth_longitude",
            "birth_latitude",
            "birth_place",
            "name",
            "analysis_year",
            "analysis_month",
            "analysis_day",
            "house_system",
            "zodiac_type",
            "window_start",
            "window_end",
            "max_returns",
        }
        filtered = {k: v for k, v in kwargs.items() if k in allowed_birth}
        return calculate_extrareturns(**filtered)
    return _run_timing_tool(f"{return_type}_return", **kwargs)


def calculate_hellenistic_timing(
    *,
    technique: Literal["profection", "zodiacal_releasing", "firdaria", "decennials"],
    **kwargs: Any,
) -> dict[str, object]:
    return _run_timing_tool(technique, **kwargs)


def calculate_primary_directions(
    *,
    mode: Literal["table", "chart"] = "table",
    **kwargs: Any,
) -> dict[str, object]:
    tool_name = "primary_directions" if mode == "table" else "primary_directions_chart"
    return _run_timing_tool(tool_name, **kwargs)


def calculate_western_progression(
    *,
    technique: Literal["solar_arc", "secondary_progression"],
    **kwargs: Any,
) -> dict[str, object]:
    tool_name = "solar_arc" if technique == "solar_arc" else "chart_for_year"
    return _run_timing_tool(tool_name, **kwargs)
