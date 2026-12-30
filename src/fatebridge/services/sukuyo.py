"""Sukuyo (27-mansion divination and Sanjiu compatibility) services."""

from __future__ import annotations

from typing import Any, Literal

from fatebridge.core.sukuyo.calendar import calendar_mansion
from fatebridge.core.sukuyo.sanjiu import (
    DistanceRule,
    candidate_relation_analysis,
    relation_between_su27,
)
from fatebridge.core.sukuyo.suzhan import build_suzhan_result
from fatebridge.core.sukuyo.texts import palace_reference
from fatebridge.utils.errors import (
    LocalClockError,
    ParameterError,
    prefix_local_clock_error,
    prefix_parameter_error,
)
from fatebridge.utils.house_systems import OfflineHouseSystem


def calculate_suzhan_analysis(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int | None = None,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_latitude: float | str | None = None,
    analysis_longitude: float | str | None = None,
    chart_variant: Literal["western", "guolao"] = "western",
    house_orientation: Literal["forward", "reverse"] = "forward",
    house_system: OfflineHouseSystem = "equal_mc",
    zodiac_type: str = "tropical",
    house_start_mode: Literal["cusp", "whole_sign"] = "cusp",
    leap_month_policy: str = "unresolved",
    natal_mansion: str | None = None,
    activity: str | None = None,
    activity_details: list[str] | None = None,
    calendar_profile: str = "t1299_fullmoon27",
    calendar_day_part: str | None = None,
    textual_pada: int | None = None,
    calendar_basis: str = "chinese_hko_utc08",
    chart_requested: bool = False,
    distance_rule: DistanceRule = "symmetric",
    birth_year: int | None = None,
    target_year: int | None = None,
    urgent: bool = False,
) -> dict[str, Any]:
    """宿占 / 宿盘分析工具。"""
    return build_suzhan_result(
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_second=analysis_second,
        analysis_timezone=analysis_timezone,
        analysis_utc_offset=analysis_utc_offset,
        analysis_latitude=analysis_latitude,
        analysis_longitude=analysis_longitude,
        chart_variant=chart_variant,
        house_orientation=house_orientation,
        house_start_mode=house_start_mode,
        house_system=house_system,
        zodiac_type=zodiac_type,
        leap_month_policy=leap_month_policy,
        natal_mansion=natal_mansion,
        activity=activity,
        activity_details=activity_details,
        calendar_profile=calendar_profile,
        calendar_day_part=calendar_day_part,
        textual_pada=textual_pada,
        calendar_basis=calendar_basis,
        chart_requested=chart_requested,
        distance_rule=distance_rule,
        birth_year=birth_year,
        target_year=target_year,
        urgent=urgent,
    )


def _format_birth_date_time(
    year: int, month: int, day: int, hour: int | None, minute: int
) -> tuple[str, str | None]:
    date_s = f"{year:04d}-{month:02d}-{day:02d}"
    time_s = f"{hour:02d}:{minute:02d}:00" if hour is not None else None
    return date_s, time_s


def _resolve_person_mansion(
    *,
    prefix: str,
    date_s: str,
    time_s: str | None,
    tz_s: str | None,
    off_s: str | None,
    win_s: list[str] | None,
    day_part: str | None,
    leap_month_policy: str,
    calendar_profile: str,
    calendar_basis: str,
) -> dict[str, object]:
    try:
        return calendar_mansion(
            date_s,
            time_s,
            tz_s,
            utc_offset=off_s,
            time_window=win_s,
            offset_field=f"{prefix}birth_utc_offset",
            timezone_field=f"{prefix}birth_timezone",
            leap_month_policy=leap_month_policy,
            calendar_profile=calendar_profile,
            calendar_day_part=day_part,
            calendar_basis=calendar_basis,
        )
    except ParameterError as exc:
        raise prefix_parameter_error(exc, prefix) from exc
    except LocalClockError as exc:
        raise prefix_local_clock_error(exc, prefix) from exc
    except ValueError as exc:
        if "Invalid birth timezone" in str(exc):
            raise ParameterError(
                str(exc),
                [{"path": f"{prefix}birth_timezone", "code": "invalid_timezone"}],
            ) from exc
        if "在该时区不存在" in str(exc):
            raise ParameterError(
                str(exc),
                [{"path": f"{prefix}birth_date", "code": "nonexistent_local_date"}],
            ) from exc
        raise


def _build_window_coverage_metadata(
    entries: tuple[tuple[str, list[str] | None, bool, dict[str, object]], ...],
) -> tuple[dict[str, object], dict[str, object]]:
    win_meta: dict[str, object] = {}
    cov_meta: dict[str, object] = {}
    for role, window, unknown, context in entries:
        if window is None and not unknown:
            continue
        support = context.get("date_support")
        dates = (
            support["possible_calendar_dates"]
            if isinstance(support, dict)
            else [context["calendar_date"]]
        )
        metadata: dict[str, object] = (
            {"window": list(window)}
            if window is not None
            else {"mode": "birth_time_unknown"}
        )
        metadata["host_date_invariant"] = len(dates) == 1
        if len(dates) > 1:
            metadata["possible_host_dates"] = dates
        if window is not None:
            win_meta[role] = metadata
        cov_meta[role] = metadata
    return win_meta, cov_meta


def calculate_sukuyo_compatibility(
    *,
    person1_name: str | None = None,
    person1_birth_year: int,
    person1_birth_month: int,
    person1_birth_day: int,
    person1_birth_hour: int | None = None,
    person1_birth_time_unknown: bool = False,
    person1_birth_time_window: list[str] | None = None,
    person1_birth_minute: int = 0,
    person1_birth_timezone: str | None = None,
    person1_birth_utc_offset: str | None = None,
    person2_name: str | None = None,
    person2_birth_year: int,
    person2_birth_month: int,
    person2_birth_day: int,
    person2_birth_hour: int | None = None,
    person2_birth_time_unknown: bool = False,
    person2_birth_time_window: list[str] | None = None,
    person2_birth_minute: int = 0,
    person2_birth_timezone: str | None = None,
    person2_birth_utc_offset: str | None = None,
    leap_month_policy: str = "unresolved",
    calendar_profile: str = "t1299_fullmoon27",
    person1_calendar_day_part: str | None = None,
    person2_calendar_day_part: str | None = None,
    person1_textual_pada: int | None = None,
    person2_textual_pada: int | None = None,
    calendar_basis: str = "chinese_hko_utc08",
    distance_rule: DistanceRule = "symmetric",
) -> dict[str, Any]:
    """按显式宿主历法月日定本命宿，依T1299三九法返回双向关系。"""
    p1_name = person1_name or "甲方"
    p2_name = person2_name or "乙方"
    p1_date, p1_time = _format_birth_date_time(
        person1_birth_year,
        person1_birth_month,
        person1_birth_day,
        person1_birth_hour,
        person1_birth_minute,
    )
    p2_date, p2_time = _format_birth_date_time(
        person2_birth_year,
        person2_birth_month,
        person2_birth_day,
        person2_birth_hour,
        person2_birth_minute,
    )
    contexts = [
        _resolve_person_mansion(
            prefix=prefix,
            date_s=date_s,
            time_s=time_s,
            tz_s=tz_s,
            off_s=off_s,
            win_s=win_s,
            day_part=day_part,
            leap_month_policy=leap_month_policy,
            calendar_profile=calendar_profile,
            calendar_basis=calendar_basis,
        )
        for prefix, date_s, time_s, tz_s, off_s, win_s, day_part in (
            (
                "person1_",
                p1_date,
                p1_time,
                person1_birth_timezone,
                person1_birth_utc_offset,
                person1_birth_time_window,
                person1_calendar_day_part,
            ),
            (
                "person2_",
                p2_date,
                p2_time,
                person2_birth_timezone,
                person2_birth_utc_offset,
                person2_birth_time_window,
                person2_calendar_day_part,
            ),
        )
    ]

    people = [
        {
            "name": name,
            "natal_su27": context["natal_su27"],
            "calendar": context,
            "palace_reference": palace_reference(context, pada),
        }
        for name, context, pada in zip(
            (p1_name, p2_name),
            contexts,
            (person1_textual_pada, person2_textual_pada),
        )
    ]
    first, second = (p["natal_su27"] for p in people)

    resolved = isinstance(first, str) and isinstance(second, str)
    partial_calendar = any(ctx.get("status") == "partial" for ctx in contexts)
    is_partial = not resolved or partial_calendar
    forward = (
        relation_between_su27(first, second, distance_rule=distance_rule)
        if isinstance(first, str) and isinstance(second, str)
        else {}
    )
    reverse = (
        relation_between_su27(second, first, distance_rule=distance_rule)
        if isinstance(first, str) and isinstance(second, str)
        else {}
    )
    candidate_analysis = candidate_relation_analysis(
        contexts[0], contexts[1], distance_rule=distance_rule
    )
    result: dict[str, object] = {
        "analysis_type": "宿曜双人相性 / T1299三九法",
        "status": "partial" if is_partial else "complete",
        "su27_basis": contexts[0]["mansion_method_id"],
        "person1": people[0],
        "person2": people[1],
        "pair": forward["pair"] if forward else None,
        "person1_to_person2": forward,
        "person2_to_person1": reverse,
        "candidate_relation_analysis": candidate_analysis,
    }
    if is_partial:
        unavail: list[str] = []
        if first is None:
            unavail.append("person1.natal_su27")
        if second is None:
            unavail.append("person2.natal_su27")
        if not resolved:
            unavail.extend(["pair", "person1_to_person2", "person2_to_person1"])
        result["unavailable_fields"] = unavail
    if calendar_basis != "chinese_hko_utc08":
        result["calendar_basis"] = calendar_basis
    win_meta, cov_meta = _build_window_coverage_metadata(
        (
            (
                "person1",
                person1_birth_time_window,
                person1_birth_time_unknown,
                contexts[0],
            ),
            (
                "person2",
                person2_birth_time_window,
                person2_birth_time_unknown,
                contexts[1],
            ),
        )
    )
    if win_meta:
        result["birth_time_window"] = win_meta
    if cov_meta:
        cov_mode = "birth_time_window" if win_meta else "birth_time_unknown"
        result["coverage"] = {"mode": cov_mode, "persons": cov_meta}
    return result
