"""
FateBridge western predictive timing services.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Literal, TypedDict, cast

from typing_extensions import NotRequired

from fatebridge.core.astro.birth import AstroBirthInfo, require_resolved_birth_timezone
from fatebridge.core.astro.time_scales import TertiaryHouseMethod, TertiaryMonthBasis
from fatebridge.core.predictive._common import (
    build_analysis_datetime,
    build_predictive_birth_info,
)
from fatebridge.core.predictive.firdaria import validate_calendar_firdaria_inputs
from fatebridge.core.predictive.transit import TransitPassage
from fatebridge.core.predictive.western_timing import (
    build_western_timing_payload,
    build_western_timing_tool_payload,
)
from fatebridge.utils.birth_time_window import sample_window_times
from fatebridge.utils.civil_clock import local_interval_preimages, resolve_civil_clock
from fatebridge.utils.civil_time import (
    NominalClockLabel,
    ZonedCalendar,
    utc_ordering_key,
)
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.house_systems import canonical_house_system_name
from fatebridge.utils.places import resolve_birth_place_context
from fatebridge.utils.timezones import format_utc_offset, parse_timezone_name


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
    tertiary_month_basis: TertiaryMonthBasis = "tropical_month",
    tertiary_house_method: TertiaryHouseMethod = "quotidian_at_progressed_utc",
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
        validate_calendar_firdaria_inputs(
            birth_info,
            resolved_analysis_datetime,
            birth_disambiguated=birth_utc_offset is not None,
        )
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
        tertiary_month_basis=tertiary_month_basis,
        tertiary_house_method=tertiary_house_method,
    )


class TransitProbeHit(TypedDict):
    source: str
    target: str
    aspect: str
    peak_at: NotRequired[str]
    entry_at: NotRequired[str]
    exit_at: NotRequired[str]
    _passage: NotRequired[TransitPassage]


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


def _transit_utc_key(label: str) -> tuple[int, int]:
    # Keep UTC second 60 after second 59 on its own day, before the next midnight.
    utc = ZonedCalendar.from_isoformat(label.replace(":60", ":59", 1)).utc
    return utc.ordinal, utc.microseconds_of_day + (1_000_000 if ":60" in label else 0)


def _matched_transit_hits(
    start: list[TransitProbeHit], end: list[TransitProbeHit]
) -> list[dict[str, object]]:
    def key(row: TransitProbeHit) -> tuple[str, str, str, tuple[float, int] | None]:
        passage = row.get("_passage")
        return (
            row["source"],
            row["target"],
            row["aspect"],
            (passage.branch_degrees, passage.motion_segment) if passage else None,
        )

    end_by_key: defaultdict[
        tuple[str, str, str, tuple[float, int] | None], list[TransitProbeHit]
    ] = defaultdict(list)
    for row in end:
        end_by_key[key(row)].append(row)
    hits = []
    for row in start:
        if row["target"] not in _NATAL_SLOW_BODIES:
            continue
        passage = row.get("_passage")
        for other in end_by_key.get(key(row), ()):
            other_passage = other.get("_passage")
            if (
                passage is not None
                and other_passage is not None
                and abs(passage.unwrapped_longitude - other_passage.unwrapped_longitude)
                >= 180.0
            ):
                continue
            entry = {
                field: value
                for field, value in row.items()
                if field != "_passage" and field in other and value == other.get(field)
            }
            for field in ("peak_at", "entry_at", "exit_at"):
                first, last = row.get(field), other.get(field)
                if isinstance(first, str) and isinstance(last, str) and first != last:
                    entry[field] = None
                    entry[f"{field}_earliest"], entry[f"{field}_latest"] = sorted(
                        (first, last), key=_transit_utc_key
                    )
            hits.append(entry)
            break
    return hits


def _resolve_transit_window_endpoints(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_time_window: list[str] | None,
    birth_timezone: str | None,
    birth_utc_offset: str | None,
    birth_place: str | None,
) -> tuple[str, list[datetime], bool]:
    """Resolve endpoint civil datetimes, timezone name, and exact-window flag."""
    if birth_time_window is not None:
        pts = sample_window_times(
            birth_time_window[0], birth_time_window[1], step_minutes=1440
        )
        endpoint_pts = tuple((hour, minute, 0) for hour, minute in pts)
    else:
        endpoint_pts = ((0, 0, 0), (23, 59, 59))

    place_ctx = resolve_birth_place_context(birth_place)
    tz_source = (
        "birth_timezone"
        if birth_timezone
        else ("birth_place" if place_ctx.timezone else "default_timezone")
    )
    require_resolved_birth_timezone(tz_source)
    tz_name = birth_timezone or place_ctx.timezone
    assert isinstance(tz_name, str) and tz_name
    first_wall = datetime(birth_year, birth_month, birth_day, *endpoint_pts[0])
    last_wall = datetime(birth_year, birth_month, birth_day, *endpoint_pts[-1])
    if birth_utc_offset is not None:
        dt_start, dt_end = (
            resolve_civil_clock(
                wall, tz_name, birth_utc_offset, offset_field="birth_utc_offset"
            )
            for wall in (first_wall, last_wall)
        )
    else:
        zone = parse_timezone_name(tz_name)
        one_second = timedelta(seconds=1)
        end_exclusive = NominalClockLabel.from_local_datetime(last_wall).shifted(
            one_second
        )
        intervals = local_interval_preimages(first_wall, end_exclusive, zone)
        if not intervals:
            raise ParameterError(
                "出生时段没有可解析的民用时刻",
                [
                    {
                        "path": (
                            "birth_time_window" if birth_time_window else "birth_day"
                        ),
                        "code": "nonexistent_local_time",
                    }
                ],
            )
        dt_start = ZonedCalendar(intervals[0][0], zone).require_datetime()
        dt_end = ZonedCalendar(
            intervals[-1][1].shifted(-one_second), zone
        ).require_datetime()
    endpoints = (
        [dt_start]
        if utc_ordering_key(dt_start) == utc_ordering_key(dt_end)
        else [dt_start, dt_end]
    )
    is_exact = birth_time_window is not None and (
        birth_time_window[0] == birth_time_window[1] and len(endpoints) == 1
    )
    return tz_name, endpoints, is_exact


def _merge_transit_window_hits(
    out: dict[str, object],
    end: dict[str, object],
    max_hits: int | None,
) -> None:
    """Keep only slow-natal transit hits that persist across both window endpoints."""
    for list_key in ("aspects", "exact_aspects", "aspect_events", "grazing_events"):
        start_rows, end_rows = out.get(list_key), end.get(list_key)
        if not isinstance(start_rows, list):
            continue
        hits = _matched_transit_hits(
            start_rows, end_rows if isinstance(end_rows, list) else []
        )
        if list_key in {"aspect_events", "grazing_events"}:
            hits.sort(
                key=lambda row: _transit_utc_key(
                    cast(str, row.get("peak_at") or row["peak_at_earliest"])
                )
            )
        count_key = f"{list_key}_total_count"
        if count_key in out:
            out[count_key] = len(hits)
        if max_hits is not None and list_key != "grazing_events":
            out[list_key] = hits[:max_hits]
            if list_key != "exact_aspects" and len(hits) > max_hits:
                out[f"{list_key}_truncated"] = True
        else:
            out[list_key] = hits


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
    tz_name, endpoints, is_exact = _resolve_transit_window_endpoints(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_time_window=birth_time_window,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_place=birth_place,
    )

    def run_at_clock(clock: datetime) -> dict[str, object]:
        offset = clock.utcoffset()
        kwargs = common_kwargs if is_exact else common_kwargs | {"max_hits": None}
        return _run_timing_tool(
            "transit_chart",
            birth_year=clock.year,
            birth_month=clock.month,
            birth_day=clock.day,
            birth_hour=clock.hour,
            birth_minute=clock.minute,
            birth_second=clock.second,
            birth_timezone=tz_name,
            birth_utc_offset=(
                format_utc_offset(offset) if offset is not None else birth_utc_offset
            ),
            birth_longitude=birth_longitude,
            birth_latitude=birth_latitude,
            birth_place=birth_place,
            name=name,
            birth_time_probe=not is_exact,
            **kwargs,
        )

    out = run_at_clock(endpoints[0])
    coverage: dict[str, object] = {
        "mode": "birth_time_unknown" if birth_time_unknown else "birth_time_window",
        "sample_count": len(endpoints),
    }
    if birth_time_window is not None:
        out["birth_time_window"] = {
            "window": list(birth_time_window),
            "sample_count": len(endpoints),
        }
        coverage["window"] = list(birth_time_window)
    out["coverage"] = coverage
    if is_exact:
        out.setdefault("status", "complete")
        return out

    end = run_at_clock(endpoints[-1]) if len(endpoints) > 1 else out
    out["status"] = "partial"
    coverage.update(
        {
            "sampling_method": "birth_window_endpoints",
            "sampled_birth_datetimes": [clock.isoformat() for clock in endpoints],
            "omitted": [
                "natal_angles",
                "natal_houses",
                "natal_moon_aspects",
                "natal_reference",
            ],
        }
    )
    out["unavailable_fields"] = [
        "analysis_context.birth_datetime",
        "analysis_context.age_years",
        "natal_reference",
        "house_emphasis",
        "natal_angles",
        "natal_moon_aspects",
    ]
    out["house_emphasis"] = None
    _merge_transit_window_hits(
        out, end, cast(int | None, common_kwargs.get("max_hits"))
    )
    return out


def _execute_timing_payload(
    tool_name: str,
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int | None,
    birth_timezone: str | None,
    birth_longitude: float | None,
    birth_latitude: float | None,
    name: str | None,
    birth_minute: int,
    birth_second: int | None,
    birth_utc_offset: str | None,
    birth_place: str | None,
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    analysis_hour: int | None,
    analysis_minute: int | None,
    analysis_datetime: str | None,
    firdaria_night_order: str,
    firdaria_year_basis: str,
    analysis_longitude: float | None,
    analysis_latitude: float | None,
    analysis_timezone: str | None,
    house_system: str,
    zodiac_type: str,
    pd_method: str,
    pd_time_key: str,
    pd_type: Literal["direct", "converse"],
    pd_aspects: list[int] | None,
    high_latitude_fallback: str,
    pd_direction_mode: str,
    pd_max_age_years: float,
    pd_window_size: int,
    orb_limit: float,
    max_hits: int | None,
    max_returns: int | None,
    window_start: str | None,
    window_end: str | None,
    lots: Sequence[str] | None,
    max_level: int | None,
    transit_bodies: Sequence[str] | None,
    decennial_start_mode: str,
    decennial_order_type: str,
    decennial_calendar_type: str,
    tertiary_month_basis: TertiaryMonthBasis,
    tertiary_house_method: TertiaryHouseMethod,
    birth_time_probe: bool,
) -> dict[str, object]:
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
        validate_calendar_firdaria_inputs(
            birth_info,
            resolved_analysis_datetime,
            birth_disambiguated=birth_utc_offset is not None,
        )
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
        tertiary_month_basis=tertiary_month_basis,
        tertiary_house_method=tertiary_house_method,
        birth_time_probe=birth_time_probe,
    )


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
    tertiary_month_basis: TertiaryMonthBasis = "tropical_month",
    tertiary_house_method: TertiaryHouseMethod = "quotidian_at_progressed_utc",
    birth_time_probe: bool = False,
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
    return _execute_timing_payload(
        tool_name,
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_timezone=birth_timezone,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        name=name,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_utc_offset=birth_utc_offset,
        birth_place=birth_place,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_datetime=analysis_datetime,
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
        tertiary_month_basis=tertiary_month_basis,
        tertiary_house_method=tertiary_house_method,
        birth_time_probe=birth_time_probe,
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
    technique: Literal[
        "solar_arc",
        "secondary_progression",
        "tertiary_progression",
        "given_year",
    ],
    **kwargs: Any,
) -> dict[str, object]:
    tool_name = "chart_for_year" if technique == "given_year" else technique
    return _run_timing_tool(tool_name, **kwargs)
