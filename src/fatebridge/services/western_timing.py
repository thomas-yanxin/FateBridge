"""
FateBridge western predictive timing services.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from fatebridge.core.predictive._common import (
    build_analysis_datetime,
    build_predictive_birth_info,
)
from fatebridge.core.predictive.firdaria import validate_calendar_firdaria_inputs
from fatebridge.core.predictive.western_timing import (
    build_western_timing_payload,
    build_western_timing_tool_payload,
)
from fatebridge.utils.house_systems import canonical_house_system_name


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
) -> dict[str, Any]:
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


def _run_timing_tool(
    tool_name: str,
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
    window_start: str | None = None,
    window_end: str | None = None,
    lots: Sequence[str] | None = None,
    max_level: int | None = None,
    transit_bodies: Sequence[str] | None = None,
    decennial_start_mode: str = "sect_light",
    decennial_order_type: str = "zodiacal",
    decennial_calendar_type: str = "calendar_360",
) -> dict[str, Any]:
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
