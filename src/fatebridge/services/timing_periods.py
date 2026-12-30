"""BaZi flow analyses from the annual to the hourly layer."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from dateutil.tz import resolve_imaginary

from fatebridge.analysis.bazi_timing_effects import BaziTimingEffectsAnalysis
from fatebridge.core.almanac import (
    build_calendar_context,
    get_bazi_month_boundaries,
    localize_datetime,
)
from fatebridge.core.bazi.policies import (
    ChangshengSchool,
    DutyProfile,
    YearBoundaryPolicy,
    ZiHourPolicy,
)
from fatebridge.core.bazi.timing import (
    DayunStartResolution,
    DayunTimeline,
    TimingAnalysis,
)
from fatebridge.core.requests.bazi_timing import (
    LiunianAnalysisRequest,
    LiuriAnalysisRequest,
    LiushiAnalysisRequest,
    LiuyueAnalysisRequest,
)
from fatebridge.core.time_window import overlaps_window
from fatebridge.services.birth_context import (
    BirthComputationContext,
    apply_civil_utc8_lunar_calendar,
    build_birth_computation_context,
    build_unknown_hour_coverage,
)
from fatebridge.services.timing_clock import resolve_analysis_moment
from fatebridge.services.timing_state import (
    build_bazi_person_info,
    calculate_analysis_age,
    resolve_local_window_bounds,
    serialize_element_effects,
    window_dayun_probes,
)
from fatebridge.utils.birth_input import PersonInfo
from fatebridge.utils.civil_time import datetime_fromisoformat_preserving_offset
from fatebridge.utils.timezones import parse_timezone_name


def day_bounds(
    target_day: date, timezone_name: str, zi_hour_policy: ZiHourPolicy
) -> tuple[datetime, datetime]:
    """Return DST-safe [start, end] aware bounds for a BaZi solar day."""
    if zi_hour_policy == "day_rollover_at_23":
        prev_day = target_day - timedelta(days=1)
        start_wall = datetime(prev_day.year, prev_day.month, prev_day.day, 23, 0, 0)
        end_wall = datetime(
            target_day.year, target_day.month, target_day.day, 22, 59, 59, 999999
        )
    else:
        start_wall = datetime(
            target_day.year, target_day.month, target_day.day, 0, 0, 0
        )
        end_wall = datetime(
            target_day.year, target_day.month, target_day.day, 23, 59, 59, 999999
        )
    d_start = resolve_imaginary(localize_datetime(start_wall, timezone_name))
    d_end = resolve_imaginary(localize_datetime(end_wall, timezone_name))
    assert isinstance(d_start, datetime) and isinstance(d_end, datetime)
    return d_start, d_end


def _resolve_active_dayun_context(
    birth_context: BirthComputationContext,
    moment: datetime,
    *,
    precomputed_dayun: tuple[DayunStartResolution, DayunTimeline] | None = None,
) -> tuple[tuple[str, str] | None, Literal["dayun", "xiaoyun"], str | None]:
    normalized = birth_context.normalized_birth_time
    dayun_res = BaziTimingEffectsAnalysis.analyze_dayun_effects(
        birth_context.birth_pillars,
        normalized.input_datetime,
        birth_context.person.gender,
        calculate_analysis_age(normalized.input_datetime, moment),
        timezone_name=normalized.timezone,
        original_element_counts=birth_context.original_element_counts,
        analysis_moment=moment,
        allow_missing_gender=True,
        probe_instants=window_dayun_probes(birth_context),
        use_true_solar_time=bool(birth_context.person.use_true_solar_time),
        longitude=normalized.longitude,
        solar_time_strategy=normalized.solar_time_strategy or "apparent",
        zi_hour_policy=birth_context.zi_hour_policy,
        precomputed_dayun=precomputed_dayun,
        include_effects=False,
    )
    if "dayun_info" in dayun_res:
        info = dayun_res["dayun_info"]
        return (info["stem"], info["branch"]), "dayun", "active"
    if dayun_res.get("status") == "before_dayun" and "xiaoyun_info" in dayun_res:
        info = dayun_res["xiaoyun_info"]
        return (info["stem"], info["branch"]), "xiaoyun", "before_dayun"
    return None, "dayun", dayun_res.get("status")


def _yearly_timeline_entry(
    order: int,
    win_start: datetime,
    win_end: datetime,
    liunian_result: dict[str, Any],
    *,
    sensitive: bool = False,
) -> dict[str, Any]:
    element_effects = liunian_result["element_effects"]
    return {
        "order": order,
        "start": win_start.isoformat(),
        "end": win_end.isoformat(),
        **liunian_result["liunian_info"],
        "overall_effect": None if sensitive else element_effects["overall_effect"],
        "element_effects": (
            None if sensitive else serialize_element_effects(element_effects)
        ),
    }


def _term_iso(term: dict[str, Any] | None) -> str | None:
    if not isinstance(term, dict):
        return None
    stamp = term.get("datetime_with_offset") or term.get("datetime_utc")
    if stamp is None:
        return None
    text = str(stamp)
    try:
        return datetime_fromisoformat_preserving_offset(text).isoformat()
    except ValueError:
        return text


def _monthly_timeline_entry(
    order: int,
    step_dt: datetime,
    liuyue_result: dict[str, Any],
    liunian_info: dict[str, Any],
    *,
    sensitive: bool = False,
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
    stw = liuyue_info.get("solar_term_window") or {}
    start_term_obj = stw.get("start_term")
    next_term_obj = stw.get("next_term")
    return {
        "order": order,
        "start": _term_iso(start_term_obj),
        "end": _term_iso(next_term_obj),
        "start_term": (
            start_term_obj.get("name") if isinstance(start_term_obj, dict) else None
        ),
        "end_term": (
            next_term_obj.get("name") if isinstance(next_term_obj, dict) else None
        ),
        "analysis_datetime": step_dt.strftime("%Y-%m-%d %H:%M"),
        "pillar": liuyue_info["pillar"],
        "stem": liuyue_info["stem"],
        "branch": liuyue_info["branch"],
        "element": liuyue_info["element"],
        "nayin": liuyue_info["nayin"],
        "stem_ten_god": detailed["shishen_analysis"]["stem_relation"],
        "liunian_pillar": liunian_info["pillar"],
        "solar_term_window": liuyue_info["solar_term_window"],
        "overall_effect": None if sensitive else element_effects["overall_effect"],
        "element_effects": (
            None if sensitive else serialize_element_effects(element_effects)
        ),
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
    day_start: datetime,
    day_end: datetime,
    step_dt: datetime,
    liuri_result: dict[str, Any],
    *,
    sensitive: bool = False,
) -> dict[str, Any]:
    liuri_info = liuri_result["liuri_info"]
    detailed = liuri_result["detailed_analysis"]
    element_effects = liuri_result["element_effects"]
    return {
        "order": order,
        "start": day_start.isoformat(),
        "end": day_end.isoformat(),
        "date": step_dt.strftime("%Y-%m-%d"),
        "pillar": liuri_info["pillar"],
        "stem": liuri_info["stem"],
        "branch": liuri_info["branch"],
        "element": liuri_info["element"],
        "nayin": liuri_info["nayin"],
        "weekday": liuri_info["weekday"],
        "stem_ten_god": detailed["shishen_analysis"]["stem_relation"],
        "late_zi_rollover_applied": liuri_info["late_zi_rollover_applied"],
        "overall_effect": None if sensitive else element_effects["overall_effect"],
        "element_effects": (
            None if sensitive else serialize_element_effects(element_effects)
        ),
        "natal_relations": detailed["natal_relations"],
        "shensha": detailed["shensha"],
    }


def _hourly_timeline_entry(
    order: int,
    slot_start: datetime,
    slot_end: datetime,
    local_dt: datetime,
    liushi_result: dict[str, Any],
    *,
    sensitive: bool = False,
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
        "overall_effect": None if sensitive else element_effects["overall_effect"],
        "element_effects": (
            None if sensitive else serialize_element_effects(element_effects)
        ),
    }


def calculate_liunian_analysis(
    person: PersonInfo,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    *,
    window_start: str | None = None,
    window_end: str | None = None,
    year_boundary_policy: YearBoundaryPolicy = "lichun",
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
    window_bounds: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """流年专项分析：包含年柱干支、十神、纳音、与命局完整刑冲合害破暗合及流年神煞。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
        window_bounds=window_bounds,
    )
    sensitive_pillars = (birth_context.coverage or {}).get("boundary_sensitive_pillars")
    candidate_pillars = birth_context.candidate_three_pillars or None
    normalized_birth_time = birth_context.normalized_birth_time
    timezone_name = normalized_birth_time.timezone

    resolution = resolve_analysis_moment(
        "liunian_analysis",
        timezone_name,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        year_boundary_policy=year_boundary_policy,
    )
    analysis_date = resolution.moment
    target_year = analysis_date.year
    provided_fields = resolution.reference["provided_fields"]
    year_only = provided_fields == ["analysis_year"]

    liunian_result = BaziTimingEffectsAnalysis.analyze_liunian_effects(
        birth_context.birth_pillars,
        target_year,
        original_element_counts=birth_context.original_element_counts,
        moment=None if year_only else analysis_date,
        timezone_name=timezone_name,
        year_boundary_policy=year_boundary_policy,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )

    liunian_info = liunian_result["liunian_info"]
    element_effects = liunian_result["element_effects"]

    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    result: dict[str, Any] = {
        "analysis_type": "bazi_yearly_timing",
        "status": "partial" if unknown_hour else "complete",
        "person_info": build_bazi_person_info(birth_context),
        "element_distribution": (
            None
            if sensitive_pillars
            else birth_context.element_analysis["element_distribution"]
        ),
        "calendar_context": birth_context.birth_calendar_context,
        "liunian": liunian_info,
        "element_effects": (
            None if sensitive_pillars else serialize_element_effects(element_effects)
        ),
        "analysis_context": resolution.reference,
    }
    if unknown_hour:
        result["coverage"] = birth_context.coverage or build_unknown_hour_coverage(
            normalized_birth_time.input_datetime.date(),
            timezone_name,
            mode="three_pillars_hour_unknown",
            omitted_components=["hour_pillar"],
            zi_hour_policy=zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
        )
        unavailable = ["hour_pillar", "hour_pillar_interactions"]
        if liunian_info.get("stem_ten_god") is None:
            unavailable.append("liunian.stem_ten_god")
        if sensitive_pillars:
            for pos in sensitive_pillars:
                if f"{pos}_pillar" not in unavailable:
                    unavailable.append(f"{pos}_pillar")
            for extra in ("element_distribution", "element_effects"):
                if extra not in unavailable:
                    unavailable.append(extra)
        result["unavailable_fields"] = unavailable

    def _year_bounds(yr: int, yr_result: dict[str, Any]) -> tuple[datetime, datetime]:
        if year_boundary_policy == "gregorian":
            return (
                localize_datetime(datetime(yr, 1, 1, 0, 0, 0), timezone_name),
                localize_datetime(
                    datetime(yr, 12, 31, 23, 59, 59, 999999), timezone_name
                ),
            )
        syw = yr_result["liunian_info"]["solar_year_window"]
        return (
            datetime_fromisoformat_preserving_offset(syw["start_lichun"]),
            datetime_fromisoformat_preserving_offset(syw["end_lichun"])
            - timedelta(microseconds=1),
        )

    if window_start is not None or window_end is not None:
        ws_local, we_local = resolve_local_window_bounds(
            window_start,
            window_end,
            timezone_name,
            default_span=timedelta(days=3652),
            policy=LiunianAnalysisRequest.window_policy,
        )
        ws_utc = ws_local.astimezone(timezone.utc)
        we_utc = we_local.astimezone(timezone.utc)
        yearly_timeline: list[dict[str, Any]] = []
        for yr in range(ws_local.year - 1, we_local.year + 2):
            yr_result = BaziTimingEffectsAnalysis.analyze_liunian_effects(
                birth_context.birth_pillars,
                yr,
                original_element_counts=birth_context.original_element_counts,
                timezone_name=timezone_name,
                year_boundary_policy=year_boundary_policy,
                boundary_sensitive_pillars=sensitive_pillars,
                candidate_pillars=candidate_pillars,
            )
            win_start, win_end = _year_bounds(yr, yr_result)
            if overlaps_window(win_start, win_end, ws_utc, we_utc):
                yearly_timeline.append(
                    _yearly_timeline_entry(
                        len(yearly_timeline) + 1,
                        win_start,
                        win_end,
                        yr_result,
                        sensitive=bool(sensitive_pillars),
                    )
                )
        result["yearly_timeline"] = yearly_timeline
    return result


def calculate_liuyue_analysis(
    person: PersonInfo,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    *,
    year_boundary_policy: YearBoundaryPolicy = "lichun",
    window_start: str | None = None,
    window_end: str | None = None,
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
    window_bounds: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """流月专项分析：包含节令月干支、十神、与命局及流年完整交互关系及神煞。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
        window_bounds=window_bounds,
    )
    sensitive_pillars = (birth_context.coverage or {}).get("boundary_sensitive_pillars")
    candidate_pillars = birth_context.candidate_three_pillars or None
    normalized_birth_time = birth_context.normalized_birth_time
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
    apply_civil_utc8_lunar_calendar(
        analysis_calendar_context,
        civil_datetime=analysis_date,
        timezone_name=timezone_name,
    )
    liuyue_info = TimingAnalysis.calculate_liuyue(
        analysis_year,
        analysis_month,
        target_day=analysis_day,
        timezone_name=timezone_name,
        target_date=analysis_date,
    )
    liunian_analysis = BaziTimingEffectsAnalysis.analyze_liunian_effects(
        birth_context.birth_pillars,
        analysis_year,
        original_element_counts=birth_context.original_element_counts,
        moment=analysis_date,
        timezone_name=timezone_name,
        year_boundary_policy=year_boundary_policy,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )
    precomputed_dayun: tuple[DayunStartResolution, DayunTimeline] | None = None
    if birth_context.person.gender is not None:
        from fatebridge.utils.birth_input import canonical_gender

        if canonical_gender(birth_context.person.gender) in {"male", "female"}:
            _dayun_res = TimingAnalysis.resolve_dayun_start(
                normalized_birth_time.input_datetime,
                birth_context.person.gender,
                timezone_name,
            )
            _dayun_tl = TimingAnalysis.build_dayun_timeline(
                _dayun_res,
                birth_context.person.gender,
                birth_context.birth_pillars["month"],
                timezone_name,
            )
            precomputed_dayun = (_dayun_res, _dayun_tl)
    dayun_pillar, dayun_layer, dayun_status = _resolve_active_dayun_context(
        birth_context, analysis_date, precomputed_dayun=precomputed_dayun
    )
    liuyue_result = BaziTimingEffectsAnalysis.analyze_liuyue_comprehensive(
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
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )

    liuyue_analysis = liuyue_result["liuyue_analysis"]
    liuyue_info = liuyue_analysis["liuyue_info"]
    detailed_analysis = liuyue_analysis["detailed_analysis"]
    element_effects = liuyue_analysis["element_effects"]
    liunian_info = liunian_analysis["liunian_info"]

    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    missing_gender_dayun = dayun_status == "unavailable_missing_gender"
    unavailable_liuyue: list[str] = []
    if unknown_hour:
        unavailable_liuyue.extend(["hour_pillar", "xiaoyun", "dayun_exact_onset_hour"])
    if missing_gender_dayun and "dayun" not in unavailable_liuyue:
        unavailable_liuyue.append("dayun")
    if detailed_analysis["shishen_analysis"]["stem_relation"] is None:
        unavailable_liuyue.append("liuyue.stem_ten_god")
    if sensitive_pillars:
        for pos in sensitive_pillars:
            if f"{pos}_pillar" not in unavailable_liuyue:
                unavailable_liuyue.append(f"{pos}_pillar")
        for extra in ("element_distribution", "element_effects"):
            if extra not in unavailable_liuyue:
                unavailable_liuyue.append(extra)
    result: dict[str, Any] = {
        "analysis_type": "bazi_monthly_timing",
        "status": "partial" if unavailable_liuyue else "complete",
        "person_info": build_bazi_person_info(birth_context),
        "element_distribution": (
            None
            if sensitive_pillars
            else birth_context.element_analysis["element_distribution"]
        ),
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
        "element_effects": (
            None if sensitive_pillars else serialize_element_effects(element_effects)
        ),
        "combined_effects": liuyue_result.get("combination_effects", {}),
        "liunian": liunian_info,
        "analysis_context": resolution.reference,
    }
    if unavailable_liuyue:
        result["unavailable_fields"] = unavailable_liuyue
    if unknown_hour:
        result["coverage"] = birth_context.coverage or build_unknown_hour_coverage(
            normalized_birth_time.input_datetime.date(),
            timezone_name,
            mode="three_pillars_hour_unknown",
            omitted_components=[
                "hour_pillar",
                "xiaoyun",
                "dayun_exact_onset_hour",
            ],
            zi_hour_policy=zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
        )

    def _compute_month_entry(
        order: int, step_dt: datetime, end_sample: datetime | None = None
    ) -> dict[str, Any]:
        step_liuyue_info = TimingAnalysis.calculate_liuyue(
            step_dt.year,
            step_dt.month,
            target_day=step_dt.day,
            timezone_name=timezone_name,
            target_date=step_dt,
        )
        step_liunian = BaziTimingEffectsAnalysis.analyze_liunian_effects(
            birth_context.birth_pillars,
            step_dt.year,
            original_element_counts=birth_context.original_element_counts,
            moment=step_dt,
            timezone_name=timezone_name,
            year_boundary_policy=year_boundary_policy,
            boundary_sensitive_pillars=sensitive_pillars,
            candidate_pillars=candidate_pillars,
        )
        step_dy, step_dy_layer, step_dy_status = _resolve_active_dayun_context(
            birth_context, step_dt, precomputed_dayun=precomputed_dayun
        )
        step_result = BaziTimingEffectsAnalysis.analyze_liuyue_comprehensive(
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
            boundary_sensitive_pillars=sensitive_pillars,
            candidate_pillars=candidate_pillars,
        )
        entry = _monthly_timeline_entry(
            order,
            step_dt,
            step_result,
            step_liunian["liunian_info"],
            sensitive=bool(sensitive_pillars),
        )
        if end_sample is not None:
            transitions: list[dict[str, Any]] = []
            end_dy, end_dy_layer, end_dy_status = _resolve_active_dayun_context(
                birth_context, end_sample, precomputed_dayun=precomputed_dayun
            )
            if (step_dy, step_dy_layer, step_dy_status) != (
                end_dy,
                end_dy_layer,
                end_dy_status,
            ):
                transitions.append(
                    {
                        "layer": "dayun",
                        "at_start": {
                            "pillar": "".join(step_dy) if step_dy is not None else None,
                            "layer": step_dy_layer,
                            "status": step_dy_status,
                        },
                        "at_end": {
                            "pillar": "".join(end_dy) if end_dy is not None else None,
                            "layer": end_dy_layer,
                            "status": end_dy_status,
                        },
                    }
                )
            if year_boundary_policy == "gregorian" and step_dt.year != end_sample.year:
                end_liunian = TimingAnalysis.calculate_liunian(
                    end_sample.year,
                    moment=end_sample,
                    timezone_name=timezone_name,
                    year_boundary_policy=year_boundary_policy,
                    include_solar_window=False,
                )
                start_liunian_info = step_liunian["liunian_info"]
                if start_liunian_info["pillar"] != end_liunian["pillar"]:
                    transitions.append(
                        {
                            "layer": "liunian",
                            "at_start": {
                                "year": start_liunian_info["year"],
                                "pillar": start_liunian_info["pillar"],
                            },
                            "at_end": {
                                "year": end_liunian["year"],
                                "pillar": end_liunian["pillar"],
                            },
                            "boundary": f"{end_sample.year:04d}-01-01T00:00:00",
                        }
                    )
            if transitions:
                entry["intra_month_transitions"] = transitions
        return entry

    if window_start is not None or window_end is not None:
        ws_local, we_local = resolve_local_window_bounds(
            window_start,
            window_end,
            timezone_name,
            default_span=timedelta(days=365),
            policy=LiuyueAnalysisRequest.window_policy,
        )
        ws_utc = ws_local.astimezone(timezone.utc)
        we_utc = we_local.astimezone(timezone.utc)
        start_term, next_term, _, _ = get_bazi_month_boundaries(ws_local, timezone_name)
        cursor_dt = TimingAnalysis._next_supported_analysis_anchor(
            start_term, timezone_name, end_term=next_term
        )
        zone = parse_timezone_name(timezone_name)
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
                end_sample = (
                    cur_next.moment.astimezone(timezone.utc) - timedelta(minutes=1)
                ).astimezone(zone)
                monthly_timeline.append(
                    _compute_month_entry(
                        order,
                        cursor_dt,
                        end_sample if end_sample > cursor_dt else None,
                    )
                )
                order += 1
            cursor_dt = TimingAnalysis._next_supported_analysis_anchor(
                cur_next, timezone_name
            )
        result["timeline_sampling"] = {
            "month_boundary": "solar_term_jie",
            "interval_semantics": "half_open_start_inclusive_end_exclusive",
            "sample_rule": "first_valid_local_minute_after_start_term",
            "sample_field": "analysis_datetime",
            "timezone": timezone_name,
            "year_boundary_policy": year_boundary_policy,
            "pillar_invariance": "liuyue_pillar_constant_across_interval",
            "point_sampled_layers": ["dayun", "liunian"],
        }
        result["monthly_timeline"] = monthly_timeline
    return result


def calculate_liuri_analysis(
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
    window_bounds: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """流日专项分析：包含流日干支、十神、完整地支交互（含刑害破暗合三合三会）与神煞。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
        window_bounds=window_bounds,
    )
    sensitive_pillars = (birth_context.coverage or {}).get("boundary_sensitive_pillars")
    candidate_pillars = birth_context.candidate_three_pillars or None
    normalized_birth_time = birth_context.normalized_birth_time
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
    apply_civil_utc8_lunar_calendar(
        analysis_calendar_context,
        civil_datetime=analysis_date,
        timezone_name=timezone_name,
    )
    liuri_result = BaziTimingEffectsAnalysis.analyze_liuri_effects(
        birth_context.birth_pillars,
        analysis_date,
        timezone_name=timezone_name,
        original_element_counts=birth_context.original_element_counts,
        zi_hour_policy=zi_hour_policy,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )
    liuri_info = liuri_result["liuri_info"]
    detailed = liuri_result["detailed_analysis"]

    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    result: dict[str, Any] = {
        "analysis_type": "bazi_daily_timing",
        "status": "partial" if unknown_hour else "complete",
        "person_info": build_bazi_person_info(birth_context),
        "element_distribution": (
            None
            if sensitive_pillars
            else birth_context.element_analysis["element_distribution"]
        ),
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
        "element_effects": (
            None
            if sensitive_pillars
            else serialize_element_effects(liuri_result["element_effects"])
        ),
        "analysis_context": resolution.reference,
    }
    if unknown_hour:
        result["coverage"] = birth_context.coverage or build_unknown_hour_coverage(
            normalized_birth_time.input_datetime.date(),
            timezone_name,
            mode="three_pillars_hour_unknown",
            omitted_components=["hour_pillar"],
            zi_hour_policy=zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
        )
        unavailable = ["hour_pillar", "hour_pillar_interactions"]
        if detailed["shishen_analysis"]["stem_relation"] is None:
            unavailable.append("liuri.stem_ten_god")
        if sensitive_pillars:
            for pos in sensitive_pillars:
                if f"{pos}_pillar" not in unavailable:
                    unavailable.append(f"{pos}_pillar")
            for extra in ("element_distribution", "element_effects"):
                if extra not in unavailable:
                    unavailable.append(extra)
        result["unavailable_fields"] = unavailable

    if window_start is not None or window_end is not None:
        ws_local, we_local = resolve_local_window_bounds(
            window_start,
            window_end,
            timezone_name,
            default_span=timedelta(days=6),
            policy=LiuriAnalysisRequest.window_policy,
        )
        end_day = (
            we_local.date() + timedelta(days=1)
            if zi_hour_policy == "day_rollover_at_23"
            else we_local.date()
        )
        day_count = (end_day - ws_local.date()).days + 1
        ws_utc = ws_local.astimezone(timezone.utc)
        we_utc = we_local.astimezone(timezone.utc)
        daily_timeline: list[dict[str, Any]] = []
        base_day = ws_local.date()
        for offset in range(day_count):
            cur_day: date = base_day + timedelta(days=offset)
            day_start, day_end = day_bounds(cur_day, timezone_name, zi_hour_policy)
            if not overlaps_window(day_start, day_end, ws_utc, we_utc):
                continue
            step_dt = resolve_imaginary(
                localize_datetime(
                    datetime(cur_day.year, cur_day.month, cur_day.day, 12, 0, 0),
                    timezone_name,
                )
            )
            step_res = BaziTimingEffectsAnalysis.analyze_liuri_effects(
                birth_context.birth_pillars,
                step_dt,
                timezone_name=timezone_name,
                original_element_counts=birth_context.original_element_counts,
                zi_hour_policy=zi_hour_policy,
                boundary_sensitive_pillars=sensitive_pillars,
                candidate_pillars=candidate_pillars,
            )
            daily_timeline.append(
                _daily_timeline_entry(
                    len(daily_timeline) + 1,
                    day_start,
                    day_end,
                    step_dt,
                    step_res,
                    sensitive=bool(sensitive_pillars),
                )
            )
        result["daily_timeline"] = daily_timeline
    return result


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
    window_bounds: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """流时专项分析：包含流时干支、十神、完整地支交互及神煞。"""
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
        window_bounds=window_bounds,
    )
    normalized_birth_time = birth_context.normalized_birth_time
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
    apply_civil_utc8_lunar_calendar(
        analysis_calendar_context,
        civil_datetime=analysis_date,
        timezone_name=timezone_name,
    )
    sensitive_pillars = (birth_context.coverage or {}).get("boundary_sensitive_pillars")
    liushi_result = BaziTimingEffectsAnalysis.analyze_liushi_effects(
        birth_context.birth_pillars,
        analysis_date,
        timezone_name=timezone_name,
        original_element_counts=birth_context.original_element_counts,
        zi_hour_policy=zi_hour_policy,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=birth_context.candidate_three_pillars,
    )
    liushi_info = liushi_result["liushi_info"]
    detailed_analysis = liushi_result["detailed_analysis"]

    result: dict[str, Any] = {
        "analysis_type": "bazi_hourly_timing",
        "person_info": build_bazi_person_info(birth_context),
        "element_distribution": (
            None
            if sensitive_pillars
            else birth_context.element_analysis["element_distribution"]
        ),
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
        "element_effects": (
            None
            if sensitive_pillars
            else serialize_element_effects(liushi_result["element_effects"])
        ),
        "analysis_context": resolution.reference,
    }
    if bool(getattr(person, "birth_time_unknown", False)):
        result["status"] = "partial"
        result["coverage"] = birth_context.coverage or build_unknown_hour_coverage(
            normalized_birth_time.input_datetime.date(),
            timezone_name,
            mode="three_pillars_hour_unknown",
            omitted_components=["hour_pillar"],
            zi_hour_policy=zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
        )
        unavailable_hourly = ["birth_hour_pillar"]
        if detailed_analysis["shishen_analysis"]["stem_relation"] is None:
            unavailable_hourly.append("liushi.stem_ten_god")
        if sensitive_pillars:
            for pos in sensitive_pillars:
                if f"{pos}_pillar" not in unavailable_hourly:
                    unavailable_hourly.append(f"{pos}_pillar")
            for extra in ("element_distribution", "element_effects"):
                if extra not in unavailable_hourly:
                    unavailable_hourly.append(extra)
        result["unavailable_fields"] = unavailable_hourly
    if window_start is not None or window_end is not None:
        ws_local, we_local = resolve_local_window_bounds(
            window_start,
            window_end,
            timezone_name,
            default_span=timedelta(hours=24),
            policy=LiushiAnalysisRequest.window_policy,
        )
        ws_utc = ws_local.astimezone(timezone.utc)
        we_utc = we_local.astimezone(timezone.utc)
        zone = parse_timezone_name(timezone_name)
        seen_slot_starts: set[datetime] = set()
        slots: list[tuple[datetime, datetime, datetime]] = []
        cursor_wall = ws_local.replace(
            tzinfo=None, minute=0, second=0, microsecond=0
        ) - timedelta(hours=2)
        end_wall = we_local.replace(
            tzinfo=None, minute=0, second=0, microsecond=0
        ) + timedelta(hours=2)
        while cursor_wall <= end_wall:
            for fold in (0, 1):
                cand_local = cursor_wall.replace(tzinfo=zone, fold=fold)
                cand_utc = cand_local.astimezone(timezone.utc)
                round_trip = cand_utc.astimezone(zone)
                if round_trip.replace(tzinfo=None) != cursor_wall:
                    continue
                if cand_utc in seen_slot_starts:
                    continue
                seen_slot_starts.add(cand_utc)
                slot_end_utc = cand_utc + timedelta(
                    minutes=59, seconds=59, microseconds=999999
                )
                if overlaps_window(cand_utc, slot_end_utc, ws_utc, we_utc):
                    slots.append((cand_utc, round_trip, slot_end_utc.astimezone(zone)))
            cursor_wall += timedelta(hours=1)
        slots.sort(key=lambda item: item[0])
        hourly_timeline: list[dict[str, Any]] = []
        for _, slot_start_local, slot_end_local in slots:
            step_res = BaziTimingEffectsAnalysis.analyze_liushi_effects(
                birth_context.birth_pillars,
                slot_start_local,
                timezone_name=timezone_name,
                original_element_counts=birth_context.original_element_counts,
                zi_hour_policy=zi_hour_policy,
                boundary_sensitive_pillars=sensitive_pillars,
                candidate_pillars=birth_context.candidate_three_pillars,
            )
            hourly_timeline.append(
                _hourly_timeline_entry(
                    len(hourly_timeline) + 1,
                    slot_start_local,
                    slot_end_local,
                    slot_start_local,
                    step_res,
                    sensitive=bool(sensitive_pillars),
                )
            )
        result["hourly_timeline"] = hourly_timeline
    return result
