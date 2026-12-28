"""Solar-term and lunar-calendar query service entry points."""

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from fatebridge.core.almanac import build_calendar_context, get_jieqi_year_grid
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.lunar_converter import LunarToSolarResult, lunar_to_solar
from fatebridge.core.solar_time import calculate_solar_time_adjustment
from fatebridge.core.zeji import (
    DEFAULT_ALMANAC_MAX_DAYS,
    AlmanacWindowResult,
    scan_almanac_window,
)
from fatebridge.services.birth_context import apply_civil_utc8_lunar_calendar
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.civil_time import NominalClockLabel
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.formatting import create_pillar_dict
from fatebridge.utils.places import DEFAULT_BIRTH_TIMEZONE


def calculate_jieqi_year(
    *,
    analysis_year: int,
    analysis_timezone: str | None = None,
    analysis_latitude: float | str | None = None,
    analysis_longitude: float | str | None = None,
    jieqis: list[str] | None = None,
) -> dict[str, object]:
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

    result: dict[str, object] = {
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
        "solar_terms": selected_terms,
    }
    if missing_terms:
        result["warnings"] = [f"未识别的节气名称：{'、'.join(missing_terms)}"]
    return result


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
    use_true_solar_time: bool = True,
    true_solar_explicit: bool = True,
) -> dict[str, object]:
    """
    农历换算辅助工具 - 输出农历、节气与干支上下文。
    """
    effective_longitude = parse_geo_coordinate(analysis_longitude, axis="longitude")
    parsed_latitude = parse_geo_coordinate(analysis_latitude, axis="latitude")
    if analysis_timezone is None and effective_longitude is not None:
        raise ParameterError(
            "提供了 analysis_longitude 时必须同时提供 analysis_timezone（或 analysis_place），"
            "不能按默认 Asia/Shanghai 推算真太阳时。",
            [{"path": "analysis_timezone", "code": "timezone_required_with_longitude"}],
            status_code=400,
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
        elif true_solar_explicit:
            raise ParameterError(
                "use_true_solar_time=True 需要 analysis_longitude（或 analysis_place）才能计算真太阳时。",
                [
                    {
                        "path": "analysis_longitude",
                        "code": "longitude_required_for_true_solar_time",
                    }
                ],
                status_code=400,
            )
        else:
            warnings.append("未提供 analysis_longitude，已按直接时间计算。")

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

    analysis_ctx: dict[str, object] = {
        "analysis_year": analysis_year,
        "analysis_month": analysis_month,
        "analysis_day": analysis_day,
        "analysis_hour": analysis_hour,
        "analysis_minute": analysis_minute,
        "analysis_second": analysis_second,
        "date": date_text,
        "time": time_text,
        "timezone": timezone_name,
        "latitude": parsed_latitude,
        "longitude": effective_longitude,
        "use_true_solar_time": use_true_solar_time,
        "input_datetime": input_datetime.isoformat(sep=" "),
        "corrected_datetime": clock.isoformat(sep=" "),
        "time_algorithm": time_algorithm_label,
        "total_correction_minutes": round(total_correction_minutes, 2),
    }

    utc8_date_str = (
        civil_datetime.astimezone(timezone(timedelta(hours=8))).date().isoformat()
        if civil_datetime.tzinfo is not None
        else str(lunar_calendar.get("civil_utc8_date") or "")
    )
    local_date_str = civil_datetime.date().isoformat()
    if utc8_date_str and utc8_date_str != local_date_str:
        warnings.append(
            f"农历按 GB/T 33661-2017 北京时间（UTC+8，对应 {utc8_date_str}）换算，"
            f"与本地民用日期 {local_date_str}（{timezone_name}）跨日不同；"
            "若与按本地日扫描的 almanac_window / date_window_search 对照，请留意该口径差异。"
        )
    result: dict[str, object] = {
        "analysis_type": "lunar_calendar_time",
        "analysis_context": analysis_ctx,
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
        "lunar_date_basis": "civil_utc8_gb_t_33661_2017",
        "calendar_context": calendar_context,
        "lunar_calendar": lunar_calendar,
        "four_pillars": create_pillar_dict(pillars),
    }
    if warnings:
        result["warnings"] = warnings
    return result


def calculate_lunar_to_solar(
    *,
    lunar_year: int,
    lunar_month: int,
    lunar_day: int,
    is_leap_month: bool | None = None,
    timezone: str = "Asia/Shanghai",
) -> LunarToSolarResult:
    """Deterministic Lunar-to-Solar date conversion with explicit leap-month ambiguity."""
    return lunar_to_solar(
        lunar_year=lunar_year,
        lunar_month=lunar_month,
        lunar_day=lunar_day,
        is_leap_month=is_leap_month,
        timezone=timezone,
    )


def calculate_almanac_window(
    *,
    start_date: str,
    end_date: str | None = None,
    timezone: str = "Asia/Shanghai",
    subject_year_branch: str | None = None,
    subject_day_branch: str | None = None,
    jianchu_in: Sequence[str] | None = None,
    exclude_jianchu: Sequence[str] | None = None,
    exclude_clash_branches: Sequence[str] | None = None,
    only_solar_term_days: bool = False,
    huangdao_only: bool = False,
    day_pillar_in: Sequence[str] | None = None,
    day_stem_in: Sequence[str] | None = None,
    day_branch_in: Sequence[str] | None = None,
    month_branch_in: Sequence[str] | None = None,
    mansion_28_in: Sequence[str] | None = None,
    lunar_month: int | None = None,
    lunar_day: int | None = None,
    max_days: int = DEFAULT_ALMANAC_MAX_DAYS,
) -> AlmanacWindowResult:
    """Deterministic Traditional Chinese Almanac & Zeji range scanner."""
    return scan_almanac_window(
        start_date=start_date,
        end_date=end_date,
        timezone=timezone,
        subject_year_branch=subject_year_branch,
        subject_day_branch=subject_day_branch,
        jianchu_in=jianchu_in,
        exclude_jianchu=exclude_jianchu,
        exclude_clash_branches=exclude_clash_branches,
        only_solar_term_days=only_solar_term_days,
        huangdao_only=huangdao_only,
        day_pillar_in=day_pillar_in,
        day_stem_in=day_stem_in,
        day_branch_in=day_branch_in,
        month_branch_in=month_branch_in,
        mansion_28_in=mansion_28_in,
        lunar_month=lunar_month,
        lunar_day=lunar_day,
        max_days=max_days,
    )
