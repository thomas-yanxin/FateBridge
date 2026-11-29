"""Shared timing-layer computation from one birth context."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, TypedDict

from dateutil.tz import resolve_imaginary

from fatebridge.analysis.timing_effects import (
    ElementShareChange,
    ElementShareCountingBasis,
    TimingEffectsAnalysis,
    TimingElementEffects,
)
from fatebridge.core.almanac import (
    get_solar_terms_for_year,
    localize_datetime,
)
from fatebridge.core.bazi.policies import YearBoundaryPolicy
from fatebridge.core.bazi.timing import TimingAnalysis, analyze_timing_interactions
from fatebridge.services.birth_context import BirthComputationContext
from fatebridge.utils.civil_time import parse_iso_datetime, parse_strict_date_text
from fatebridge.utils.data import SEXAGENARY_INDEX
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.timezones import parse_timezone_name

_ISO_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HAS_TZ_OFFSET_RE = re.compile(r"(?:[Zz]|[+-]\d{2}:\d{2}(?::\d{2})?)$")


def _parse_local_window_bound(
    value: str, timezone_name: str, *, is_end: bool
) -> datetime:
    text = value.strip()
    zone = parse_timezone_name(timezone_name)
    if _ISO_DATE_ONLY_RE.fullmatch(text):
        d = parse_strict_date_text(text)
        wall = (
            datetime(d.year, d.month, d.day, 23, 59, 59, 999999)
            if is_end
            else datetime(d.year, d.month, d.day, 0, 0, 0, 0)
        )
        resolved = resolve_imaginary(localize_datetime(wall, timezone_name))
        assert isinstance(resolved, datetime)
        return resolved
    iso_text = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    parsed = parse_iso_datetime(iso_text)
    if _HAS_TZ_OFFSET_RE.search(text) and parsed.tzinfo is not None:
        return parsed.astimezone(zone)
    resolved = resolve_imaginary(
        localize_datetime(parsed.replace(tzinfo=None), timezone_name)
    )
    assert isinstance(resolved, datetime)
    return resolved


def resolve_local_window_bounds(
    window_start: str | None,
    window_end: str | None,
    timezone_name: str,
    *,
    default_span: timedelta,
) -> tuple[datetime, datetime]:
    """Resolve optional ISO window_start/window_end in local timezone."""
    zone = parse_timezone_name(timezone_name)
    if window_start is not None and window_end is not None:
        start_dt = _parse_local_window_bound(window_start, timezone_name, is_end=False)
        end_dt = _parse_local_window_bound(window_end, timezone_name, is_end=True)
    elif window_start is not None:
        start_dt = _parse_local_window_bound(window_start, timezone_name, is_end=False)
        end_dt = (start_dt.astimezone(timezone.utc) + default_span).astimezone(zone)
    else:
        assert window_end is not None
        end_dt = _parse_local_window_bound(window_end, timezone_name, is_end=True)
        start_dt = (end_dt.astimezone(timezone.utc) - default_span).astimezone(zone)

    if start_dt.astimezone(timezone.utc) > end_dt.astimezone(timezone.utc):
        raise ParameterError(
            "window_start 不能晚于 window_end",
            [{"path": "window_end", "code": "invalid_time_window"}],
        )
    return start_dt, end_dt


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
            "start_at": dayun_info["start_at"],
            "end_at": dayun_info["end_at"],
            "child_limit": dayun_analysis.get("child_limit") or {},
        }
        if not compact:
            section["start_age_unrounded"] = age_info.get("start_age_unrounded")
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
    else:
        section = {
            "status": dayun_analysis.get("status"),
            "current_dayun": None,
            "message": dayun_analysis.get("message", "大运信息不可用"),
        }

    if include_element_effects and "element_effects" in dayun_analysis:
        section["element_effects"] = serialize_element_effects(
            dayun_analysis["element_effects"]
        )
    if include_timing_context and "timing_context" in dayun_analysis:
        section["timing_context"] = dayun_analysis["timing_context"]
    return section


def derive_current_dayun_liunian_context(
    birth_context: BirthComputationContext,
    analysis_date: datetime,
) -> tuple[tuple[str, str] | None, tuple[str, str] | None, dict[str, Any]]:
    """Shared current Dayun/Xiaoyun & Liunian pillar derivation for BaZi dimension tools."""
    normalized = birth_context.normalized_birth_time
    timezone_name = normalized.timezone
    dayun_result = TimingEffectsAnalysis.analyze_dayun_effects(
        birth_context.birth_pillars,
        normalized.input_datetime,
        birth_context.person.gender,
        calculate_analysis_age(normalized.input_datetime, analysis_date),
        timezone_name=timezone_name,
        original_element_counts=birth_context.original_element_counts,
        analysis_moment=analysis_date,
        allow_missing_gender=True,
    )
    dayun_info = dayun_result.get("dayun_info", {})
    dayun_pillar_str = dayun_info.get("pillar")
    liunian_pillar_str = TimingAnalysis.calculate_liunian(
        analysis_date.year, moment=analysis_date, timezone_name=timezone_name
    )["pillar"]
    anchor = localize_datetime(analysis_date, timezone_name)
    year_boundaries = [
        term
        for term in get_solar_terms_for_year(anchor.year, timezone_name)
        if term.name == "立春"
        and term.has_defined_local_clock
        and term.moment.date() == anchor.date()
    ]
    context: dict[str, Any] = {
        "analysis_date": analysis_date.strftime("%Y-%m-%d"),
        "analysis_datetime": anchor.isoformat(),
        "timezone": timezone_name,
        "input_granularity": "date",
        "anchor_policy": "local_midnight",
        "year_boundary_policy": "lichun_exact_moment",
        "boundary_status": (
            "year_boundary_day" if year_boundaries else "not_year_boundary_day"
        ),
        "boundaries_on_date": [term.as_dict() for term in year_boundaries],
        "dayun_pillar": dayun_pillar_str,
        "liunian_pillar": liunian_pillar_str,
        "dayun_age": (dayun_result.get("age_info") or {}).get("dayun_age"),
        "dayun_selection_basis": (dayun_result.get("age_info") or {}).get(
            "selection_basis"
        ),
        "dayun_start_at": dayun_info.get("start_at"),
        "dayun_end_at": dayun_info.get("end_at"),
        "source": "auto-derived",
    }
    if dayun_result.get("status") == "before_dayun":
        context["dayun_status"] = "before_dayun"
        context["child_limit"] = dayun_result["child_limit"]
        context["xiaoyun_pillar"] = dayun_result["xiaoyun_info"]["pillar"]
        context["xiaoyun"] = dayun_result["xiaoyun_info"]
    elif "status" in dayun_result:
        context["dayun_status"] = (
            "unavailable_gender_direction"
            if dayun_result["status"] == "unavailable_missing_gender"
            else dayun_result["status"]
        )
        context["message"] = dayun_result.get("message")

    dayun_tuple = (
        (dayun_pillar_str[0], dayun_pillar_str[1])
        if isinstance(dayun_pillar_str, str) and dayun_pillar_str in SEXAGENARY_INDEX
        else None
    )
    liunian_tuple = (
        (liunian_pillar_str[0], liunian_pillar_str[1])
        if isinstance(liunian_pillar_str, str)
        and liunian_pillar_str in SEXAGENARY_INDEX
        else None
    )
    return dayun_tuple, liunian_tuple, context


def build_current_timing_state(
    birth_context: BirthComputationContext,
    *,
    analysis_date: datetime,
    analysis_age: int | None = None,
    include_interactions: bool = True,
    year_boundary_policy: YearBoundaryPolicy = "lichun",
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
    dayun_analysis = TimingEffectsAnalysis.analyze_dayun_effects(
        birth_context.birth_pillars,
        birth_context.normalized_birth_time.input_datetime,
        birth_context.person.gender,
        current_age,
        timezone_name=timezone_name,
        original_element_counts=birth_context.original_element_counts,
        analysis_moment=analysis_date if analysis_age is None else None,
        allow_missing_gender=True,
    )
    liunian_analysis = TimingEffectsAnalysis.analyze_liunian_effects(
        birth_context.birth_pillars,
        analysis_date.year,
        original_element_counts=birth_context.original_element_counts,
        moment=analysis_date,
        timezone_name=timezone_name,
        year_boundary_policy=year_boundary_policy,
    )
    liuyue_analysis = TimingEffectsAnalysis.analyze_liuyue_effects(
        birth_context.birth_pillars,
        analysis_date.year,
        analysis_date.month,
        target_day=analysis_date.day,
        timezone_name=timezone_name,
        target_date=analysis_date,
        liuyue_info=liuyue_info,
        original_element_counts=birth_context.original_element_counts,
    )
    liuri_analysis = TimingEffectsAnalysis.analyze_liuri_effects(
        birth_context.birth_pillars,
        analysis_date,
        timezone_name=timezone_name,
        liuri_info=liuri_info,
        original_element_counts=birth_context.original_element_counts,
        zi_hour_policy=zi_hour_policy,
    )
    liushi_analysis = TimingEffectsAnalysis.analyze_liushi_effects(
        birth_context.birth_pillars,
        analysis_date,
        timezone_name=timezone_name,
        liushi_info=liushi_info,
        original_element_counts=birth_context.original_element_counts,
        zi_hour_policy=zi_hour_policy,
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

    combined_effects = TimingEffectsAnalysis.analyze_element_strength_changes(
        birth_context.birth_pillars,
        combined_timing_pillars,
        original_element_counts=birth_context.original_element_counts,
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
        )
    return state


def enrich_liuyue_timeline(
    birth_context: BirthComputationContext,
    *,
    target_year: int,
) -> list[dict[str, Any]]:
    timezone_name = birth_context.normalized_birth_time.timezone
    liuyue_timeline = TimingAnalysis.calculate_liuyue_timeline(
        target_year, timezone_name=timezone_name
    )
    for item in liuyue_timeline:
        if "analysis_anchor" not in item:
            continue
        anchor = datetime.strptime(item["analysis_anchor"], "%Y-%m-%d %H:%M:%S")
        liuyue_effect = TimingEffectsAnalysis.analyze_liuyue_effects(
            birth_context.birth_pillars,
            anchor.year,
            anchor.month,
            target_day=anchor.day,
            timezone_name=timezone_name,
            target_date=anchor,
            liuyue_info=item["liuyue"],
            original_element_counts=birth_context.original_element_counts,
        )
        item["overall_effect"] = liuyue_effect["element_effects"]["overall_effect"]
    return liuyue_timeline


def enrich_jieqi_timeline(
    birth_context: BirthComputationContext,
    *,
    target_year: int,
) -> list[dict[str, Any]]:
    timezone_name = birth_context.normalized_birth_time.timezone
    jieqi_timeline = TimingAnalysis.calculate_jieqi_transition_timeline(
        target_year, timezone_name=timezone_name
    )
    for item in jieqi_timeline:
        if "analysis_anchor" not in item:
            continue
        liuyue_pillar = item["liuyue"]
        liuri_pillar = item["liuri"]
        node_effect = TimingEffectsAnalysis.analyze_element_strength_changes(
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
