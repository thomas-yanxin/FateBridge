"""Named Canping luck schedules with lazy Lichun evaluation and compact output."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any

from dateutil.relativedelta import relativedelta

from fatebridge.core.almanac import (
    get_bazi_year,
    localize_datetime,
)
from fatebridge.core.bazi.timing import TimingAnalysis
from fatebridge.core.numerology.canping import _verses, _year_ganzhi, compute_number
from fatebridge.core.numerology.solar import (
    ResolvedProjectionBoundary,
    boundary_context,
    resolve_projection_boundaries,
    resolve_projection_boundary,
)
from fatebridge.core.time_window import overlaps_window, parse_local_window_bound
from fatebridge.utils.civil_time import (
    CivilPoint,
    UTCCalendar,
    ZonedCalendar,
    parse_civil_iso_clock,
    utc_calendar,
)
from fatebridge.utils.errors import NumerologySourceError, ParameterError
from fatebridge.utils.timezones import parse_timezone_name

APPENDIX = "bazi_appendix_v1"
CONTINUOUS = "bazi_continuous_v1"

COLLATION_PATH = (
    Path(__file__).resolve().parents[2] / "data/canping/schedule-basis-v1.json"
)
POLICY_ID = "canping_schedule_source_mapping_v1"
APPLIED = {
    APPENDIX: ["appendix_month_order", "appendix_integer_rounding"],
    CONTINUOUS: ["appendix_month_order"],
}
SUMMARIES = MappingProxyType(
    {
        APPENDIX: "卷七月柱顺逆及三日整日借除；民用日差与半开区间映射。",
        CONTINUOUS: "月柱顺逆及现代连续折算。",
    }
)


def clause_role(profile: str, clause: dict[str, Any]) -> str:
    if clause["id"] in APPLIED[profile]:
        return "applied_rule"
    if clause["source_id"] == "sanming_nlc":
        return "supplementary_ziping_background"
    if clause["kind"] in {"attribution", "method_distinction"}:
        return "source_context"
    return "comparison_not_applied"


def clock_policy_for_rules(rules: dict[str, Any]) -> str | None:
    database = rules.get("database")
    if database is None:
        return None
    if database == "explicit_fixed_offset":
        return "explicit_fixed_offset_assumption; no_regional_future_rules"
    if database == "pytz":
        return "pinned_regional_rules; subject_to_future_legislation"
    raise ValueError("参评时区规则提供方未登记。")


@lru_cache(maxsize=1)
def _schedule_collation() -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(COLLATION_PATH.read_bytes())
        return data
    except (OSError, TypeError, ValueError) as exc:
        raise NumerologySourceError("invalid_canping_schedule_collation") from exc


def source_readings() -> dict[str, Any]:
    return deepcopy(_schedule_collation())


def date_mapping_statement(
    profile: str, future_clock_policy: str | None, timezone_spec: str | None
) -> str:
    if profile not in APPLIED:
        raise ValueError("未登记的参评配运方法。")
    if not isinstance(timezone_spec, str) or not timezone_spec.strip():
        raise ValueError("日期条件需要同次实际时区记录。")
    if (
        future_clock_policy
        == "explicit_fixed_offset_assumption; no_regional_future_rules"
    ):
        return f"日期按显式固定偏移{timezone_spec}映射。"
    if future_clock_policy == "pinned_regional_rules; subject_to_future_legislation":
        return f"日期按封存的{timezone_spec}地区规则映射。"
    raise ValueError("日期条件缺少已登记的同次钟制政策。")


def build_reading_context(
    profile: str, future_clock_policy: str, timezone_spec: str
) -> dict[str, Any]:
    return {
        "profile_id": profile,
        "future_clock_policy": future_clock_policy,
        "timezone_spec": timezone_spec,
        "date_mapping_statement": date_mapping_statement(
            profile, future_clock_policy, timezone_spec
        ),
    }


def build_schedule_basis(profile: str, timing: dict, clock: dict) -> dict[str, Any]:
    if profile not in APPLIED or timing.get("profile_id") != profile:
        raise NumerologySourceError("runtime_canping_schedule_profile_conflict")
    try:
        clock_policy = clock_policy_for_rules(clock["timezone_rules"])
    except (TypeError, ValueError) as exc:
        raise NumerologySourceError(
            "runtime_canping_schedule_binding_conflict"
        ) from exc
    if clock_policy is None:
        raise NumerologySourceError("runtime_canping_schedule_binding_conflict")
    return {
        "policy_id": POLICY_ID,
        "profile_id": profile,
        "applied_clause_ids": list(APPLIED[profile]),
        "has_actual_date_mapping": True,
        "actual_start_at": timing.get("start_at"),
        "timezone_spec": clock["timezone_spec"],
        "future_clock_policy": clock_policy,
    }


@dataclass(frozen=True)
class ResolvedCanpingInterval:
    """A numerical interval and its display labels."""

    start: CivilPoint
    end: CivilPoint
    start_label: ZonedCalendar
    end_label: ZonedCalendar
    year: int
    facts: dict[str, object]
    year_start_boundary: ResolvedProjectionBoundary
    year_end_boundary: ResolvedProjectionBoundary

    def to_record(self) -> dict[str, object]:
        return {
            "start_at": self.start_label.isoformat(),
            "end_at": self.end_label.isoformat(),
            **self.facts,
        }


@dataclass(frozen=True)
class ResolvedAnnualSeries:
    record: dict[str, object]
    intervals: tuple[ResolvedCanpingInterval, ...]


def _utc(moment: datetime) -> UTCCalendar:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("配运和查询必须使用带时区的时刻。")
    return utc_calendar(moment)


def appendix_age(
    birth: datetime, reference: datetime | ZonedCalendar
) -> dict[str, Any]:
    """Literal three-day grouping: remainder one discarded, remainder two lent."""
    birth_clock = ZonedCalendar.from_datetime(birth)
    reference_clock = (
        reference
        if isinstance(reference, ZonedCalendar)
        else ZonedCalendar.from_datetime(reference)
    )
    days = abs(
        ZonedCalendar(reference_clock.utc, birth_clock.zone).local_ordinal
        - birth.toordinal()
    )
    return {
        "civil_days_to_reference": days,
        "whole_years": (days + 1) // 3,
        "discarded_days": 1 if days % 3 == 1 else 0,
        "borrowed_days": 1 if days % 3 == 2 else 0,
        "policy": "civil_date_difference; remainder_1_discarded_remainder_2_borrowed",
    }


def luck_timeline(
    birth: datetime, gender: str, month_pillar: tuple[str, str], zone: str, method: str
) -> dict[str, Any]:
    if method not in {APPENDIX, CONTINUOUS}:
        raise ValueError("日期配运方法必须为bazi_appendix_v1或bazi_continuous_v1。")
    _utc(birth)
    if gender not in {"male", "female"}:
        raise ValueError("参评配运方向需要明确gender为male或female，不能默认性别。")
    birth = localize_datetime(birth, zone)
    if method == CONTINUOUS:
        timeline = TimingAnalysis.calculate_dayun_timeline(
            birth, gender, month_pillar, zone, periods=12
        )
        timeline["profile_id"] = method
        timeline.setdefault(
            "calendar_policy",
            "360_nominal_days_to_year_30_to_month_then_civil_addition",
        )
        timeline.setdefault(
            "reference_policy",
            "next_jie_strict_for_forward_previous_jie_inclusive_for_reverse",
        )
        timeline.setdefault("dst_policy", "fold_0_gap_forward")
        return timeline
    resolution = TimingAnalysis.resolve_dayun_start(birth, gender, zone)
    term = resolution.target_term
    if not term.has_defined_local_clock:
        raise ParameterError(
            f"参评附法需要{term.name}的当地日期，时区规则未定义该时点的当地钟时。",
            [
                {
                    "path": "request.dayun_method",
                    "code": "undefined_canping_reference_date",
                }
            ],
        )
    start_details = resolution.to_details()
    reference = term.calendar
    offset = appendix_age(birth, reference)
    details = {
        **{
            k: start_details[k]
            for k in (
                "forward_direction",
                "year_stem",
                "reference_term",
                "reference_term_resolution",
                "elapsed_seconds",
            )
        },
        "reference_at": reference.isoformat(),
        "start_age_years": offset["whole_years"],
        "within_day_fraction_used": False,
    }
    start_wall = birth.replace(tzinfo=None) + relativedelta(years=offset["whole_years"])
    periods: list[dict[str, Any]] = [
        dict(row)
        for row in TimingAnalysis.calculate_dayun_sequence(
            *month_pillar,
            gender,
            details["year_stem"],
            periods=12,
            start_age=offset["whole_years"],
        )
    ]
    boundary, preserve_birth = TimingAnalysis._resolve_dayun_calendar_boundary(
        birth, start_wall, 0, zone
    )
    for index, row in enumerate(periods, start=1):
        row["start"] = boundary.isoformat()
        boundary, _ = TimingAnalysis._resolve_dayun_calendar_boundary(
            birth, start_wall, 10 * index, zone
        )
        row["end"] = boundary.isoformat()
    return {
        "profile_id": method,
        "method_id": "ziping_month_pillar_three_day_rounding_v1",
        "birth_at": birth.isoformat(),
        "timezone": zone,
        "start_at": periods[0]["start"],
        "calendar_offset": offset,
        "calendar_policy": offset["policy"]
        + "; integer_years_added_to_birth_civil_clock",
        "reference_policy": "next_jie_strict_for_forward_previous_jie_inclusive_for_reverse",
        "boundary_policy": "start_inclusive_end_exclusive",
        "dst_policy": (
            "fold_0_gap_forward_initial_birth_preserved"
            if preserve_birth
            else "fold_0_gap_forward"
        ),
        "periods": periods,
    }


def _active_segment(
    period: dict | None, element: str, taisui: str, *, include_verses: bool = True
) -> dict[str, object]:
    if period is None:
        return {"status": "not_started"}
    numbers = compute_number(taisui, period["branch"], element)
    data: dict[str, object] = {
        "status": "active",
        "dayun_index": period["index"],
        "dayun_branch": period["branch"],
        "dayun_pillar": period["pillar"],
        "num_shun": numbers["num_shun"],
        "num_ni": numbers["num_ni"],
    }
    if include_verses:
        data.update(numbers)
        data["verses"] = _verses(element, numbers, "luck", compact=True)
    return data


def _compact_emitted_seg(seg: dict[str, Any]) -> dict[str, Any]:
    compact: dict[str, Any] = {
        "start_at": seg["start_at"],
        "end_at": seg["end_at"],
    }
    if seg.get("status") == "not_started":
        compact["status"] = "not_started"
    else:
        compact.update(
            {
                "dayun_branch": seg["dayun_branch"],
                "num_shun": seg["num_shun"],
                "num_ni": seg["num_ni"],
            }
        )
    return compact


def _compact_emitted_row(row: dict[str, Any]) -> dict[str, Any]:
    compact: dict[str, Any] = {
        "age": row["age"],
        "year": row["year"],
        "ganzhi": row["ganzhi"],
    }
    if row.get("status") == "split" and isinstance(row.get("segments"), list):
        compact["status"] = "split"
        compact["segments"] = [_compact_emitted_seg(s) for s in row["segments"]]
    elif row.get("status") == "not_started":
        compact["status"] = "not_started"
    else:
        compact.update(
            {
                "dayun_branch": row["dayun_branch"],
                "num_shun": row["num_shun"],
                "num_ni": row["num_ni"],
            }
        )
    return compact


def _half_open_overlaps(
    start_at: str,
    end_at: str,
    window_start: str | None,
    window_end: str | None,
) -> bool:
    end_inclusive = datetime.fromisoformat(end_at) - timedelta(microseconds=1)
    return overlaps_window(start_at, end_inclusive, window_start, window_end)


def _build_annual_series_data(
    birth: datetime,
    zone: str,
    periods: list[dict],
    element: str,
    horizon: int = 120,
    *,
    include_intervals: bool = True,
    need_row_timestamps: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any], tuple[ResolvedCanpingInterval, ...]]:
    """Shared annual series resolver supporting full intervals or compact zero-overhead rows."""
    if type(horizon) is not int or not 1 <= horizon <= 120:
        raise ValueError("年序范围须为1至120。")
    birth_year = get_bazi_year(birth, zone)
    birth_label = ZonedCalendar.from_datetime(birth)
    birth_point = CivilPoint(birth_label.utc.julian_day_exact())
    origin_year = ZonedCalendar(birth_label.utc, parse_timezone_name(zone)).local_parts[
        0
    ]
    boundaries = resolve_projection_boundaries(
        range(birth_year, birth_year + horizon + 1),
        zone,
        origin_civil_year=origin_year,
        origin_bazi_year=birth_year,
        horizon=horizon,
    )
    resolved: list[
        tuple[CivilPoint, ZonedCalendar, CivilPoint, ZonedCalendar, dict[str, Any]]
    ] = []
    for p in periods:
        s_cal = ZonedCalendar.from_isoformat(p["start_at"])
        e_cal = ZonedCalendar.from_isoformat(p["end_at"])
        resolved.append(
            (
                CivilPoint(s_cal.utc.julian_day_exact()),
                s_cal,
                CivilPoint(e_cal.utc.julian_day_exact()),
                e_cal,
                p,
            )
        )

    boundary_iso_cache: list[str | None] = [None] * len(boundaries)
    birth_iso_cache: str | None = None

    def _boundary_iso(idx: int) -> str:
        cached = boundary_iso_cache[idx]
        if cached is None:
            cached = boundaries[idx].term.calendar.isoformat()
            boundary_iso_cache[idx] = cached
        return cached

    def _birth_iso() -> str:
        nonlocal birth_iso_cache
        if birth_iso_cache is None:
            birth_iso_cache = birth_label.isoformat()
        return birth_iso_cache

    n_periods = len(resolved)
    is_sorted = all(
        resolved[k][0].day <= resolved[k + 1][0].day
        and resolved[k][2].day <= resolved[k + 1][2].day
        for k in range(n_periods - 1)
    )
    p_idx = 0

    rows: list[dict[str, Any]] = []
    intervals: list[ResolvedCanpingInterval] = []
    for index, year in enumerate(range(birth_year, birth_year + horizon)):
        previous, following = boundaries[index], boundaries[index + 1]
        if birth_point.day >= previous.term.point.day:
            start, start_label, start_is_birth = birth_point, birth_label, True
        else:
            start, start_label, start_is_birth = (
                previous.term.point,
                previous.term.calendar,
                False,
            )
        end, end_label = following.term.point, following.term.calendar

        if is_sorted:
            while p_idx < n_periods and resolved[p_idx][2].day <= start.day:
                p_idx += 1
            scan_start = p_idx
        else:
            scan_start = 0

        cuts: dict[Any, tuple[CivilPoint, ZonedCalendar, int | None]] = {
            start.day: (start, start_label, -1 if start_is_birth else index),
            end.day: (end, end_label, index + 1),
        }
        for j in range(scan_start, n_periods):
            lo, lo_cal, hi, hi_cal, _ = resolved[j]
            if is_sorted and lo.day >= end.day:
                break
            if start.day < lo.day < end.day:
                cuts[lo.day] = (lo, lo_cal, None)
            if start.day < hi.day < end.day:
                cuts[hi.day] = (hi, hi_cal, None)

        ordered = [cuts[key] for key in sorted(cuts)]
        ganzhi = _year_ganzhi(year)

        if len(ordered) == 2 and not include_intervals:
            a = ordered[0][0]
            period: dict[str, Any] | None = None
            if is_sorted:
                if (
                    p_idx < n_periods
                    and resolved[p_idx][0].day <= a.day < resolved[p_idx][2].day
                ):
                    period = resolved[p_idx][4]
            else:
                period = next(
                    (p for lo, _, hi, _, p in resolved if lo.day <= a.day < hi.day),
                    None,
                )
            if period is None and resolved and a.day >= resolved[0][0].day:
                raise ValueError("配运时间轴未覆盖请求年序；不能沿用最后一运。")
            facts = _active_segment(period, element, ganzhi[1], include_verses=False)
            if need_row_timestamps:
                row: dict[str, object] = {
                    "age": year - birth_year + 1,
                    "year": year,
                    "ganzhi": ganzhi,
                    "taisui_branch": ganzhi[1],
                    "start_at": (
                        _birth_iso() if start_is_birth else _boundary_iso(index)
                    ),
                    "end_at": _boundary_iso(index + 1),
                    **facts,
                }
            else:
                row = {
                    "age": year - birth_year + 1,
                    "year": year,
                    "ganzhi": ganzhi,
                }
                if facts["status"] == "not_started":
                    row["status"] = "not_started"
                else:
                    row["dayun_branch"] = facts["dayun_branch"]
                    row["num_shun"] = facts["num_shun"]
                    row["num_ni"] = facts["num_ni"]
            rows.append(row)
            continue

        segments: list[dict[str, object]] = []
        seg_p = scan_start
        for (a, a_label, a_bidx), (b, b_label, b_bidx) in zip(ordered, ordered[1:]):
            period = None
            if is_sorted:
                while seg_p < n_periods and resolved[seg_p][2].day <= a.day:
                    seg_p += 1
                if (
                    seg_p < n_periods
                    and resolved[seg_p][0].day <= a.day < resolved[seg_p][2].day
                ):
                    period = resolved[seg_p][4]
            else:
                period = next(
                    (p for lo, _, hi, _, p in resolved if lo.day <= a.day < hi.day),
                    None,
                )
            if period is None and resolved and a.day >= resolved[0][0].day:
                raise ValueError("配运时间轴未覆盖请求年序；不能沿用最后一运。")
            facts = _active_segment(period, element, ganzhi[1], include_verses=False)
            if include_intervals:
                interval = ResolvedCanpingInterval(
                    a,
                    b,
                    a_label,
                    b_label,
                    year,
                    facts,
                    previous,
                    following,
                )
                intervals.append(interval)
                segments.append(interval.to_record())
            else:
                a_iso = (
                    _birth_iso()
                    if a_bidx == -1
                    else (
                        _boundary_iso(a_bidx)
                        if a_bidx is not None
                        else a_label.isoformat()
                    )
                )
                b_iso = (
                    _birth_iso()
                    if b_bidx == -1
                    else (
                        _boundary_iso(b_bidx)
                        if b_bidx is not None
                        else b_label.isoformat()
                    )
                )
                segments.append(
                    {
                        "start_at": a_iso,
                        "end_at": b_iso,
                        **facts,
                    }
                )
        if include_intervals or need_row_timestamps:
            row = {
                "age": year - birth_year + 1,
                "year": year,
                "ganzhi": ganzhi,
                "taisui_branch": ganzhi[1],
                "start_at": _birth_iso() if start_is_birth else _boundary_iso(index),
                "end_at": _boundary_iso(index + 1),
                "status": "split" if len(segments) > 1 else segments[0]["status"],
            }
            if len(segments) == 1:
                row.update(
                    {
                        k: v
                        for k, v in segments[0].items()
                        if k not in {"start_at", "end_at", "status"}
                    }
                )
            else:
                row["segments"] = segments
        else:
            row = {
                "age": year - birth_year + 1,
                "year": year,
                "ganzhi": ganzhi,
                "status": "split",
                "segments": [_compact_emitted_seg(s) for s in segments],
            }
        rows.append(row)

    solar_ctx = boundary_context(
        birth,
        zone,
        birth_year,
        horizon,
        boundaries,
    )
    return rows, solar_ctx, tuple(intervals)


def resolve_annual_series(
    birth: datetime, zone: str, periods: list[dict], element: str, horizon: int = 120
) -> ResolvedAnnualSeries:
    """Resolve explicit Lichun intervals across the requested horizon."""
    birth_year = get_bazi_year(birth, zone)
    rows, solar_ctx, intervals = _build_annual_series_data(
        birth,
        zone,
        periods,
        element,
        horizon,
        include_intervals=True,
        need_row_timestamps=True,
    )
    record: dict[str, object] = {
        "element": element,
        "rows": rows,
        "year_boundary": "lichun",
        "birth_pillar_year": birth_year,
        "age_policy": "sexagenary_year_ordinal; not_elapsed_age_or_lunar_new_year_age",
        "solar_context": solar_ctx,
    }
    return ResolvedAnnualSeries(record, intervals)


def _resolve_queried_interval(
    *,
    birth: datetime,
    zone: str,
    periods: list[dict],
    element: str,
    analysis_datetime: str,
    horizon: int = 120,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve Lichun boundaries lazily ONLY for the queried analysis_datetime year."""
    query = parse_civil_iso_clock(analysis_datetime.replace("Z", "+00:00"))
    if not isinstance(query, UTCCalendar):
        raise ValueError("analysis_datetime须为带时区的ISO时刻。")
    tz = parse_timezone_name(zone)
    query_clock = ZonedCalendar(query, tz)
    query_day = query_clock.utc.julian_day_exact()
    birth_label = ZonedCalendar.from_datetime(birth)
    birth_day = birth_label.utc.julian_day_exact()
    if query_day < birth_day:
        raise ValueError("查询时刻不能早于出生时刻。")

    birth_year = get_bazi_year(birth, zone)
    origin_year = ZonedCalendar(birth_label.utc, tz).local_parts[0]
    query_civil_year = query_clock.local_parts[0]

    # Determine which Lichun year [match_year, match_year+1) contains query_day.
    if not birth_year <= query_civil_year <= birth_year + horizon:
        if query_civil_year < birth_year:
            raise ValueError("查询时刻不能早于出生时刻。")
        raise ValueError("查询时刻超出本次年序范围；不外推。")

    # Solve Lichun for query_civil_year (1 boundary call) to tell before vs after Lichun.
    pivot = resolve_projection_boundary(
        query_civil_year,
        zone,
        origin_civil_year=origin_year,
        origin_bazi_year=birth_year,
        horizon=horizon,
    )
    if query_day < pivot.term.point.day:
        match_year = query_civil_year - 1
        end_boundary = pivot
        if not birth_year <= match_year < birth_year + horizon:
            raise ValueError("查询时刻超出本次年序范围；不外推。")
        start_boundary = resolve_projection_boundary(
            match_year,
            zone,
            origin_civil_year=origin_year,
            origin_bazi_year=birth_year,
            horizon=horizon,
        )
    else:
        match_year = query_civil_year
        start_boundary = pivot
        if not birth_year <= match_year < birth_year + horizon:
            raise ValueError("查询时刻超出本次年序范围；不外推。")
        end_boundary = resolve_projection_boundary(
            match_year + 1,
            zone,
            origin_civil_year=origin_year,
            origin_bazi_year=birth_year,
            horizon=horizon,
        )

    year_start_day = max(birth_day, start_boundary.term.point.day)
    year_start_label = (
        birth_label
        if birth_day >= start_boundary.term.point.day
        else start_boundary.term.calendar
    )
    year_end_day = end_boundary.term.point.day
    year_end_label = end_boundary.term.calendar

    resolved_periods = [
        (
            ZonedCalendar.from_isoformat(p["start_at"]).utc.julian_day_exact(),
            ZonedCalendar.from_isoformat(p["start_at"]),
            ZonedCalendar.from_isoformat(p["end_at"]).utc.julian_day_exact(),
            ZonedCalendar.from_isoformat(p["end_at"]),
            p,
        )
        for p in periods
    ]
    cuts = {
        year_start_day: year_start_label,
        year_end_day: year_end_label,
    }
    for a_day, a_lbl, b_day, b_lbl, _ in resolved_periods:
        if year_start_day < a_day < year_end_day:
            cuts[a_day] = a_lbl
        if year_start_day < b_day < year_end_day:
            cuts[b_day] = b_lbl
    ordered_days = sorted(cuts)
    seg_start_day = year_start_day
    seg_end_day = year_end_day
    for a_day, b_day in zip(ordered_days, ordered_days[1:]):
        if a_day <= query_day < b_day:
            seg_start_day, seg_end_day = a_day, b_day
            break

    period = next(
        (p for lo, _, hi, _, p in resolved_periods if lo <= seg_start_day < hi),
        None,
    )
    if period is None and seg_start_day >= resolved_periods[0][0]:
        raise ValueError("配运时间轴未覆盖请求年序；不能沿用最后一运。")

    ganzhi = _year_ganzhi(match_year)
    facts = _active_segment(period, element, ganzhi[1], include_verses=True)
    selected = {
        "at": query_clock.isoformat(),
        "year": match_year,
        "ganzhi": ganzhi,
        "start_at": cuts[seg_start_day].isoformat(),
        "end_at": cuts[seg_end_day].isoformat(),
        **facts,
        "year_start_boundary": start_boundary.to_record(),
        "year_end_boundary": end_boundary.to_record(),
    }
    solar_ctx = boundary_context(
        birth,
        zone,
        birth_year,
        horizon,
        [],
    )
    return selected, solar_ctx


def build_canping_timing(
    *,
    birth: datetime,
    zone: str,
    gender: str,
    month_pillar: tuple[str, str],
    calculation: dict,
    method: str = APPENDIX,
    analysis_datetime: str | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> tuple[dict, list[dict], dict]:
    timeline = luck_timeline(birth, gender, month_pillar, zone, method)
    element = calculation["element"]
    periods = []
    for i, p in enumerate(timeline["periods"]):
        numbers = compute_number(calculation["day_palace_branch"], p["branch"], element)
        periods.append(
            {
                "index": i,
                "branch": p["branch"],
                "pillar": p["pillar"],
                "start_at": p["start"],
                "end_at": p["end"],
                "start_age": p["age_range"]["start"],
                "end_age": p["age_range"]["end"],
                "num_shun": numbers["num_shun"],
                "num_ni": numbers["num_ni"],
                "verses": _verses(element, numbers, "luck", compact=True),
            }
        )
    birth_year = get_bazi_year(birth, zone)
    horizon = 120
    has_window = window_start is not None or window_end is not None
    rows, solar_ctx, _ = _build_annual_series_data(
        birth,
        zone,
        periods,
        element,
        horizon,
        include_intervals=False,
        need_row_timestamps=has_window,
    )

    if analysis_datetime is not None:
        selected, _ = _resolve_queried_interval(
            birth=birth,
            zone=zone,
            periods=periods,
            element=element,
            analysis_datetime=analysis_datetime,
            horizon=horizon,
        )
    else:
        selected = {}

    if has_window:
        filtered_rows: list[dict[str, Any]] = []
        for row in rows:
            start_at = row.get("start_at")
            end_at = row.get("end_at")
            if not (isinstance(start_at, str) and isinstance(end_at, str)):
                continue
            if not _half_open_overlaps(start_at, end_at, window_start, window_end):
                continue
            segments = row.get("segments")
            if isinstance(segments, list):
                surviving = [
                    seg
                    for seg in segments
                    if isinstance(seg.get("start_at"), str)
                    and isinstance(seg.get("end_at"), str)
                    and _half_open_overlaps(
                        seg["start_at"], seg["end_at"], window_start, window_end
                    )
                ]
                if not surviving:
                    continue
                if len(surviving) == 1:
                    seg = surviving[0]
                    updated = {k: v for k, v in row.items() if k != "segments"}
                    updated["status"] = seg["status"]
                    updated.update(
                        {
                            k: v
                            for k, v in seg.items()
                            if k not in {"start_at", "end_at", "status"}
                        }
                    )
                    filtered_rows.append(updated)
                else:
                    filtered_rows.append({**row, "segments": surviving})
            else:
                filtered_rows.append(row)
        rows = [_compact_emitted_row(row) for row in filtered_rows]
        periods = [
            p
            for p in periods
            if isinstance(p.get("start_at"), str)
            and isinstance(p.get("end_at"), str)
            and _half_open_overlaps(
                p["start_at"], p["end_at"], window_start, window_end
            )
        ]
    series: dict[str, Any] = {
        "element": element,
        "rows": rows,
        "year_boundary": "lichun",
        "birth_pillar_year": birth_year,
        "age_policy": "sexagenary_year_ordinal; not_elapsed_age_or_lunar_new_year_age",
        "solar_context": solar_ctx,
        **({"window_start": window_start} if window_start is not None else {}),
        **({"window_end": window_end} if window_end is not None else {}),
    }
    details = {k: v for k, v in timeline.items() if k != "periods"}
    details.update(
        {
            "ruleset_id": "canping_ziping_appendix_bridge_v1",
            "ruleset_version": "1.0.0",
            "source_title": "河洛理數 史應選校訂 卷六及卷七附子平起運法",
            "source_status": "named_appendix_schedule",
            "selected": selected,
            "solar_year_context": solar_ctx,
        }
    )
    return details, periods, series
