"""西占综合时序聚合（Western Timing）。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, Literal

from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.birth import AstroBirthInfo, GeocentricBirthInfo
from fatebridge.core.astro.native_chart import NativeSubject
from fatebridge.core.astro.time_scales import TertiaryHouseMethod, TertiaryMonthBasis
from fatebridge.core.astro.western_points import TRANSIT_POINT_NAMES
from fatebridge.core.execution_context import active_default_omit_paths
from fatebridge.core.predictive._common import (
    build_lot_payloads,
    build_natal_subject,
    build_subject,
    calculate_age_years,
    determine_sect,
    extract_named_points,
    extract_reference_points,
    sect_label,
)
from fatebridge.core.predictive.decennials import build_decennials_payload
from fatebridge.core.predictive.firdaria import build_firdaria_payload
from fatebridge.core.predictive.primary_directions import (
    build_primary_direction_analysis,
    build_primary_direction_chart_payload,
    build_primary_directions_payload,
)
from fatebridge.core.predictive.profections import (
    build_annual_profection_payload,
    build_given_year_payload,
)
from fatebridge.core.predictive.progressions import (
    build_secondary_progression_payload,
    build_tertiary_progression_payload,
)
from fatebridge.core.predictive.returns import build_return_payload
from fatebridge.core.predictive.solar_arc import build_solar_arc_payload
from fatebridge.core.predictive.transit import (
    build_transit_analysis,
    build_transit_payload,
)
from fatebridge.core.predictive.zodiacal_releasing import (
    _unresolved_lot_payload,
    build_zodiacal_releasing_payload,
)
from fatebridge.utils.civil_time import ZonedCalendar, utc_calendar
from fatebridge.utils.house_systems import (
    house_system_fields,
    house_system_name_for_letter,
    normalize_zodiac_type,
)
from fatebridge.utils.timezones import parse_timezone_name

ALL_WESTERN_TIMING_TECHNIQUES = frozenset(
    {
        "firdaria",
        "profection",
        "solar_return",
        "lunar_return",
        "transit",
        "given_year",
        "secondary_progression",
        "tertiary_progression",
        "solar_arc",
        "primary_directions",
        "primary_direction_chart",
        "decennials",
        "zodiacal_releasing",
    }
)


def _resolve_western_timing_analysis_location(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    *,
    analysis_longitude: float | None = None,
    analysis_latitude: float | None = None,
    analysis_timezone: str | None = None,
) -> dict[str, Any]:
    return {
        "longitude": (
            getattr(birth_info, "longitude", None)
            if analysis_longitude is None
            else analysis_longitude
        ),
        "latitude": (
            getattr(birth_info, "latitude", None)
            if analysis_latitude is None
            else analysis_latitude
        ),
        "timezone": analysis_timezone or birth_info.timezone,
    }


def _build_western_timing_natal_reference(
    natal_subject: NativeSubject,
    *,
    natal_lots: Mapping[str, dict[str, Any]] | None = None,
    point_names: Sequence[str] | None = None,
) -> dict[str, Any]:
    natal_reference: dict[str, Any] = dict(
        extract_named_points(natal_subject, list(point_names))
        if point_names is not None
        else extract_reference_points(natal_subject)
    )
    has_coords = natal_subject.lng is not None and natal_subject.lat is not None
    sect = determine_sect(natal_subject) if has_coords else None
    natal_reference["sect"] = sect
    natal_reference["sect_label"] = sect_label(sect) if sect is not None else None
    if is_ascendant_resolved(natal_subject):
        natal_reference["lots"] = (
            {key: dict(value) for key, value in natal_lots.items()}
            if natal_lots is not None
            else build_lot_payloads(natal_subject)
        )
    else:
        natal_reference["lots"] = {
            lot_key: _unresolved_lot_payload(lot_key)
            for lot_key in ("lot_of_fortune", "lot_of_spirit", "lot_of_eros")
        }
    return natal_reference


def _build_western_timing_analysis_context(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    *,
    analysis_datetime: datetime,
    house_system: str,
    zodiac_type: str,
    analysis_location: dict[str, Any],
    effective_house_system: str | None = None,
    natal_house_system: str | None = None,
    requested_house_system: str | None = None,
    high_latitude_fallback_applied: bool | None = None,
    birth_time_resolved: bool = True,
) -> dict[str, Any]:
    context: dict[str, Any] = {
        "name": birth_info.name,
        "birth_place": birth_info.birth_place,
        "analysis_datetime": analysis_datetime.isoformat(),
        **house_system_fields(effective_house_system or house_system),
        "zodiac_type": normalize_zodiac_type(zodiac_type),
        "analysis_location": analysis_location,
    }
    if natal_house_system is not None and natal_house_system != context.get(
        "house_system"
    ):
        context["natal_house_system"] = natal_house_system
    if requested_house_system is not None:
        context["requested_house_system"] = requested_house_system
    if high_latitude_fallback_applied:
        context["high_latitude_fallback_applied"] = True
    if birth_time_resolved:
        context["birth_datetime"] = birth_info.local_datetime.isoformat()
        context["age_years"] = round(
            calculate_age_years(birth_info, analysis_datetime), 4
        )
    return context


def _build_primary_direction_pair(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    pd_method: str,
    pd_time_key: str,
    pd_type: Literal["direct", "converse"],
    pd_aspects: list[int] | None,
    pd_direction_mode: str = "zodiacal",
    pd_max_age_years: float = 100.0,
    pd_window_size: int = 6,
    natal_lots: Mapping[str, dict[str, Any]] | None = None,
    embedded_in_western_timing: bool = False,
    include_shared_primary_directions: bool = False,
    build_chart: bool = True,
    window_start: str | None = None,
    window_end: str | None = None,
    high_latitude_fallback: str = "error",
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    directions = build_primary_direction_analysis(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        pd_method=pd_method,
        pd_time_key=pd_time_key,
        pd_type=pd_type,
        pd_aspects=pd_aspects,
        max_age_years=pd_max_age_years,
        current_window_size=pd_window_size,
        direction_mode=pd_direction_mode,
        natal_lots=natal_lots,
        window_start=window_start,
        window_end=window_end,
        lazy_omit=None if build_chart else active_default_omit_paths(),
    )
    primary_directions_payload = directions.payload
    if not build_chart:
        return primary_directions_payload, None
    is_windowed = window_start is not None or window_end is not None
    if is_windowed:
        windowed_timeline = primary_directions_payload["timeline"]
        chart_hits = windowed_timeline[:pd_window_size]
        chart_hits_total = len(windowed_timeline)
        windowed_exact = [
            item for item in windowed_timeline if item.get("timing_phase") == "exact"
        ]
        chart_exact_hits = windowed_exact[:pd_window_size]
        chart_exact_total = len(windowed_exact)
    else:
        chart_hits = primary_directions_payload["current_window"]
        chart_hits_total = primary_directions_payload["current_window_total_count"]
        chart_exact_hits = primary_directions_payload["exact_window"]
        chart_exact_total = primary_directions_payload["exact_window_total_count"]
    primary_direction_chart_payload = build_primary_direction_chart_payload(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        pd_method=pd_method,
        pd_time_key=pd_time_key,
        pd_type=pd_type,
        direction_mode=pd_direction_mode,
        coordinate_system=primary_directions_payload["coordinate_system"],
        coordinate_label=primary_directions_payload["coordinate_label"],
        approximation=primary_directions_payload["approximation"],
        approximation_label=primary_directions_payload["approximation_label"],
        coordinate_precision=primary_directions_payload["coordinate_precision"],
        coordinate_backend=primary_directions_payload["coordinate_backend"],
        coordinate_diagnostics=primary_directions_payload["coordinate_diagnostics"],
        coordinate_points=primary_directions_payload["coordinate_points"],
        coordinate_lots=primary_directions_payload["coordinate_lots"],
        current_coordinate_points=primary_directions_payload[
            "current_coordinate_points"
        ],
        current_coordinate_lots=primary_directions_payload["current_coordinate_lots"],
        current_arc_degrees=directions.current_arc,
        current_hits=chart_hits,
        exact_hits=chart_exact_hits,
        hits_total_count=chart_hits_total,
        exact_hits_total_count=chart_exact_total,
        natal_lots=directions.natal_lots,
        context=directions.context,
        equatorial=directions.equatorial,
        embedded_in_western_timing=embedded_in_western_timing,
        include_shared_primary_directions=include_shared_primary_directions,
        window_start=window_start,
        window_end=window_end,
        high_latitude_fallback=high_latitude_fallback,
    )
    return primary_directions_payload, primary_direction_chart_payload


STANDALONE_TOOL_ANALYSIS_TYPES: dict[str, str] = {
    "solar_return": "西占太阳返照",
    "lunar_return": "西占月亮返照",
    "transit_chart": "西占行运盘",
    "solar_arc": "西占太阳弧",
    "secondary_progression": "西占次限盘",
    "tertiary_progression": "西占三限盘",
    "chart_for_year": "西占指定年盘",
    "profection": "西占年小限",
    "primary_directions": "西占主限",
    "primary_directions_chart": "西占主限法盘",
    "zodiacal_releasing": "西占黄道释放",
    "firdaria": "西占法达星限",
    "decennials": "西占十年星限",
}


def _prepare_western_timing_base(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    *,
    house_system: str,
    zodiac_type: str,
    high_latitude_fallback: str,
    analysis_longitude: float | None,
    analysis_latitude: float | None,
    analysis_timezone: str | None,
    resolve_houses: bool = True,
    birth_time_probe: bool = False,
    reference_point_names: Sequence[str] | None = None,
) -> tuple[
    NativeSubject, dict[str, dict[str, Any]], dict[str, Any] | None, dict[str, Any]
]:
    natal_subject = build_natal_subject(
        birth_info,
        house_system=house_system,
        zodiac_type=zodiac_type,
        high_latitude_fallback=high_latitude_fallback,
        resolve_houses=resolve_houses,
    )
    natal_lots = (
        build_lot_payloads(natal_subject)
        if natal_subject.lng is not None
        and natal_subject.lat is not None
        and is_ascendant_resolved(natal_subject)
        else {}
    )
    natal_reference = (
        None
        if birth_time_probe
        else _build_western_timing_natal_reference(
            natal_subject,
            natal_lots=natal_lots,
            point_names=reference_point_names,
        )
    )
    analysis_location = _resolve_western_timing_analysis_location(
        birth_info,
        analysis_longitude=analysis_longitude,
        analysis_latitude=analysis_latitude,
        analysis_timezone=analysis_timezone,
    )
    return natal_subject, natal_lots, natal_reference, analysis_location


def _build_secondary_and_solar_arc(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    house_system: str,
    zodiac_type: str,
    orb_limit: float,
    max_hits: int | None,
    high_latitude_fallback: str,
    window_start: str | None,
    window_end: str | None,
    need_solar_arc: bool,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    progression_payload = build_secondary_progression_payload(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        house_system=house_system,
        zodiac_type=zodiac_type,
        orb_limit=orb_limit,
        max_hits=max_hits,
        high_latitude_fallback=high_latitude_fallback,
    )
    progressed_subject = progression_payload.pop("subject")
    solar_arc_payload = (
        build_solar_arc_payload(
            natal_subject,
            progressed_subject,
            orb_limit=orb_limit,
            max_hits=max_hits,
            progression_options=progression_payload["calculation_options"],
            birth_info=birth_info,
            window_start=window_start,
            window_end=window_end,
        )
        if need_solar_arc
        else None
    )
    return progression_payload, solar_arc_payload


def _build_tertiary_without_subject(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    house_system: str,
    zodiac_type: str,
    orb_limit: float,
    max_hits: int | None,
    high_latitude_fallback: str,
    month_basis: TertiaryMonthBasis,
    house_method: TertiaryHouseMethod,
) -> dict[str, Any]:
    tertiary_payload = build_tertiary_progression_payload(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        house_system=house_system,
        zodiac_type=zodiac_type,
        orb_limit=orb_limit,
        max_hits=max_hits,
        high_latitude_fallback=high_latitude_fallback,
        month_basis=month_basis,
        house_method=house_method,
    )
    tertiary_payload.pop("subject")
    return tertiary_payload


def _build_standalone_payload(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    natal_subject: NativeSubject,
    natal_lots: Mapping[str, dict[str, Any]],
    analysis_location: dict[str, Any],
    *,
    tool_name: str,
    analysis_datetime: datetime,
    firdaria_night_order: str,
    firdaria_year_basis: str,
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
) -> dict[str, Any]:
    if tool_name == "transit_chart":
        return build_transit_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            analysis_longitude=analysis_location["longitude"],
            analysis_latitude=analysis_location["latitude"],
            analysis_timezone=analysis_location["timezone"],
            house_system=house_system,
            zodiac_type=zodiac_type,
            orb_limit=orb_limit,
            max_hits=max_hits,
            include_natal_reference=False,
            high_latitude_fallback=high_latitude_fallback,
            window_start=window_start,
            window_end=window_end,
            transit_bodies=transit_bodies,
            birth_time_probe=birth_time_probe,
        )
    assert isinstance(birth_info, AstroBirthInfo)
    if tool_name in {"solar_return", "lunar_return"}:
        return dict(
            build_return_payload(
                natal_subject,
                analysis_datetime=analysis_datetime,
                analysis_longitude=analysis_location["longitude"],
                analysis_latitude=analysis_location["latitude"],
                analysis_timezone=analysis_location["timezone"],
                include=[tool_name],
                orb_limit=orb_limit,
                max_hits=max_hits,
                max_returns=max_returns,
                window_start=window_start,
                window_end=window_end,
                house_system=house_system,
                high_latitude_fallback=high_latitude_fallback,
            )[tool_name]
        )
    if tool_name in {"solar_arc", "secondary_progression"}:
        progression_payload, solar_arc_payload = _build_secondary_and_solar_arc(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            house_system=house_system,
            zodiac_type=zodiac_type,
            orb_limit=orb_limit,
            max_hits=max_hits,
            high_latitude_fallback=high_latitude_fallback,
            window_start=window_start,
            window_end=window_end,
            need_solar_arc=(tool_name == "solar_arc"),
        )
        if tool_name == "secondary_progression":
            return progression_payload
        assert solar_arc_payload is not None
        return solar_arc_payload
    if tool_name == "tertiary_progression":
        return _build_tertiary_without_subject(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            house_system=house_system,
            zodiac_type=zodiac_type,
            orb_limit=orb_limit,
            max_hits=max_hits,
            high_latitude_fallback=high_latitude_fallback,
            month_basis=tertiary_month_basis,
            house_method=tertiary_house_method,
        )
    if tool_name == "primary_directions":
        return build_primary_directions_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            pd_method=pd_method,
            pd_time_key=pd_time_key,
            pd_type=pd_type,
            pd_aspects=pd_aspects,
            max_age_years=pd_max_age_years,
            current_window_size=pd_window_size,
            direction_mode=pd_direction_mode,
            natal_lots=natal_lots,
            window_start=window_start,
            window_end=window_end,
        )
    if tool_name == "primary_directions_chart":
        _, chart_payload = _build_primary_direction_pair(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            pd_method=pd_method,
            pd_time_key=pd_time_key,
            pd_type=pd_type,
            pd_aspects=pd_aspects,
            pd_direction_mode=pd_direction_mode,
            pd_max_age_years=pd_max_age_years,
            pd_window_size=pd_window_size,
            natal_lots=natal_lots,
            embedded_in_western_timing=False,
            window_start=window_start,
            window_end=window_end,
            high_latitude_fallback=high_latitude_fallback,
        )
        assert chart_payload is not None
        return chart_payload
    if tool_name == "profection":
        return build_annual_profection_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            window_start=window_start,
            window_end=window_end,
        )
    if tool_name == "chart_for_year":
        profection_payload = build_annual_profection_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
        )
        return build_given_year_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            annual_profection=profection_payload,
            analysis_longitude=analysis_location["longitude"],
            analysis_latitude=analysis_location["latitude"],
            analysis_timezone=analysis_location["timezone"],
            house_system=house_system,
            zodiac_type=zodiac_type,
            orb_limit=orb_limit,
            max_hits=max_hits,
            window_start=window_start,
            window_end=window_end,
            high_latitude_fallback=high_latitude_fallback,
        )
    if tool_name == "zodiacal_releasing":
        return build_zodiacal_releasing_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            natal_lots=natal_lots,
            window_start=window_start,
            window_end=window_end,
            lots=lots,
            max_level=max_level,
        )
    if tool_name == "firdaria":
        return build_firdaria_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            firdaria_night_order=firdaria_night_order,
            firdaria_year_basis=firdaria_year_basis,
            window_start=window_start,
            window_end=window_end,
        )
    assert tool_name == "decennials"
    return dict(
        build_decennials_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            start_mode=decennial_start_mode,
            order_type=decennial_order_type,
            calendar_type=decennial_calendar_type,
            window_start=window_start,
            window_end=window_end,
        )
    )


def build_western_timing_tool_payload(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    *,
    tool_name: str,
    analysis_datetime: datetime,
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
) -> dict[str, Any]:
    if tool_name not in STANDALONE_TOOL_ANALYSIS_TYPES:
        raise ValueError(f"Unsupported western timing tool: {tool_name}")
    natal_subject, natal_lots, natal_reference, analysis_location = (
        _prepare_western_timing_base(
            birth_info,
            house_system=house_system,
            zodiac_type=zodiac_type,
            high_latitude_fallback=high_latitude_fallback,
            analysis_longitude=analysis_longitude,
            analysis_latitude=analysis_latitude,
            analysis_timezone=analysis_timezone,
            resolve_houses=not birth_time_probe,
            birth_time_probe=birth_time_probe,
            reference_point_names=(
                TRANSIT_POINT_NAMES if tool_name == "transit_chart" else None
            ),
        )
    )
    natal_house_system = (
        house_system_name_for_letter(natal_subject.houses_system_identifier)
        or house_system
    )
    payload = _build_standalone_payload(
        birth_info,
        natal_subject,
        natal_lots,
        analysis_location,
        tool_name=tool_name,
        analysis_datetime=analysis_datetime,
        firdaria_night_order=firdaria_night_order,
        firdaria_year_basis=firdaria_year_basis,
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
    engine_backend = (
        natal_subject.calculation_basis.get("engine_backend") or "fatebridge-offline"
    )
    payload_hs = payload.get("house_system")
    effective_hs = (
        str(payload_hs)
        if tool_name
        in {"solar_return", "lunar_return", "transit_chart", "chart_for_year"}
        and isinstance(payload_hs, str)
        and payload_hs
        else natal_house_system
    )
    fb_applied = bool(
        payload.get("high_latitude_fallback_applied")
        or natal_subject.calculation_basis.get("high_latitude_fallback_applied")
    )
    req_hs = (
        payload.get("requested_house_system")
        or natal_subject.calculation_basis.get("requested_house_system")
        or (house_system if fb_applied else None)
    )
    analysis_context = _build_western_timing_analysis_context(
        birth_info,
        analysis_datetime=analysis_datetime,
        house_system=house_system,
        zodiac_type=zodiac_type,
        analysis_location=analysis_location,
        effective_house_system=effective_hs,
        natal_house_system=natal_house_system,
        requested_house_system=str(req_hs) if isinstance(req_hs, str) else None,
        high_latitude_fallback_applied=fb_applied or None,
        birth_time_resolved=not birth_time_probe,
    )
    out: dict[str, Any] = {
        "analysis_type": STANDALONE_TOOL_ANALYSIS_TYPES[tool_name],
        "engine": engine_backend,
        "analysis_context": analysis_context,
        **({"natal_reference": natal_reference} if natal_reference is not None else {}),
        **payload,
    }
    out.setdefault("calculation_basis", dict(natal_subject.calculation_basis))
    if isinstance(birth_info, GeocentricBirthInfo) and not birth_time_probe:
        out["status"] = "partial"
        out["unavailable_fields"] = [
            "natal_angles",
            "natal_houses",
            "natal_reference.sect",
            "natal_reference.lots",
        ]
    return out


def build_western_timing_payload(
    birth_info: AstroBirthInfo,
    *,
    analysis_datetime: datetime,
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
    techniques: Sequence[str] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    decennial_start_mode: str = "sect_light",
    decennial_order_type: str = "zodiacal",
    decennial_calendar_type: str = "calendar_360",
    tertiary_month_basis: TertiaryMonthBasis = "tropical_month",
    tertiary_house_method: TertiaryHouseMethod = "quotidian_at_progressed_utc",
) -> dict[str, Any]:
    if techniques is None:
        selected = ALL_WESTERN_TIMING_TECHNIQUES
    else:
        if not techniques:
            raise ValueError("techniques 不能为空列表")
        unknown = [t for t in techniques if t not in ALL_WESTERN_TIMING_TECHNIQUES]
        if unknown:
            raise ValueError(f"Unsupported western timing techniques: {unknown}")
        selected = frozenset(techniques)

    natal_subject, natal_lots, natal_reference, analysis_location = (
        _prepare_western_timing_base(
            birth_info,
            house_system=house_system,
            zodiac_type=zodiac_type,
            high_latitude_fallback=high_latitude_fallback,
            analysis_longitude=analysis_longitude,
            analysis_latitude=analysis_latitude,
            analysis_timezone=analysis_timezone,
        )
    )
    assert natal_reference is not None

    returns_include: list[str] = [
        key for key in ("solar_return", "lunar_return") if key in selected
    ]
    returns_payload = (
        build_return_payload(
            natal_subject,
            analysis_datetime=analysis_datetime,
            analysis_longitude=analysis_location["longitude"],
            analysis_latitude=analysis_location["latitude"],
            analysis_timezone=analysis_location["timezone"],
            include=returns_include,
            orb_limit=orb_limit,
            max_hits=max_hits,
            max_returns=max_returns,
            window_start=window_start,
            window_end=window_end,
            house_system=house_system,
            high_latitude_fallback=high_latitude_fallback,
        )
        if returns_include
        else None
    )

    analysis_subject: NativeSubject | None = None
    if (
        "transit" in selected and window_start is None and window_end is None
    ) or "given_year" in selected:
        analysis_zone = parse_timezone_name(analysis_location["timezone"])
        analysis_local = ZonedCalendar(
            utc_calendar(analysis_datetime), analysis_zone
        ).require_datetime()
        analysis_subject = build_subject(
            name=f"{birth_info.name}-analysis",
            local_datetime=analysis_local,
            longitude=analysis_location["longitude"],
            latitude=analysis_location["latitude"],
            timezone_name=analysis_location["timezone"],
            house_system=house_system,
            zodiac_type=zodiac_type,
            high_latitude_fallback=high_latitude_fallback,
        )

    transit_payload: dict[str, Any] | None = None
    all_transit_hits: list[dict[str, Any]] | None = None
    if "transit" in selected:
        transit_payload, all_transit_hits = build_transit_analysis(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            analysis_longitude=analysis_location["longitude"],
            analysis_latitude=analysis_location["latitude"],
            analysis_timezone=analysis_location["timezone"],
            house_system=house_system,
            zodiac_type=zodiac_type,
            orb_limit=orb_limit,
            max_hits=max_hits,
            transit_subject=analysis_subject,
            include_natal_reference=False,
            high_latitude_fallback=high_latitude_fallback,
            window_start=window_start,
            window_end=window_end,
        )

    directions_section: dict[str, Any] = {}
    if "secondary_progression" in selected or "solar_arc" in selected:
        progression_payload, solar_arc_payload = _build_secondary_and_solar_arc(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            house_system=house_system,
            zodiac_type=zodiac_type,
            orb_limit=orb_limit,
            max_hits=max_hits,
            high_latitude_fallback=high_latitude_fallback,
            window_start=window_start,
            window_end=window_end,
            need_solar_arc=("solar_arc" in selected),
        )
        if "secondary_progression" in selected:
            directions_section["secondary_progression"] = progression_payload
        if solar_arc_payload is not None:
            directions_section["solar_arc"] = solar_arc_payload

    if "tertiary_progression" in selected:
        directions_section["tertiary_progression"] = _build_tertiary_without_subject(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            house_system=house_system,
            zodiac_type=zodiac_type,
            orb_limit=orb_limit,
            max_hits=max_hits,
            high_latitude_fallback=high_latitude_fallback,
            month_basis=tertiary_month_basis,
            house_method=tertiary_house_method,
        )

    if "primary_directions" in selected or "primary_direction_chart" in selected:
        pd_payload, pd_chart_payload = _build_primary_direction_pair(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            pd_method=pd_method,
            pd_time_key=pd_time_key,
            pd_type=pd_type,
            pd_aspects=pd_aspects,
            pd_direction_mode=pd_direction_mode,
            pd_max_age_years=pd_max_age_years,
            pd_window_size=pd_window_size,
            natal_lots=natal_lots,
            embedded_in_western_timing=True,
            include_shared_primary_directions=("primary_directions" in selected),
            build_chart=("primary_direction_chart" in selected),
            window_start=window_start,
            window_end=window_end,
            high_latitude_fallback=high_latitude_fallback,
        )
        if "primary_directions" in selected:
            directions_section["primary_directions"] = pd_payload
        if "primary_direction_chart" in selected and pd_chart_payload is not None:
            directions_section["primary_direction_chart"] = pd_chart_payload

    profection_payload = (
        build_annual_profection_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            window_start=window_start,
            window_end=window_end,
        )
        if ("profection" in selected or "given_year" in selected)
        else None
    )
    given_year_payload: dict[str, Any] | None = None
    if "given_year" in selected:
        assert profection_payload is not None
        given_year_payload = build_given_year_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            annual_profection=profection_payload,
            analysis_longitude=analysis_location["longitude"],
            analysis_latitude=analysis_location["latitude"],
            analysis_timezone=analysis_location["timezone"],
            house_system=house_system,
            zodiac_type=zodiac_type,
            orb_limit=orb_limit,
            max_hits=max_hits,
            analysis_subject=analysis_subject,
            transit_hits=(
                all_transit_hits
                if (window_start is None and window_end is None)
                else None
            ),
            window_start=window_start,
            window_end=window_end,
            high_latitude_fallback=high_latitude_fallback,
        )
        directions_section["given_year"] = given_year_payload

    time_lords_section: dict[str, Any] = {}
    if "profection" in selected and profection_payload is not None:
        time_lords_section["annual_profection"] = profection_payload
    if "firdaria" in selected:
        time_lords_section["firdaria"] = build_firdaria_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            firdaria_night_order=firdaria_night_order,
            firdaria_year_basis=firdaria_year_basis,
            window_start=window_start,
            window_end=window_end,
        )
    if "decennials" in selected:
        time_lords_section["decennials"] = build_decennials_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            start_mode=decennial_start_mode,
            order_type=decennial_order_type,
            calendar_type=decennial_calendar_type,
            window_start=window_start,
            window_end=window_end,
        )
    if "zodiacal_releasing" in selected:
        time_lords_section["zodiacal_releasing"] = build_zodiacal_releasing_payload(
            birth_info,
            natal_subject,
            analysis_datetime=analysis_datetime,
            natal_lots=natal_lots,
            window_start=window_start,
            window_end=window_end,
        )

    effective_house_system = (
        house_system_name_for_letter(natal_subject.houses_system_identifier)
        or house_system
    )
    relocated_sub_charts: list[dict[str, Any]] = [
        c
        for c in (
            (returns_payload or {}).get("solar_return"),
            (returns_payload or {}).get("lunar_return"),
            transit_payload,
            given_year_payload,
        )
        if isinstance(c, dict)
    ]
    any_fb = bool(
        natal_subject.calculation_basis.get("high_latitude_fallback_applied")
        or any(c.get("high_latitude_fallback_applied") for c in relocated_sub_charts)
    )
    result: dict[str, Any] = {
        "analysis_type": "西占推运与返照分析",
        "calculation_basis": dict(natal_subject.calculation_basis),
        "analysis_context": _build_western_timing_analysis_context(
            birth_info,
            analysis_datetime=analysis_datetime,
            house_system=house_system,
            zodiac_type=zodiac_type,
            analysis_location=analysis_location,
            effective_house_system=effective_house_system,
            requested_house_system=house_system if any_fb else None,
            high_latitude_fallback_applied=any_fb or None,
        ),
        "natal_reference": natal_reference,
    }
    if returns_payload is not None:
        result["returns"] = returns_payload
    if transit_payload is not None:
        result["transits"] = {"current_transit": transit_payload}
    if directions_section:
        result["directions"] = directions_section
    if time_lords_section:
        result["time_lords"] = time_lords_section
    return result
