"""Shared timing-layer computation from one birth context."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, TypedDict

from fatebridge.core.almanac import BAZI_MONTH_START_TERMS, get_solar_terms_for_year
from fatebridge.core.bazi.policies import YearBoundaryPolicy
from fatebridge.core.bazi.timing import TimingAnalysis, analyze_timing_interactions
from fatebridge.core.bazi.timing_effects import (
    BaziTimingEffectsAnalysis,
    ElementShareChange,
    ElementShareCountingBasis,
    TimingElementEffects,
)
from fatebridge.core.time_window import resolve_local_window_bounds
from fatebridge.services._eastern_window import eastern_window_utc_spans
from fatebridge.services.birth_context import BirthComputationContext
from fatebridge.utils.birth_input import canonical_gender
from fatebridge.utils.formatting import format_birth_datetime_display
from fatebridge.utils.timezones import parse_timezone_name

__all__ = [
    "SerializedTimingElementEffects",
    "build_bazi_person_info",
    "build_current_timing_state",
    "calculate_analysis_age",
    "enrich_jieqi_timeline",
    "format_dayun_section",
    "redact_dayun_onset_fields",
    "resolve_local_window_bounds",
    "serialize_element_effects",
    "window_dayun_probes",
]


def redact_dayun_onset_fields(
    dayun_section: dict[str, object], *, redact_first_dayun: bool = False
) -> None:
    """Clear exact Dayun onset timestamps and ages when birth hour is unknown or windowed."""
    dayun_section["start"] = None
    dayun_section["end"] = None
    dayun_section["start_age_precise"] = None
    dayun_section["start_age_unrounded"] = None
    dayun_section["child_limit"] = None
    dayun_section["dayun_age"] = None
    dayun_section["years_in_period"] = None
    dayun_section.pop("first_start_at", None)
    raw_first_dayun = dayun_section.get("first_dayun")
    if redact_first_dayun and isinstance(raw_first_dayun, dict):
        first_dayun = dict(raw_first_dayun)
        first_dayun["start"] = None
        first_dayun["end"] = None
        first_dayun["age_range"] = None
        dayun_section["first_dayun"] = first_dayun


def window_dayun_probes(
    birth_context: BirthComputationContext,
) -> list[datetime] | None:
    """Return exact endpoint and intra-window solar-term instants for window Dayun checks."""
    wb = birth_context.window_bounds
    if wb is None:
        return None
    start_hm, end_hm = wb
    nbt = birth_context.normalized_birth_time
    b_date = nbt.input_datetime.date()
    tz_name = nbt.timezone
    zone = parse_timezone_name(tz_name)
    spans = eastern_window_utc_spans(
        b_date.year,
        b_date.month,
        b_date.day,
        start_hm,
        end_hm,
        tz_name,
        explicit_offset=birth_context.person.birth_utc_offset,
    )
    if not spans:
        return None
    pts: list[datetime] = []
    years = {b_date.year - 1, b_date.year, b_date.year + 1}
    term_utcs: list[datetime] = []
    for y in sorted(years):
        for term in get_solar_terms_for_year(y, tz_name):
            if term.name in BAZI_MONTH_START_TERMS:
                tu = term.calendar.utc.as_datetime()
                if tu is not None:
                    term_utcs.append(tu)
    for sp_start, sp_end, sp_point in spans:
        pts.append(sp_start.astimezone(zone))
        if sp_point:
            continue
        last_closed = sp_end - timedelta(seconds=1)
        pts.append(last_closed.astimezone(zone))
        for tu in term_utcs:
            if sp_start < tu < sp_end:
                pre_t = tu - timedelta(seconds=1)
                if pre_t >= sp_start:
                    pts.append(pre_t.astimezone(zone))
                pts.append(tu.astimezone(zone))
    return pts or None


def build_bazi_person_info(birth_context: BirthComputationContext) -> dict[str, Any]:
    """Build the canonical person_info payload shared by all BaZi and timing services."""
    person = birth_context.person
    normalized = birth_context.normalized_birth_time
    birth_datetime = normalized.input_datetime
    corrected = normalized.corrected_datetime
    include_minutes = (
        person.birth_minute != 0 or normalized.applied or corrected.minute != 0
    )
    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    birth_display = (
        f"{birth_datetime.year:04d}年{birth_datetime.month:02d}月{birth_datetime.day:02d}日 (时辰未知)"
        if unknown_hour
        else format_birth_datetime_display(
            birth_datetime,
            include_minutes=include_minutes,
            include_seconds=person.birth_second is not None,
        )
    )
    normalized_display = (
        None
        if unknown_hour
        else format_birth_datetime_display(
            corrected,
            include_minutes=True,
            include_seconds=person.birth_second is not None,
        )
    )
    return {
        "name": person.name or "未提供",
        "birth_datetime": birth_display,
        "normalized_birth_datetime": normalized_display,
        "gender": canonical_gender(person.gender),
        "birth_place": person.birth_place or "未提供",
        "birth_timezone": normalized.timezone,
        "birth_longitude": normalized.longitude,
        "zi_hour_policy": birth_context.zi_hour_policy,
        "time_adjustment": normalized.as_dict(),
    }


def calculate_analysis_age(
    birth_datetime: datetime,
    analysis_date: datetime,
    explicit_age: int | None = None,
) -> int:
    if explicit_age is not None:
        return explicit_age
    age = analysis_date.year - birth_datetime.year
    if (analysis_date.month, analysis_date.day) < (
        birth_datetime.month,
        birth_datetime.day,
    ):
        age -= 1
    return age


class SerializedTimingElementEffects(TypedDict):
    overall_effect: str
    element_changes: dict[str, ElementShareChange]
    counting_basis: ElementShareCountingBasis


def serialize_element_effects(
    element_effects: TimingElementEffects,
) -> SerializedTimingElementEffects:
    return {
        "overall_effect": element_effects["overall_effect"],
        "element_changes": {
            element: change.copy()
            for element, change in element_effects["element_changes"].items()
            if change["change"] != 0
        },
        "counting_basis": element_effects["counting_basis"],
    }


def format_dayun_section(
    dayun_analysis: dict[str, Any],
    *,
    compact: bool = False,
    include_element_effects: bool = False,
    include_timing_context: bool = False,
    include_first_start_at: bool = False,
) -> dict[str, Any]:
    """Canonical formatter for active / before_dayun / unavailable Dayun sections."""
    if "dayun_info" in dayun_analysis:
        dayun_info = dayun_analysis["dayun_info"]
        age_info = dayun_analysis["age_info"]
        section: dict[str, Any] = {
            "status": "active",
            "current_dayun": dayun_info["pillar"],
            "stem": dayun_info["stem"],
            "branch": dayun_info["branch"],
            "stem_ten_god": dayun_info["stem_ten_god"],
            "nayin": dayun_info["nayin"],
            "start_age": age_info["start_age"],
            "start_age_precise": age_info.get("start_age_precise"),
            "dayun_age": age_info["dayun_age"],
            "years_in_period": age_info["years_in_period"],
            "direction": age_info.get("direction"),
            "selection_basis": age_info["selection_basis"],
            "start": (
                None
                if dayun_analysis.get("birth_time_unknown")
                else dayun_info["start"]
            ),
            "end": (
                None if dayun_analysis.get("birth_time_unknown") else dayun_info["end"]
            ),
            **(
                {"onset_interval": dayun_analysis["onset_interval"]}
                if "onset_interval" in dayun_analysis
                else {}
            ),
            "child_limit": dayun_analysis.get("child_limit") or {},
        }
        if not compact:
            section["start_age_unrounded"] = age_info.get("start_age_unrounded")
            section["hidden_stems"] = dayun_info["hidden_stems"]
            section["natal_relations"] = dayun_info["natal_relations"]
            section["shensha"] = dayun_info["shensha"]
    elif dayun_analysis.get("status") == "before_dayun":
        section = {
            "status": "before_dayun",
            "current_dayun": None,
            "child_limit": dayun_analysis.get("child_limit") or {},
            "xiaoyun": dayun_analysis["xiaoyun_info"],
            "first_dayun": dayun_analysis["first_dayun"],
        }
        if not compact:
            section["xiaoyun_timeline"] = dayun_analysis["xiaoyun_timeline"]
        if include_first_start_at:
            section["first_start_at"] = dayun_analysis["timing_context"]["timeline"][
                "start_at"
            ]
    elif dayun_analysis.get("status") == "dayun_boundary_uncertain":
        section = {
            "status": "dayun_boundary_uncertain",
            "current_dayun": None,
            "message": dayun_analysis.get("message", "大运交运边界不确定"),
            "onset_window": dayun_analysis["onset_window"],
            "candidates": dayun_analysis["candidates"],
            "child_limit": dayun_analysis.get("child_limit") or {},
            "first_dayun": dayun_analysis.get("first_dayun"),
        }
    else:
        section = {
            "status": dayun_analysis.get("status"),
            "current_dayun": None,
            **(
                {"onset_interval": dayun_analysis["onset_interval"]}
                if "onset_interval" in dayun_analysis
                else {}
            ),
            **(
                {"child_limit": dayun_analysis["child_limit"]}
                if "child_limit" in dayun_analysis
                else {}
            ),
            **(
                {"first_dayun": dayun_analysis["first_dayun"]}
                if "first_dayun" in dayun_analysis
                else {}
            ),
            "message": dayun_analysis.get("message", "大运信息不可用"),
        }

    if include_element_effects and "element_effects" in dayun_analysis:
        section["element_effects"] = serialize_element_effects(
            dayun_analysis["element_effects"]
        )
    if include_timing_context and "timing_context" in dayun_analysis:
        section["timing_context"] = dayun_analysis["timing_context"]
    return section


def build_current_timing_state(
    birth_context: BirthComputationContext,
    *,
    analysis_date: datetime,
    analysis_age: int | None = None,
    include_interactions: bool = True,
    year_boundary_policy: YearBoundaryPolicy = "lichun",
    liunian_year_only: bool = False,
) -> dict[str, Any]:
    """Build current Dayun/小运, 流年, 流月, 流日, 流时 and full interactions."""
    timezone_name = birth_context.normalized_birth_time.timezone
    zi_hour_policy = birth_context.zi_hour_policy
    current_age = calculate_analysis_age(
        birth_context.normalized_birth_time.input_datetime,
        analysis_date,
        explicit_age=analysis_age,
    )
    liuyue_info = TimingAnalysis.calculate_liuyue(
        analysis_date.year,
        analysis_date.month,
        target_day=analysis_date.day,
        timezone_name=timezone_name,
        target_date=analysis_date,
    )
    liuri_info = TimingAnalysis.calculate_liuri(
        analysis_date,
        timezone_name=timezone_name,
        zi_hour_policy=zi_hour_policy,
    )
    liushi_info = TimingAnalysis.calculate_liushi(
        analysis_date,
        timezone_name=timezone_name,
        zi_hour_policy=zi_hour_policy,
    )
    sensitive_pillars = (birth_context.coverage or {}).get("boundary_sensitive_pillars")
    candidate_pillars = birth_context.candidate_three_pillars or None
    win_probes = window_dayun_probes(birth_context)
    nbt = birth_context.normalized_birth_time
    dayun_analysis = BaziTimingEffectsAnalysis.analyze_dayun_effects(
        birth_context.birth_pillars,
        nbt.input_datetime,
        birth_context.person.gender,
        current_age,
        timezone_name=timezone_name,
        original_element_counts=birth_context.original_element_counts,
        analysis_moment=analysis_date if analysis_age is None else None,
        allow_missing_gender=True,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
        probe_instants=win_probes,
        use_true_solar_time=bool(birth_context.person.use_true_solar_time),
        longitude=nbt.longitude,
        solar_time_strategy=nbt.solar_time_strategy or "apparent",
        zi_hour_policy=zi_hour_policy,
    )
    liunian_analysis = BaziTimingEffectsAnalysis.analyze_liunian_effects(
        birth_context.birth_pillars,
        analysis_date.year,
        original_element_counts=birth_context.original_element_counts,
        moment=None if liunian_year_only else analysis_date,
        timezone_name=timezone_name,
        year_boundary_policy=year_boundary_policy,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )
    liuyue_analysis = BaziTimingEffectsAnalysis.analyze_liuyue_effects(
        birth_context.birth_pillars,
        analysis_date.year,
        analysis_date.month,
        target_day=analysis_date.day,
        timezone_name=timezone_name,
        target_date=analysis_date,
        liuyue_info=liuyue_info,
        original_element_counts=birth_context.original_element_counts,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )
    liuri_analysis = BaziTimingEffectsAnalysis.analyze_liuri_effects(
        birth_context.birth_pillars,
        analysis_date,
        timezone_name=timezone_name,
        liuri_info=liuri_info,
        original_element_counts=birth_context.original_element_counts,
        zi_hour_policy=zi_hour_policy,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )
    liushi_analysis = BaziTimingEffectsAnalysis.analyze_liushi_effects(
        birth_context.birth_pillars,
        analysis_date,
        timezone_name=timezone_name,
        liushi_info=liushi_info,
        original_element_counts=birth_context.original_element_counts,
        zi_hour_policy=zi_hour_policy,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )

    combined_timing_pillars: dict[str, dict[str, str]] = {}
    if "dayun_info" in dayun_analysis:
        combined_timing_pillars["dayun"] = {
            "stem": dayun_analysis["dayun_info"]["stem"],
            "branch": dayun_analysis["dayun_info"]["branch"],
        }
    elif "xiaoyun_info" in dayun_analysis:
        combined_timing_pillars["xiaoyun"] = {
            "stem": dayun_analysis["xiaoyun_info"]["stem"],
            "branch": dayun_analysis["xiaoyun_info"]["branch"],
        }
    combined_timing_pillars["liunian"] = {
        "stem": liunian_analysis["liunian_info"]["stem"],
        "branch": liunian_analysis["liunian_info"]["branch"],
    }
    combined_timing_pillars["liuyue"] = {
        "stem": liuyue_analysis["liuyue_info"]["stem"],
        "branch": liuyue_analysis["liuyue_info"]["branch"],
    }
    combined_timing_pillars["liuri"] = {
        "stem": liuri_analysis["liuri_info"]["stem"],
        "branch": liuri_analysis["liuri_info"]["branch"],
    }
    combined_timing_pillars["liushi"] = {
        "stem": liushi_analysis["liushi_info"]["stem"],
        "branch": liushi_analysis["liushi_info"]["branch"],
    }

    combined_effects = (
        None
        if sensitive_pillars
        else BaziTimingEffectsAnalysis.analyze_element_strength_changes(
            birth_context.birth_pillars,
            combined_timing_pillars,
            original_element_counts=birth_context.original_element_counts,
        )
    )

    state: dict[str, Any] = {
        "analysis_date": analysis_date,
        "current_age": current_age,
        "dayun_analysis": dayun_analysis,
        "liunian_analysis": liunian_analysis,
        "liuyue_analysis": liuyue_analysis,
        "liuri_analysis": liuri_analysis,
        "liushi_analysis": liushi_analysis,
        "combined_effects": combined_effects,
    }
    if include_interactions:
        state["interaction_analysis"] = analyze_timing_interactions(
            birth_context.birth_pillars,
            combined_timing_pillars,
            boundary_sensitive_pillars=sensitive_pillars,
        )
    return state


def enrich_jieqi_timeline(
    birth_context: BirthComputationContext,
    *,
    target_year: int,
) -> list[dict[str, Any]]:
    timezone_name = birth_context.normalized_birth_time.timezone
    jieqi_timeline = TimingAnalysis.calculate_jieqi_transition_timeline(
        target_year,
        timezone_name=timezone_name,
        zi_hour_policy=birth_context.zi_hour_policy,
    )
    for item in jieqi_timeline:
        if "analysis_anchor" not in item:
            continue
        liuyue_pillar = item["liuyue"]
        liuri_pillar = item["liuri"]
        node_effect = BaziTimingEffectsAnalysis.analyze_element_strength_changes(
            birth_context.birth_pillars,
            {
                "liuyue": {
                    "stem": liuyue_pillar["stem"],
                    "branch": liuyue_pillar["branch"],
                },
                "liuri": {
                    "stem": liuri_pillar["stem"],
                    "branch": liuri_pillar["branch"],
                },
            },
            original_element_counts=birth_context.original_element_counts,
        )
        item["overall_effect"] = node_effect["overall_effect"]
    return jieqi_timeline
