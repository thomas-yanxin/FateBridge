"""Zi Wei Dou Shu calculation services."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any

from fatebridge.core.almanac import GAN
from fatebridge.core.execution_context import current_datetime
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
    clock_fold: int | None = None
    clock_offset: str | None = None
    if clock_now is not None and analysis_hour is None:
        clock_fold = clock_now.fold
        offset = clock_now.utcoffset()
        clock_offset = format_utc_offset(offset) if offset is not None else None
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
            clock_fold,
            clock_offset,
        ),
        {
            "basis": basis,
            "provided_fields": provided,
            "defaulted_from_clock": defaulted,
            "fixed_defaults": fixed,
        },
    )


def calculate_ziwei_birth(
    person: PersonInfo,
    *,
    school: str = DEFAULT_ZIWEI_SCHOOL,
    astro_type: str = DEFAULT_ZIWEI_ASTRO_TYPE,
    rule_profile: str = DEFAULT_ZIWEI_PROFILE,
    sihua_source: str = "rule_profile",
    brightness_source: ZiweiBrightnessSource = "rule_profile",
    day_divide: str = DEFAULT_ZIWEI_DAY_DIVIDE,
    year_divide: str = DEFAULT_ZIWEI_YEAR_DIVIDE,
    birth_utc_offset: str | None = None,
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None = None,
) -> dict[str, Any]:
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
        year_divide=year_divide,
        natal_leap_month_policy=natal_leap_month_policy,
        include_calendar_basis=True,
    )
    return {
        "analysis_type": "紫微斗数命盘",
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
    school: str = DEFAULT_ZIWEI_SCHOOL,
    astro_type: str = DEFAULT_ZIWEI_ASTRO_TYPE,
    natal_leap_month_policy: ZiweiNatalLeapMonthPolicy | None = None,
    rule_profile: str = DEFAULT_ZIWEI_PROFILE,
    sihua_source: str = "rule_profile",
    brightness_source: ZiweiBrightnessSource = "rule_profile",
    day_divide: str = DEFAULT_ZIWEI_DAY_DIVIDE,
    year_divide: str = DEFAULT_ZIWEI_YEAR_DIVIDE,
    horoscope_divide: str = DEFAULT_ZIWEI_HOROSCOPE_DIVIDE,
    age_divide: str = DEFAULT_ZIWEI_AGE_DIVIDE,
    scopes: Sequence[ZiweiScopeName] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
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
        year_divide=year_divide,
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
    return {
        "analysis_type": "紫微斗数运限",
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


def calculate_ziwei_rules(
    year_stem: str | None = None,
    *,
    school: str = DEFAULT_ZIWEI_SCHOOL,
    astro_type: str = DEFAULT_ZIWEI_ASTRO_TYPE,
    rule_profile: str = DEFAULT_ZIWEI_PROFILE,
    sihua_source: str = "rule_profile",
    brightness_source: ZiweiBrightnessSource = "rule_profile",
    day_divide: str = DEFAULT_ZIWEI_DAY_DIVIDE,
    year_divide: str = DEFAULT_ZIWEI_YEAR_DIVIDE,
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
        year_divide=year_divide,
    )
    payload["engine"] = "fatebridge-offline"
    return {
        "analysis_type": "紫微规则库",
        **payload,
    }
