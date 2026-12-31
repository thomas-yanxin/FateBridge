"""BaZi flow analyses from the annual to the hourly layer."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fatebridge.core.almanac import (
    SolarTerm,
    build_calendar_context,
    get_bazi_month_boundaries,
    get_bazi_year,
)
from fatebridge.core.bazi.calendar import LATE_ZI_HOUR
from fatebridge.core.bazi.policies import (
    ChangshengSchool,
    DutyProfile,
    YearBoundaryPolicy,
    ZiHourPolicy,
)
from fatebridge.core.bazi.timing import (
    WEEKDAY_NAMES,
    DayunStartResolution,
    DayunTimeline,
    TimingAnalysis,
    solar_year_terms,
)
from fatebridge.core.bazi.timing_effects import BaziTimingEffectsAnalysis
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
from fatebridge.utils.birth_input import PersonInfo, canonical_gender
from fatebridge.utils.civil_clock import local_interval_preimages
from fatebridge.utils.civil_time import (
    NominalClockLabel,
    ZonedCalendar,
    gregorian_ordinal,
    utc_calendar,
)
from fatebridge.utils.timezones import (
    is_unspecified_local_time,
    parse_timezone_name,
    validate_local_clock,
)


def format_period_layer_summary(
    info: Mapping[str, object],
    detailed: Mapping[str, object],
    *extra_keys: str,
) -> dict[str, object]:
    """Serialize a flow-layer summary (liuyue/liuri/liushi) with optional layer-specific keys."""
    shishen = detailed["shishen_analysis"]
    assert isinstance(shishen, Mapping)
    summary: dict[str, object] = {
        "pillar": info["pillar"],
        "stem": info["stem"],
        "branch": info["branch"],
        "element": info["element"],
        "nayin": info["nayin"],
    }
    for key in extra_keys:
        summary[key] = info[key]
    summary["stem_ten_god"] = shishen["stem_relation"]
    summary["hidden_stems"] = shishen["hidden_stems"]
    summary["natal_relations"] = detailed["natal_relations"]
    summary["shensha"] = detailed["shensha"]
    return summary


def _build_analysis_calendar_context(
    analysis_date: datetime, timezone_name: str
) -> dict[str, object]:
    ctx = build_calendar_context(analysis_date, timezone_name=timezone_name)
    apply_civil_utc8_lunar_calendar(
        ctx, civil_datetime=analysis_date, timezone_name=timezone_name
    )
    return ctx


def _resolve_unknown_hour_coverage(
    birth_context: BirthComputationContext,
    person: PersonInfo,
    omitted_components: list[str],
    *,
    ensure_omitted: tuple[str, ...] = (),
) -> dict[str, object]:
    normalized = birth_context.normalized_birth_time
    coverage: dict[str, object] = dict(
        birth_context.coverage
        or build_unknown_hour_coverage(
            normalized.input_datetime.date(),
            normalized.timezone,
            mode="three_pillars_hour_unknown",
            omitted_components=omitted_components,
            zi_hour_policy=birth_context.zi_hour_policy,
            longitude=normalized.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(normalized.solar_time_strategy or "apparent"),
        )
    )
    if ensure_omitted:
        raw_omitted = coverage.get("omitted_components")
        omitted = list(raw_omitted) if isinstance(raw_omitted, list) else []
        for name in ensure_omitted:
            if name not in omitted:
                omitted.append(name)
        coverage["omitted_components"] = omitted
    return coverage


def _append_sensitive_unavailable(
    unavailable: list[str], sensitive_pillars: list[str] | None
) -> None:
    if not sensitive_pillars:
        return
    for pos in sensitive_pillars:
        key = f"{pos}_pillar"
        if key not in unavailable:
            unavailable.append(key)
    for extra in ("element_distribution", "element_effects"):
        if extra not in unavailable:
            unavailable.append(extra)


def _attach_period_unknown_hour_fields(
    result: dict[str, object],
    birth_context: BirthComputationContext,
    person: PersonInfo,
    *,
    base_unavailable: list[str],
    stem_ten_god: object,
    stem_ten_god_field: str,
    sensitive_pillars: list[str] | None,
    omitted_components: list[str],
    ensure_omitted: tuple[str, ...] = (),
) -> None:
    result["coverage"] = _resolve_unknown_hour_coverage(
        birth_context,
        person,
        omitted_components,
        ensure_omitted=ensure_omitted,
    )
    unavailable = list(base_unavailable)
    if stem_ten_god is None and stem_ten_god_field not in unavailable:
        unavailable.append(stem_ten_god_field)
    _append_sensitive_unavailable(unavailable, sensitive_pillars)
    result["unavailable_fields"] = unavailable


def _inclusive_civil_periods(
    start: datetime,
    end: datetime,
    unit: Literal["year", "day", "hour"],
    *,
    daily_policy: ZiHourPolicy | None = None,
) -> Iterator[tuple[datetime, datetime]]:
    zone = start.tzinfo
    assert zone is not None
    cursor, last = utc_calendar(start), utc_calendar(end)
    hourly = unit == "hour"
    span = timedelta(hours=1) if hourly else timedelta(days=1)
    day_start = LATE_ZI_HOUR if daily_policy == "day_rollover_at_23" else 0
    while cursor <= last:
        local = ZonedCalendar(cursor, zone).require_datetime()
        validate_local_clock(local, allow_ambiguous=True, clock_label="时间窗口")
        if unit == "year":
            wall = NominalClockLabel(gregorian_ordinal(local.year, 1, 1), 0)
            following = NominalClockLabel(gregorian_ordinal(local.year + 1, 1, 1), 0)
        else:
            hour = local.hour if hourly else day_start
            wall = NominalClockLabel.from_local_datetime(
                local.replace(hour=hour, minute=0, second=0, microsecond=0)
            )
            if hour > local.hour:
                wall = wall.shifted(-span)
            following = wall.shifted(span)
        intervals = local_interval_preimages(
            wall, following, zone, required_offset=local.utcoffset() if hourly else None
        )
        lo, hi = next((a, b) for a, b in intervals if a <= cursor < b)
        yield (
            ZonedCalendar(lo, zone).require_datetime(),
            ZonedCalendar(hi.shifted(-timedelta.resolution), zone).require_datetime(),
        )
        cursor = hi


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


def _term_boundary(term: SolarTerm, *, inclusive_end: bool = False) -> datetime:
    _, first_at_or_after = term.point.nominal_calendar_bracket()
    stamp = (
        first_at_or_after.shifted(-timedelta.resolution)
        if inclusive_end
        else first_at_or_after
    )
    local = ZonedCalendar(stamp, term.calendar.zone).require_datetime()
    return local.astimezone(timezone.utc) if is_unspecified_local_time(local) else local


def _monthly_timeline_entry(
    order: int,
    win_start: datetime,
    win_end: datetime,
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
        "start": win_start.isoformat(),
        "end": win_end.isoformat(),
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
    liuri_result: dict[str, Any],
    *,
    sensitive: bool = False,
) -> dict[str, Any]:
    liuri_info = liuri_result["liuri_info"]
    effective_date = date.fromisoformat(liuri_info["effective_date"])
    detailed = liuri_result["detailed_analysis"]
    element_effects = liuri_result["element_effects"]
    return {
        "order": order,
        "start": day_start.isoformat(),
        "end": day_end.isoformat(),
        "date": effective_date.isoformat(),
        "pillar": liuri_info["pillar"],
        "stem": liuri_info["stem"],
        "branch": liuri_info["branch"],
        "element": liuri_info["element"],
        "nayin": liuri_info["nayin"],
        "weekday": WEEKDAY_NAMES[effective_date.weekday()],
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


def _year_periods(
    start: datetime,
    end: datetime,
    year_boundary_policy: YearBoundaryPolicy,
    timezone_name: str,
) -> Iterator[tuple[int, datetime, datetime]]:
    if year_boundary_policy == "gregorian":
        for first, last in _inclusive_civil_periods(start, end, "year"):
            yield first.year, first, last
        return
    first_year = get_bazi_year(start, timezone_name)
    last_year = get_bazi_year(end, timezone_name)
    for year in range(first_year, last_year + 1):
        current, following = solar_year_terms(year, timezone_name)
        yield year, _term_boundary(current), _term_boundary(
            following, inclusive_end=True
        )


def _build_yearly_timeline(
    birth_context: BirthComputationContext,
    window_start: str | None,
    window_end: str | None,
    *,
    timezone_name: str,
    year_boundary_policy: YearBoundaryPolicy,
    sensitive_pillars: list[str] | None,
    candidate_pillars: tuple[dict[str, tuple[str, str]], ...] | None,
) -> list[dict[str, object]]:
    ws_local, we_local = resolve_local_window_bounds(
        window_start,
        window_end,
        timezone_name,
        default_span=timedelta(days=3652),
        policy=LiunianAnalysisRequest.window_policy,
    )
    yearly_timeline: list[dict[str, object]] = []
    for yr, win_start, win_end in _year_periods(
        ws_local, we_local, year_boundary_policy, timezone_name
    ):
        yr_result = BaziTimingEffectsAnalysis.analyze_liunian_effects(
            birth_context.birth_pillars,
            yr,
            original_element_counts=birth_context.original_element_counts,
            timezone_name=timezone_name,
            year_boundary_policy=year_boundary_policy,
            boundary_sensitive_pillars=sensitive_pillars,
            candidate_pillars=candidate_pillars,
        )
        yearly_timeline.append(
            _yearly_timeline_entry(
                len(yearly_timeline) + 1,
                win_start,
                win_end,
                yr_result,
                sensitive=bool(sensitive_pillars),
            )
        )
    return yearly_timeline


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
    timezone_name = birth_context.normalized_birth_time.timezone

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
    year_only = resolution.reference["provided_fields"] == ["analysis_year"]

    liunian_result = BaziTimingEffectsAnalysis.analyze_liunian_effects(
        birth_context.birth_pillars,
        analysis_date.year,
        original_element_counts=birth_context.original_element_counts,
        moment=None if year_only else analysis_date,
        timezone_name=timezone_name,
        year_boundary_policy=year_boundary_policy,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )
    liunian_info = liunian_result["liunian_info"]
    unknown_hour = person.birth_time_unknown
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
            None
            if sensitive_pillars
            else serialize_element_effects(liunian_result["element_effects"])
        ),
        "analysis_context": resolution.reference,
    }
    if unknown_hour:
        _attach_period_unknown_hour_fields(
            result,
            birth_context,
            person,
            base_unavailable=["hour_pillar", "hour_pillar_interactions"],
            stem_ten_god=liunian_info.get("stem_ten_god"),
            stem_ten_god_field="liunian.stem_ten_god",
            sensitive_pillars=sensitive_pillars,
            omitted_components=[
                "hour_pillar",
                "hour_pillar_interactions",
                "dayun_exact_onset_hour",
            ],
            ensure_omitted=("hour_pillar_interactions",),
        )
    if window_start is not None or window_end is not None:
        result["yearly_timeline"] = _build_yearly_timeline(
            birth_context,
            window_start,
            window_end,
            timezone_name=timezone_name,
            year_boundary_policy=year_boundary_policy,
            sensitive_pillars=sensitive_pillars,
            candidate_pillars=candidate_pillars,
        )
    return result


def _detect_intra_month_transitions(
    birth_context: BirthComputationContext,
    step_dt: datetime,
    end_sample: datetime,
    *,
    timezone_name: str,
    year_boundary_policy: YearBoundaryPolicy,
    precomputed_dayun: tuple[DayunStartResolution, DayunTimeline] | None,
    step_dy_state: tuple[
        tuple[str, str] | None, Literal["dayun", "xiaoyun"], str | None
    ],
    start_liunian_info: Mapping[str, object],
) -> list[dict[str, object]]:
    step_dy, step_dy_layer, step_dy_status = step_dy_state
    transitions: list[dict[str, object]] = []
    end_dy, end_dy_layer, end_dy_status = _resolve_active_dayun_context(
        birth_context, end_sample, precomputed_dayun=precomputed_dayun
    )
    if step_dy_state != (end_dy, end_dy_layer, end_dy_status):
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
    return transitions


def _build_monthly_timeline(
    birth_context: BirthComputationContext,
    window_start: str | None,
    window_end: str | None,
    *,
    timezone_name: str,
    year_boundary_policy: YearBoundaryPolicy,
    sensitive_pillars: list[str] | None,
    candidate_pillars: tuple[dict[str, tuple[str, str]], ...] | None,
    precomputed_dayun: tuple[DayunStartResolution, DayunTimeline] | None,
) -> list[dict[str, object]]:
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
    monthly_timeline: list[dict[str, object]] = []
    order = 1
    while cursor_dt is not None:
        cur_start, cur_next, _, _ = get_bazi_month_boundaries(cursor_dt, timezone_name)
        win_s = _term_boundary(cur_start)
        win_e = _term_boundary(cur_next)
        if win_s.astimezone(timezone.utc) > we_utc:
            break
        if overlaps_window(win_s, win_e, ws_utc, we_utc, end_exclusive=True):
            step_liuyue_info = TimingAnalysis.calculate_liuyue(
                cursor_dt.year,
                cursor_dt.month,
                target_day=cursor_dt.day,
                timezone_name=timezone_name,
                target_date=cursor_dt,
            )
            step_liunian = BaziTimingEffectsAnalysis.analyze_liunian_effects(
                birth_context.birth_pillars,
                cursor_dt.year,
                original_element_counts=birth_context.original_element_counts,
                moment=cursor_dt,
                timezone_name=timezone_name,
                year_boundary_policy=year_boundary_policy,
                boundary_sensitive_pillars=sensitive_pillars,
                candidate_pillars=candidate_pillars,
            )
            step_dy_state = _resolve_active_dayun_context(
                birth_context, cursor_dt, precomputed_dayun=precomputed_dayun
            )
            step_dy, step_dy_layer, step_dy_status = step_dy_state
            step_result = BaziTimingEffectsAnalysis.analyze_liuyue_comprehensive(
                birth_context.birth_pillars,
                cursor_dt.year,
                cursor_dt.month,
                include_liunian=True,
                target_day=cursor_dt.day,
                timezone_name=timezone_name,
                target_date=cursor_dt,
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
                win_s,
                win_e,
                cursor_dt,
                step_result,
                step_liunian["liunian_info"],
                sensitive=bool(sensitive_pillars),
            )
            end_sample = (
                cur_next.moment.astimezone(timezone.utc) - timedelta(minutes=1)
            ).astimezone(zone)
            if end_sample > cursor_dt:
                transitions = _detect_intra_month_transitions(
                    birth_context,
                    cursor_dt,
                    end_sample,
                    timezone_name=timezone_name,
                    year_boundary_policy=year_boundary_policy,
                    precomputed_dayun=precomputed_dayun,
                    step_dy_state=step_dy_state,
                    start_liunian_info=step_liunian["liunian_info"],
                )
                if transitions:
                    entry["intra_month_transitions"] = transitions
            monthly_timeline.append(entry)
            order += 1
        cursor_dt = TimingAnalysis._next_supported_analysis_anchor(
            cur_next, timezone_name
        )
    return monthly_timeline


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
    analysis_calendar_context = _build_analysis_calendar_context(
        analysis_date, timezone_name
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
    if birth_context.person.gender is not None and canonical_gender(
        birth_context.person.gender
    ) in {"male", "female"}:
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

    unknown_hour = person.birth_time_unknown
    unavailable_liuyue: list[str] = []
    if unknown_hour:
        unavailable_liuyue.extend(["hour_pillar", "xiaoyun", "dayun_exact_onset_hour"])
    if (
        dayun_status == "unavailable_missing_gender"
        and "dayun" not in unavailable_liuyue
    ):
        unavailable_liuyue.append("dayun")
    if detailed_analysis["shishen_analysis"]["stem_relation"] is None:
        unavailable_liuyue.append("liuyue.stem_ten_god")
    _append_sensitive_unavailable(unavailable_liuyue, sensitive_pillars)

    liuyue_summary = format_period_layer_summary(liuyue_info, detailed_analysis)
    liuyue_summary["solar_term_window"] = liuyue_info["solar_term_window"]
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
        "liuyue": liuyue_summary,
        "element_effects": (
            None
            if sensitive_pillars
            else serialize_element_effects(liuyue_analysis["element_effects"])
        ),
        "combined_effects": liuyue_result.get("combination_effects", {}),
        "liunian": liunian_analysis["liunian_info"],
        "analysis_context": resolution.reference,
    }
    if unavailable_liuyue:
        result["unavailable_fields"] = unavailable_liuyue
    if unknown_hour:
        result["coverage"] = _resolve_unknown_hour_coverage(
            birth_context,
            person,
            ["hour_pillar", "xiaoyun", "dayun_exact_onset_hour"],
        )

    if window_start is not None or window_end is not None:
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
        result["monthly_timeline"] = _build_monthly_timeline(
            birth_context,
            window_start,
            window_end,
            timezone_name=timezone_name,
            year_boundary_policy=year_boundary_policy,
            sensitive_pillars=sensitive_pillars,
            candidate_pillars=candidate_pillars,
            precomputed_dayun=precomputed_dayun,
        )
    return result


def _build_daily_timeline(
    birth_context: BirthComputationContext,
    window_start: str | None,
    window_end: str | None,
    *,
    timezone_name: str,
    zi_hour_policy: ZiHourPolicy,
    sensitive_pillars: list[str] | None,
    candidate_pillars: tuple[dict[str, tuple[str, str]], ...] | None,
    include_ten_god_status: bool,
) -> list[dict[str, object]]:
    ws_local, we_local = resolve_local_window_bounds(
        window_start,
        window_end,
        timezone_name,
        default_span=timedelta(days=6),
        policy=LiuriAnalysisRequest.window_policy,
    )
    daily_timeline: list[dict[str, object]] = []
    for day_start, day_end in _inclusive_civil_periods(
        ws_local, we_local, "day", daily_policy=zi_hour_policy
    ):
        step_res = BaziTimingEffectsAnalysis.analyze_liuri_effects(
            birth_context.birth_pillars,
            day_end,
            timezone_name=timezone_name,
            original_element_counts=birth_context.original_element_counts,
            zi_hour_policy=zi_hour_policy,
            boundary_sensitive_pillars=sensitive_pillars,
            candidate_pillars=candidate_pillars,
        )
        entry = _daily_timeline_entry(
            len(daily_timeline) + 1,
            day_start,
            day_end,
            step_res,
            sensitive=bool(sensitive_pillars),
        )
        if include_ten_god_status:
            shishen = step_res["detailed_analysis"]["shishen_analysis"]
            if "ten_god_status" in shishen:
                entry["ten_god_status"] = shishen["ten_god_status"]
        daily_timeline.append(entry)
    return daily_timeline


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
    timezone_name = birth_context.normalized_birth_time.timezone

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
    analysis_calendar_context = _build_analysis_calendar_context(
        analysis_date, timezone_name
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
    shishen = detailed["shishen_analysis"]
    unknown_hour = person.birth_time_unknown
    liuri_payload = format_period_layer_summary(
        liuri_info,
        detailed,
        "weekday",
        "zi_hour_policy",
        "late_zi_rollover_applied",
    )
    if unknown_hour:
        for key in ("status", "boundary_sensitive_pillars"):
            if key in detailed:
                liuri_payload[key] = detailed[key]
        for key in ("ten_god_status", "ten_god_candidates"):
            if key in shishen:
                liuri_payload[key] = shishen[key]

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
        "liuri": liuri_payload,
        "element_effects": (
            None
            if sensitive_pillars
            else serialize_element_effects(liuri_result["element_effects"])
        ),
        "analysis_context": resolution.reference,
    }
    if unknown_hour:
        _attach_period_unknown_hour_fields(
            result,
            birth_context,
            person,
            base_unavailable=["hour_pillar", "hour_pillar_interactions"],
            stem_ten_god=shishen["stem_relation"],
            stem_ten_god_field="liuri.stem_ten_god",
            sensitive_pillars=sensitive_pillars,
            omitted_components=[
                "hour_pillar",
                "hour_pillar_interactions",
                "dayun_exact_onset_hour",
            ],
            ensure_omitted=("hour_pillar_interactions",),
        )
    if window_start is not None or window_end is not None:
        result["daily_timeline"] = _build_daily_timeline(
            birth_context,
            window_start,
            window_end,
            timezone_name=timezone_name,
            zi_hour_policy=zi_hour_policy,
            sensitive_pillars=sensitive_pillars,
            candidate_pillars=candidate_pillars,
            include_ten_god_status=unknown_hour,
        )
    return result


def _build_hourly_timeline(
    birth_context: BirthComputationContext,
    window_start: str | None,
    window_end: str | None,
    *,
    timezone_name: str,
    zi_hour_policy: ZiHourPolicy,
    sensitive_pillars: list[str] | None,
) -> list[dict[str, object]]:
    ws_local, we_local = resolve_local_window_bounds(
        window_start,
        window_end,
        timezone_name,
        default_span=timedelta(hours=24),
        policy=LiushiAnalysisRequest.window_policy,
    )
    hourly_timeline: list[dict[str, object]] = []
    for slot_start_local, slot_end_local in _inclusive_civil_periods(
        ws_local, we_local, "hour"
    ):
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
    return hourly_timeline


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
    timezone_name = birth_context.normalized_birth_time.timezone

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
    analysis_calendar_context = _build_analysis_calendar_context(
        analysis_date, timezone_name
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
        "liushi": format_period_layer_summary(
            liushi_info, detailed_analysis, "hour", "shichen"
        ),
        "element_effects": (
            None
            if sensitive_pillars
            else serialize_element_effects(liushi_result["element_effects"])
        ),
        "analysis_context": resolution.reference,
    }
    if person.birth_time_unknown:
        result["status"] = "partial"
        _attach_period_unknown_hour_fields(
            result,
            birth_context,
            person,
            base_unavailable=["birth_hour_pillar"],
            stem_ten_god=detailed_analysis["shishen_analysis"]["stem_relation"],
            stem_ten_god_field="liushi.stem_ten_god",
            sensitive_pillars=sensitive_pillars,
            omitted_components=["hour_pillar"],
        )
    if window_start is not None or window_end is not None:
        result["hourly_timeline"] = _build_hourly_timeline(
            birth_context,
            window_start,
            window_end,
            timezone_name=timezone_name,
            zi_hour_policy=zi_hour_policy,
            sensitive_pillars=sensitive_pillars,
        )
    return result
