"""Shared birth primitives independent of any analysis response renderer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fatebridge.core.almanac import (
    build_calendar_context,
    get_lunar_context,
    get_solar_terms_for_year,
    localize_datetime,
    lunar_supported_range_message,
)
from fatebridge.core.batch_cache import batch_cached, freeze_cache_value
from fatebridge.core.bazi.calendar import (
    BaZiCalendar,
    resolve_month_duty,
)
from fatebridge.core.bazi.policies import (
    ChangshengSchool,
    DutyProfile,
    ZiHourPolicy,
)
from fatebridge.core.bazi.strength import analyze_elements_and_structure
from fatebridge.core.birth_clock import birth_clock_input_receipt
from fatebridge.core.solar_time import (
    SOLAR_TIME_STRATEGY_APPARENT,
    NormalizedBirthTime,
    calculate_solar_time_adjustment,
    normalize_birth_time,
)
from fatebridge.utils.birth_input import PersonInfo
from fatebridge.utils.civil_clock import local_interval_preimages
from fatebridge.utils.civil_time import NominalClockLabel
from fatebridge.utils.data import Element
from fatebridge.utils.timezones import parse_timezone_name


@dataclass(frozen=True)
class BirthComputationContext:
    """Shared deterministic birth-computation primitives for downstream services."""

    person: PersonInfo
    normalized_birth_time: NormalizedBirthTime
    birth_pillars: dict[str, tuple[str, str]]
    birth_calendar_context: dict[str, Any]
    element_analysis: dict[str, Any]
    original_element_counts: dict[Element, float]
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23"
    changsheng_school: ChangshengSchool = "fire_earth_same_palace"
    duty_profile: DutyProfile = "sanming"
    intra_month_duty: dict[str, Any] | None = None


def _solar_day_pillar_segments(
    birth_date_obj: date,
    timezone_name: str,
    longitude: float,
    *,
    zi_hour_policy: ZiHourPolicy,
    solar_time_strategy: str,
) -> tuple[list[tuple[str, str, str]], str]:
    """Sweep civil minutes of birth_date_obj under true solar time to find all reachable day pillars."""
    tzinfo = parse_timezone_name(timezone_name)
    day_start_naive = datetime(
        birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 0, 0, 0
    )
    next_day_naive = day_start_naive + timedelta(days=1)
    preimages = local_interval_preimages(day_start_naive, next_day_naive, tzinfo)

    def _pillar_at(local_dt: datetime) -> str:
        adj = calculate_solar_time_adjustment(
            local_dt, timezone_name, longitude, strategy=solar_time_strategy
        )
        solar_naive = local_dt.replace(tzinfo=None) + timedelta(
            minutes=adj["total_correction_minutes"]
        )
        return "".join(
            BaZiCalendar.calculate_day_pillar(
                solar_naive.year,
                solar_naive.month,
                solar_naive.day,
                hour=solar_naive.hour,
                zi_hour_policy=zi_hour_policy,
            )
        )

    minute_points: list[tuple[datetime, str]] = []
    for utc_start, utc_end in preimages:
        start_dt = utc_start.as_datetime()
        end_dt = utc_end.as_datetime()
        assert start_dt is not None and end_dt is not None
        total_mins = max(1, int((end_dt - start_dt).total_seconds() // 60))
        step_hours = list(range(0, total_mins, 60))
        if (total_mins - 1) not in step_hours:
            step_hours.append(total_mins - 1)
        coarse_pillars: dict[int, str] = {}
        for m in step_hours:
            local_dt = (start_dt + timedelta(minutes=m)).astimezone(tzinfo)
            coarse_pillars[m] = _pillar_at(local_dt)

        for idx in range(len(step_hours)):
            m0 = step_hours[idx]
            p0 = coarse_pillars[m0]
            if idx + 1 >= len(step_hours):
                local_dt = (start_dt + timedelta(minutes=m0)).astimezone(tzinfo)
                minute_points.append((local_dt, p0))
                break
            m1 = step_hours[idx + 1]
            p1 = coarse_pillars[m1]
            if p0 == p1:
                for m in range(m0, m1):
                    local_dt = (start_dt + timedelta(minutes=m)).astimezone(tzinfo)
                    minute_points.append((local_dt, p0))
            else:
                for m in range(m0, m1):
                    local_dt = (start_dt + timedelta(minutes=m)).astimezone(tzinfo)
                    minute_points.append((local_dt, _pillar_at(local_dt)))

    segments: list[tuple[str, str, str]] = []
    anchor_dt = datetime(
        birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 12, 0, 0
    )
    anchor_local = localize_datetime(anchor_dt, timezone_name)
    anchor_pillar = _pillar_at(anchor_local)

    for local_dt, pillar in minute_points:
        label = local_dt.strftime("%H:%M")
        if not segments or segments[-1][2] != pillar:
            segments.append((label, label, pillar))
        else:
            s_label, _, _ = segments[-1]
            segments[-1] = (s_label, label, pillar)
    return segments, anchor_pillar


def build_unknown_hour_coverage(
    birth_date_obj: date,
    timezone_name: str,
    *,
    mode: Literal["three_pillars_hour_unknown", "date_only_hour_unknown"],
    omitted_components: list[str],
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    longitude: float | None = None,
    use_true_solar_time: bool = False,
    solar_time_strategy: str = SOLAR_TIME_STRATEGY_APPARENT,
) -> dict[str, Any]:
    """Build honest coverage and solar-term / late-zi / lunar-new-year boundary warnings."""
    boundary_warnings: list[str] = []
    boundary_sensitive: list[str] = []
    jie_names = {
        "立春",
        "惊蛰",
        "清明",
        "立夏",
        "芒种",
        "小暑",
        "立秋",
        "白露",
        "寒露",
        "立冬",
        "大雪",
        "小寒",
    }
    for term in get_solar_terms_for_year(birth_date_obj.year, timezone_name):
        if not term.has_defined_local_clock:
            continue
        if term.moment.date() == birth_date_obj and term.name in jie_names:
            boundary_warnings.append(
                f"出生公历日 {birth_date_obj.isoformat()} 当日交节「{term.name}」（{term.moment.strftime('%H:%M:%S')}），"
                f"因出生时辰未知，{'年/月柱' if term.name == '立春' else '月柱'}归属存在跨节边界敏感性。"
            )
            if term.name == "立春":
                for p in ("year", "month"):
                    if p not in boundary_sensitive:
                        boundary_sensitive.append(p)
            elif "month" not in boundary_sensitive:
                boundary_sensitive.append("month")
    if mode == "date_only_hour_unknown":
        lunar = get_lunar_context(
            datetime(
                birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 12, 0
            ),
            timezone_name=timezone_name,
        )
        if (
            isinstance(lunar, dict)
            and lunar.get("month") == 1
            and lunar.get("day") == 1
        ):
            boundary_warnings.append(
                f"出生公历日 {birth_date_obj.isoformat()} 为农历正月初一，时辰/零点换日临界处农历年份需核对出生时段。"
            )
            if "year" not in boundary_sensitive:
                boundary_sensitive.append("year")
        payload: dict[str, Any] = {
            "mode": mode,
            "known_pillars": [],
            "omitted_components": omitted_components,
            "reference_clock_policy": "civil_noon_12_00_anchor_for_calendar_lookup_only",
            "boundary_warnings": boundary_warnings,
        }
        if boundary_sensitive:
            payload["boundary_sensitive_pillars"] = boundary_sensitive
        return payload

    day_pillar_candidates: list[dict[str, Any]] | None = None
    if use_true_solar_time and longitude is not None:
        segments, anchor_pillar = _solar_day_pillar_segments(
            birth_date_obj,
            timezone_name,
            longitude,
            zi_hour_policy=zi_hour_policy,
            solar_time_strategy=solar_time_strategy,
        )
        if len({p for _, _, p in segments}) > 1:
            if "day" not in boundary_sensitive:
                boundary_sensitive.append("day")
            day_pillar_candidates = [
                {
                    "pillar": pillar,
                    "clock_window": f"{start_label}-{end_label}",
                    "selected_as_anchor": pillar == anchor_pillar,
                }
                for start_label, end_label, pillar in segments
            ]
            cand_summary = "；".join(
                f"{item['clock_window']} 为「{item['pillar']}」"
                for item in day_pillar_candidates
            )
            boundary_warnings.append(
                f"在真太阳时（经度 {longitude:.4f}°）与早晚子时口径 {zi_hour_policy} 下，"
                f"出生日 {birth_date_obj.isoformat()} 的日柱随出生钟时变化：{cand_summary}；"
                f"正午 12:00 锚点当前选用「{anchor_pillar}」。"
            )
    else:
        day_before_23 = "".join(
            BaZiCalendar.calculate_day_pillar(
                birth_date_obj.year,
                birth_date_obj.month,
                birth_date_obj.day,
                hour=12,
                zi_hour_policy=zi_hour_policy,
            )
        )
        day_at_23 = "".join(
            BaZiCalendar.calculate_day_pillar(
                birth_date_obj.year,
                birth_date_obj.month,
                birth_date_obj.day,
                hour=23,
                zi_hour_policy=zi_hour_policy,
            )
        )
        if day_before_23 != day_at_23:
            if "day" not in boundary_sensitive:
                boundary_sensitive.append("day")
            boundary_warnings.append(
                f"在当前早晚子时口径 {zi_hour_policy} 下，出生日 {birth_date_obj.isoformat()} 的日柱于 23:00 换日："
                f"00:00–22:59 为「{day_before_23}」，23:00–23:59 为「{day_at_23}」；"
                f"正午 12:00 锚点当前选用「{day_before_23}」，若实际生于 23:00 及以后请改按「{day_at_23}」核对或切换晚子时流派。"
            )
            day_pillar_candidates = [
                {
                    "pillar": day_before_23,
                    "clock_window": "00:00-22:59",
                    "selected_as_anchor": True,
                },
                {
                    "pillar": day_at_23,
                    "clock_window": "23:00-23:59",
                    "selected_as_anchor": False,
                },
            ]

    utc8_zone = timezone(timedelta(hours=8))
    day_start_utc8 = localize_datetime(
        datetime(
            birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 0, 0, 0
        ),
        timezone_name,
    ).astimezone(utc8_zone)
    day_end_utc8 = localize_datetime(
        datetime(
            birth_date_obj.year,
            birth_date_obj.month,
            birth_date_obj.day,
            23,
            59,
            59,
        ),
        timezone_name,
    ).astimezone(utc8_zone)
    lunar_date_candidates: list[dict[str, Any]] | None = None
    if day_start_utc8.date() != day_end_utc8.date():
        lunar_start = get_lunar_context(
            NominalClockLabel.from_local_datetime(day_start_utc8),
            timezone_name="+08:00",
            civil_datetime=day_start_utc8,
            hour_unknown=True,
        )
        lunar_end = get_lunar_context(
            NominalClockLabel.from_local_datetime(day_end_utc8),
            timezone_name="+08:00",
            civil_datetime=day_end_utc8,
            hour_unknown=True,
        )
        candidates = []
        for l_ctx, u_dt in ((lunar_start, day_start_utc8), (lunar_end, day_end_utc8)):
            if isinstance(l_ctx, dict):
                candidates.append(
                    {
                        "utc8_solar_date": u_dt.date().isoformat(),
                        "lunar_year": l_ctx["year"],
                        "lunar_month": l_ctx["month"],
                        "lunar_day": l_ctx["day"],
                        "is_leap_month": l_ctx["is_leap_month"],
                        "display": l_ctx["display"],
                    }
                )
        if len(candidates) == 2 and (
            candidates[0]["display"] != candidates[1]["display"]
            or candidates[0]["lunar_year"] != candidates[1]["lunar_year"]
        ):
            lunar_date_candidates = candidates

    computed_pillars = ["year", "month", "day"]
    boundary_sensitive_pillars = [
        p for p in ("year", "month", "day") if p in boundary_sensitive
    ]
    known_pillars = [p for p in ("year", "month", "day") if p not in boundary_sensitive]
    coverage: dict[str, Any] = {
        "mode": mode,
        "computed_pillars": computed_pillars,
        "known_pillars": known_pillars,
        "boundary_sensitive_pillars": boundary_sensitive_pillars,
        "omitted_components": omitted_components,
        "reference_clock_policy": "civil_noon_12_00_anchor_for_calendar_lookup_only",
        "boundary_warnings": boundary_warnings,
    }
    if day_pillar_candidates is not None:
        coverage["day_pillar_candidates"] = day_pillar_candidates
    if lunar_date_candidates is not None:
        coverage["lunar_date_candidates"] = lunar_date_candidates
    return coverage


def _birth_context_cache_key(
    person: PersonInfo,
    *,
    field_prefix: str = "",
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
) -> tuple[object, ...]:
    return (
        freeze_cache_value(person.model_dump(mode="json")),
        tuple(sorted(person.model_fields_set)),
        field_prefix,
        zi_hour_policy,
        changsheng_school,
        duty_profile,
    )


def apply_civil_utc8_lunar_calendar(
    calendar_context: dict[str, Any],
    *,
    civil_datetime: datetime,
    timezone_name: str,
    pillars: dict[str, tuple[str, str]] | None = None,
    hour_unknown: bool = False,
) -> dict[str, Any]:
    """Compute lunar_calendar from civil UTC+8 date per GB/T 33661-2017."""
    aware_civil = localize_datetime(civil_datetime, timezone_name)
    utc8_civil = aware_civil.astimezone(timezone(timedelta(hours=8)))
    utc8_label = NominalClockLabel.from_local_datetime(utc8_civil)
    lunar_context = get_lunar_context(
        utc8_label,
        timezone_name="+08:00",
        label_timezone="+08:00",
        seasonal_timezone=timezone_name,
        pillars=pillars,
        civil_datetime=aware_civil,
        hour_unknown=hour_unknown,
    )
    calendar_context["lunar_calendar"] = lunar_context
    lunar_support = calendar_context["lunar_calendar_support"]
    lunar_support["supported"] = lunar_context is not None
    if lunar_context is None:
        lunar_support["reason"] = lunar_supported_range_message()
    else:
        lunar_support.pop("reason", None)
    return calendar_context


@batch_cached(
    "bazi.build_birth_computation_context",
    _birth_context_cache_key,
    copy_result=True,
)
def build_birth_computation_context(
    person: PersonInfo,
    *,
    field_prefix: str = "",
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
) -> BirthComputationContext:
    """Build the shared birth context once so downstream services can reuse it."""
    normalized_birth_time = normalize_birth_time(person, field_prefix=field_prefix)
    corrected_birth_datetime = normalized_birth_time.corrected_datetime
    raw_pillars = BaZiCalendar.get_four_pillars(
        corrected_birth_datetime,
        timezone_name=normalized_birth_time.timezone,
        civil_datetime=normalized_birth_time.input_datetime,
        zi_hour_policy=zi_hour_policy,
    )
    hour_unknown = bool(getattr(person, "birth_time_unknown", False))
    birth_pillars = (
        {k: v for k, v in raw_pillars.items() if k != "hour"}
        if hour_unknown
        else raw_pillars
    )
    birth_calendar_context = build_calendar_context(
        corrected_birth_datetime,
        timezone_name=normalized_birth_time.timezone,
        pillars=birth_pillars,
        civil_datetime=normalized_birth_time.input_datetime,
        hour_unknown=hour_unknown,
    )
    apply_civil_utc8_lunar_calendar(
        birth_calendar_context,
        civil_datetime=normalized_birth_time.input_datetime,
        timezone_name=normalized_birth_time.timezone,
        pillars=birth_pillars,
        hour_unknown=hour_unknown,
    )
    birth_calendar_context["birth_time_input"] = birth_clock_input_receipt(
        person, normalized_birth_time
    )
    element_analysis = analyze_elements_and_structure(
        birth_pillars, changsheng_school=changsheng_school
    )
    raw_counts = element_analysis["element_distribution_raw"]
    month_boundary = birth_calendar_context["bazi_month_boundary"]
    duty = resolve_month_duty(
        birth_pillars["month"][1],
        month_boundary.get("days_since_start"),
        day_stem=birth_pillars["day"][0],
        profile=duty_profile,
    )

    return BirthComputationContext(
        person=person,
        normalized_birth_time=normalized_birth_time,
        birth_pillars=birth_pillars,
        birth_calendar_context=birth_calendar_context,
        element_analysis=element_analysis,
        original_element_counts={
            element: float(raw_counts.get(element.value, 0.0)) for element in Element
        },
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
        intra_month_duty=duty,
    )
