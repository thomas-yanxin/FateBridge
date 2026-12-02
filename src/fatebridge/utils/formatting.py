"""Shared response text, pillar representation and JSON formatting."""

import json
from collections.abc import Mapping
from datetime import datetime

from fatebridge.utils.civil_time import NominalClockLabel


def format_birth_datetime_display(
    birth_datetime: datetime | NominalClockLabel,
    include_minutes: bool = False,
    *,
    include_seconds: bool = False,
) -> str:
    """Format birth datetime for user-facing API responses."""
    label = (
        NominalClockLabel.from_local_datetime(birth_datetime)
        if isinstance(birth_datetime, datetime)
        else birth_datetime
    )
    year, month, day = label.date_parts
    hour, minute, second, microsecond = label.time_parts
    display = f"{year:04d}年{month:02d}月{day:02d}日 {hour:02d}时"
    if include_minutes or include_seconds:
        display += f"{minute:02d}分"
    if include_seconds:
        fraction = f".{microsecond:06d}" if microsecond else ""
        display += f"{second:02d}{fraction}秒"
    return display


def create_pillar_dict(
    pillars: Mapping[str, tuple[str, str] | None],
) -> dict[str, dict[str, str] | None]:
    """Name the stem and branch of each pillar (hour may be None in 3-pillar mode)."""
    hour = pillars.get("hour")
    return {
        "year": {"stem": pillars["year"][0], "branch": pillars["year"][1]},  # type: ignore[index]
        "month": {"stem": pillars["month"][0], "branch": pillars["month"][1]},  # type: ignore[index]
        "day": {"stem": pillars["day"][0], "branch": pillars["day"][1]},  # type: ignore[index]
        "hour": ({"stem": hour[0], "branch": hour[1]} if hour is not None else None),
    }


def format_json_response(
    data: object,
    *,
    compact: bool = True,
    default_str: bool = False,
) -> str:
    """Serialize JSON with Unicode text, strict NaN rejection, and the chosen spacing."""
    default_fn = str if default_str else None
    if compact:
        return json.dumps(
            data,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            default=default_fn,
        )
    return json.dumps(
        data,
        ensure_ascii=False,
        allow_nan=False,
        indent=2,
        default=default_fn,
    )
