"""Compute BaZi time pillars, Dayun/小运, and timing interactions."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal, cast

from dateutil.tz import resolve_imaginary

from fatebridge.analysis.bazi_timing_effects import BaziTimingEffectsAnalysis
from fatebridge.core.almanac import (
    BAZI_MONTH_START_TERMS,
    build_calendar_context,
    get_jieqi_year_grid,
    get_solar_terms_for_year,
    localize_datetime,
)
from fatebridge.core.bazi.calendar import BaZiCalendar
from fatebridge.core.bazi.policies import (
    ChangshengSchool,
    DutyProfile,
    YearBoundaryPolicy,
    ZiHourPolicy,
)
from fatebridge.core.bazi.timing import TimingAnalysis
from fatebridge.core.requests.bazi_timing import (
    DayunAnalysisRequest,
    LiunianAnalysisRequest,
    LiuriAnalysisRequest,
)
from fatebridge.core.solar_time import calculate_solar_time_adjustment
from fatebridge.core.time_window import TimeWindow, filter_intervals, overlaps_window
from fatebridge.services._eastern_window import (
    apply_candidate_clock,
    candidate_clock_fields,
    eastern_window_utc_spans,
    resolve_eastern_birth_time_window,
    window_counts,
)
from fatebridge.services.birth_context import (
    _window_civil_probes,
    apply_civil_utc8_lunar_calendar,
    build_birth_computation_context,
    build_unknown_hour_coverage,
)
from fatebridge.services.timing_clock import (
    AnalysisClockReference,
    age_only_reference,
    resolve_analysis_moment,
)
from fatebridge.services.timing_periods import (
    _daily_timeline_entry,
    _yearly_timeline_entry,
)
from fatebridge.services.timing_periods import (
    calculate_liunian_analysis as _base_liunian_analysis,
)
from fatebridge.services.timing_periods import (
    calculate_liuri_analysis as _base_liuri_analysis,
)
from fatebridge.services.timing_periods import (
    calculate_liushi_analysis,
    calculate_liuyue_analysis,
    day_bounds,
)
from fatebridge.services.timing_state import (
    build_bazi_person_info,
    build_current_timing_state,
    calculate_analysis_age,
    enrich_jieqi_timeline,
    format_dayun_section,
    resolve_local_window_bounds,
    serialize_element_effects,
    window_dayun_probes,
)
from fatebridge.services.timing_uncertainty import (
    DayunBoundaryRange,
    analyze_birth_time_range,
)
from fatebridge.utils.birth_input import PersonInfo, canonical_gender
from fatebridge.utils.civil_clock import local_interval_preimages
from fatebridge.utils.civil_time import (
    datetime_fromisoformat_preserving_offset as parse_iso_datetime,
)
from fatebridge.utils.civil_time import utc_ordering_key
from fatebridge.utils.data import get_shishen
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.formatting import create_pillar_dict
from fatebridge.utils.timezones import parse_timezone_name

__all__ = [
    "calculate_bazi_timing_unified",
    "calculate_comprehensive_timing",
    "calculate_dayun_analysis",
    "calculate_jieqi_timeline_analysis",
    "calculate_liunian_analysis",
    "calculate_liuri_analysis",
    "calculate_liushi_analysis",
    "calculate_liuyue_analysis",
]


def _collect_dayun_boundary_ranges_for_instants(
    person: PersonInfo,
    *,
    instants: list[datetime],
    timezone_name: str,
    zi_hour_policy: ZiHourPolicy,
    longitude: float | None,
    solar_time_strategy: str,
) -> tuple[
    list[DayunBoundaryRange],
    list[str],
    set[Literal["forward", "backward"]],
    bool,
    list[str],
]:
    deduped: dict[datetime, datetime] = {}
    for dt in instants:
        deduped.setdefault(dt.astimezone(timezone.utc), dt)
    ordered_samples = [deduped[k] for k in sorted(deduped)]
    starts: dict[tuple[Literal["forward", "backward"], int, str], list[datetime]] = {}
    ends: dict[tuple[Literal["forward", "backward"], int, str], list[datetime]] = {}
    directions: set[Literal["forward", "backward"]] = set()
    timeline_sigs: set[tuple[str, tuple[tuple[int, str], ...]]] = set()

    for sample_dt in ordered_samples:
        if bool(person.use_true_solar_time) and longitude is not None:
            adj = calculate_solar_time_adjustment(
                sample_dt, timezone_name, longitude, strategy=solar_time_strategy
            )
            solar_naive = sample_dt.replace(tzinfo=None) + timedelta(
                minutes=adj["total_correction_minutes"]
            )
            pillars = BaZiCalendar.get_four_pillars(
                solar_naive,
                timezone_name=timezone_name,
                civil_datetime=sample_dt,
                zi_hour_policy=zi_hour_policy,
            )
        else:
            pillars = BaZiCalendar.get_four_pillars(
                sample_dt,
                timezone_name=timezone_name,
                civil_datetime=sample_dt,
                zi_hour_policy=zi_hour_policy,
            )
        res = TimingAnalysis.resolve_dayun_start(
            sample_dt, person.gender, timezone_name
        )
        tl = TimingAnalysis.build_dayun_timeline(
            res, person.gender, pillars["month"], timezone_name
        )
        direction: Literal["forward", "backward"] = (
            "forward" if res.forward_direction else "backward"
        )
        directions.add(direction)
        sig_periods: list[tuple[int, str]] = []
        for period in tl["periods"]:
            period_num = int(period["period"])
            pillar_str = str(period["pillar"])
            sig_periods.append((period_num, pillar_str))
            key = (direction, period_num, pillar_str)
            starts.setdefault(key, []).append(
                parse_iso_datetime(str(period["start"])).astimezone(timezone.utc)
            )
            ends.setdefault(key, []).append(
                parse_iso_datetime(str(period["end"])).astimezone(timezone.utc)
            )
        timeline_sigs.add((direction, tuple(sig_periods)))

    ranges: list[DayunBoundaryRange] = [
        {
            "direction": key[0],
            "period": key[1],
            "pillar": key[2],
            "earliest_start_at": localize_datetime(
                min(values, key=utc_ordering_key), timezone_name
            ).isoformat(),
            "latest_start_at": localize_datetime(
                max(values, key=utc_ordering_key), timezone_name
            ).isoformat(),
            "earliest_end_at": localize_datetime(
                min(ends[key], key=utc_ordering_key), timezone_name
            ).isoformat(),
            "latest_end_at": localize_datetime(
                max(ends[key], key=utc_ordering_key), timezone_name
            ).isoformat(),
        }
        for key, values in starts.items()
    ]
    return (
        ranges,
        [dt.isoformat() for dt in ordered_samples],
        directions,
        len(timeline_sigs) > 1,
        [str(r["earliest_start_at"]) for r in ranges if r["period"] == 1],
    )


def _window_shichen_timing_candidates(
    person: PersonInfo,
    win_cands: list[dict[str, object]],
    *,
    zi_hour_policy: ZiHourPolicy,
    changsheng_school: ChangshengSchool,
    duty_profile: DutyProfile,
) -> list[dict[str, object]]:
    gender_known = canonical_gender(person.gender) in {"male", "female"}
    out: list[dict[str, object]] = []
    for cand in win_cands:
        cand_person = apply_candidate_clock(
            person, cand, fallback_offset=person.birth_utc_offset
        )
        ctx = build_birth_computation_context(
            cand_person,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
        )
        pillars = create_pillar_dict(ctx.birth_pillars)
        nbt = ctx.normalized_birth_time
        dayun_direction: str | None = None
        first_dayun: str | None = None
        if gender_known:
            dayun_res = TimingAnalysis.resolve_dayun_start(
                nbt.input_datetime, person.gender, nbt.timezone
            )
            dayun_tl = TimingAnalysis.build_dayun_timeline(
                dayun_res,
                person.gender,
                ctx.birth_pillars["month"],
                nbt.timezone,
                periods=1,
            )
            dayun_direction = "forward" if dayun_res.forward_direction else "backward"
            first_dayun = str(dayun_tl["periods"][0]["pillar"])
        out.append(
            {
                **candidate_clock_fields(cand),
                "hour_pillar": pillars["hour"],
                "dayun_direction": dayun_direction,
                "first_dayun": first_dayun,
            }
        )
    return out


def calculate_bazi_timing_unified(
    person: PersonInfo,
    *,
    scope: str = "comprehensive",
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_age: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    birth_time_uncertainty_minutes: int | None = None,
    birth_time_window: list[str] | None = None,
    max_age_years: int | None = None,
    max_age_explicit: bool = False,
    year_boundary_policy: YearBoundaryPolicy = "lichun",
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
    _window_bounds: tuple[str, str] | None = None,
) -> dict[str, object]:
    """Dispatch unified bazi_timing calls across comprehensive, luck_cycles, yearly, monthly, daily, and hourly scopes."""
    if birth_time_window is not None:
        start_hm, end_hm = birth_time_window[0], birth_time_window[1]
        win_res = resolve_eastern_birth_time_window(
            person,
            birth_time_window,
            birth_utc_offset=person.birth_utc_offset,
            preserve_civil_offset=True,
        )
        win_cands = win_res.candidates
        if win_res.is_single_invariant:
            cand = win_cands[0]
            resolved_person = apply_candidate_clock(
                person, cand, fallback_offset=person.birth_utc_offset
            )
            res = calculate_bazi_timing_unified(
                resolved_person,
                scope=scope,
                analysis_year=analysis_year,
                analysis_month=analysis_month,
                analysis_age=analysis_age,
                analysis_day=analysis_day,
                analysis_hour=analysis_hour,
                analysis_minute=analysis_minute,
                window_start=window_start,
                window_end=window_end,
                birth_time_uncertainty_minutes=birth_time_uncertainty_minutes,
                max_age_years=max_age_years,
                max_age_explicit=max_age_explicit,
                year_boundary_policy=year_boundary_policy,
                zi_hour_policy=zi_hour_policy,
                changsheng_school=changsheng_school,
                duty_profile=duty_profile,
                _window_bounds=(
                    (start_hm, end_hm)
                    if scope == "monthly" and start_hm != end_hm
                    else None
                ),
            )
            win_info: dict[str, object] = {
                "window": [start_hm, end_hm],
                "shichen_count": 1,
                "resolved_shichen": cand["shichen"],
                "slot_id": cand["slot_id"],
                "time_range": cand["time_range"],
            }
            if (
                scope in {"comprehensive", "luck_cycles", "monthly"}
                and start_hm != end_hm
                and canonical_gender(person.gender) in {"male", "female"}
            ):
                bctx = build_birth_computation_context(
                    resolved_person,
                    zi_hour_policy=zi_hour_policy,
                    changsheng_school=changsheng_school,
                    duty_profile=duty_profile,
                    window_bounds=(start_hm, end_hm),
                )
                nbt = bctx.normalized_birth_time
                b_date = nbt.input_datetime.date()
                ep_dts = window_dayun_probes(bctx) or []
                boundary_ranges, sampled_instants, sampled_dirs, timeline_varies, _ = (
                    _collect_dayun_boundary_ranges_for_instants(
                        resolved_person,
                        instants=ep_dts,
                        timezone_name=nbt.timezone,
                        zi_hour_policy=zi_hour_policy,
                        longitude=nbt.longitude,
                        solar_time_strategy=nbt.solar_time_strategy or "apparent",
                    )
                )
                p1_ranges = [r for r in boundary_ranges if r["period"] == 1]
                onset_interval: dict[str, str] | None = None
                if p1_ranges:
                    onset_interval = {
                        "earliest_start_at": min(
                            (
                                parse_iso_datetime(r["earliest_start_at"])
                                for r in p1_ranges
                            ),
                            key=utc_ordering_key,
                        ).isoformat(),
                        "latest_start_at": max(
                            (
                                parse_iso_datetime(r["latest_start_at"])
                                for r in p1_ranges
                            ),
                            key=utc_ordering_key,
                        ).isoformat(),
                    }
                unavail_win = [
                    "dayun_exact_onset_hour",
                    "dayun.start",
                    "dayun.end",
                    "dayun.child_limit",
                    "dayun.start_age_precise",
                ]
                if len(sampled_dirs) > 1:
                    unavail_win.append("dayun.direction")

                if scope in {"comprehensive", "luck_cycles"}:
                    eval_moment: datetime | None = None
                    eval_age: int
                    if analysis_age is None:
                        eval_res = resolve_analysis_moment(
                            (
                                "dayun_analysis"
                                if scope == "luck_cycles"
                                else "timing_analysis"
                            ),
                            nbt.timezone,
                            analysis_year=analysis_year,
                            analysis_month=analysis_month,
                            analysis_day=analysis_day,
                            analysis_hour=analysis_hour,
                            analysis_minute=analysis_minute,
                            year_boundary_policy=year_boundary_policy,
                        )
                        eval_moment = eval_res.moment
                        eval_age = calculate_analysis_age(
                            nbt.input_datetime, eval_moment
                        )
                    else:
                        eval_age = analysis_age
                    win_dayun_res = BaziTimingEffectsAnalysis.analyze_dayun_effects(
                        bctx.birth_pillars,
                        nbt.input_datetime,
                        resolved_person.gender,
                        eval_age,
                        timezone_name=nbt.timezone,
                        original_element_counts=bctx.original_element_counts,
                        analysis_moment=eval_moment,
                        boundary_sensitive_pillars=None,
                        candidate_pillars=None,
                        probe_instants=ep_dts,
                        use_true_solar_time=bool(resolved_person.use_true_solar_time),
                        longitude=nbt.longitude,
                        solar_time_strategy=nbt.solar_time_strategy or "apparent",
                        zi_hour_policy=zi_hour_policy,
                    )
                    dayun_d = format_dayun_section(
                        win_dayun_res,
                        include_element_effects=False,
                        include_timing_context=True,
                        include_first_start_at=False,
                    )
                    dayun_d["onset_interval"] = onset_interval
                    if dayun_d.get("status") == "dayun_boundary_uncertain":
                        dayun_d["onset_window"] = onset_interval
                        dayun_d["current_dayun"] = None
                    dayun_d["start"] = None
                    dayun_d["end"] = None
                    dayun_d["start_age_precise"] = None
                    dayun_d["start_age_unrounded"] = None
                    dayun_d["child_limit"] = None
                    dayun_d["dayun_age"] = None
                    dayun_d["years_in_period"] = None
                    dayun_d.pop("first_start_at", None)
                    if isinstance(dayun_d.get("first_dayun"), dict):
                        fd = dict(dayun_d["first_dayun"])
                        fd["start"] = None
                        fd["end"] = None
                        fd["age_range"] = None
                        dayun_d["first_dayun"] = fd
                    if len(sampled_dirs) > 1:
                        dayun_d["direction"] = None
                    if dayun_d.get("current_dayun") is None:
                        unavail_win.append("dayun.current_dayun")
                    dayun_d["timing_context"] = {
                        "selection_basis": (
                            win_dayun_res.get("timing_context") or {}
                        ).get("selection_basis"),
                        "birth_time_unknown": False,
                        "onset_interval": onset_interval,
                        "sampled_instants": sampled_instants,
                    }
                    res["dayun"] = dayun_d
                    if scope == "luck_cycles":
                        res["dayun_boundary_ranges"] = boundary_ranges
                        if timeline_varies:
                            res.pop("dayun_timeline", None)
                            unavail_win.append("dayun_timeline")
                        elif isinstance(res.get("dayun_timeline"), list):
                            for item in cast(list[object], res["dayun_timeline"]):
                                if isinstance(item, dict):
                                    item["start"] = None
                                    item["end"] = None
                                    item["age_range"] = None
                if isinstance(res.get("person_info"), dict):
                    pinfo = dict(cast(dict[str, object], res["person_info"]))
                    pinfo["birth_datetime"] = (
                        f"{b_date.year:04d}年{b_date.month:02d}月{b_date.day:02d}日 ({start_hm}-{end_hm})"
                    )
                    res["person_info"] = pinfo
                res["status"] = "partial"
                res["unavailable_fields"] = unavail_win
                res["coverage"] = {
                    "mode": "birth_time_window",
                    "window": [start_hm, end_hm],
                    "shichen_count": 1,
                    "resolved_shichen": cand["shichen"],
                }
            else:
                if res.get("status") != "partial":
                    res["status"] = "complete"
                res["coverage"] = {
                    "mode": "birth_time_window",
                    "window": [start_hm, end_hm],
                    "shichen_count": 1,
                }
            res["birth_time_window"] = win_info
            return res

        unknown_person = person.model_copy(
            update={
                "birth_hour": None,
                "birth_minute": 0,
                "birth_second": None,
                "birth_time_unknown": True,
            }
        )
        window_bounds_arg = (start_hm, end_hm)
        res = calculate_bazi_timing_unified(
            unknown_person,
            scope=scope,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_age=analysis_age,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            window_start=window_start,
            window_end=window_end,
            birth_time_uncertainty_minutes=birth_time_uncertainty_minutes,
            max_age_years=max_age_years,
            max_age_explicit=max_age_explicit,
            year_boundary_policy=year_boundary_policy,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
            _window_bounds=window_bounds_arg,
        )
        res["status"] = "partial"
        res["birth_time_window"] = {
            "window": [start_hm, end_hm],
            **window_counts(win_cands),
        }
        cov = dict(cast(dict[str, object], res.get("coverage") or {}))
        cov["mode"] = "birth_time_window"
        cov["window"] = [start_hm, end_hm]
        cov.update(window_counts(win_cands))
        res["coverage"] = cov
        res["birth_time_window_candidates"] = _window_shichen_timing_candidates(
            person,
            win_cands,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
        )
        return res

    del max_age_explicit
    if scope == "comprehensive":
        return calculate_comprehensive_timing(
            person,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_age=analysis_age,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            birth_time_uncertainty_minutes=birth_time_uncertainty_minutes,
            year_boundary_policy=year_boundary_policy,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
            window_bounds=_window_bounds,
        )
    if scope == "luck_cycles":
        return calculate_dayun_analysis(
            person,
            analysis_age=analysis_age,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            birth_time_uncertainty_minutes=birth_time_uncertainty_minutes,
            max_age_years=max_age_years,
            window_start=window_start,
            window_end=window_end,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
            window_bounds=_window_bounds,
        )
    if scope == "yearly":
        return calculate_liunian_analysis(
            person,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            window_start=window_start,
            window_end=window_end,
            year_boundary_policy=year_boundary_policy,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
            window_bounds=_window_bounds,
        )
    if scope == "monthly":
        return calculate_liuyue_analysis(
            person,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            window_start=window_start,
            window_end=window_end,
            year_boundary_policy=year_boundary_policy,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
            window_bounds=_window_bounds,
        )
    if scope == "daily":
        return calculate_liuri_analysis(
            person,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            window_start=window_start,
            window_end=window_end,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
            window_bounds=_window_bounds,
        )
    if scope == "hourly":
        return calculate_liushi_analysis(
            person,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            window_start=window_start,
            window_end=window_end,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
            window_bounds=_window_bounds,
        )
    raise ValueError(f"Unsupported bazi_timing scope: {scope!r}")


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
    window_bounds: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """综合时运分析：大运（或起运前小运+童限）、流年、流月、流日、流时及完整干支交互。"""
    date_parts = (
        analysis_year,
        analysis_month,
        analysis_day,
        analysis_hour,
        analysis_minute,
    )
    if analysis_age is not None and any(part is not None for part in date_parts):
        raise ParameterError(
            "analysis_age年龄参考不能与analysis_*分析日期同时使用",
            [
                {
                    "path": "analysis_age",
                    "code": "mutually_exclusive",
                    "constraints": {
                        "conflicts_with": [
                            "analysis_year",
                            "analysis_month",
                            "analysis_day",
                            "analysis_hour",
                            "analysis_minute",
                        ]
                    },
                }
            ],
        )

    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
        window_bounds=window_bounds,
    )
    normalized_birth_time = birth_context.normalized_birth_time
    input_birth_datetime = normalized_birth_time.input_datetime

    resolution = resolve_analysis_moment(
        "timing_analysis",
        normalized_birth_time.timezone,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        year_boundary_policy=year_boundary_policy,
    )
    analysis_date = resolution.moment
    analysis_calendar_context = build_calendar_context(
        analysis_date,
        timezone_name=normalized_birth_time.timezone,
    )
    apply_civil_utc8_lunar_calendar(
        analysis_calendar_context,
        civil_datetime=analysis_date,
        timezone_name=normalized_birth_time.timezone,
    )
    liunian_year_only = (
        analysis_year is not None
        and analysis_month is None
        and analysis_day is None
        and analysis_hour is None
        and analysis_minute is None
        and analysis_age is None
    )
    timing_result = build_current_timing_state(
        birth_context,
        analysis_date=analysis_date,
        analysis_age=analysis_age,
        year_boundary_policy=year_boundary_policy,
        liunian_year_only=liunian_year_only,
    )

    analysis_calendar: dict[str, Any] = {
        "analysis_date_context": analysis_calendar_context,
    }

    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    result: dict[str, Any] = {
        "analysis_type": "bazi_timing",
        "person_info": build_bazi_person_info(birth_context),
        "four_pillars": create_pillar_dict(birth_context.birth_pillars),
        "element_distribution": birth_context.element_analysis["element_distribution"],
        "calendar_context": birth_context.birth_calendar_context,
        "analysis_calendar": analysis_calendar,
    }
    if unknown_hour:
        result["coverage"] = birth_context.coverage or build_unknown_hour_coverage(
            input_birth_datetime.date(),
            normalized_birth_time.timezone,
            mode="three_pillars_hour_unknown",
            omitted_components=[
                "hour_pillar",
                "xiaoyun",
                "dayun_exact_onset_hour",
            ],
            zi_hour_policy=birth_context.zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
        )

    dayun_analysis = timing_result["dayun_analysis"]
    missing_gender_dayun = dayun_analysis.get("status") == "unavailable_missing_gender"
    unavailable_fields: list[str] = []
    if unknown_hour:
        unavailable_fields.extend(["hour_pillar", "xiaoyun", "dayun_exact_onset_hour"])
        sens = (result.get("coverage") or {}).get("boundary_sensitive_pillars") or []
        if sens:
            for pos in sens:
                if pos in result["four_pillars"]:
                    result["four_pillars"][pos] = None
                if f"{pos}_pillar" not in unavailable_fields:
                    unavailable_fields.append(f"{pos}_pillar")
            result["element_distribution"] = None
            if "element_distribution" not in unavailable_fields:
                unavailable_fields.append("element_distribution")
    if missing_gender_dayun:
        for f in ("dayun", "xiaoyun"):
            if f not in unavailable_fields:
                unavailable_fields.append(f)
    sens_comp = (birth_context.coverage or {}).get("boundary_sensitive_pillars") or []
    dayun_section = format_dayun_section(
        dayun_analysis,
        include_element_effects=not bool(sens_comp),
        include_timing_context=True,
    )
    if unknown_hour and not missing_gender_dayun:
        (
            onset_interval,
            boundary_ranges,
            sampled_instants,
            sampled_dirs,
            timeline_varies,
            redacted_timing_ctx,
        ) = _redact_unknown_hour_dayun_section(
            person,
            dayun_section=dayun_section,
            dayun_result=dayun_analysis,
            birth_date_obj=normalized_birth_time.input_datetime.date(),
            timezone_name=normalized_birth_time.timezone,
            zi_hour_policy=zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
            window_bounds=window_bounds,
        )
        dayun_section["timing_context"] = redacted_timing_ctx
        result["dayun_boundary_ranges"] = boundary_ranges
        for uf in (
            "dayun.start",
            "dayun.end",
            "dayun.child_limit",
            "dayun.start_age_precise",
        ):
            if uf not in unavailable_fields:
                unavailable_fields.append(uf)
        if len(sampled_dirs) > 1 and "dayun.direction" not in unavailable_fields:
            unavailable_fields.append("dayun.direction")
        if (
            dayun_section.get("current_dayun") is None
            and "dayun.current_dayun" not in unavailable_fields
        ):
            unavailable_fields.append("dayun.current_dayun")
        if timeline_varies:
            dayun_section["current_dayun"] = None
            if "dayun_timeline" not in unavailable_fields:
                unavailable_fields.append("dayun_timeline")
    if unavailable_fields:
        result["status"] = "partial"
        result["unavailable_fields"] = unavailable_fields
    else:
        result["status"] = "complete"
    result["dayun"] = dayun_section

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

    result["combined_effects"] = (
        serialize_element_effects(timing_result["combined_effects"])
        if timing_result["combined_effects"] is not None
        else None
    )
    if (
        timing_result["combined_effects"] is None
        and "combined_effects" not in unavailable_fields
    ):
        unavailable_fields.append("combined_effects")
        result["status"] = "partial"
        result["unavailable_fields"] = unavailable_fields
    result["interaction_analysis"] = timing_result["interaction_analysis"]
    if birth_time_uncertainty_minutes is not None:
        result["birth_time_sensitivity"] = analyze_birth_time_range(
            person,
            birth_time_uncertainty_minutes,
            analysis_moment=analysis_date if analysis_age is None else None,
            analysis_age=analysis_age,
            zi_hour_policy=zi_hour_policy,
        )
    result["analysis_context"] = resolution.reference
    return result


def _unknown_hour_dayun_boundary_ranges(
    person: PersonInfo,
    *,
    birth_date_obj: date,
    timezone_name: str,
    zi_hour_policy: ZiHourPolicy,
    longitude: float | None,
    solar_time_strategy: str,
    window_bounds: tuple[str, str] | None = None,
) -> tuple[
    list[DayunBoundaryRange],
    list[str],
    set[Literal["forward", "backward"]],
    bool,
    list[str],
]:
    """Sample civil-day or window boundaries (and intra-span jie crossings) for Dayun bounds."""
    all_jie: list[datetime] = []
    for term in get_solar_terms_for_year(birth_date_obj.year, timezone_name):
        if not term.has_defined_local_clock:
            continue
        if term.moment.date() == birth_date_obj and term.name in BAZI_MONTH_START_TERMS:
            all_jie.append(term.moment)

    if window_bounds is not None:
        ordered_samples, _, _, _ = _window_civil_probes(
            birth_date_obj,
            timezone_name,
            window_bounds,
            zi_hour_policy=zi_hour_policy,
            longitude=longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=solar_time_strategy,
            jie_moments=all_jie,
        )
        return _collect_dayun_boundary_ranges_for_instants(
            person,
            instants=ordered_samples,
            timezone_name=timezone_name,
            zi_hour_policy=zi_hour_policy,
            longitude=longitude,
            solar_time_strategy=solar_time_strategy,
        )

    tzinfo = parse_timezone_name(timezone_name)
    day_start_naive = datetime(
        birth_date_obj.year, birth_date_obj.month, birth_date_obj.day, 0, 0, 0
    )
    preimages = local_interval_preimages(
        day_start_naive, day_start_naive + timedelta(days=1), tzinfo
    )
    sample_candidates: list[datetime] = []
    for utc_start, utc_end in preimages:
        s_dt = utc_start.as_datetime()
        e_dt = utc_end.as_datetime()
        assert s_dt is not None and e_dt is not None
        sample_candidates.append(s_dt.astimezone(tzinfo))
        sample_candidates.append((e_dt - timedelta(minutes=1)).astimezone(tzinfo))
        sample_candidates.append((e_dt - timedelta(seconds=1)).astimezone(tzinfo))

    for hour, minute, second in ((22, 59, 59), (23, 0, 0)):
        resolved = resolve_imaginary(
            localize_datetime(
                datetime(
                    birth_date_obj.year,
                    birth_date_obj.month,
                    birth_date_obj.day,
                    hour,
                    minute,
                    second,
                ),
                timezone_name,
            )
        )
        assert isinstance(resolved, datetime)
        sample_candidates.append(resolved)

    for jm in all_jie:
        before = jm - timedelta(seconds=1)
        if before.date() == birth_date_obj:
            sample_candidates.append(before)
        sample_candidates.append(jm)
        after = jm + timedelta(microseconds=1)
        if after.date() == birth_date_obj:
            sample_candidates.append(after)

    ordered_samples = sample_candidates
    return _collect_dayun_boundary_ranges_for_instants(
        person,
        instants=ordered_samples,
        timezone_name=timezone_name,
        zi_hour_policy=zi_hour_policy,
        longitude=longitude,
        solar_time_strategy=solar_time_strategy,
    )


def _redact_unknown_hour_dayun_section(
    person: PersonInfo,
    *,
    dayun_section: dict[str, Any],
    dayun_result: dict[str, Any],
    birth_date_obj: date,
    timezone_name: str,
    zi_hour_policy: ZiHourPolicy,
    longitude: float | None,
    solar_time_strategy: str,
    window_bounds: tuple[str, str] | None = None,
) -> tuple[
    dict[str, str] | None,
    list[DayunBoundaryRange],
    list[str],
    set[Literal["forward", "backward"]],
    bool,
    dict[str, Any],
]:
    """Redact guessed 12:00 Dayun onset timestamps/ages and attach honest onset intervals."""
    boundary_ranges, sampled_instants, sampled_dirs, timeline_varies, _ = (
        _unknown_hour_dayun_boundary_ranges(
            person,
            birth_date_obj=birth_date_obj,
            timezone_name=timezone_name,
            zi_hour_policy=zi_hour_policy,
            longitude=longitude,
            solar_time_strategy=solar_time_strategy,
            window_bounds=window_bounds,
        )
    )
    period1_ranges = [r for r in boundary_ranges if r["period"] == 1]
    onset_interval: dict[str, str] | None = None
    if period1_ranges:
        earliest_start = min(
            (parse_iso_datetime(r["earliest_start_at"]) for r in period1_ranges),
            key=utc_ordering_key,
        )
        latest_start = max(
            (parse_iso_datetime(r["latest_start_at"]) for r in period1_ranges),
            key=utc_ordering_key,
        )
        onset_interval = {
            "earliest_start_at": earliest_start.isoformat(),
            "latest_start_at": latest_start.isoformat(),
        }
        dayun_section["onset_interval"] = onset_interval
        if dayun_section.get("status") == "dayun_boundary_uncertain":
            dayun_section["onset_window"] = onset_interval

    dayun_section["start"] = None
    dayun_section["end"] = None
    dayun_section["start_age_precise"] = None
    dayun_section["start_age_unrounded"] = None
    dayun_section["child_limit"] = None
    dayun_section["dayun_age"] = None
    dayun_section["years_in_period"] = None
    dayun_section.pop("first_start_at", None)
    if len(sampled_dirs) > 1:
        dayun_section["direction"] = None

    redacted_timing_ctx: dict[str, object] = {
        "selection_basis": (dayun_result.get("timing_context") or {}).get(
            "selection_basis"
        ),
        "birth_time_unknown": True,
        "onset_interval": onset_interval,
        "sampled_instants": sampled_instants,
    }
    return (
        onset_interval,
        boundary_ranges,
        sampled_instants,
        sampled_dirs,
        timeline_varies,
        redacted_timing_ctx,
    )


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
    max_age_years: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    changsheng_school: ChangshengSchool = "fire_earth_same_palace",
    duty_profile: DutyProfile = "sanming",
    window_bounds: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """大运专项分析：包含起运童限(X年Y月Z日)、交运时刻与干支、十年一运及起运前小运。"""
    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    if unknown_hour and birth_time_uncertainty_minutes is not None:
        raise ParameterError(
            "birth_time_unknown=True 时不能同时指定 birth_time_uncertainty_minutes",
            [
                {
                    "path": "birth_time_uncertainty_minutes",
                    "code": "conflicting_uncertainty_with_unknown_birth_time",
                }
            ],
        )
    birth_context = build_birth_computation_context(
        person,
        zi_hour_policy=zi_hour_policy,
        changsheng_school=changsheng_school,
        duty_profile=duty_profile,
        window_bounds=window_bounds,
    )
    normalized_birth_time = birth_context.normalized_birth_time

    date_parts = (
        analysis_year,
        analysis_month,
        analysis_day,
        analysis_hour,
        analysis_minute,
    )
    if analysis_age is not None and any(part is not None for part in date_parts):
        raise ParameterError(
            "analysis_age年龄参考不能与analysis_*分析日期同时使用",
            [
                {
                    "path": "analysis_age",
                    "code": "mutually_exclusive",
                    "constraints": {
                        "conflicts_with": [
                            "analysis_year",
                            "analysis_month",
                            "analysis_day",
                            "analysis_hour",
                            "analysis_minute",
                        ]
                    },
                }
            ],
        )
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

    sensitive_pillars = (birth_context.coverage or {}).get("boundary_sensitive_pillars")
    candidate_pillars = birth_context.candidate_three_pillars or None
    dayun_result = BaziTimingEffectsAnalysis.analyze_dayun_effects(
        birth_context.birth_pillars,
        normalized_birth_time.input_datetime,
        person.gender,
        analysis_age,
        timezone_name=normalized_birth_time.timezone,
        original_element_counts=birth_context.original_element_counts,
        analysis_moment=analysis_moment,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
        probe_instants=window_dayun_probes(birth_context),
        use_true_solar_time=bool(person.use_true_solar_time),
        longitude=normalized_birth_time.longitude,
        solar_time_strategy=normalized_birth_time.solar_time_strategy or "apparent",
        zi_hour_policy=zi_hour_policy,
    )

    result: dict[str, Any] = {
        "analysis_type": "bazi_luck_cycles",
        "person_info": build_bazi_person_info(birth_context),
        "element_distribution": (
            None
            if sensitive_pillars
            else birth_context.element_analysis["element_distribution"]
        ),
        "calendar_context": birth_context.birth_calendar_context,
    }

    dayun_section = format_dayun_section(dayun_result, include_first_start_at=True)
    result["dayun"] = dayun_section
    if "element_effects" in dayun_result and not sensitive_pillars:
        result["element_effects"] = serialize_element_effects(
            dayun_result["element_effects"]
        )

    result["timing_context"] = dayun_result["timing_context"]
    timeline = dayun_result["timing_context"].get("timeline")
    win = (
        TimeWindow.from_bounds(
            window_start,
            window_end,
            policy=DayunAnalysisRequest.window_policy,
            tz_name=normalized_birth_time.timezone,
        )
        if (window_start is not None or window_end is not None)
        else None
    )
    if isinstance(timeline, dict) and isinstance(timeline.get("periods"), list):
        day_stem = birth_context.birth_pillars["day"][0]
        day_stem_ambiguous = bool(
            sensitive_pillars
            and "day" in sensitive_pillars
            and (
                not candidate_pillars
                or len({c["day"][0] for c in candidate_pillars if "day" in c}) != 1
            )
        )
        periods = [
            {
                "period": period["period"],
                "pillar": period["pillar"],
                "stem": period["stem"],
                "branch": period["branch"],
                "stem_ten_god": (
                    None
                    if day_stem_ambiguous
                    else get_shishen(day_stem, period["stem"])
                ),
                "nayin": period["nayin"],
                "age_range": period["age_range"],
                "start": period.get("start"),
                "end": period.get("end"),
            }
            for period in timeline["periods"]
        ]
        if max_age_years is not None:
            capped = [
                period
                for period in periods
                if float(period["age_range"]["start"]) < max_age_years
            ]
            periods = capped or periods[:1]
        if win is not None:
            periods = filter_intervals(
                periods, win, start_key="start", end_key="end", end_exclusive=True
            )
        result["dayun_timeline"] = periods

    if unknown_hour:
        (
            onset_interval,
            boundary_ranges,
            sampled_instants,
            sampled_dirs,
            timeline_varies,
            redacted_timing_ctx,
        ) = _redact_unknown_hour_dayun_section(
            person,
            dayun_section=dayun_section,
            dayun_result=dayun_result,
            birth_date_obj=normalized_birth_time.input_datetime.date(),
            timezone_name=normalized_birth_time.timezone,
            zi_hour_policy=zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
            window_bounds=window_bounds,
        )

        unavailable_fields = [
            "hour_pillar",
            "xiaoyun",
            "dayun.start",
            "dayun.end",
            "dayun.child_limit",
            "dayun.start_age_precise",
        ]
        if len(sampled_dirs) > 1:
            unavailable_fields.append("dayun.direction")
        if dayun_section.get("current_dayun") is None:
            unavailable_fields.append("dayun.current_dayun")
        if timeline_varies:
            unavailable_fields.append("dayun_timeline")
            result.pop("dayun_timeline", None)
        elif isinstance(result.get("dayun_timeline"), list):
            for item in result["dayun_timeline"]:
                item["start"] = None
                item["end"] = None
                item["age_range"] = None
        if "element_effects" not in result:
            unavailable_fields.append("element_effects")

        filtered_ranges: list[DayunBoundaryRange] = boundary_ranges
        if win is not None:
            filtered_ranges = [
                item
                for item in boundary_ranges
                if overlaps_window(
                    item["earliest_start_at"],
                    item["latest_end_at"],
                    win.start_utc,
                    win.end_utc,
                )
            ]

        result["status"] = "partial"
        result["dayun_boundary_ranges"] = filtered_ranges
        result["unavailable_fields"] = unavailable_fields
        result["coverage"] = birth_context.coverage or build_unknown_hour_coverage(
            normalized_birth_time.input_datetime.date(),
            normalized_birth_time.timezone,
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
        result["timing_context"] = redacted_timing_ctx

    if birth_time_uncertainty_minutes is not None:
        result["birth_time_sensitivity"] = analyze_birth_time_range(
            person,
            birth_time_uncertainty_minutes,
            analysis_moment=analysis_moment,
            analysis_age=analysis_age if analysis_moment is None else None,
            zi_hour_policy=zi_hour_policy,
        )
    result["analysis_context"] = analysis_reference
    return result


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
) -> dict[str, object]:
    """流年专项分析：包含年柱干支、十神、纳音、与命局完整刑冲合害破暗合及流年神煞。"""
    if not bool(getattr(person, "birth_time_unknown", False)):
        return _base_liunian_analysis(
            person,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            window_start=window_start,
            window_end=window_end,
            year_boundary_policy=year_boundary_policy,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
        )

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
    year_only = resolution.reference["provided_fields"] == ["analysis_year"]
    sensitive_pillars = (birth_context.coverage or {}).get("boundary_sensitive_pillars")
    candidate_pillars = birth_context.candidate_three_pillars or None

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
    unavailable_fields = ["hour_pillar", "hour_pillar_interactions"]
    if liunian_info.get("stem_ten_god") is None:
        unavailable_fields.append("liunian.stem_ten_god")

    coverage = dict(
        birth_context.coverage
        or build_unknown_hour_coverage(
            normalized_birth_time.input_datetime.date(),
            timezone_name,
            mode="three_pillars_hour_unknown",
            omitted_components=[
                "hour_pillar",
                "hour_pillar_interactions",
                "dayun_exact_onset_hour",
            ],
            zi_hour_policy=zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
        )
    )
    omitted = list(coverage.get("omitted_components") or [])
    if "hour_pillar_interactions" not in omitted:
        omitted.append("hour_pillar_interactions")
    coverage["omitted_components"] = omitted

    if sensitive_pillars:
        for pos in sensitive_pillars:
            if f"{pos}_pillar" not in unavailable_fields:
                unavailable_fields.append(f"{pos}_pillar")
        for extra in ("element_distribution", "element_effects"):
            if extra not in unavailable_fields:
                unavailable_fields.append(extra)

    result: dict[str, object] = {
        "status": "partial",
        "analysis_type": "bazi_yearly_timing",
        "person_info": build_bazi_person_info(birth_context),
        "element_distribution": (
            None
            if sensitive_pillars
            else birth_context.element_analysis["element_distribution"]
        ),
        "calendar_context": birth_context.birth_calendar_context,
        "coverage": coverage,
        "unavailable_fields": unavailable_fields,
        "liunian": liunian_info,
        "element_effects": (
            None if sensitive_pillars else serialize_element_effects(element_effects)
        ),
        "analysis_context": resolution.reference,
    }

    def _year_bounds(
        yr: int, yr_result: dict[str, object]
    ) -> tuple[datetime, datetime]:
        if year_boundary_policy == "gregorian":
            return (
                localize_datetime(datetime(yr, 1, 1, 0, 0, 0), timezone_name),
                localize_datetime(
                    datetime(yr, 12, 31, 23, 59, 59, 999999), timezone_name
                ),
            )
        liunian_dict = yr_result["liunian_info"]
        assert isinstance(liunian_dict, dict)
        syw = liunian_dict["solar_year_window"]
        assert isinstance(syw, dict)
        return (
            parse_iso_datetime(str(syw["start_lichun"])),
            parse_iso_datetime(str(syw["end_lichun"])) - timedelta(microseconds=1),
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
        yearly_timeline: list[dict[str, object]] = []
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


def _build_unknown_hour_liuri_payload(
    liuri_result: dict[str, object],
) -> dict[str, object]:
    liuri_info = liuri_result["liuri_info"]
    detailed = liuri_result["detailed_analysis"]
    assert isinstance(liuri_info, dict) and isinstance(detailed, dict)
    shishen = detailed["shishen_analysis"]
    assert isinstance(shishen, dict)
    payload: dict[str, object] = {
        "pillar": liuri_info["pillar"],
        "stem": liuri_info["stem"],
        "branch": liuri_info["branch"],
        "element": liuri_info["element"],
        "nayin": liuri_info["nayin"],
        "weekday": liuri_info["weekday"],
        "zi_hour_policy": liuri_info["zi_hour_policy"],
        "late_zi_rollover_applied": liuri_info["late_zi_rollover_applied"],
        "stem_ten_god": shishen["stem_relation"],
        "hidden_stems": shishen["hidden_stems"],
        "natal_relations": detailed["natal_relations"],
        "shensha": detailed["shensha"],
    }
    for key in ("status", "boundary_sensitive_pillars"):
        if key in detailed:
            payload[key] = detailed[key]
    for key in ("ten_god_status", "ten_god_candidates"):
        if key in shishen:
            payload[key] = shishen[key]
    return payload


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
) -> dict[str, object]:
    """流日专项分析：包含流日干支、十神、完整地支交互（含刑害破暗合三合三会）与神煞。"""
    if not bool(getattr(person, "birth_time_unknown", False)):
        return _base_liuri_analysis(
            person,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            window_start=window_start,
            window_end=window_end,
            zi_hour_policy=zi_hour_policy,
            changsheng_school=changsheng_school,
            duty_profile=duty_profile,
        )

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
    sensitive_pillars = (birth_context.coverage or {}).get("boundary_sensitive_pillars")
    candidate_pillars = birth_context.candidate_three_pillars or None
    liuri_result = BaziTimingEffectsAnalysis.analyze_liuri_effects(
        birth_context.birth_pillars,
        analysis_date,
        timezone_name=timezone_name,
        original_element_counts=birth_context.original_element_counts,
        zi_hour_policy=zi_hour_policy,
        boundary_sensitive_pillars=sensitive_pillars,
        candidate_pillars=candidate_pillars,
    )
    liuri_payload = _build_unknown_hour_liuri_payload(liuri_result)
    unavailable_fields = ["hour_pillar", "hour_pillar_interactions"]
    if liuri_payload.get("stem_ten_god") is None:
        unavailable_fields.append("liuri.stem_ten_god")

    coverage = dict(
        birth_context.coverage
        or build_unknown_hour_coverage(
            normalized_birth_time.input_datetime.date(),
            timezone_name,
            mode="three_pillars_hour_unknown",
            omitted_components=[
                "hour_pillar",
                "hour_pillar_interactions",
                "dayun_exact_onset_hour",
            ],
            zi_hour_policy=zi_hour_policy,
            longitude=normalized_birth_time.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(
                normalized_birth_time.solar_time_strategy or "apparent"
            ),
        )
    )
    omitted = list(coverage.get("omitted_components") or [])
    if "hour_pillar_interactions" not in omitted:
        omitted.append("hour_pillar_interactions")
    coverage["omitted_components"] = omitted

    if sensitive_pillars:
        for pos in sensitive_pillars:
            if f"{pos}_pillar" not in unavailable_fields:
                unavailable_fields.append(f"{pos}_pillar")
        for extra in ("element_distribution", "element_effects"):
            if extra not in unavailable_fields:
                unavailable_fields.append(extra)

    result: dict[str, object] = {
        "status": "partial",
        "analysis_type": "bazi_daily_timing",
        "person_info": build_bazi_person_info(birth_context),
        "element_distribution": (
            None
            if sensitive_pillars
            else birth_context.element_analysis["element_distribution"]
        ),
        "calendar_context": birth_context.birth_calendar_context,
        "analysis_calendar": {"analysis_date_context": analysis_calendar_context},
        "coverage": coverage,
        "unavailable_fields": unavailable_fields,
        "liuri": liuri_payload,
        "element_effects": (
            None
            if sensitive_pillars
            else serialize_element_effects(liuri_result["element_effects"])
        ),
        "analysis_context": resolution.reference,
    }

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
        daily_timeline: list[dict[str, object]] = []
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
            assert isinstance(step_dt, datetime)
            step_res = BaziTimingEffectsAnalysis.analyze_liuri_effects(
                birth_context.birth_pillars,
                step_dt,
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
                step_dt,
                step_res,
                sensitive=bool(sensitive_pillars),
            )
            if "ten_god_status" in step_res["detailed_analysis"]["shishen_analysis"]:
                entry["ten_god_status"] = step_res["detailed_analysis"][
                    "shishen_analysis"
                ]["ten_god_status"]
            daily_timeline.append(entry)
        result["daily_timeline"] = daily_timeline
    return result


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
        target_year = ws_local.year
        raw_items: list[dict[str, Any]] = []
        for yr in range(ws_local.year, we_local.year + 1):
            for item in enrich_jieqi_timeline(birth_context, target_year=yr):
                jieqi_dict = item["jieqi"]
                term_stamp = jieqi_dict.get("datetime_with_offset") or jieqi_dict.get(
                    "datetime_utc"
                )
                if term_stamp is not None and overlaps_window(
                    term_stamp, term_stamp, ws_utc, we_utc
                ):
                    raw_items.append(item)
        jieqi_timeline = [
            {**item, "order": idx} for idx, item in enumerate(raw_items, start=1)
        ]
        solar_terms = [
            term
            for yr in range(ws_local.year, we_local.year + 1)
            for term in get_jieqi_year_grid(yr, timezone_name)
        ]
    else:
        target_year = resolution.moment.year
        jieqi_timeline = enrich_jieqi_timeline(birth_context, target_year=target_year)
        solar_terms = get_jieqi_year_grid(target_year, timezone_name)
    return {
        "analysis_type": "solar_term_timeline",
        "person_info": build_bazi_person_info(birth_context),
        "calendar_context": birth_context.birth_calendar_context,
        "solar_terms": solar_terms,
        "jieqi_timeline": jieqi_timeline,
        "analysis_context": resolution.reference,
    }
