"""Shared UTC-normalized time-window parsing and interval-overlap primitives."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

from fatebridge.utils.civil_time import parse_iso_datetime, parse_strict_date_text

WindowValue = date | datetime | str

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?"
    r"(?:[Zz]|[+-]\d{2}:\d{2}(?::\d{2})?)?$"
)


def parse_window_bound(value: WindowValue, *, is_end: bool = False) -> datetime:
    """Parse an ISO date/datetime or Python date/datetime into a UTC-aware datetime."""
    if isinstance(value, datetime):
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )
    if isinstance(value, date):
        if is_end:
            return datetime(
                value.year,
                value.month,
                value.day,
                23,
                59,
                59,
                999999,
                tzinfo=timezone.utc,
            )
        return datetime(
            value.year, value.month, value.day, 0, 0, 0, 0, tzinfo=timezone.utc
        )
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("时间窗口边界不能为空")
        if _ISO_DATE_RE.fullmatch(text):
            parsed_date = parse_strict_date_text(text)
            if is_end:
                return datetime(
                    parsed_date.year,
                    parsed_date.month,
                    parsed_date.day,
                    23,
                    59,
                    59,
                    999999,
                    tzinfo=timezone.utc,
                )
            return datetime(
                parsed_date.year,
                parsed_date.month,
                parsed_date.day,
                0,
                0,
                0,
                0,
                tzinfo=timezone.utc,
            )
        if _ISO_DATETIME_RE.fullmatch(text) is None:
            raise ValueError("时间窗口边界须为 YYYY-MM-DD 或 ISO-8601 日期时间")
        iso_text = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        parsed_dt = parse_iso_datetime(iso_text)
        return (
            parsed_dt.replace(tzinfo=timezone.utc)
            if parsed_dt.tzinfo is None
            else parsed_dt.astimezone(timezone.utc)
        )
    raise TypeError("时间窗口边界须为 date、datetime 或 ISO 字符串")


def overlaps_window(
    start: WindowValue | None,
    end: WindowValue | None,
    window_start: WindowValue | None,
    window_end: WindowValue | None,
) -> bool:
    """Return True iff [start, end] overlaps inclusive [window_start, window_end]."""
    ws = (
        parse_window_bound(window_start, is_end=False)
        if window_start is not None
        else None
    )
    we = parse_window_bound(window_end, is_end=True) if window_end is not None else None
    if ws is not None and we is not None and ws > we:
        return False
    s = parse_window_bound(start, is_end=False) if start is not None else None
    e = parse_window_bound(end, is_end=True) if end is not None else None
    if s is not None and e is not None and s > e:
        return False
    if ws is not None and e is not None and e < ws:
        return False
    if we is not None and s is not None and s > we:
        return False
    return True
