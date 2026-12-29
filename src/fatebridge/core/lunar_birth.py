"""Shared lunar birthday resolution for request models across core/requests and core/fengshui."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date

from pydantic_core import PydanticCustomError

from fatebridge.core.lunar_converter import lunar_to_solar
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.timezones import (
    coerce_integral_clock_int,
    parse_timezone_name,
)

_LUNAR_DATE_TEXT_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")

_LUNAR_ERROR_PATHS: dict[str, str] = {
    "lunar_year": "birth_year",
    "lunar_month": "birth_month",
    "lunar_day": "birth_day",
    "is_leap_month": "birth_is_leap_month",
}


def resolve_lunar_birth_inputs(data: object, *, prefix: str = "") -> object:
    """Resolve optional {prefix}birth_calendar='lunar' inputs into Gregorian solar birth fields."""
    if not isinstance(data, Mapping):
        return data
    cal_field = f"{prefix}birth_calendar"
    leap_field = f"{prefix}birth_is_leap_month"
    date_field = f"{prefix}birth_date"
    year_field = f"{prefix}birth_year"
    month_field = f"{prefix}birth_month"
    day_field = f"{prefix}birth_day"
    tz_field = f"{prefix}birth_timezone"
    place_field = f"{prefix}birth_place"

    birth_calendar = data.get(cal_field)
    birth_is_leap_month = data.get(leap_field)
    if birth_calendar is None or birth_calendar == "solar":
        if birth_is_leap_month is not None:
            raise PydanticCustomError(
                "invalid_lunar_options",
                f"{leap_field} 仅在 {cal_field}='lunar' 时有效",
                {"path": leap_field},
            )
        return data
    if birth_calendar != "lunar":
        raise PydanticCustomError(
            "invalid_lunar_options",
            f"{cal_field} 仅支持 'solar' 或 'lunar'",
            {"path": cal_field},
        )
    if birth_is_leap_month is not None and not isinstance(birth_is_leap_month, bool):
        raise PydanticCustomError(
            "invalid_lunar_options",
            f"{leap_field} 须为布尔值（true / false / null）",
            {"path": leap_field},
        )

    raw_date = data.get(date_field)
    if isinstance(raw_date, date):
        raw_date = raw_date.isoformat()
    ly = data.get(year_field)
    lm = data.get(month_field)
    ld = data.get(day_field)
    if raw_date is not None:
        if not isinstance(raw_date, str):
            return data
        match = _LUNAR_DATE_TEXT_RE.match(raw_date)
        if match is None:
            raise PydanticCustomError(
                "invalid_birth_date_format",
                f"{date_field} 须为 YYYY-MM-DD 格式",
                {"path": date_field},
            )
        lunar_year, lunar_month, lunar_day = (
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)),
        )
        for comp, val, field_name in (
            (ly, lunar_year, year_field),
            (lm, lunar_month, month_field),
            (ld, lunar_day, day_field),
        ):
            if comp is None:
                continue
            coerced = coerce_integral_clock_int(comp)
            if coerced is None:
                raise PydanticCustomError(
                    "invalid_lunar_options",
                    f"{field_name} 须为有效整数",
                    {"path": field_name},
                )
            if coerced != val:
                raise PydanticCustomError(
                    "conflicting_birth_date",
                    f"{date_field} 与 {field_name} 不一致",
                    {"path": date_field},
                )
    else:
        cy = coerce_integral_clock_int(ly)
        cm = coerce_integral_clock_int(lm)
        cd = coerce_integral_clock_int(ld)
        for raw, coerced, field_name in (
            (ly, cy, year_field),
            (lm, cm, month_field),
            (ld, cd, day_field),
        ):
            if raw is not None and coerced is None:
                raise PydanticCustomError(
                    "invalid_lunar_options",
                    f"{field_name} 须为有效整数",
                    {"path": field_name},
                )
        if cy is None or cm is None or cd is None:
            raise PydanticCustomError(
                "invalid_lunar_options",
                f"{cal_field}='lunar' 需要提供 {date_field} 或完整的农历 {year_field}/{month_field}/{day_field}",
                {"path": cal_field},
            )
        lunar_year, lunar_month, lunar_day = cy, cm, cd

    tz_name = "Asia/Shanghai"
    raw_tz = data.get(tz_field)
    if isinstance(raw_tz, str) and raw_tz.strip():
        stripped_tz = raw_tz.strip()
        try:
            parse_timezone_name(stripped_tz, issue_path=tz_field)
            tz_name = stripped_tz
        except (ValueError, ParameterError) as exc:
            raise PydanticCustomError(
                "invalid_timezone",
                str(exc),
                {"path": tz_field},
            ) from exc
    else:
        raw_place = data.get(place_field)
        if (
            isinstance(raw_place, str)
            and raw_place.strip()
            and raw_place.strip() != "未提供"
        ):
            from fatebridge.utils.places import resolve_birth_place_context

            try:
                place_tz = resolve_birth_place_context(raw_place.strip()).timezone
            except (ParameterError, ValueError):
                place_tz = None
            if place_tz:
                tz_name = place_tz

    try:
        converted = lunar_to_solar(
            lunar_year,
            lunar_month,
            lunar_day,
            is_leap_month=birth_is_leap_month,
            timezone=tz_name,
        )
    except ParameterError as err:
        issue = err.issues[0] if err.issues else {}
        code = str(issue.get("code") or "invalid_lunar_options")
        raw_path = str(issue.get("path") or "birth_calendar")
        mapped_path = (
            f"{prefix}{_LUNAR_ERROR_PATHS[raw_path]}"
            if raw_path in _LUNAR_ERROR_PATHS
            else cal_field
        )
        raise PydanticCustomError(
            code,
            str(err),
            {"path": mapped_path},
        ) from err

    if converted["status"] == "partial":
        candidates = [
            {
                "solar_date": str(item["solar_date"]),
                "is_leap_month": bool(item["is_leap_month"]),
                "lunar_display": str(item["lunar_display"]),
            }
            for item in converted["candidates"]
        ]
        raise PydanticCustomError(
            "ambiguous_lunar_leap_month",
            f"农历 {lunar_year} 年有闰{lunar_month}月且本命盘无法自动消歧；"
            f"请显式指定 {leap_field}=True 或 False。",
            {"path": leap_field, "candidates": candidates},
        )

    updated = dict(data)
    solar_y = converted["solar_year"]
    solar_m = converted["solar_month"]
    solar_d = converted["solar_day"]
    assert solar_y is not None and solar_m is not None and solar_d is not None
    target_solar = date(int(solar_y), int(solar_m), int(solar_d))
    from fatebridge.utils.timezones import align_overseas_lunar_from_mapping

    try:
        target_solar = align_overseas_lunar_from_mapping(
            target_solar,
            tz_name,
            data,
            prefix=prefix,
            stem="birth_",
            tz_field=tz_field,
        )
    except ParameterError as err:
        issue = err.issues[0] if err.issues else {}
        code = str(issue.get("code") or "invalid_lunar_birth_window")
        mapped_path = str(issue.get("path") or f"{prefix}birth_time_window")
        raise PydanticCustomError(
            code,
            str(err),
            {"path": mapped_path},
        ) from err
    updated[date_field] = target_solar.isoformat()
    updated[year_field] = target_solar.year
    updated[month_field] = target_solar.month
    updated[day_field] = target_solar.day
    return updated
