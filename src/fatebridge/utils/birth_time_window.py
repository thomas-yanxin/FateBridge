"""Shared birth time window parsing, shichen enumeration, and sub-hour sampling."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TypedDict

from pydantic_core import PydanticCustomError
from typing_extensions import NotRequired


class ShichenCandidate(TypedDict):
    slot_id: str
    shichen: str
    branch_en: str | None
    time_range: str
    overlap_range: str
    representative_hour: int
    representative_minute: int
    is_late_zi: bool
    effective_date: NotRequired[str]
    civil_samples: NotRequired[list[str]]
    representative_second: NotRequired[int]
    birth_utc_offset: NotRequired[str | None]


_HHMM_RE = re.compile(r"([0-9]{2}):([0-9]{2})")

_SHICHEN_SLICES: tuple[tuple[str, str, str, int, int, bool], ...] = (
    ("early_zi", "子", "Zi (00:00-00:59)", 0, 59, False),
    ("chou", "丑", "Chou (01:00-02:59)", 60, 179, False),
    ("yin", "寅", "Yin (03:00-04:59)", 180, 299, False),
    ("mao", "卯", "Mao (05:00-06:59)", 300, 419, False),
    ("chen", "辰", "Chen (07:00-08:59)", 420, 539, False),
    ("si", "巳", "Si (09:00-10:59)", 540, 659, False),
    ("wu", "午", "Wu (11:00-12:59)", 660, 779, False),
    ("wei", "未", "Wei (13:00-14:59)", 780, 899, False),
    ("shen", "申", "Shen (15:00-16:59)", 900, 1019, False),
    ("you", "酉", "You (17:00-18:59)", 1020, 1139, False),
    ("xu", "戌", "Xu (19:00-20:59)", 1140, 1259, False),
    ("hai", "亥", "Hai (21:00-22:59)", 1260, 1379, False),
    ("late_zi", "晚子", "Late Zi (23:00-23:59)", 1380, 1439, True),
)


def parse_hhmm_minutes(text: str, *, path: str = "birth_time_window") -> int:
    """Parse strict HH:MM (00:00–23:59) into minutes since midnight."""
    match = _HHMM_RE.fullmatch(text)
    if match is None:
        raise PydanticCustomError(
            "invalid_birth_time_window_format",
            "birth_time_window 端点须为 HH:MM 两位格式（00:00–23:59）",
            {"path": path},
        )
    hour = int(match.group(1))
    minute = int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise PydanticCustomError(
            "invalid_birth_time_window",
            f"birth_time_window 时刻 {text!r} 超出 00:00–23:59 范围",
            {"path": path},
        )
    return hour * 60 + minute


def _format_minutes(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def validate_birth_time_window(
    value: object,
    *,
    path: str = "birth_time_window",
) -> tuple[str, str]:
    """Validate and normalize [start_HH:MM, end_HH:MM] with start <= end."""
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise PydanticCustomError(
            "invalid_birth_time_window",
            'birth_time_window 须为长度为 2 的 ["HH:MM", "HH:MM"] 数组',
            {"path": path},
        )
    items = list(value)
    if len(items) != 2 or not all(isinstance(item, str) for item in items):
        raise PydanticCustomError(
            "invalid_birth_time_window",
            'birth_time_window 须为两个 "HH:MM" 字符串 [start, end]',
            {"path": path},
        )
    start_min = parse_hhmm_minutes(items[0], path=path)
    end_min = parse_hhmm_minutes(items[1], path=path)
    if start_min > end_min:
        raise PydanticCustomError(
            "invalid_birth_time_window",
            "birth_time_window 起始时刻不能晚于结束时刻（须在同一公历日 00:00–23:59 内）",
            {"path": path},
        )
    return _format_minutes(start_min), _format_minutes(end_min)


def shichen_candidates_for_window(
    start_hm: str,
    end_hm: str,
) -> list[ShichenCandidate]:
    """Return every Chinese shichen slice overlapping [start_hm, end_hm]."""
    start_min = parse_hhmm_minutes(start_hm)
    end_min = parse_hhmm_minutes(end_hm)
    if start_min > end_min:
        raise PydanticCustomError(
            "invalid_birth_time_window",
            "birth_time_window 起始时刻不能晚于结束时刻",
            {"path": "birth_time_window"},
        )
    candidates: list[ShichenCandidate] = []
    for slot_id, label, branch_en, slot_start, slot_end, is_late_zi in _SHICHEN_SLICES:
        ov_start = max(start_min, slot_start)
        ov_end = min(end_min, slot_end)
        if ov_start > ov_end:
            continue
        rep_min = (ov_start + ov_end) // 2
        candidates.append(
            {
                "slot_id": slot_id,
                "shichen": label,
                "branch_en": branch_en,
                "time_range": f"{_format_minutes(slot_start)}-{_format_minutes(slot_end)}",
                "overlap_range": f"{_format_minutes(ov_start)}-{_format_minutes(ov_end)}",
                "representative_hour": rep_min // 60,
                "representative_minute": rep_min % 60,
                "is_late_zi": is_late_zi,
            }
        )
    return candidates


def sample_window_times(
    start_hm: str,
    end_hm: str,
    *,
    step_minutes: int = 30,
) -> list[tuple[int, int]]:
    """Sample inclusive (hour, minute) points across [start_hm, end_hm]."""
    if step_minutes <= 0:
        raise ValueError("step_minutes must be positive")
    start_min = parse_hhmm_minutes(start_hm)
    end_min = parse_hhmm_minutes(end_hm)
    if start_min > end_min:
        raise PydanticCustomError(
            "invalid_birth_time_window",
            "birth_time_window 起始时刻不能晚于结束时刻",
            {"path": "birth_time_window"},
        )
    samples: list[tuple[int, int]] = []
    cur = start_min
    while cur < end_min:
        samples.append((cur // 60, cur % 60))
        cur += step_minutes
    samples.append((end_min // 60, end_min % 60))
    return samples
