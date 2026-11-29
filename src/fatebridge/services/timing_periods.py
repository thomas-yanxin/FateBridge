"""BaZi flow analyses from the annual to the hourly layer."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from dateutil.tz import resolve_imaginary

from fatebridge.analysis.timing_effects import TimingEffectsAnalysis
from fatebridge.core.almanac import (
    build_calendar_context,
    get_bazi_month_boundaries,
    localize_datetime,
)
from fatebridge.core.bazi.calendar import ChangshengSchool, DutyProfile, ZiHourPolicy
from fatebridge.core.bazi.policies import YearBoundaryPolicy
from fatebridge.core.bazi.timing import TimingAnalysis
from fatebridge.core.time_window import overlaps_window
from fatebridge.services.birth_context import (
    BirthComputationContext,
    build_birth_computation_context,
)
from fatebridge.services.timing_clock import resolve_analysis_moment
from fatebridge.services.timing_state import (
    calculate_analysis_age,
    resolve_local_window_bounds,
    serialize_element_effects,
)
from fatebridge.utils.birth_input import PersonInfo
from fatebridge.utils.civil_time import datetime_fromisoformat_preserving_offset
from fatebridge.utils.errors import ParameterError, calculation_guard
from fatebridge.utils.formatting import format_clock_datetime
from fatebridge.utils.timezones import parse_timezone_name


def _resolve_active_dayun_context(
    birth_context: BirthComputationContext,
    moment: datetime,
) -> tuple[tuple[str, str] | None, Literal["dayun", "xiaoyun"], str | None]:
    normalized = birth_context.normalized_birth_time
    dayun_res = TimingEffectsAnalysis.analyze_dayun_effects(
        birth_context.birth_pillars,
        normalized.input_datetime,
        birth_context.person.gender,
        calculate_analysis_age(normalized.input_datetime, moment),
        timezone_name=normalized.timezone,
        original_element_counts=birth_context.original_element_counts,
        analysis_moment=moment,
        allow_missing_gender=True,
    )
    if "dayun_info" in dayun_res:
        info = dayun_res["dayun_info"]
        return (info["stem"], info["branch"]), "dayun", "active"
    if dayun_res.get("status") == "before_dayun" and "xiaoyun_info" in dayun_res:
        info = dayun_res["xiaoyun_info"]
        return (info["stem"], info["branch"]), "xiaoyun", "before_dayun"
    return None, "dayun", dayun_res.get("status")


def _yearly_timeline_entry(liunian_result: dict[str, Any]) -> dict[str, Any]:
    return {
        **liunian_result["liunian_info"],
        "element_effects": serialize_element_effects(liunian_result["element_effects"]),
    }


def _monthly_timeline_entry(
    order: int,
    step_dt: datetime,
    liuyue_result: dict[str, Any],
    liunian_info: dict[str, Any],
) -> dict[str, Any]:
    liuyue_analysis = liuyue_result["liuyue_analysis"]
    liuyue_info = liuyue_analysis["liuyue_info"]
    detailed = liuyue_analysis["detailed_analysis"]
    element_effects = liuyue_analysis["element_effects"]
    combo = liuyue_result.get("combination_effects", {})
    liunian_combo = combo.get("liuyue_liunian", {})
    dayun_combo = combo.get("liuyue_dayun", {})
    dayun_entry: dict[str, Any] = {
        "pillar": dayun_combo.get("pillar"),
        "relations": dayun_combo.get("relations", []),
    }
    if dayun_combo.get("layer") and dayun_combo["layer"] != "dayun":
        dayun_entry["layer"] = dayun_combo["layer"]
    if dayun_combo.get("status"):
        dayun_entry["status"] = dayun_combo["status"]
    return {
        "order": order,
        "analysis_datetime": step_dt.strftime("%Y-%m-%d %H:%M"),
        "pillar": liuyue_info["pillar"],
        "stem": liuyue_info["stem"],
        "branch": liuyue_info["branch"],
        "element": liuyue_info["element"],
        "nayin": liuyue_info["nayin"],
        "stem_ten_god": detailed["shishen_analysis"]["stem_relation"],
        "liunian_pillar": liunian_info["pillar"],
        "solar_term_window": liuyue_info["solar_term_window"],
        "overall_effect": element_effects["overall_effect"],
        "element_effects": serialize_element_effects(element_effects),
        "natal_relations": detailed["natal_relations"],
        "shensha": detailed["shensha"],
        "interactions": {
            "dayun": dayun_entry,
            "liunian": {
                "pillar": liunian_info["pillar"],
                "relations": liunian_combo.get("relations", []),
            },
        },
    }


def _daily_timeline_entry(
    order: int,
    step_dt: datetime,
    liuri_result: dict[str, Any],
) -> dict[str, Any]:
    liuri_info = liuri_result["liuri_info"]
    detailed = liuri_result["detailed_analysis"]
    element_effects = liuri_result["element_effects"]
    return {
        "order": order,
        "date": step_dt.strftime("%Y-%m-%d"),
        "pillar": liuri_info["pillar"],
        "stem": liuri_info["stem"],
        "branch": liuri_info["branch"],
        "element": liuri_info["element"],
        "nayin": liuri_info["nayin"],
        "weekday": liuri_info["weekday"],
        "stem_ten_god": detailed["shishen_analysis"]["stem_relation"],
        "late_zi_rollover_applied": liuri_info["late_zi_rollover_applied"],
        "overall_effect": element_effects["overall_effect"],
        "element_effects": serialize_element_effects(element_effects),
        "natal_relations": detailed["natal_relations"],
    }


def _hourly_timeline_entry(
    order: int,
    slot_start: datetime,
    slot_end: datetime,
    local_dt: datetime,
    liushi_result: dict[str, Any],
) -> dict[str, Any]:
    liushi_info = liushi_result["liushi_info"]
    detailed = liushi_result["detailed_analysis"]
    element_effects = liushi_result["element_effects"]
    return {
        "order": order,
        "analysis_datetime": local_dt.strftime("%Y-%m-%d %H:%M"),
        "start": slot_start.isoformat(),
        "end": slot_end.isoformat(),
        "pillar": liushi_info["pillar"],
        "stem": liushi_info["stem"],
        "branch": liushi_info["branch"],
        "element": liushi_info["element"],
        "nayin": liushi_info["nayin"],
        "hour": liushi_info["hour"],
        "shichen": liushi_info["shichen"],
        "stem_ten_god": detailed["shishen_analysis"]["stem_relation"],
        "hidden_stems": detailed["shishen_analysis"]["hidden_stems"],
        "natal_relations": detailed["natal_relations"],
        "shensha": detailed["shensha"],
        "overall_effect": element_effects["overall_effect"],
        "element_effects": serialize_element_effects(element_effects),
    }


@calculation_guard("流年分析计算")
def calculate_liunian_analysis(
    person: PersonInfo,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    *,
    end_year: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    year_boundary_policy: YearBoundaryPolicy = "lichun",
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
) -> dict[str, Any]:
    """流年专项分析：包含年柱干支、十神、纳音、与命局完整刑冲合害破暗合及流年神煞。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
    )
    normalized_birth_time = birth_context.normalized_birth_time
    birth_date = normalized_birth_time.corrected_datetime
    timezone_name = normalized_birth_time.timezone

    resolution = resolve_analysis_moment(
        "liunian_analysis",
        timezone_name,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
    )
    analysis_date = resolution.moment
    target_year = analysis_date.year
    provided_fields = resolution.reference["provided_fields"]
    year_only = provided_fields == ["analysis_year"]

    if end_year is not None:
        if end_year < target_year:
            msg = "end_year不能小于analysis_year"
            raise ParameterError(
                msg,
                [
                    {
                        "path": "end_year",
                        "code": "invalid_year_range",
                        "message": msg,
                        "constraints": {"ge": target_year},
                    }
                ],
            )
        if end_year - target_year + 1 > 20:
            msg = "年份扫描范围最多20年（end_year - analysis_year + 1 <= 20）"
            raise ParameterError(
                msg,
                [
                    {
                        "path": "end_year",
                        "code": "year_range_too_large",
                        "message": msg,
                        "constraints": {"le": target_year + 19},
                    }
                ],
            )

    liunian_result = TimingEffectsAnalysis.analyze_liunian_effects(
        birth_context.birth_pillars,
        target_year,
        original_element_counts=birth_context.original_element_counts,
        moment=None if year_only else analysis_date,
        timezone_name=timezone_name,
        year_boundary_policy=year_boundary_policy,
    )

    liunian_info = liunian_result["liunian_info"]
    element_effects = liunian_result["element_effects"]

    result: dict[str, Any] = {
        "analysis_type": "bazi_yearly_timing",
        "person_info": {
            "name": person.name,
            "target_year": liunian_info["year"],
            "birth_datetime": format_clock_datetime(
                normalized_birth_time.input_datetime,
                include_seconds=person.birth_second is not None,
            ),
            "normalized_birth_datetime": format_clock_datetime(
                birth_date, include_seconds=person.birth_second is not None
            ),
            "time_adjustment": normalized_birth_time.as_dict(),
        },
        "element_distribution": birth_context.element_analysis["element_distribution"],
        "calendar_context": birth_context.birth_calendar_context,
        "liunian": liunian_info,
        "element_effects": serialize_element_effects(element_effects),
        "analysis_context": resolution.reference,
    }
    if window_start is not None or window_end is not None:
        ws_local, we_local = resolve_local_window_bounds(
            window_start,
            window_end,
            timezone_name,
            default_span=timedelta(days=3652),
        )
        ws_utc = ws_local.astimezone(timezone.utc)
        we_utc = we_local.astimezone(timezone.utc)
        yearly_timeline: list[dict[str, Any]] = []
        for yr in range(ws_local.year - 1, we_local.year + 2):
            yr_result = TimingEffectsAnalysis.analyze_liunian_effects(
                birth_context.birth_pillars,
                yr,
                original_element_counts=birth_context.original_element_counts,
                timezone_name=timezone_name,
                year_boundary_policy=year_boundary_policy,
            )
            if year_boundary_policy == "gregorian":
                win_start = localize_datetime(
                    datetime(yr, 1, 1, 0, 0, 0), timezone_name
                )
                win_end = localize_datetime(
                    datetime(yr, 12, 31, 23, 59, 59, 999999), timezone_name
                )
            else:
                syw = yr_result["liunian_info"]["solar_year_window"]
                win_start = datetime_fromisoformat_preserving_offset(
                    syw["start_lichun"]
                )
                win_end = datetime_fromisoformat_preserving_offset(
                    syw["end_lichun"]
                ) - timedelta(microseconds=1)
            if overlaps_window(win_start, win_end, ws_utc, we_utc):
                yearly_timeline.append(_yearly_timeline_entry(yr_result))
        if len(yearly_timeline) > 20:
            raise ParameterError(
                "年份扫描范围最多20年",
                [{"path": "window_end", "code": "year_range_too_large"}],
            )
        result["yearly_timeline"] = yearly_timeline
    elif end_year is not None:
        yearly_timeline = []
        for yr in range(target_year, end_year + 1):
            if year_only and yr == target_year:
                yr_result = liunian_result
            else:
                yr_result = TimingEffectsAnalysis.analyze_liunian_effects(
                    birth_context.birth_pillars,
                    yr,
                    original_element_counts=birth_context.original_element_counts,
                    timezone_name=timezone_name,
                    year_boundary_policy=year_boundary_policy,
                )
            yearly_timeline.append(_yearly_timeline_entry(yr_result))
        result["yearly_timeline"] = yearly_timeline
    return result


@calculation_guard("流月分析计算")
def calculate_liuyue_analysis(
    person: PersonInfo,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    *,
    year_boundary_policy: YearBoundaryPolicy = "lichun",
    scan_months: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
) -> dict[str, Any]:
    """流月专项分析：包含节令月干支、十神、与命局及流年完整交互关系及神煞。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
    )
    normalized_birth_time = birth_context.normalized_birth_time
    birth_date = normalized_birth_time.corrected_datetime
    timezone_name = normalized_birth_time.timezone

    resolution = resolve_analysis_moment(
        "liuyue_analysis",
        timezone_name,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
    )
    analysis_date = resolution.moment
    analysis_year, analysis_month, analysis_day = (
        analysis_date.year,
        analysis_date.month,
        analysis_date.day,
    )
    analysis_calendar_context = build_calendar_context(
        analysis_date,
        timezone_name=timezone_name,
    )
    liuyue_info = TimingAnalysis.calculate_liuyue(
        analysis_year,
        analysis_month,
        target_day=analysis_day,
        timezone_name=timezone_name,
        target_date=analysis_date,
    )
    liunian_analysis = TimingEffectsAnalysis.analyze_liunian_effects(
        birth_context.birth_pillars,
        analysis_year,
        original_element_counts=birth_context.original_element_counts,
        moment=analysis_date,
        timezone_name=timezone_name,
        year_boundary_policy=year_boundary_policy,
    )
    dayun_pillar, dayun_layer, dayun_status = _resolve_active_dayun_context(
        birth_context, analysis_date
    )
    liuyue_result = TimingEffectsAnalysis.analyze_liuyue_comprehensive(
        birth_context.birth_pillars,
        analysis_year,
        analysis_month,
        include_liunian=True,
        target_day=analysis_day,
        timezone_name=timezone_name,
        target_date=analysis_date,
        liuyue_info=liuyue_info,
        liunian_analysis=liunian_analysis,
        original_element_counts=birth_context.original_element_counts,
        year_boundary_policy=year_boundary_policy,
        dayun_pillar=dayun_pillar,
        dayun_layer=dayun_layer,
        dayun_status=dayun_status,
    )

    liuyue_analysis = liuyue_result["liuyue_analysis"]
    liuyue_info = liuyue_analysis["liuyue_info"]
    detailed_analysis = liuyue_analysis["detailed_analysis"]
    element_effects = liuyue_analysis["element_effects"]
    liunian_info = liunian_analysis["liunian_info"]

    result: dict[str, Any] = {
        "analysis_type": "bazi_monthly_timing",
        "person_info": {
            "name": person.name,
            "analysis_date": analysis_date.strftime("%Y-%m-%d"),
            "analysis_datetime": analysis_date.strftime("%Y-%m-%d %H:%M"),
            "birth_datetime": format_clock_datetime(
                normalized_birth_time.input_datetime,
                include_seconds=person.birth_second is not None,
            ),
            "normalized_birth_datetime": format_clock_datetime(
                birth_date, include_seconds=person.birth_second is not None
            ),
            "time_adjustment": normalized_birth_time.as_dict(),
        },
        "element_distribution": birth_context.element_analysis["element_distribution"],
        "calendar_context": birth_context.birth_calendar_context,
        "analysis_calendar": {"analysis_date_context": analysis_calendar_context},
        "liuyue": {
            "pillar": liuyue_info["pillar"],
            "stem": liuyue_info["stem"],
            "branch": liuyue_info["branch"],
            "element": liuyue_info["element"],
            "nayin": liuyue_info["nayin"],
            "stem_ten_god": detailed_analysis["shishen_analysis"]["stem_relation"],
            "hidden_stems": detailed_analysis["shishen_analysis"]["hidden_stems"],
            "natal_relations": detailed_analysis["natal_relations"],
            "shensha": detailed_analysis["shensha"],
            "solar_term_window": liuyue_info["solar_term_window"],
        },
        "element_effects": serialize_element_effects(element_effects),
        "combined_effects": liuyue_result.get("combination_effects", {}),
        "liunian": liunian_info,
        "analysis_context": resolution.reference,
    }

    def _compute_month_entry(order: int, step_dt: datetime) -> dict[str, Any]:
        step_liuyue_info = TimingAnalysis.calculate_liuyue(
            step_dt.year,
            step_dt.month,
            target_day=step_dt.day,
            timezone_name=timezone_name,
            target_date=step_dt,
        )
        step_liunian = TimingEffectsAnalysis.analyze_liunian_effects(
            birth_context.birth_pillars,
            step_dt.year,
            original_element_counts=birth_context.original_element_counts,
            moment=step_dt,
            timezone_name=timezone_name,
            year_boundary_policy=year_boundary_policy,
        )
        step_dy, step_dy_layer, step_dy_status = _resolve_active_dayun_context(
            birth_context, step_dt
        )
        step_result = TimingEffectsAnalysis.analyze_liuyue_comprehensive(
            birth_context.birth_pillars,
            step_dt.year,
            step_dt.month,
            include_liunian=True,
            target_day=step_dt.day,
            timezone_name=timezone_name,
            target_date=step_dt,
            liuyue_info=step_liuyue_info,
            liunian_analysis=step_liunian,
            original_element_counts=birth_context.original_element_counts,
            year_boundary_policy=year_boundary_policy,
            dayun_pillar=step_dy,
            dayun_layer=step_dy_layer,
            dayun_status=step_dy_status,
        )
        return _monthly_timeline_entry(
            order, step_dt, step_result, step_liunian["liunian_info"]
        )

    if window_start is not None or window_end is not None:
        ws_local, we_local = resolve_local_window_bounds(
            window_start,
            window_end,
            timezone_name,
            default_span=timedelta(days=365),
        )
        ws_utc = ws_local.astimezone(timezone.utc)
        we_utc = we_local.astimezone(timezone.utc)
        start_term, next_term, _, _ = get_bazi_month_boundaries(ws_local, timezone_name)
        cursor_dt = TimingAnalysis._next_supported_analysis_anchor(
            start_term, timezone_name, end_term=next_term
        )
        monthly_timeline: list[dict[str, Any]] = []
        order = 1
        while cursor_dt is not None:
            cur_start, cur_next, _, _ = get_bazi_month_boundaries(
                cursor_dt, timezone_name
            )
            win_s = cur_start.moment
            win_e = cur_next.moment - timedelta(microseconds=1)
            if win_s.astimezone(timezone.utc) > we_utc:
                break
            if overlaps_window(win_s, win_e, ws_utc, we_utc):
                if len(monthly_timeline) >= 24:
                    raise ParameterError(
                        "流月扫描范围最多24个月",
                        [{"path": "window_end", "code": "month_range_too_large"}],
                    )
                monthly_timeline.append(_compute_month_entry(order, cursor_dt))
                order += 1
            cursor_dt = TimingAnalysis._next_supported_analysis_anchor(
                cur_next, timezone_name
            )
        result["monthly_timeline"] = monthly_timeline
    elif scan_months is not None:
        monthly_timeline = [
            _monthly_timeline_entry(1, analysis_date, liuyue_result, liunian_info)
        ]
        cursor_dt = analysis_date
        for order in range(2, scan_months + 1):
            _, next_boundary, _, _ = get_bazi_month_boundaries(cursor_dt, timezone_name)
            next_anchor = TimingAnalysis._next_supported_analysis_anchor(
                next_boundary, timezone_name
            )
            if next_anchor is None:
                break
            cursor_dt = next_anchor
            monthly_timeline.append(_compute_month_entry(order, cursor_dt))
        result["monthly_timeline"] = monthly_timeline
    return result


@calculation_guard("流日分析计算")
def calculate_liuri_analysis(
    person: PersonInfo,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    *,
    scan_days: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
) -> dict[str, Any]:
    """流日专项分析：包含流日干支、十神、完整地支交互（含刑害破暗合三合三会）与神煞。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
    )
    normalized_birth_time = birth_context.normalized_birth_time
    birth_date = normalized_birth_time.corrected_datetime
    timezone_name = normalized_birth_time.timezone

    resolution = resolve_analysis_moment(
        "liuri_analysis",
        timezone_name,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
    )
    analysis_date = resolution.moment
    analysis_calendar_context = build_calendar_context(
        analysis_date,
        timezone_name=timezone_name,
    )
    liuri_result = TimingEffectsAnalysis.analyze_liuri_effects(
        birth_context.birth_pillars,
        analysis_date,
        timezone_name=timezone_name,
        original_element_counts=birth_context.original_element_counts,
        zi_hour_policy=zi_hour_policy,
    )
    liuri_info = liuri_result["liuri_info"]
    detailed = liuri_result["detailed_analysis"]

    result: dict[str, Any] = {
        "analysis_type": "bazi_daily_timing",
        "person_info": {
            "name": person.name,
            "birth_datetime": format_clock_datetime(
                normalized_birth_time.input_datetime,
                include_seconds=person.birth_second is not None,
            ),
            "normalized_birth_datetime": format_clock_datetime(
                birth_date, include_seconds=person.birth_second is not None
            ),
            "analysis_date": analysis_date.strftime("%Y-%m-%d"),
            "analysis_datetime": analysis_date.strftime("%Y-%m-%d %H:%M"),
            "time_adjustment": normalized_birth_time.as_dict(),
        },
        "element_distribution": birth_context.element_analysis["element_distribution"],
        "calendar_context": birth_context.birth_calendar_context,
        "analysis_calendar": {"analysis_date_context": analysis_calendar_context},
        "liuri": {
            "pillar": liuri_info["pillar"],
            "stem": liuri_info["stem"],
            "branch": liuri_info["branch"],
            "element": liuri_info["element"],
            "nayin": liuri_info["nayin"],
            "weekday": liuri_info["weekday"],
            "zi_hour_policy": liuri_info["zi_hour_policy"],
            "late_zi_rollover_applied": liuri_info["late_zi_rollover_applied"],
            "stem_ten_god": detailed["shishen_analysis"]["stem_relation"],
            "hidden_stems": detailed["shishen_analysis"]["hidden_stems"],
            "natal_relations": detailed["natal_relations"],
            "shensha": detailed["shensha"],
        },
        "element_effects": serialize_element_effects(liuri_result["element_effects"]),
        "analysis_context": resolution.reference,
    }
    if window_start is not None or window_end is not None:
        ws_local, we_local = resolve_local_window_bounds(
            window_start,
            window_end,
            timezone_name,
            default_span=timedelta(days=6),
        )
        day_count = (we_local.date() - ws_local.date()).days + 1
        if day_count > 31:
            raise ParameterError(
                "流日扫描范围最多31天",
                [{"path": "window_end", "code": "daily_window_too_large"}],
            )
        ws_utc = ws_local.astimezone(timezone.utc)
        we_utc = we_local.astimezone(timezone.utc)
        daily_timeline: list[dict[str, Any]] = []
        base_day = ws_local.date()
        for offset in range(day_count):
            cur_day: date = base_day + timedelta(days=offset)
            day_start = resolve_imaginary(
                localize_datetime(
                    datetime(cur_day.year, cur_day.month, cur_day.day, 0, 0, 0),
                    timezone_name,
                )
            )
            day_end = resolve_imaginary(
                localize_datetime(
                    datetime(
                        cur_day.year, cur_day.month, cur_day.day, 23, 59, 59, 999999
                    ),
                    timezone_name,
                )
            )
            if not overlaps_window(day_start, day_end, ws_utc, we_utc):
                continue
            step_dt = resolve_imaginary(
                localize_datetime(
                    datetime(cur_day.year, cur_day.month, cur_day.day, 12, 0, 0),
                    timezone_name,
                )
            )
            step_res = TimingEffectsAnalysis.analyze_liuri_effects(
                birth_context.birth_pillars,
                step_dt,
                timezone_name=timezone_name,
                original_element_counts=birth_context.original_element_counts,
                zi_hour_policy=zi_hour_policy,
            )
            daily_timeline.append(
                _daily_timeline_entry(len(daily_timeline) + 1, step_dt, step_res)
            )
        result["daily_timeline"] = daily_timeline
    elif scan_days is not None:
        base_wall = localize_datetime(analysis_date, timezone_name).replace(tzinfo=None)
        daily_timeline = [_daily_timeline_entry(1, analysis_date, liuri_result)]
        for offset in range(1, scan_days):
            step_dt = resolve_imaginary(
                localize_datetime(base_wall + timedelta(days=offset), timezone_name)
            )
            step_res = TimingEffectsAnalysis.analyze_liuri_effects(
                birth_context.birth_pillars,
                step_dt,
                timezone_name=timezone_name,
                original_element_counts=birth_context.original_element_counts,
                zi_hour_policy=zi_hour_policy,
            )
            daily_timeline.append(_daily_timeline_entry(offset + 1, step_dt, step_res))
        result["daily_timeline"] = daily_timeline
    return result


@calculation_guard("流时分析计算")
def calculate_liushi_analysis(
    person: PersonInfo,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    *,
    window_start: str | None = None,
    window_end: str | None = None,
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
) -> dict[str, Any]:
    """流时专项分析：包含流时干支、十神、完整地支交互及神煞。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
    )
    normalized_birth_time = birth_context.normalized_birth_time
    birth_date = normalized_birth_time.corrected_datetime
    timezone_name = normalized_birth_time.timezone

    resolution = resolve_analysis_moment(
        "liushi_analysis",
        timezone_name,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
    )
    analysis_date = resolution.moment
    analysis_calendar_context = build_calendar_context(
        analysis_date,
        timezone_name=timezone_name,
    )
    liushi_result = TimingEffectsAnalysis.analyze_liushi_effects(
        birth_context.birth_pillars,
        analysis_date,
        timezone_name=timezone_name,
        original_element_counts=birth_context.original_element_counts,
        zi_hour_policy=zi_hour_policy,
    )
    liushi_info = liushi_result["liushi_info"]
    detailed_analysis = liushi_result["detailed_analysis"]

    result: dict[str, Any] = {
        "analysis_type": "bazi_hourly_timing",
        "person_info": {
            "name": person.name,
            "birth_datetime": format_clock_datetime(
                normalized_birth_time.input_datetime,
                include_seconds=person.birth_second is not None,
            ),
            "normalized_birth_datetime": format_clock_datetime(
                birth_date, include_seconds=person.birth_second is not None
            ),
            "analysis_datetime": analysis_date.strftime("%Y-%m-%d %H:%M"),
            "time_adjustment": normalized_birth_time.as_dict(),
        },
        "element_distribution": birth_context.element_analysis["element_distribution"],
        "calendar_context": birth_context.birth_calendar_context,
        "analysis_calendar": {"analysis_date_context": analysis_calendar_context},
        "liushi": {
            "pillar": liushi_info["pillar"],
            "stem": liushi_info["stem"],
            "branch": liushi_info["branch"],
            "element": liushi_info["element"],
            "nayin": liushi_info["nayin"],
            "hour": liushi_info["hour"],
            "shichen": liushi_info["shichen"],
            "stem_ten_god": detailed_analysis["shishen_analysis"]["stem_relation"],
            "hidden_stems": detailed_analysis["shishen_analysis"]["hidden_stems"],
            "natal_relations": detailed_analysis["natal_relations"],
            "shensha": detailed_analysis["shensha"],
        },
        "element_effects": serialize_element_effects(liushi_result["element_effects"]),
        "analysis_context": resolution.reference,
    }
    if window_start is not None or window_end is not None:
        ws_local, we_local = resolve_local_window_bounds(
            window_start,
            window_end,
            timezone_name,
            default_span=timedelta(hours=24),
        )
        ws_utc = ws_local.astimezone(timezone.utc)
        we_utc = we_local.astimezone(timezone.utc)
        if (we_utc - ws_utc) > timedelta(hours=72):
            raise ParameterError(
                "小时扫描窗口最多支持72小时",
                [{"path": "window_end", "code": "hourly_window_too_large"}],
            )
        zone = parse_timezone_name(timezone_name)
        cursor_utc = ws_utc.replace(minute=0, second=0, microsecond=0)
        hourly_timeline: list[dict[str, Any]] = []
        while cursor_utc <= we_utc:
            slot_end_utc = cursor_utc + timedelta(
                minutes=59, seconds=59, microseconds=999999
            )
            if overlaps_window(cursor_utc, slot_end_utc, ws_utc, we_utc):
                local_dt = cursor_utc.astimezone(zone)
                step_res = TimingEffectsAnalysis.analyze_liushi_effects(
                    birth_context.birth_pillars,
                    local_dt,
                    timezone_name=timezone_name,
                    original_element_counts=birth_context.original_element_counts,
                    zi_hour_policy=zi_hour_policy,
                )
                hourly_timeline.append(
                    _hourly_timeline_entry(
                        len(hourly_timeline) + 1,
                        local_dt,
                        slot_end_utc.astimezone(zone),
                        local_dt,
                        step_res,
                    )
                )
            cursor_utc += timedelta(hours=1)
        result["hourly_timeline"] = hourly_timeline
    return result
