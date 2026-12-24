"""Zi Wei Dou Shu calculation services."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any, cast

from fatebridge.core.almanac import GAN
from fatebridge.core.execution_context import current_datetime
from fatebridge.core.metaphysics.common import MetaphysicsSeed
from fatebridge.core.requests.ziwei import ZiweiHoroscopeRequest
from fatebridge.core.time_window import TimeWindow, parse_window_bound
from fatebridge.core.ziwei.calendar import (
    build_ziwei_analysis_seed,
    build_ziwei_person_seed,
    context_basis,
    ziwei_analysis_context_payload,
)
from fatebridge.core.ziwei.chart import (
    build_ziwei_chart,
    build_ziwei_rules,
)
from fatebridge.core.ziwei.horoscope import build_ziwei_horoscope
from fatebridge.core.ziwei.tables import (
    DEFAULT_ZIWEI_AGE_DIVIDE,
    DEFAULT_ZIWEI_ASTRO_TYPE,
    DEFAULT_ZIWEI_DAY_DIVIDE,
    DEFAULT_ZIWEI_HOROSCOPE_DIVIDE,
    DEFAULT_ZIWEI_PROFILE,
    DEFAULT_ZIWEI_SCHOOL,
    DEFAULT_ZIWEI_YEAR_DIVIDE,
    STEM_EN_TO_ZH,
    ZiweiBrightnessSource,
    ZiweiNatalLeapMonthPolicy,
    ZiweiScopeName,
)
from fatebridge.services._eastern_window import (
    apply_candidate_clock,
    resolve_eastern_birth_time_window,
)
from fatebridge.utils.birth_input import PersonInfo, canonical_gender
from fatebridge.utils.civil_clock import format_utc_offset
from fatebridge.utils.civil_time import (
    ZonedCalendar,
    parse_strict_date_text,
    utc_calendar,
)
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.formatting import format_birth_datetime_display
from fatebridge.utils.timezones import parse_timezone_name


def _parse_window_local_date(value: str, timezone_name: str, *, is_end: bool) -> date:
    text = value.strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        return parse_strict_date_text(text)
    dt = parse_window_bound(value, is_end=is_end)
    zone = parse_timezone_name(timezone_name)
    return ZonedCalendar(utc_calendar(dt), zone).require_datetime().date()


def _window_anchor_date(
    *,
    year: int,
    month: int | None,
    window_start: str | None,
    window_end: str | None,
    timezone_name: str,
) -> date | None:
    if window_start is None and window_end is None:
        return None
    span_start = date(year, month, 1) if month is not None else date(year, 1, 1)
    span_end = (
        date(year, month, monthrange(year, month)[1])
        if month is not None
        else date(year, 12, 31)
    )
    if window_start is not None:
        ws_date = _parse_window_local_date(window_start, timezone_name, is_end=False)
        if ws_date > span_start:
            span_start = ws_date
    if window_end is not None:
        we_date = _parse_window_local_date(window_end, timezone_name, is_end=True)
        if we_date < span_end:
            span_end = we_date
    if span_start > span_end:
        return None
    return span_start + timedelta(days=(span_end - span_start).days // 2)


def _resolve_ziwei_analysis_clock(
    *,
    analysis_year: int | None,
    analysis_month: int | None,
    analysis_day: int | None,
    analysis_hour: int | None,
    analysis_minute: int | None,
    analysis_timezone: str,
    window_start: str | None = None,
    window_end: str | None = None,
) -> tuple[
    datetime | None,
    tuple[int, int, int, int, int, int, int | None, str | None],
    dict[str, Any],
]:
    fields = (
        "analysis_year",
        "analysis_month",
        "analysis_day",
        "analysis_hour",
        "analysis_minute",
    )
    supplied = {
        "analysis_year": analysis_year,
        "analysis_month": analysis_month,
        "analysis_day": analysis_day,
        "analysis_hour": analysis_hour,
        "analysis_minute": analysis_minute,
    }
    provided = [name for name in fields if supplied[name] is not None]
    if not provided:
        if window_start is not None or window_end is not None:
            win = TimeWindow.from_bounds(
                window_start,
                window_end,
                policy=ZiweiHoroscopeRequest.window_policy,
                tz_name=analysis_timezone,
            )
            anchor_dt = win.start_local
            offset = anchor_dt.utcoffset()
            return (
                anchor_dt,
                (
                    anchor_dt.year,
                    anchor_dt.month,
                    anchor_dt.day,
                    anchor_dt.hour,
                    anchor_dt.minute,
                    anchor_dt.second,
                    anchor_dt.fold,
                    format_utc_offset(offset) if offset is not None else None,
                ),
                {
                    "basis": "window_anchor_start",
                    "provided_fields": [],
                    "defaulted_from_clock": [],
                    "fixed_defaults": {
                        "analysis_year": anchor_dt.year,
                        "analysis_month": anchor_dt.month,
                        "analysis_day": anchor_dt.day,
                        "analysis_hour": anchor_dt.hour,
                        "analysis_minute": anchor_dt.minute,
                    },
                },
            )
        zone = parse_timezone_name(analysis_timezone)
        now = current_datetime(zone, analysis_timezone)
        offset = now.utcoffset()
        return (
            now,
            (
                now.year,
                now.month,
                now.day,
                now.hour,
                now.minute,
                now.second,
                now.fold,
                format_utc_offset(offset) if offset is not None else None,
            ),
            {
                "basis": "implicit_execution_clock",
                "provided_fields": [],
                "defaulted_from_clock": list(fields),
                "fixed_defaults": {},
            },
        )

    date_fields = ("analysis_year", "analysis_month", "analysis_day")
    defaulted_date = [name for name in date_fields if supplied[name] is None]
    has_window = window_start is not None or window_end is not None
    clock_now = (
        current_datetime(parse_timezone_name(analysis_timezone), analysis_timezone)
        if defaulted_date
        else None
    )
    anchor: date | None = None
    if analysis_day is None and has_window:
        anchor_year = (
            analysis_year
            if analysis_year is not None
            else (clock_now.year if clock_now is not None else None)
        )
        if anchor_year is not None:
            anchor = _window_anchor_date(
                year=anchor_year,
                month=analysis_month,
                window_start=window_start,
                window_end=window_end,
                timezone_name=analysis_timezone,
            )
    defaulted: list[str] = []
    fixed: dict[str, int] = {}
    resolved_year = (
        analysis_year if analysis_year is not None else clock_now.year  # type: ignore[union-attr]
    )
    if analysis_year is None:
        defaulted.append("analysis_year")
    if analysis_month is not None:
        resolved_month = analysis_month
    elif anchor is not None:
        resolved_month = anchor.month
        fixed["analysis_month"] = resolved_month
    else:
        assert clock_now is not None
        resolved_month = clock_now.month
        defaulted.append("analysis_month")
    if analysis_day is not None:
        resolved_day = analysis_day
    elif anchor is not None:
        resolved_day = anchor.day
        fixed["analysis_day"] = resolved_day
    else:
        assert clock_now is not None
        max_day = monthrange(resolved_year, resolved_month)[1]
        resolved_day = min(clock_now.day, max_day)
        defaulted.append("analysis_day")
    if analysis_hour is not None:
        resolved_hour = analysis_hour
    else:
        resolved_hour = 0
        fixed["analysis_hour"] = 0
    if analysis_minute is not None:
        resolved_minute = analysis_minute
    else:
        resolved_minute = 0
        fixed["analysis_minute"] = 0
    basis = (
        "declared_partial_components" if len(provided) < 5 else "explicit_components"
    )
    return (
        None,
        (
            resolved_year,
            resolved_month,
            resolved_day,
            resolved_hour,
            resolved_minute,
            0,
            None,
            None,
        ),
        {
            "basis": basis,
            "provided_fields": provided,
            "defaulted_from_clock": defaulted,
            "fixed_defaults": fixed,
        },
    )


def _is_lunar_range_error(exc: Exception) -> bool:
    if isinstance(exc, ParameterError):
        return any(iss.get("code") == "out_of_supported_range" for iss in exc.issues)
    return "仅支持公历" in str(exc)


def _ziwei_candidate_entry(
    person: PersonInfo,
    cand: dict[str, object],
    *,
    school: str,
    astro_type: str,
    rule_profile: str,
    sihua_source: str,
    brightness_source: ZiweiBrightnessSource,
    day_divide: str,
    year_boundary_policy: str,
    birth_utc_offset: str | None,
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None,
) -> tuple[dict[str, Any], dict[str, Any], MetaphysicsSeed]:
    cand_person = apply_candidate_clock(person, cand, fallback_offset=birth_utc_offset)
    seed = build_ziwei_person_seed(
        cand_person, birth_utc_offset=cand_person.birth_utc_offset
    )
    chart = build_ziwei_chart(
        seed,
        cand_person.gender or "unknown",
        school=school,
        astro_type=astro_type,
        rule_profile=rule_profile,
        sihua_source=sihua_source,
        brightness_source=brightness_source,
        day_divide=day_divide,
        year_divide=year_boundary_policy,
        natal_leap_month_policy=natal_leap_month_policy,
        include_calendar_basis=True,
    )
    ming = chart["ming_gong"]
    shen = chart["shen_gong"]
    by_name = {p["palace_name"]: p for p in chart["palaces"]}
    ming_palace = by_name.get(ming["name"], {})
    summary = {
        "slot_id": cand["slot_id"],
        "shichen": cand["shichen"],
        "time_range": cand["time_range"],
        "overlap_range": cand["overlap_range"],
        "ming_palace_branch": ming.get("branch"),
        "ming_palace_ganzhi": ming_palace.get("palace_ganzhi"),
        "ming_palace_major_stars": list(
            (ming_palace.get("structural_evidence") or {}).get("major_stars", [])
        ),
        "shen_palace_branch": shen.get("branch"),
        "shen_palace_name": shen.get("name"),
        "five_elements_class": chart["wuxing_ju"].get("label"),
        "soul_star": chart["chart_masters"].get("life", {}).get("star"),
        "body_star": chart["chart_masters"].get("body", {}).get("star"),
    }
    return summary, chart, seed


def calculate_ziwei_birth(
    person: PersonInfo,
    *,
    school: str = DEFAULT_ZIWEI_SCHOOL,
    astro_type: str = DEFAULT_ZIWEI_ASTRO_TYPE,
    rule_profile: str = DEFAULT_ZIWEI_PROFILE,
    sihua_source: str = "rule_profile",
    brightness_source: ZiweiBrightnessSource = "rule_profile",
    day_divide: str = DEFAULT_ZIWEI_DAY_DIVIDE,
    year_boundary_policy: str = DEFAULT_ZIWEI_YEAR_DIVIDE,
    birth_utc_offset: str | None = None,
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None = None,
    birth_time_window: list[str] | None = None,
) -> dict[str, Any]:
    if birth_time_window is not None:
        start_hm, end_hm = birth_time_window[0], birth_time_window[1]
        win_res = resolve_eastern_birth_time_window(
            person,
            birth_time_window,
            birth_utc_offset=birth_utc_offset,
            boundary_terms=("立春",) if year_boundary_policy == "lichun" else (),
        )
        win_candidates = win_res.candidates
        if win_res.is_single_invariant:
            cand = win_candidates[0]
            cand_person = apply_candidate_clock(
                person, cand, fallback_offset=birth_utc_offset
            )
            single = calculate_ziwei_birth(
                cand_person,
                school=school,
                astro_type=astro_type,
                rule_profile=rule_profile,
                sihua_source=sihua_source,
                brightness_source=brightness_source,
                day_divide=day_divide,
                year_boundary_policy=year_boundary_policy,
                birth_utc_offset=cand_person.birth_utc_offset,
                natal_leap_month_policy=natal_leap_month_policy,
            )
            if single.get("status") != "partial" and not single.get(
                "unavailable_fields"
            ):
                single["status"] = "complete"
            single["birth_time_window"] = {
                "window": [start_hm, end_hm],
                "shichen_count": 1,
                "resolved_shichen": cand["shichen"],
                "slot_id": cand["slot_id"],
                "time_range": cand["time_range"],
            }
            existing_cov = single.get("coverage")
            if isinstance(existing_cov, dict) and existing_cov.get("mode"):
                single["coverage"] = {
                    **existing_cov,
                    "window": [start_hm, end_hm],
                    "shichen_count": 1,
                }
            else:
                single["coverage"] = {
                    "mode": "birth_time_window",
                    "window": [start_hm, end_hm],
                    "shichen_count": 1,
                }
            return single
        mode_cands = win_candidates
        cov_mode = "birth_time_window"
    elif getattr(person, "birth_time_unknown", False):
        mode_cands = resolve_eastern_birth_time_window(
            person,
            ["00:00", "23:59"],
            birth_utc_offset=birth_utc_offset,
            boundary_terms=("立春",) if year_boundary_policy == "lichun" else (),
        ).candidates
        cov_mode = "birth_time_unknown"
    else:
        mode_cands = []
        cov_mode = ""

    if mode_cands:
        summaries: list[dict[str, Any]] = []
        ref_chart: dict[str, Any] | None = None
        ref_seed: MetaphysicsSeed | None = None
        year_stems: set[str] = set()
        lunar_keys: set[tuple[object, ...]] = set()
        effective_months: set[object] = set()
        date_shifts: set[object] = set()
        utc_offsets: set[object] = set()
        time_input_statuses: set[object] = set()
        ref_lunar_keys: set[tuple[object, ...] | None] = set()
        lunar_displays: set[object] = set()
        out_of_lunar_range_slots: list[str] = []
        for cand in mode_cands:
            try:
                summary, chart, c_seed = _ziwei_candidate_entry(
                    person,
                    cand,
                    school=school,
                    astro_type=astro_type,
                    rule_profile=rule_profile,
                    sihua_source=sihua_source,
                    brightness_source=brightness_source,
                    day_divide=day_divide,
                    year_boundary_policy=year_boundary_policy,
                    birth_utc_offset=birth_utc_offset,
                    natal_leap_month_policy=natal_leap_month_policy,
                )
            except (ValueError, ParameterError) as exc:
                if _is_lunar_range_error(exc):
                    out_of_lunar_range_slots.append(str(cand["slot_id"]))
                    continue
                raise
            summaries.append(summary)
            year_stems.add(str(chart["year_stem"]))
            ld = chart["lunar_date"]
            lunar_keys.add(
                (
                    ld.get("year"),
                    ld.get("month"),
                    ld.get("day"),
                    ld.get("is_leap_month"),
                )
            )
            cb = chart.get("calendar_basis") or {}
            cb_ctx = context_basis(cb)
            if "lunar_display" in cb_ctx:
                lunar_displays.add(cb_ctx.get("lunar_display"))
            date_shifts.add(cb.get("date_shift_days"))
            ref_ld = cb.get("reference_lunar_date")
            ref_lunar_keys.add(
                (
                    ref_ld.get("year"),
                    ref_ld.get("month"),
                    ref_ld.get("day"),
                    ref_ld.get("is_leap_month"),
                )
                if isinstance(ref_ld, dict)
                else None
            )
            ti = cb.get("time_input") or {}
            if isinstance(ti, dict):
                time_input_statuses.add(ti.get("status"))
            cc = cb.get("civil_clock") or {}
            if isinstance(cc, dict):
                utc_offsets.add(cc.get("utc_offset"))
            cr = chart.get("calendar_rules") or {}
            if isinstance(cr, dict):
                effective_months.add(cr.get("effective_birth_month"))
            if ref_chart is None:
                ref_chart = chart
                ref_seed = c_seed
        if ref_chart is None or ref_seed is None:
            _ziwei_candidate_entry(
                person,
                mode_cands[0],
                school=school,
                astro_type=astro_type,
                rule_profile=rule_profile,
                sihua_source=sihua_source,
                brightness_source=brightness_source,
                day_divide=day_divide,
                year_boundary_policy=year_boundary_policy,
                birth_utc_offset=birth_utc_offset,
                natal_leap_month_policy=natal_leap_month_policy,
            )
        assert ref_chart is not None and ref_seed is not None
        boundary_sensitive: list[str] = []
        if len(year_stems) > 1:
            boundary_sensitive.extend(["year_stem", "sihua"])
        if len(lunar_keys) > 1:
            boundary_sensitive.append("lunar_date")
        ref_cb = dict(ref_chart.get("calendar_basis") or {})
        ref_cb_ctx = context_basis(ref_cb)
        date_display = (
            f"{person.birth_year:04d}-{person.birth_month:02d}-{person.birth_day:02d}"
        )
        # Build honest untimed analysis_context and calendar_basis without mixing
        # a synthetic noon instant with candidate-0's midnight/UTC timestamps.
        honest_analysis_context: dict[str, Any] = {
            "input_datetime": None,
            "corrected_datetime": None,
            "timezone": ref_seed.timezone,
            "longitude": ref_seed.longitude,
            "time_algorithm": (
                "真太阳时" if ref_seed.applied_true_solar else "直接时间"
            ),
            "total_correction_minutes": None,
            "basis": cov_mode,
            "lunar_display": (
                next(iter(lunar_displays))
                if len(lunar_keys) == 1 and len(lunar_displays) == 1
                else None
            ),
            "lunar_date_basis": ref_cb_ctx.get("lunar_date_basis"),
            "calendar_date_shift_days": (
                next(iter(date_shifts)) if len(date_shifts) == 1 else None
            ),
            "civil_utc_offset": (
                next(iter(utc_offsets)) if len(utc_offsets) == 1 else None
            ),
            "civil_instant_utc": None,
            "time_input_status": (
                next(iter(time_input_statuses))
                if len(time_input_statuses) == 1
                else None
            ),
        }
        honest_calendar_basis: dict[str, Any] = {
            "method_id": ref_cb.get("method_id"),
            "placement_clock": ref_cb.get("placement_clock"),
            "placement_datetime": None,
            "civil_datetime": None,
            "civil_instant_utc": None,
            "apparent_solar_datetime": None,
            "timezone": ref_cb.get("timezone") or ref_seed.timezone,
            "day_divide": ref_cb.get("day_divide") or day_divide,
            "late_zi_rollover_applied": (False if day_divide == "current" else None),
            "date_shift_days": (
                next(iter(date_shifts)) if len(date_shifts) == 1 else None
            ),
            "placement_lunar_date": (
                ref_cb.get("placement_lunar_date") if len(lunar_keys) == 1 else None
            ),
            "civil_date_lunar_date": ref_cb.get("civil_date_lunar_date"),
            "reference_datetime_utc_plus_08": None,
            "reference_lunar_date": (
                ref_cb.get("reference_lunar_date") if len(ref_lunar_keys) == 1 else None
            ),
            "day_boundary": ref_cb.get("day_boundary"),
            "time_input": None,
            "civil_clock": None,
        }
        honest_calendar_rules = dict(ref_chart.get("calendar_rules") or {})
        if len(effective_months) > 1:
            honest_calendar_rules["effective_birth_month"] = None
            if "lunar_date" not in boundary_sensitive:
                boundary_sensitive.append("lunar_date")
        coverage: dict[str, Any] = {
            "mode": cov_mode,
            "candidate_count": len(summaries),
        }
        if boundary_sensitive:
            coverage["boundary_sensitive_fields"] = boundary_sensitive
        if out_of_lunar_range_slots:
            coverage["out_of_lunar_range_slots"] = out_of_lunar_range_slots
        if birth_time_window is not None:
            coverage["window"] = list(birth_time_window)
        unavailable = [
            "ming_gong",
            "shen_gong",
            "palaces",
            "wuxing_ju",
            "daxian_direction",
            "flying_sihua",
            "named_patterns",
            *boundary_sensitive,
        ]
        if out_of_lunar_range_slots:
            unavailable.append("out_of_lunar_range_slots")
        return {
            "analysis_type": "紫微斗数命盘",
            "status": "partial",
            "person_info": {
                "name": person.name or "未提供",
                "birth_datetime": f"{date_display} ({'时段未知' if cov_mode == 'birth_time_unknown' else '区间未定'})",
                "birth_time_unknown": bool(
                    getattr(person, "birth_time_unknown", False)
                ),
                "gender": canonical_gender(person.gender),
                "birth_place": person.birth_place or "未提供",
                "birth_timezone": ref_seed.timezone,
                "birth_longitude": ref_seed.longitude,
                "time_algorithm": (
                    "真太阳时" if ref_seed.applied_true_solar else "直接时间"
                ),
            },
            "analysis_context": honest_analysis_context,
            "engine": ref_chart["engine"],
            "school": ref_chart["school"],
            "astro_type": ref_chart["astro_type"],
            "calendar_basis": honest_calendar_basis,
            "calendar_rules": honest_calendar_rules,
            "ruleset": ref_chart["ruleset"],
            "lunar_date": (
                None if "lunar_date" in boundary_sensitive else ref_chart["lunar_date"]
            ),
            "year_stem": (
                None if "year_stem" in boundary_sensitive else ref_chart["year_stem"]
            ),
            "sihua": None if "sihua" in boundary_sensitive else ref_chart["sihua"],
            "coverage": coverage,
            "unavailable_fields": unavailable,
            **(
                {
                    "birth_time_window": {
                        "window": list(birth_time_window),
                        "shichen_count": len(summaries),
                    }
                }
                if birth_time_window is not None
                else {}
            ),
            "candidates": summaries,
        }

    seed = build_ziwei_person_seed(person, birth_utc_offset=birth_utc_offset)
    ziwei_birth = build_ziwei_chart(
        seed,
        person.gender or "unknown",
        school=school,
        astro_type=astro_type,
        rule_profile=rule_profile,
        sihua_source=sihua_source,
        brightness_source=brightness_source,
        day_divide=day_divide,
        year_divide=year_boundary_policy,
        natal_leap_month_policy=natal_leap_month_policy,
        include_calendar_basis=True,
    )
    gender_unknown = canonical_gender(person.gender) not in {"male", "female"}
    result: dict[str, object] = {
        "analysis_type": "紫微斗数命盘",
        "status": "partial" if gender_unknown else "complete",
        "person_info": {
            "name": person.name or "未提供",
            "birth_datetime": format_birth_datetime_display(
                seed.input_datetime, include_minutes=True
            ),
            "normalized_birth_datetime": format_birth_datetime_display(
                seed.clock, include_minutes=True
            ),
            "gender": canonical_gender(person.gender),
            "birth_place": person.birth_place or "未提供",
            "birth_timezone": seed.timezone,
            "birth_longitude": seed.longitude,
            "time_algorithm": "真太阳时" if seed.applied_true_solar else "直接时间",
        },
        "analysis_context": {
            **ziwei_analysis_context_payload(seed),
            **context_basis(ziwei_birth["calendar_basis"]),
        },
        **ziwei_birth,
    }
    if gender_unknown:
        result["unavailable_fields"] = ["daxian_direction", "palaces.*.decadal"]
        result["coverage"] = {
            "mode": "gender_unknown",
            "missing_prerequisites": ["gender"],
        }
    return result


def calculate_ziwei_horoscope(
    person: PersonInfo,
    *,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    analysis_timezone: str = "Asia/Shanghai",
    analysis_utc_offset: str | None = None,
    birth_utc_offset: str | None = None,
    birth_time_window: list[str] | None = None,
    school: str = DEFAULT_ZIWEI_SCHOOL,
    astro_type: str = DEFAULT_ZIWEI_ASTRO_TYPE,
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None = None,
    rule_profile: str = DEFAULT_ZIWEI_PROFILE,
    sihua_source: str = "rule_profile",
    brightness_source: ZiweiBrightnessSource = "rule_profile",
    day_divide: str = DEFAULT_ZIWEI_DAY_DIVIDE,
    year_boundary_policy: str = DEFAULT_ZIWEI_YEAR_DIVIDE,
    horoscope_divide: str = DEFAULT_ZIWEI_HOROSCOPE_DIVIDE,
    age_divide: str = DEFAULT_ZIWEI_AGE_DIVIDE,
    scopes: Sequence[ZiweiScopeName] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    if birth_time_window is not None or unknown_hour:
        eff_window = (
            birth_time_window if birth_time_window is not None else ["00:00", "23:59"]
        )
        win_res = resolve_eastern_birth_time_window(
            person,
            eff_window,
            birth_utc_offset=birth_utc_offset,
            boundary_terms=("立春",) if year_boundary_policy == "lichun" else (),
        )
        win_cands = win_res.candidates
        if birth_time_window is not None and win_res.is_single_invariant:
            cand = win_cands[0]
            resolved_person = apply_candidate_clock(
                person, cand, fallback_offset=birth_utc_offset
            )
            single_res = calculate_ziwei_horoscope(
                resolved_person,
                analysis_year=analysis_year,
                analysis_month=analysis_month,
                analysis_day=analysis_day,
                analysis_hour=analysis_hour,
                analysis_minute=analysis_minute,
                analysis_timezone=analysis_timezone,
                analysis_utc_offset=analysis_utc_offset,
                birth_utc_offset=resolved_person.birth_utc_offset,
                school=school,
                astro_type=astro_type,
                natal_leap_month_policy=natal_leap_month_policy,
                rule_profile=rule_profile,
                sihua_source=sihua_source,
                brightness_source=brightness_source,
                day_divide=day_divide,
                year_boundary_policy=year_boundary_policy,
                horoscope_divide=horoscope_divide,
                age_divide=age_divide,
                scopes=scopes,
                window_start=window_start,
                window_end=window_end,
            )
            if single_res.get("status") != "partial" and not single_res.get(
                "unavailable_fields"
            ):
                single_res["status"] = "complete"
            single_res["birth_time_window"] = {
                "window": list(birth_time_window),
                "shichen_count": 1,
                "resolved_shichen": cand["shichen"],
                "slot_id": cand["slot_id"],
                "time_range": cand["time_range"],
            }
            existing_cov = single_res.get("coverage")
            if isinstance(existing_cov, dict) and existing_cov.get("mode"):
                single_res["coverage"] = {
                    **existing_cov,
                    "window": list(birth_time_window),
                    "shichen_count": 1,
                }
            else:
                single_res["coverage"] = {
                    "mode": "birth_time_window",
                    "window": list(birth_time_window),
                    "shichen_count": 1,
                }
            return single_res

        cand_entries: list[dict[str, Any]] = []
        out_of_lunar_range_slots: list[str] = []
        ref_res: dict[str, Any] | None = None
        for cand in win_cands:
            cand_person = apply_candidate_clock(
                person, cand, fallback_offset=birth_utc_offset
            ).model_copy(update={"birth_time_unknown": False})
            try:
                cand_res = calculate_ziwei_horoscope(
                    cand_person,
                    analysis_year=analysis_year,
                    analysis_month=analysis_month,
                    analysis_day=analysis_day,
                    analysis_hour=analysis_hour,
                    analysis_minute=analysis_minute,
                    analysis_timezone=analysis_timezone,
                    analysis_utc_offset=analysis_utc_offset,
                    birth_utc_offset=cand_person.birth_utc_offset,
                    school=school,
                    astro_type=astro_type,
                    natal_leap_month_policy=natal_leap_month_policy,
                    rule_profile=rule_profile,
                    sihua_source=sihua_source,
                    brightness_source=brightness_source,
                    day_divide=day_divide,
                    year_boundary_policy=year_boundary_policy,
                    horoscope_divide=horoscope_divide,
                    age_divide=age_divide,
                    scopes=scopes,
                    window_start=window_start,
                    window_end=window_end,
                )
            except (ValueError, ParameterError) as exc:
                if _is_lunar_range_error(exc):
                    out_of_lunar_range_slots.append(str(cand["slot_id"]))
                    continue
                raise
            if ref_res is None:
                ref_res = cand_res
            cand_entries.append(
                {
                    "slot_id": cand["slot_id"],
                    "shichen": cand["shichen"],
                    "time_range": cand["time_range"],
                    "overlap_range": cand["overlap_range"],
                    "nominal_age": cand_res.get("nominal_age"),
                    "scopes": cand_res.get("scopes"),
                }
            )
        if ref_res is None:
            raise ParameterError(
                "所选出生时辰窗口超出农历受支持年份范围（1899-2100）。",
                [{"path": "birth_date", "code": "out_of_supported_range"}],
            )
        horo_unavail = ["nominal_age", "scopes"]
        if out_of_lunar_range_slots:
            horo_unavail.append("out_of_lunar_range_slots")
        horo_pinfo = dict(ref_res["person_info"])
        horo_pinfo.pop("normalized_birth_datetime", None)
        horo_pinfo["birth_datetime"] = (
            f"{person.birth_year:04d}-{person.birth_month:02d}-{person.birth_day:02d} "
            f"({f'{birth_time_window[0]}-{birth_time_window[1]}' if birth_time_window is not None else 'birth_time_unknown'})"
        )
        horo_pinfo["birth_time_unknown"] = unknown_hour and birth_time_window is None
        horo_cov: dict[str, object] = (
            {
                "mode": "birth_time_window",
                "window": list(birth_time_window),
                "shichen_count": len(cand_entries),
            }
            if birth_time_window is not None
            else {
                "mode": "birth_time_unknown",
                "shichen_count": len(cand_entries),
            }
        )
        if out_of_lunar_range_slots:
            horo_cov["out_of_lunar_range_slots"] = out_of_lunar_range_slots
        out_multi: dict[str, object] = {
            "analysis_type": "紫微斗数运限",
            "status": "partial",
            "person_info": horo_pinfo,
            "analysis_context": ref_res["analysis_context"],
            **(
                {
                    "birth_time_window": {
                        "window": list(birth_time_window),
                        "shichen_count": len(cand_entries),
                    },
                }
                if birth_time_window is not None
                else {}
            ),
            "coverage": horo_cov,
            "unavailable_fields": horo_unavail,
            "candidates": cand_entries,
        }
        return out_multi
    is_windowed = window_start is not None or window_end is not None
    eff_window_start = window_start
    eff_window_end = window_end
    if is_windowed:
        win = TimeWindow.from_bounds(
            window_start,
            window_end,
            policy=ZiweiHoroscopeRequest.window_policy,
            tz_name=analysis_timezone,
        )
        eff_window_start = window_start or win.start_local.isoformat()
        eff_window_end = window_end or win.end_local.isoformat()

    (
        resolved_dt,
        (
            resolved_year,
            resolved_month,
            resolved_day,
            resolved_hour,
            resolved_minute,
            resolved_second,
            resolved_fold,
            derived_utc_offset,
        ),
        clock_meta,
    ) = _resolve_ziwei_analysis_clock(
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_timezone=analysis_timezone,
        window_start=eff_window_start,
        window_end=eff_window_end,
    )
    seed = build_ziwei_person_seed(person, birth_utc_offset=birth_utc_offset)
    chart = build_ziwei_chart(
        seed,
        person.gender or "unknown",
        school=school,
        astro_type=astro_type,
        rule_profile=rule_profile,
        sihua_source=sihua_source,
        brightness_source=brightness_source,
        day_divide=day_divide,
        year_divide=year_boundary_policy,
        natal_leap_month_policy=natal_leap_month_policy,
        include_calendar_basis=True,
    )
    target_seed = build_ziwei_analysis_seed(
        analysis_year=resolved_year,
        analysis_month=resolved_month,
        analysis_day=resolved_day,
        analysis_hour=resolved_hour,
        analysis_minute=resolved_minute,
        analysis_second=resolved_second,
        analysis_fold=resolved_fold,
        analysis_timezone=analysis_timezone,
        analysis_utc_offset=(
            analysis_utc_offset
            if analysis_utc_offset is not None
            else derived_utc_offset
        ),
        resolved_datetime=resolved_dt,
    )
    horoscope = build_ziwei_horoscope(
        chart=chart,
        gender=person.gender or "unknown",
        target_seed=target_seed,
        birth_seed=seed,
        day_divide=day_divide,
        horoscope_divide=horoscope_divide,
        age_divide=age_divide,
        scopes=scopes,
        window_start=eff_window_start,
        window_end=eff_window_end,
    )
    gender_unknown = canonical_gender(person.gender) not in {"male", "female"}
    result: dict[str, object] = {
        "analysis_type": "紫微斗数运限",
        "status": "partial" if gender_unknown else "complete",
        "person_info": {
            "name": person.name or "未提供",
            "birth_datetime": format_birth_datetime_display(
                seed.input_datetime, include_minutes=True
            ),
            "normalized_birth_datetime": format_birth_datetime_display(
                seed.clock, include_minutes=True
            ),
            "gender": canonical_gender(person.gender),
            "birth_place": person.birth_place or "未提供",
            "birth_timezone": seed.timezone,
            "birth_longitude": seed.longitude,
            "time_algorithm": "真太阳时" if seed.applied_true_solar else "直接时间",
        },
        "birth_context": {
            **ziwei_analysis_context_payload(seed),
            **context_basis(horoscope["calendar_basis"]["birth"]),
            "context_role": "birth",
        },
        "analysis_context": {
            **ziwei_analysis_context_payload(target_seed),
            **context_basis(horoscope["calendar_basis"]["target"]),
            **clock_meta,
            "context_role": "target",
            "analysis_datetime": target_seed.clock.isoformat(
                sep=" ", timespec="seconds"
            ),
            "analysis_year": target_seed.clock.date_parts[0],
            "analysis_month": target_seed.clock.date_parts[1],
            "analysis_day": target_seed.clock.date_parts[2],
            "analysis_hour": target_seed.clock.time_parts[0],
            "analysis_minute": target_seed.clock.time_parts[1],
        },
        **horoscope,
    }
    if gender_unknown:
        result["unavailable_fields"] = ["scopes.decadal"]
        result["coverage"] = {
            "mode": "gender_unknown",
            "missing_prerequisites": ["gender"],
        }
    return result


def calculate_ziwei_rules(
    year_stem: str | None = None,
    *,
    school: str = DEFAULT_ZIWEI_SCHOOL,
    astro_type: str = DEFAULT_ZIWEI_ASTRO_TYPE,
    rule_profile: str = DEFAULT_ZIWEI_PROFILE,
    sihua_source: str = "rule_profile",
    brightness_source: ZiweiBrightnessSource = "rule_profile",
    day_divide: str = DEFAULT_ZIWEI_DAY_DIVIDE,
    year_boundary_policy: str = DEFAULT_ZIWEI_YEAR_DIVIDE,
) -> dict[str, Any]:
    if year_stem is not None:
        canonical_stem = STEM_EN_TO_ZH.get(year_stem, year_stem)
        if canonical_stem not in set(GAN):
            raise ParameterError(
                "year_stem 必须是单个天干（甲..癸 或 jia..gui）",
                [
                    {
                        "path": "year_stem",
                        "code": "enum",
                        "constraints": {"allowed": list(STEM_EN_TO_ZH)},
                    }
                ],
            )
    payload = build_ziwei_rules(
        year_stem,
        school=school,
        astro_type=astro_type,
        rule_profile=rule_profile,
        sihua_source=sihua_source,
        brightness_source=brightness_source,
        day_divide=day_divide,
        year_divide=year_boundary_policy,
    )
    payload["engine"] = "fatebridge-offline"
    return {
        "analysis_type": "紫微规则库",
        **payload,
    }
