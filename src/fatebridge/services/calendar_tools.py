"""Solar-term and lunar-calendar query service entry points."""

from datetime import datetime, timedelta
from typing import Any

from fatebridge.core.almanac import build_calendar_context, get_jieqi_year_grid
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.solar_time import calculate_solar_time_adjustment
from fatebridge.services.birth_context import apply_civil_utc8_lunar_calendar
from fatebridge.utils.birth_input import canonical_gender
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.civil_time import NominalClockLabel
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.errors import ParameterError, calculation_guard
from fatebridge.utils.formatting import create_pillar_dict
from fatebridge.utils.places import DEFAULT_BIRTH_TIMEZONE


@calculation_guard("全年节气盘")
def calculate_jieqi_year(
    *,
    analysis_year: int,
    analysis_timezone: str | None = None,
    analysis_latitude: float | str | None = None,
    analysis_longitude: float | str | None = None,
    jieqis: list[str] | None = None,
) -> dict[str, Any]:
    """
    全年节气辅助工具 - 生成全年 24 节气列表，并可筛选重点节气。
    """
    timezone_name = analysis_timezone or DEFAULT_BIRTH_TIMEZONE
    parsed_latitude = parse_geo_coordinate(analysis_latitude, axis="latitude")
    parsed_longitude = parse_geo_coordinate(analysis_longitude, axis="longitude")
    normalized_year = int(analysis_year)
    annual_grid = get_jieqi_year_grid(normalized_year, timezone_name)
    requested_terms = jieqis or []
    by_name = {item["name"]: item for item in annual_grid}
    selected_terms = (
        [by_name[name] for name in requested_terms if name in by_name]
        if requested_terms
        else annual_grid
    )
    missing_terms = [name for name in requested_terms if name not in by_name]

    result: dict[str, Any] = {
        "analysis_type": "solar_terms_for_year",
        "analysis_context": {
            "analysis_year": normalized_year,
            "year": normalized_year,
            "timezone": timezone_name,
            "latitude": parsed_latitude,
            "longitude": parsed_longitude,
            "requested_jieqis": requested_terms,
        },
        "year": normalized_year,
        "jieqi_year": selected_terms,
    }
    if missing_terms:
        result["warnings"] = [f"未识别的节气名称：{'、'.join(missing_terms)}"]
    return result


@calculation_guard("农历换算")
def calculate_nongli_time(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_latitude: float | str | None = None,
    analysis_longitude: float | str | None = None,
    gender: Any | None = None,
    use_true_solar_time: bool = True,
    ad: int = 1,
) -> dict[str, Any]:
    """
    农历换算辅助工具 - 输出农历、节气与干支上下文。
    """
    if ad != 1:
        raise ParameterError(
            "离线农历换算当前仅支持公元日期（ad=1）。",
            [
                {
                    "path": "ad",
                    "code": "invalid_parameter",
                    "constraints": {"allowed": [1]},
                }
            ],
        )

    timezone_name = analysis_timezone or DEFAULT_BIRTH_TIMEZONE
    input_datetime = datetime(
        analysis_year,
        analysis_month,
        analysis_day,
        analysis_hour,
        analysis_minute,
        analysis_second,
    )
    date_text = f"{analysis_year:04d}-{analysis_month:02d}-{analysis_day:02d}"
    time_text = f"{analysis_hour:02d}:{analysis_minute:02d}:{analysis_second:02d}"
    civil_datetime = resolve_civil_clock(
        input_datetime,
        timezone_name,
        analysis_utc_offset,
        timezone_field="analysis_timezone",
    )
    clock = NominalClockLabel.from_local_datetime(input_datetime)
    total_correction_minutes = 0.0
    effective_longitude = parse_geo_coordinate(analysis_longitude, axis="longitude")
    parsed_latitude = parse_geo_coordinate(analysis_latitude, axis="latitude")
    time_algorithm_label = "direct_time"
    warnings: list[str] = []

    if use_true_solar_time:
        if effective_longitude is not None:
            adjustment = calculate_solar_time_adjustment(
                civil_datetime,
                timezone_name,
                effective_longitude,
            )
            total_correction_minutes = adjustment["total_correction_minutes"]
            clock = clock.shifted(timedelta(minutes=total_correction_minutes))
            time_algorithm_label = "true_solar_time"
        else:
            warnings.append(
                "use_true_solar_time=True 需要 analysis_longitude 才能计算真太阳时，已回退为直接时间。"
            )

    pillars = BaZiCalendar.get_four_pillars(
        clock,
        timezone_name=timezone_name,
        civil_datetime=civil_datetime,
    )
    calendar_context = build_calendar_context(
        clock,
        timezone_name=timezone_name,
        pillars=pillars,
        civil_datetime=civil_datetime,
    )
    apply_civil_utc8_lunar_calendar(
        calendar_context,
        civil_datetime=civil_datetime,
        timezone_name=timezone_name,
        pillars=pillars,
    )
    lunar_calendar = calendar_context.get("lunar_calendar") or {}
    lunar_support = calendar_context.get("lunar_calendar_support") or {}
    if not lunar_support.get("supported", bool(lunar_calendar)):
        reason = lunar_support.get("reason") or "离线农历换算当前不支持该日期。"
        raise ParameterError(
            reason,
            [{"path": "analysis_year", "code": "out_of_supported_range"}],
        )

    year_ganzhi = f"{pillars['year'][0]}{pillars['year'][1]}"
    month_ganzhi = f"{pillars['month'][0]}{pillars['month'][1]}"
    day_ganzhi = f"{pillars['day'][0]}{pillars['day'][1]}"
    time_ganzhi = f"{pillars['hour'][0]}{pillars['hour'][1]}"
    nongli_display = (
        f"{lunar_calendar.get('year_cn', '')}年"
        f"{lunar_calendar.get('month_cn', '')}"
        f"{lunar_calendar.get('day_cn', '')}"
    ).strip() or lunar_calendar.get("display", "")

    normalized_gender = canonical_gender(gender) if gender is not None else None
    analysis_ctx: dict[str, Any] = {
        "analysis_year": analysis_year,
        "analysis_month": analysis_month,
        "analysis_day": analysis_day,
        "analysis_hour": analysis_hour,
        "analysis_minute": analysis_minute,
        "date": date_text,
        "time": time_text,
        "timezone": timezone_name,
        "latitude": parsed_latitude,
        "longitude": effective_longitude,
        "use_true_solar_time": use_true_solar_time,
        "ad": ad,
        "input_datetime": input_datetime.isoformat(sep=" "),
        "corrected_datetime": clock.isoformat(sep=" "),
        "time_algorithm": time_algorithm_label,
        "total_correction_minutes": round(total_correction_minutes, 2),
    }
    person_payload: dict[str, Any] = {
        "birth_datetime": input_datetime.isoformat(sep=" "),
        "normalized_birth_datetime": clock.isoformat(sep=" "),
        "birth_timezone": timezone_name,
        "birth_longitude": effective_longitude,
        "birth_latitude": parsed_latitude,
        "time_algorithm": time_algorithm_label,
    }
    if normalized_gender is not None:
        analysis_ctx["gender"] = normalized_gender
        person_payload["gender"] = normalized_gender

    result: dict[str, Any] = {
        "analysis_type": "lunar_calendar_time",
        "analysis_context": analysis_ctx,
        "person_info": person_payload,
        "nongli": nongli_display,
        "year_ganzhi": year_ganzhi,
        "month_ganzhi": lunar_calendar.get("month_ganzhi", month_ganzhi),
        "day_ganzhi": lunar_calendar.get("day_ganzhi", day_ganzhi),
        "time_ganzhi": lunar_calendar.get("time_ganzhi", time_ganzhi),
        "jieqi": lunar_calendar.get("jieqi"),
        "jiedelta": lunar_calendar.get("jiedelta"),
        "month": lunar_calendar.get("month_cn"),
        "day": lunar_calendar.get("day_cn"),
        "month_int": lunar_calendar.get("month"),
        "day_int": lunar_calendar.get("day"),
        "leap": lunar_calendar.get("is_leap_month", False),
        "calendar_context": calendar_context,
        "lunar_calendar": lunar_calendar,
        "four_pillars": create_pillar_dict(pillars),
    }
    if warnings:
        result["warnings"] = warnings
    return result
