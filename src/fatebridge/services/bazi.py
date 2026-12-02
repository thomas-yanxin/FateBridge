"""Standalone BaZi tool surfaces for FateBridge."""

from __future__ import annotations

import calendar
from datetime import datetime
from typing import Any

from fatebridge.core.almanac import (
    DEFAULT_TIMEZONE,
    build_calendar_context,
    current_local_datetime,
    get_solar_terms_for_year,
)
from fatebridge.core.bazi.calendar import (
    BaZiCalendar,
    build_taixi,
    build_three_origins,
)
from fatebridge.core.bazi.policies import (
    ChangshengSchool,
    DutyProfile,
    ZiHourPolicy,
)
from fatebridge.core.bazi.shensha import build_shensha_profile
from fatebridge.core.bazi.timing import TimingAnalysis
from fatebridge.services.birth_context import (
    BirthComputationContext,
    apply_civil_utc8_lunar_calendar,
    build_birth_computation_context,
)
from fatebridge.services.birth_payload import build_destiny_payload
from fatebridge.services.timing_state import (
    build_current_timing_state,
    format_dayun_section,
)
from fatebridge.utils.birth_input import PersonInfo


def _resolve_analysis_date_with_precision(
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    *,
    timezone_name: str | None = None,
) -> tuple[datetime, bool]:
    if analysis_year is None and analysis_month is None and analysis_day is None:
        now = (
            current_local_datetime(timezone_name)
            if timezone_name is not None
            else current_local_datetime()
        )
        return now, True
    if (
        analysis_year is not None
        and analysis_month is not None
        and analysis_day is not None
    ):
        return datetime(analysis_year, analysis_month, analysis_day), False
    if analysis_year is not None and analysis_month is None and analysis_day is None:
        tz_name = timezone_name or DEFAULT_TIMEZONE
        lichun_term = next(
            term
            for term in get_solar_terms_for_year(analysis_year, tz_name)
            if term.name == "立春"
        )
        anchor = TimingAnalysis._next_supported_analysis_anchor(lichun_term, tz_name)
        if anchor is not None:
            return (
                datetime(
                    anchor.year, anchor.month, anchor.day, anchor.hour, anchor.minute
                ),
                False,
            )
    now = (
        current_local_datetime(timezone_name)
        if timezone_name is not None
        else current_local_datetime()
    )
    year = analysis_year if analysis_year is not None else now.year
    month = analysis_month if analysis_month is not None else now.month
    if analysis_day is not None:
        return datetime(year, month, analysis_day), False
    last_day = calendar.monthrange(year, month)[1]
    return datetime(year, month, min(now.day, last_day)), False


def _resolve_analysis_date(
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    *,
    timezone_name: str | None = None,
) -> datetime:
    resolved, _ = _resolve_analysis_date_with_precision(
        analysis_year,
        analysis_month,
        analysis_day,
        timezone_name=timezone_name,
    )
    return resolved


def _build_timing_overview(
    *,
    birth_context: BirthComputationContext,
    analysis_date: datetime,
    analysis_calendar: dict[str, Any] | None = None,
    include_liushi: bool = True,
) -> dict[str, Any]:
    timing_state = build_current_timing_state(
        birth_context,
        analysis_date=analysis_date,
        include_interactions=False,
    )
    dayun_result = timing_state["dayun_analysis"]
    liunian_result = timing_state["liunian_analysis"]
    liuyue_result = timing_state["liuyue_analysis"]
    liuri_result = timing_state["liuri_analysis"]
    liushi_result = timing_state["liushi_analysis"]

    dayun_payload = format_dayun_section(dayun_result, compact=True)
    liuyue_info = liuyue_result["liuyue_info"]
    liuri_info = liuri_result["liuri_info"]
    liushi_info = liushi_result["liushi_info"]
    current_solar_term_name = (
        (analysis_calendar or {}).get("current_solar_term", {}).get("name", "unknown")
    )
    next_solar_term_name = (
        (analysis_calendar or {}).get("next_solar_term", {}).get("name", "unknown")
    )

    overview: dict[str, Any] = {
        "analysis_date": analysis_date.strftime("%Y-%m-%d"),
        "dayun": dayun_payload,
        "liunian": {
            "pillar": liunian_result["liunian_info"]["pillar"],
            "stem_ten_god": liunian_result["liunian_info"]["stem_ten_god"],
        },
        "liuyue": {
            "pillar": liuyue_info["pillar"],
            "start_term": liuyue_info["solar_term_window"]["start_term"]["name"],
            "end_term": liuyue_info["solar_term_window"]["next_term"]["name"],
        },
        "liuri": {
            "pillar": liuri_info["pillar"],
            "weekday": liuri_info["weekday"],
        },
        "current_solar_term_name": current_solar_term_name,
        "next_solar_term_name": next_solar_term_name,
    }
    if include_liushi:
        overview["liushi"] = {
            "pillar": liushi_info["pillar"],
            "hour": liushi_info["hour"],
            "shichen": liushi_info["shichen"],
        }
    return overview


def calculate_bazi_overview(
    person: PersonInfo,
    *,
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
) -> dict[str, Any]:
    context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
    )
    return build_destiny_payload(context, analysis_type="bazi_overview")


def calculate_bazi_birth(
    person: PersonInfo,
    *,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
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
    normalized = birth_context.normalized_birth_time
    analysis_date, has_clock_time = _resolve_analysis_date_with_precision(
        analysis_year,
        analysis_month,
        analysis_day,
        timezone_name=normalized.timezone,
    )
    base_analysis = build_destiny_payload(
        birth_context, analysis_type="bazi_birth_chart"
    )
    three_origins = build_three_origins(birth_context.birth_pillars)
    taixi = build_taixi(birth_context.birth_pillars)
    shensha_profile = build_shensha_profile(
        pillars=birth_context.birth_pillars,
        three_origins=three_origins,
        taixi=taixi,
        gender=birth_context.person.gender,
    )
    analysis_pillars = BaZiCalendar.get_four_pillars(
        analysis_date,
        timezone_name=normalized.timezone,
        zi_hour_policy=zi_hour_policy,
    )
    if not has_clock_time:
        analysis_pillars = {
            key: value for key, value in analysis_pillars.items() if key != "hour"
        }
    analysis_calendar = build_calendar_context(
        analysis_date,
        timezone_name=normalized.timezone,
        pillars=analysis_pillars,
    )
    apply_civil_utc8_lunar_calendar(
        analysis_calendar,
        civil_datetime=analysis_date,
        timezone_name=normalized.timezone,
        pillars=analysis_pillars,
    )
    timing_overview = _build_timing_overview(
        birth_context=birth_context,
        analysis_date=analysis_date,
        analysis_calendar=analysis_calendar,
        include_liushi=has_clock_time,
    )
    return {
        **base_analysis,
        "engine": "fatebridge-offline",
        "time_algorithm": (
            "three_pillars_hour_unknown"
            if getattr(person, "birth_time_unknown", False)
            else ("true_solar_time" if normalized.applied else "direct_time")
        ),
        "analysis_date": analysis_date.strftime("%Y-%m-%d"),
        "three_origins": three_origins,
        "taixi": taixi,
        "kongwang": shensha_profile["kongwang"],
        "shensha": shensha_profile["natal_entries"],
        "shensha_triggered": shensha_profile["triggered_natal"],
        "three_origins_shensha": shensha_profile["three_origins_entries"],
        "analysis_calendar": analysis_calendar,
        "timing_overview": timing_overview,
    }
