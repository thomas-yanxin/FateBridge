"""Compute BaZi time pillars, Dayun/小运, and timing interactions."""

from __future__ import annotations

from datetime import timedelta, timezone
from typing import Any

from fatebridge.analysis.timing_effects import TimingEffectsAnalysis
from fatebridge.core.almanac import (
    build_calendar_context,
    get_jieqi_year_grid,
)
from fatebridge.core.bazi.calendar import ChangshengSchool, DutyProfile, ZiHourPolicy
from fatebridge.core.bazi.policies import YearBoundaryPolicy
from fatebridge.core.time_window import overlaps_window
from fatebridge.services.birth_context import (
    build_birth_computation_context,
    build_unknown_hour_coverage,
)
from fatebridge.services.timing_clock import (
    AnalysisClockReference,
    age_only_reference,
    resolve_analysis_moment,
)
from fatebridge.services.timing_periods import (
    calculate_liunian_analysis,
    calculate_liuri_analysis,
    calculate_liushi_analysis,
    calculate_liuyue_analysis,
)
from fatebridge.services.timing_state import (
    build_current_timing_state,
    calculate_analysis_age,
    enrich_jieqi_timeline,
    enrich_liuyue_timeline,
    format_dayun_section,
    resolve_local_window_bounds,
    serialize_element_effects,
)
from fatebridge.services.timing_uncertainty import analyze_birth_time_range
from fatebridge.utils.birth_input import GENDER_ZH_TO_EN, PersonInfo, normalize_gender
from fatebridge.utils.data import get_shishen
from fatebridge.utils.errors import ParameterError, calculation_guard
from fatebridge.utils.formatting import create_pillar_dict, format_clock_datetime

__all__ = [
    "calculate_comprehensive_timing",
    "calculate_dayun_analysis",
    "calculate_jieqi_timeline_analysis",
    "calculate_liunian_analysis",
    "calculate_liuri_analysis",
    "calculate_liushi_analysis",
    "calculate_liuyue_analysis",
]


@calculation_guard("时运分析计算")
def calculate_comprehensive_timing(
    person: PersonInfo,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_age: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    birth_time_uncertainty_minutes: int | None = None,
    *,
    year_boundary_policy: YearBoundaryPolicy = "lichun",
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
    include_timelines: bool = False,
) -> dict[str, Any]:
    """综合时运分析：大运（或起运前小运+童限）、流年、流月、流日、流时及完整干支交互。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
    )
    normalized_birth_time = birth_context.normalized_birth_time
    input_birth_datetime = normalized_birth_time.input_datetime
    birth_date = normalized_birth_time.corrected_datetime

    resolution = resolve_analysis_moment(
        "timing_analysis",
        normalized_birth_time.timezone,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
    )
    analysis_date = resolution.moment
    analysis_calendar_context = build_calendar_context(
        analysis_date,
        timezone_name=normalized_birth_time.timezone,
    )
    timing_result = build_current_timing_state(
        birth_context,
        analysis_date=analysis_date,
        analysis_age=analysis_age,
        year_boundary_policy=year_boundary_policy,
    )
    current_age = timing_result["current_age"]

    analysis_calendar: dict[str, Any] = {
        "analysis_date_context": analysis_calendar_context,
    }
    if include_timelines:
        analysis_calendar["analysis_year_jieqi"] = get_jieqi_year_grid(
            analysis_date.year, normalized_birth_time.timezone
        )
        analysis_calendar["liuyue_timeline"] = enrich_liuyue_timeline(
            birth_context, target_year=analysis_date.year
        )
        analysis_calendar["jieqi_timeline"] = enrich_jieqi_timeline(
            birth_context, target_year=analysis_date.year
        )

    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    result: dict[str, Any] = {
        "analysis_type": "bazi_timing",
        "summary": "",
        "person_info": {
            "name": person.name,
            "birth_datetime": (
                f"{input_birth_datetime:%Y-%m-%d} (时辰未知)"
                if unknown_hour
                else format_clock_datetime(
                    input_birth_datetime,
                    include_seconds=person.birth_second is not None,
                )
            ),
            "normalized_birth_datetime": (
                None
                if unknown_hour
                else format_clock_datetime(
                    birth_date, include_seconds=person.birth_second is not None
                )
            ),
            "gender": GENDER_ZH_TO_EN[normalize_gender(person.gender)],
            "analysis_date": analysis_date.strftime("%Y-%m-%d"),
            "analysis_datetime": analysis_date.strftime("%Y-%m-%d %H:%M"),
            "current_age": current_age,
            "zi_hour_policy": zi_hour_policy,
            "time_adjustment": normalized_birth_time.as_dict(),
        },
        "four_pillars": create_pillar_dict(birth_context.birth_pillars),
        "element_distribution": birth_context.element_analysis["element_distribution"],
        "calendar_context": birth_context.birth_calendar_context,
        "analysis_calendar": analysis_calendar,
    }
    if unknown_hour:
        result["coverage"] = build_unknown_hour_coverage(
            input_birth_datetime.date(),
            normalized_birth_time.timezone,
            mode="three_pillars_hour_unknown",
            omitted_components=[
                "hour_pillar",
                "xiaoyun",
                "dayun_exact_onset_hour",
            ],
        )

    dayun_analysis = timing_result["dayun_analysis"]
    result["dayun"] = format_dayun_section(
        dayun_analysis,
        include_element_effects=True,
        include_timing_context=True,
    )

    liunian_analysis = timing_result["liunian_analysis"]
    liunian_info = liunian_analysis["liunian_info"]
    result["liunian"] = {
        **liunian_info,
        "element_effects": serialize_element_effects(
            liunian_analysis["element_effects"]
        ),
    }

    liuyue_analysis = timing_result["liuyue_analysis"]
    liuyue_info = liuyue_analysis["liuyue_info"]
    liuyue_detailed = liuyue_analysis["detailed_analysis"]
    result["liuyue"] = {
        "pillar": liuyue_info["pillar"],
        "stem": liuyue_info["stem"],
        "branch": liuyue_info["branch"],
        "element": liuyue_info["element"],
        "nayin": liuyue_info["nayin"],
        "stem_ten_god": liuyue_detailed["shishen_analysis"]["stem_relation"],
        "hidden_stems": liuyue_detailed["shishen_analysis"]["hidden_stems"],
        "natal_relations": liuyue_detailed["natal_relations"],
        "shensha": liuyue_detailed["shensha"],
    }

    liuri_analysis = timing_result["liuri_analysis"]
    liuri_info = liuri_analysis["liuri_info"]
    liuri_detailed = liuri_analysis["detailed_analysis"]
    result["liuri"] = {
        "pillar": liuri_info["pillar"],
        "stem": liuri_info["stem"],
        "branch": liuri_info["branch"],
        "element": liuri_info["element"],
        "nayin": liuri_info["nayin"],
        "weekday": liuri_info["weekday"],
        "stem_ten_god": liuri_detailed["shishen_analysis"]["stem_relation"],
        "hidden_stems": liuri_detailed["shishen_analysis"]["hidden_stems"],
        "natal_relations": liuri_detailed["natal_relations"],
        "shensha": liuri_detailed["shensha"],
    }

    liushi_analysis = timing_result["liushi_analysis"]
    liushi_info = liushi_analysis["liushi_info"]
    liushi_detailed = liushi_analysis["detailed_analysis"]
    result["liushi"] = {
        "pillar": liushi_info["pillar"],
        "stem": liushi_info["stem"],
        "branch": liushi_info["branch"],
        "element": liushi_info["element"],
        "nayin": liushi_info["nayin"],
        "hour": liushi_info["hour"],
        "shichen": liushi_info["shichen"],
        "stem_ten_god": liushi_detailed["shishen_analysis"]["stem_relation"],
        "hidden_stems": liushi_detailed["shishen_analysis"]["hidden_stems"],
        "natal_relations": liushi_detailed["natal_relations"],
        "shensha": liushi_detailed["shensha"],
    }

    result["combined_effects"] = serialize_element_effects(
        timing_result["combined_effects"]
    )
    result["interaction_analysis"] = timing_result["interaction_analysis"]
    if birth_time_uncertainty_minutes is not None:
        result["birth_time_sensitivity"] = analyze_birth_time_range(
            person,
            birth_time_uncertainty_minutes,
            analysis_moment=analysis_date if analysis_age is None else None,
            analysis_age=analysis_age,
        )
    result["analysis_context"] = resolution.reference
    return result


@calculation_guard("大运分析计算")
def calculate_dayun_analysis(
    person: PersonInfo,
    analysis_age: int | None = None,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    birth_time_uncertainty_minutes: int | None = None,
    *,
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
) -> dict[str, Any]:
    """大运专项分析：包含起运童限(X年Y月Z日)、交运时刻与干支、十年一运及起运前小运。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
    )
    normalized_birth_time = birth_context.normalized_birth_time
    birth_date = normalized_birth_time.corrected_datetime

    date_parts = (
        analysis_year,
        analysis_month,
        analysis_day,
        analysis_hour,
        analysis_minute,
    )
    if analysis_age is not None and any(part is not None for part in date_parts):
        raise ValueError("analysis_age年龄参考不能与analysis_*分析日期同时使用")
    analysis_moment = None
    analysis_reference: AnalysisClockReference = age_only_reference()
    if analysis_age is None:
        resolution = resolve_analysis_moment(
            "dayun_analysis",
            normalized_birth_time.timezone,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
        )
        analysis_moment = resolution.moment
        analysis_reference = resolution.reference
        analysis_age = calculate_analysis_age(
            normalized_birth_time.input_datetime, analysis_moment
        )

    dayun_result = TimingEffectsAnalysis.analyze_dayun_effects(
        birth_context.birth_pillars,
        normalized_birth_time.input_datetime,
        person.gender,
        analysis_age,
        timezone_name=normalized_birth_time.timezone,
        original_element_counts=birth_context.original_element_counts,
        analysis_moment=analysis_moment,
    )

    result: dict[str, Any] = {
        "analysis_type": "bazi_luck_cycles",
        "person_info": {
            "name": person.name,
            "gender": GENDER_ZH_TO_EN[normalize_gender(person.gender)],
            "analysis_age": analysis_age,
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
    }

    result["dayun"] = format_dayun_section(dayun_result, include_first_start_at=True)
    if "element_effects" in dayun_result:
        result["element_effects"] = serialize_element_effects(
            dayun_result["element_effects"]
        )

    result["timing_context"] = dayun_result["timing_context"]
    timeline = dayun_result["timing_context"].get("timeline")
    if isinstance(timeline, dict) and isinstance(timeline.get("periods"), list):
        day_stem = birth_context.birth_pillars["day"][0]
        result["dayun_timeline"] = [
            {
                "period": period["period"],
                "pillar": period["pillar"],
                "stem": period["stem"],
                "branch": period["branch"],
                "stem_ten_god": get_shishen(day_stem, period["stem"]),
                "nayin": period["nayin"],
                "age_range": period["age_range"],
                "start_at": period.get("start_at"),
                "end_at": period.get("end_at"),
            }
            for period in timeline["periods"]
        ]
    if birth_time_uncertainty_minutes is not None:
        result["birth_time_sensitivity"] = analyze_birth_time_range(
            person,
            birth_time_uncertainty_minutes,
            analysis_moment=analysis_moment,
            analysis_age=analysis_age if analysis_moment is None else None,
        )
    result["analysis_context"] = analysis_reference
    return result


@calculation_guard("节气时间轴分析计算")
def calculate_jieqi_timeline_analysis(
    person: PersonInfo,
    analysis_year: int | None = None,
    *,
    window_start: str | None = None,
    window_end: str | None = None,
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
) -> dict[str, Any]:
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
        "jieqi_timeline",
        timezone_name,
        analysis_year=analysis_year,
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
        if (we_utc - ws_utc) > timedelta(days=732):
            raise ParameterError(
                "节气时间轴扫描窗口最多支持2年",
                [{"path": "window_end", "code": "jieqi_window_too_large"}],
            )
        target_year = ws_local.year
        raw_items: list[dict[str, Any]] = []
        for yr in range(ws_local.year, we_local.year + 1):
            for item in enrich_jieqi_timeline(birth_context, target_year=yr):
                jieqi_dict = item["jieqi"]
                term_stamp = (
                    jieqi_dict.get("datetime_with_offset")
                    or jieqi_dict.get("datetime_utc")
                    or jieqi_dict.get("datetime")
                )
                if term_stamp is not None and overlaps_window(
                    term_stamp, term_stamp, ws_utc, we_utc
                ):
                    raw_items.append(item)
        jieqi_timeline = [
            {**item, "order": idx} for idx, item in enumerate(raw_items, start=1)
        ]
    else:
        target_year = resolution.moment.year
        jieqi_timeline = enrich_jieqi_timeline(birth_context, target_year=target_year)
    target_year_jieqi = get_jieqi_year_grid(target_year, timezone_name)
    return {
        "analysis_type": "solar_term_timeline",
        "person_info": {
            "name": person.name,
            "target_year": target_year,
            "birth_datetime": format_clock_datetime(
                normalized_birth_time.input_datetime,
                include_seconds=person.birth_second is not None,
            ),
            "normalized_birth_datetime": format_clock_datetime(
                birth_date, include_seconds=person.birth_second is not None
            ),
            "time_adjustment": normalized_birth_time.as_dict(),
        },
        "calendar_context": birth_context.birth_calendar_context,
        "target_year_jieqi": target_year_jieqi,
        "jieqi_timeline": jieqi_timeline,
        "analysis_context": resolution.reference,
    }
