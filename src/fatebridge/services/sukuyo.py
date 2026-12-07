"""Sukuyo (27-mansion divination and Sanjiu compatibility) services."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Literal

from fatebridge.core.sukuyo.calendar import _basis_parameters as basis_parameters
from fatebridge.core.sukuyo.calendar import calendar_mansion
from fatebridge.core.sukuyo.sanjiu import (
    DistanceRule,
    candidate_relation_analysis,
    relation_between_su27,
)
from fatebridge.core.sukuyo.suzhan import build_suzhan_result
from fatebridge.core.sukuyo.texts import palace_reference
from fatebridge.utils.birth_time_window import sample_window_times
from fatebridge.utils.civil_clock import resolve_civil_day_probes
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


def _resolve_sukuyo_window_time(
    *,
    year: int,
    month: int,
    day: int,
    hour: int | None,
    minute: int,
    tz: str | None,
    window: list[str] | None,
    offset_hours: int,
) -> tuple[str | None, dict[str, Any] | None]:
    if window is None:
        return (f"{hour:02d}:{minute:02d}:00" if hour is not None else None), None
    pts = tuple(
        (h, m, 0) for h, m in sample_window_times(window[0], window[1], step_minutes=30)
    )
    probes = resolve_civil_day_probes(year, month, day, tz or "+08:00", pts)
    host_dates = {
        (
            dt.replace(tzinfo=None)
            + timedelta(hours=offset_hours)
            - (dt.utcoffset() or timedelta(0))
        ).date()
        for _, dt in probes
    }
    if len(host_dates) == 1:
        h0, m0, _ = pts[0]
        return f"{h0:02d}:{m0:02d}:00", {
            "window": list(window),
            "sample_count": len(probes),
            "host_date_invariant": True,
        }
    return None, {
        "window": list(window),
        "sample_count": len(probes),
        "host_date_invariant": False,
        "possible_host_dates": [d.isoformat() for d in sorted(host_dates)],
    }


def calculate_sukuyo_compatibility(
    *,
    person1_name: str | None = None,
    person1_birth_year: int,
    person1_birth_month: int,
    person1_birth_day: int,
    person1_birth_hour: int | None = None,
    person1_birth_time_window: list[str] | None = None,
    person1_birth_minute: int = 0,
    person1_birth_timezone: str | None = None,
    person2_name: str | None = None,
    person2_birth_year: int,
    person2_birth_month: int,
    person2_birth_day: int,
    person2_birth_hour: int | None = None,
    person2_birth_time_window: list[str] | None = None,
    person2_birth_minute: int = 0,
    person2_birth_timezone: str | None = None,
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
    basis_offset, _, _, _ = basis_parameters(calendar_basis)
    p1_date = (
        f"{person1_birth_year:04d}-{person1_birth_month:02d}-{person1_birth_day:02d}"
    )
    p1_time, p1_win_meta = _resolve_sukuyo_window_time(
        year=person1_birth_year,
        month=person1_birth_month,
        day=person1_birth_day,
        hour=person1_birth_hour,
        minute=person1_birth_minute,
        tz=person1_birth_timezone,
        window=person1_birth_time_window,
        offset_hours=basis_offset,
    )
    p2_date = (
        f"{person2_birth_year:04d}-{person2_birth_month:02d}-{person2_birth_day:02d}"
    )
    p2_time, p2_win_meta = _resolve_sukuyo_window_time(
        year=person2_birth_year,
        month=person2_birth_month,
        day=person2_birth_day,
        hour=person2_birth_hour,
        minute=person2_birth_minute,
        tz=person2_birth_timezone,
        window=person2_birth_time_window,
        offset_hours=basis_offset,
    )
    contexts = [
        calendar_mansion(
            p1_date,
            p1_time,
            person1_birth_timezone,
            leap_month_policy=leap_month_policy,
            calendar_profile=calendar_profile,
            calendar_day_part=person1_calendar_day_part,
            calendar_basis=calendar_basis,
        ),
        calendar_mansion(
            p2_date,
            p2_time,
            person2_birth_timezone,
            leap_month_policy=leap_month_policy,
            calendar_profile=calendar_profile,
            calendar_day_part=person2_calendar_day_part,
            calendar_basis=calendar_basis,
        ),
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

    basis_parameters(calendar_basis)
    resolved = first is not None and second is not None
    forward: dict[str, Any] = (
        relation_between_su27(first, second, distance_rule=distance_rule)
        if resolved and first is not None and second is not None
        else {}
    )
    reverse: dict[str, Any] = (
        relation_between_su27(second, first, distance_rule=distance_rule)
        if resolved and first is not None and second is not None
        else {}
    )
    candidate_analysis = candidate_relation_analysis(
        contexts[0], contexts[1], distance_rule=distance_rule
    )
    result: dict[str, Any] = {
        "analysis_type": "宿曜双人相性 / T1299三九法",
        "status": "computed" if resolved else "partial",
        "su27_basis": contexts[0]["mansion_method_id"],
        "person1": people[0],
        "person2": people[1],
        "pair": forward["pair"] if forward else None,
        "person1_to_person2": forward,
        "person2_to_person1": reverse,
        "candidate_relation_analysis": candidate_analysis,
    }
    if calendar_basis != "chinese_hko_utc08":
        result["calendar_basis"] = calendar_basis
    win_meta = {
        k: v
        for k, v in (("person1", p1_win_meta), ("person2", p2_win_meta))
        if v is not None
    }
    if win_meta:
        result["birth_time_window"] = win_meta
        result["coverage"] = {"mode": "birth_time_window", "persons": win_meta}
    return result
