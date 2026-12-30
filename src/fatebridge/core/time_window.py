"""Shared time-window policy SSoT, bound parsing, and interval-overlap primitives."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, ClassVar, TypeVar

from pydantic import (
    BaseModel,
    Field,
    GetJsonSchemaHandler,
    field_validator,
    model_validator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema, PydanticCustomError

from fatebridge.utils.civil_time import parse_iso_datetime, parse_strict_date_text
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.timezones import (
    exact_civil_day_bounds,
    parse_timezone_name,
    validate_local_clock,
)

WindowValue = date | datetime | str
_ItemT = TypeVar("_ItemT")

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?"
    r"(?:[Zz]|[+-]\d{2}:\d{2}(?::\d{2})?)?$"
)
_HAS_TZ_OFFSET_RE = re.compile(r"(?:[Zz]|[+-]\d{2}:\d{2}(?::\d{2})?)$")


def has_tz_offset(value: str) -> bool:
    """Return True iff the ISO string carries an explicit UTC/offset suffix."""
    return _HAS_TZ_OFFSET_RE.search(value.strip()) is not None


@dataclass(frozen=True)
class WindowPolicy:
    """Single source of truth for per-tool time-window limits, defaults, and schema metadata."""

    max_span_days: int | None = None
    max_span_hours: int | None = None
    max_span_months: int | None = None
    max_span_years: int | None = None
    max_items: int | None = None
    default_span_days: int | None = None
    default_span_hours: int | None = None
    require_both_bounds: bool = False
    min_year: int | None = None
    max_year: int | None = None
    reject_mixed_timezone: bool = False
    default_timezone_field: str | None = None
    conditional_note: str | None = None

    def default_span_timedelta(self) -> timedelta | None:
        """Return the single-bound default span as a timedelta, if configured."""
        if self.default_span_hours is not None:
            return timedelta(hours=self.default_span_hours)
        if self.default_span_days is not None:
            return timedelta(days=self.default_span_days)
        return None

    def compact_badge(self) -> str | None:
        """Return a short badge (e.g. '<=36m', '<=366d', '<=72h', '<=10y') for discovery."""
        base: str | None = None
        if self.max_span_hours is not None:
            base = f"<={self.max_span_hours}h"
        elif self.max_span_days is not None:
            base = f"<={self.max_span_days}d"
        elif self.max_span_months is not None:
            base = f"<={self.max_span_months}m"
        elif self.max_span_years is not None:
            base = f"<={self.max_span_years}y"
        elif self.max_items is not None:
            base = f"<={self.max_items} items"
        if base is None:
            return None
        notes: list[str] = []
        if self.require_both_bounds:
            notes.append("both bounds required")
        if self.conditional_note:
            notes.append(self.conditional_note)
        return f"{base} ({'; '.join(notes)})" if notes else base

    def to_schema_dict(self) -> dict[str, Any]:
        """Serialize active policy constraints for JSON Schema `x-window-policy`."""
        data: dict[str, Any] = {}
        if self.max_span_hours is not None:
            data["max_span_hours"] = self.max_span_hours
        if self.max_span_days is not None:
            data["max_span_days"] = self.max_span_days
        if self.max_span_months is not None:
            data["max_span_months"] = self.max_span_months
        if self.max_span_years is not None:
            data["max_span_years"] = self.max_span_years
        if self.max_items is not None:
            data["max_items"] = self.max_items
        if self.default_span_hours is not None:
            data["default_span_hours"] = self.default_span_hours
        if self.default_span_days is not None:
            data["default_span_days"] = self.default_span_days
        if self.require_both_bounds:
            data["require_both_bounds"] = True
        if self.min_year is not None:
            data["min_year"] = self.min_year
        if self.max_year is not None:
            data["max_year"] = self.max_year
        if self.reject_mixed_timezone:
            data["reject_mixed_timezone"] = True
        if self.conditional_note:
            data["conditional_note"] = self.conditional_note
        return data

    def describe(self) -> str:
        """Build a concise human/agent constraint clause for schema descriptions."""
        clauses: list[str] = []
        if self.max_span_hours is not None:
            clauses.append(f"Max span: {self.max_span_hours} hours")
        elif self.max_span_days is not None:
            clauses.append(f"Max span: {self.max_span_days} days")
        elif self.max_span_months is not None:
            clauses.append(f"Max span: {self.max_span_months} months")
        elif self.max_span_years is not None:
            clauses.append(f"Max span: {self.max_span_years} years")
        if self.max_items is not None:
            clauses.append(f"max items: {self.max_items}")
        if self.require_both_bounds:
            clauses.append("requires both window_start and window_end")
        elif self.default_span_hours is not None:
            clauses.append(
                f"default single-bound span: {self.default_span_hours} hours"
            )
        elif self.default_span_days is not None:
            clauses.append(f"default single-bound span: {self.default_span_days} days")
        if self.min_year is not None or self.max_year is not None:
            lo = str(self.min_year) if self.min_year is not None else "*"
            hi = str(self.max_year) if self.max_year is not None else "*"
            clauses.append(f"supported years: {lo}..{hi}")
        if self.reject_mixed_timezone:
            clauses.append("match aware vs naive/date-only bounds")
        if self.conditional_note:
            clauses.append(self.conditional_note)
        if not clauses:
            return ""
        return "; ".join(clauses) + "."


def _exceeds_max_span_years(
    start_dt: datetime, end_dt: datetime, max_years: int
) -> bool:
    target_year = start_dt.year + max_years
    if target_year > 9999:
        return False
    try:
        limit_dt = start_dt.replace(year=target_year)
    except ValueError:
        limit_dt = start_dt.replace(year=target_year, day=28)
    return end_dt > limit_dt


def _local_civil_day_bound(d: date, tz: tzinfo, *, is_end: bool) -> datetime:
    try:
        start_dt, end_dt = exact_civil_day_bounds(d, tz)
    except OverflowError as exc:
        raise ValueError("时间窗口边界超出可表示的 UTC 日期范围") from exc
    return end_dt if is_end else start_dt


def _to_utc_with_default_tz(dt: datetime, default_timezone: str | None) -> datetime:
    try:
        if dt.tzinfo is None:
            if default_timezone is not None:
                return dt.replace(
                    tzinfo=parse_timezone_name(default_timezone)
                ).astimezone(timezone.utc)
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("时间窗口边界超出可表示的 UTC 日期范围") from exc


def _civil_date_to_utc(
    d: date, *, is_end: bool, default_timezone: str | None
) -> datetime:
    if default_timezone is not None:
        tz = parse_timezone_name(default_timezone)
        try:
            return _local_civil_day_bound(d, tz, is_end=is_end).astimezone(timezone.utc)
        except OverflowError as exc:
            raise ValueError("时间窗口边界超出可表示的 UTC 日期范围") from exc
    clock = (23, 59, 59, 999999) if is_end else (0, 0, 0, 0)
    return datetime(d.year, d.month, d.day, *clock, tzinfo=timezone.utc)


def _astimezone_or_fallback(dt: datetime, zone: tzinfo) -> datetime:
    try:
        return dt.astimezone(zone)
    except OverflowError:
        return dt


def parse_window_bound(
    value: WindowValue,
    *,
    is_end: bool = False,
    default_timezone: str | None = None,
) -> datetime:
    """Parse an ISO date/datetime or Python date/datetime into a UTC-aware datetime."""
    if isinstance(value, datetime):
        return _to_utc_with_default_tz(value, default_timezone)
    if isinstance(value, date):
        return _civil_date_to_utc(
            value, is_end=is_end, default_timezone=default_timezone
        )
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("时间窗口边界不能为空")
        if _ISO_DATE_RE.fullmatch(text):
            return _civil_date_to_utc(
                parse_strict_date_text(text),
                is_end=is_end,
                default_timezone=default_timezone,
            )
        if _ISO_DATETIME_RE.fullmatch(text) is None:
            raise ValueError("时间窗口边界须为 YYYY-MM-DD 或 ISO-8601 日期时间")
        iso_text = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        return _to_utc_with_default_tz(parse_iso_datetime(iso_text), default_timezone)
    raise TypeError("时间窗口边界须为 date、datetime 或 ISO 字符串")


def _parse_window_bound_preserving_offset(
    value: WindowValue, *, is_end: bool = False
) -> tuple[datetime, bool]:
    """Parse window bound keeping any explicit offset so calendar months aren't UTC-shifted."""
    if isinstance(value, str):
        text = value.strip()
        if _ISO_DATE_RE.fullmatch(text):
            return parse_window_bound(value, is_end=is_end), False
        iso_text = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        parsed_dt = parse_iso_datetime(iso_text)
        explicit = has_tz_offset(text) and parsed_dt.tzinfo is not None
        if parsed_dt.tzinfo is None:
            parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
        return parsed_dt, explicit
    if isinstance(value, datetime):
        explicit = value.tzinfo is not None
        return (value if explicit else value.replace(tzinfo=timezone.utc)), explicit
    return parse_window_bound(value, is_end=is_end), False


def parse_local_window_bound(
    value: str, timezone_name: str, *, is_end: bool
) -> datetime:
    """Parse an ISO date/datetime string into a timezone-aware local datetime."""
    text = value.strip()
    zone = parse_timezone_name(timezone_name)
    if _ISO_DATE_RE.fullmatch(text):
        d = parse_strict_date_text(text)
        return _local_civil_day_bound(d, zone, is_end=is_end)
    iso_text = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    parsed = parse_iso_datetime(iso_text)
    if has_tz_offset(text) and parsed.tzinfo is not None:
        try:
            return parsed.astimezone(zone)
        except OverflowError as exc:
            raise ValueError("时间窗口边界超出可表示的本地日期范围") from exc
    aware = parsed.replace(tzinfo=zone)
    validate_local_clock(aware, clock_label="时间窗口边界")
    return aware


@dataclass(frozen=True)
class TimeWindow:
    """Resolved inclusive time window with both UTC and local representations."""

    start_utc: datetime
    end_utc: datetime
    start_local: datetime
    end_local: datetime
    timezone_name: str

    @classmethod
    def from_bounds(
        cls,
        window_start: str | None,
        window_end: str | None,
        *,
        policy: WindowPolicy | None = None,
        tz_name: str | None = None,
        default_span: timedelta | None = None,
    ) -> TimeWindow:
        """Resolve optional inclusive bounds into a concrete UTC + local TimeWindow."""
        if window_start is None and window_end is None:
            raise ValueError("至少需要提供 window_start 或 window_end 之一")
        resolved_tz = tz_name or "UTC"
        zone = parse_timezone_name(resolved_tz)
        effective_span = default_span or (
            policy.default_span_timedelta() if policy is not None else None
        )
        if effective_span is None:
            effective_span = timedelta(days=365)

        def _parse(val: str, *, is_end: bool) -> datetime:
            if tz_name is None:
                return parse_window_bound(val, is_end=is_end)
            return parse_local_window_bound(val, resolved_tz, is_end=is_end)

        if window_start is not None and window_end is not None:
            start_local = _parse(window_start, is_end=False)
            end_local = _parse(window_end, is_end=True)
        elif window_start is not None:
            start_local = _parse(window_start, is_end=False)
            end_local = (
                start_local.astimezone(timezone.utc) + effective_span
            ).astimezone(zone)
        else:
            assert window_end is not None
            end_local = _parse(window_end, is_end=True)
            start_local = (
                end_local.astimezone(timezone.utc) - effective_span
            ).astimezone(zone)

        start_utc = start_local.astimezone(timezone.utc)
        end_utc = end_local.astimezone(timezone.utc)
        if start_utc > end_utc:
            raise ValueError("window_start 不能晚于 window_end")
        if policy is not None:
            violation = _check_policy_span(
                start_utc, end_utc, start_local, end_local, policy
            )
            if violation is not None:
                message, constraints = violation
                raise ParameterError(
                    message,
                    [
                        {
                            "path": "window_end",
                            "code": "time_window_too_wide",
                            "constraints": constraints,
                        }
                    ],
                )
        return cls(
            start_utc=start_utc,
            end_utc=end_utc,
            start_local=start_local,
            end_local=end_local,
            timezone_name=resolved_tz,
        )

    def overlaps(
        self,
        start: WindowValue | None,
        end: WindowValue | None,
        *,
        end_exclusive: bool = False,
    ) -> bool:
        """Return True iff [start, end] (or [start, end)) overlaps this window."""
        return overlaps_window(
            start,
            end,
            self.start_utc,
            self.end_utc,
            end_exclusive=end_exclusive,
        )


def resolve_local_window_bounds(
    window_start: str | None,
    window_end: str | None,
    timezone_name: str,
    *,
    default_span: timedelta,
    policy: WindowPolicy | None = None,
) -> tuple[datetime, datetime]:
    """Resolve optional ISO window_start/window_end in local timezone."""
    try:
        win = TimeWindow.from_bounds(
            window_start,
            window_end,
            policy=policy,
            tz_name=timezone_name,
            default_span=default_span,
        )
    except ParameterError:
        raise
    except ValueError as exc:
        raise ParameterError(
            str(exc),
            [{"path": "window_end", "code": "invalid_time_window"}],
        ) from None
    return win.start_local, win.end_local


def overlaps_window(
    start: WindowValue | None,
    end: WindowValue | None,
    window_start: WindowValue | None,
    window_end: WindowValue | None,
    *,
    end_exclusive: bool = False,
) -> bool:
    """Return True iff [start, end] (or [start, end)) overlaps inclusive [window_start, window_end]."""
    ws = (
        parse_window_bound(window_start, is_end=False)
        if window_start is not None
        else None
    )
    we = parse_window_bound(window_end, is_end=True) if window_end is not None else None
    if ws is not None and we is not None and ws > we:
        return False
    s = parse_window_bound(start, is_end=False) if start is not None else None
    e = parse_window_bound(end, is_end=not end_exclusive) if end is not None else None
    if s is not None and e is not None and (s >= e if end_exclusive else s > e):
        return False
    if ws is not None and e is not None and (e <= ws if end_exclusive else e < ws):
        return False
    if we is not None and s is not None and s > we:
        return False
    return True


def filter_intervals(
    items: Iterable[_ItemT],
    window: TimeWindow | tuple[WindowValue | None, WindowValue | None],
    *,
    start_key: str | Callable[[_ItemT], WindowValue | None] = "start",
    end_key: str | Callable[[_ItemT], WindowValue | None] = "end",
    end_exclusive: bool = False,
) -> list[_ItemT]:
    """Filter interval items whose [start, end] (or [start, end)) overlaps window."""
    if isinstance(window, TimeWindow):
        ws: WindowValue | None = window.start_utc
        we: WindowValue | None = window.end_utc
    else:
        ws, we = window
    if ws is None and we is None:
        return list(items)

    def _extract(
        item: _ItemT, accessor: str | Callable[[_ItemT], WindowValue | None]
    ) -> WindowValue | None:
        if callable(accessor):
            return accessor(item)
        if isinstance(item, Mapping):
            val = item.get(accessor)
            return val if isinstance(val, (date, datetime, str)) else None
        val = getattr(item, accessor, None)
        return val if isinstance(val, (date, datetime, str)) else None

    return [
        item
        for item in items
        if overlaps_window(
            _extract(item, start_key),
            _extract(item, end_key),
            ws,
            we,
            end_exclusive=end_exclusive,
        )
    ]


def _bound_civil_year(text: str) -> int | None:
    if _ISO_DATE_RE.fullmatch(text):
        return parse_strict_date_text(text).year
    if _ISO_DATETIME_RE.fullmatch(text):
        iso_text = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        return parse_iso_datetime(iso_text).year
    return None


def _check_policy_span(
    start_utc: datetime,
    end_utc: datetime,
    start_cmp: datetime,
    end_cmp: datetime,
    policy: WindowPolicy,
    *,
    month_span_override: int | None = None,
) -> tuple[str, dict[str, int]] | None:
    span_seconds = (end_utc - start_utc).total_seconds()
    if (
        policy.max_span_hours is not None
        and span_seconds > policy.max_span_hours * 3600
    ):
        return (
            f"时间窗口跨度不能超过 {policy.max_span_hours} 小时",
            {"max_span_hours": policy.max_span_hours},
        )
    if policy.max_span_days is not None and span_seconds > policy.max_span_days * 86400:
        return (
            f"时间窗口跨度不能超过 {policy.max_span_days} 天",
            {"max_span_days": policy.max_span_days},
        )
    if policy.max_span_months is not None:
        span_months = (
            month_span_override
            if month_span_override is not None
            else (
                (end_cmp.year - start_cmp.year) * 12
                + (end_cmp.month - start_cmp.month)
                + 1
            )
        )
        if span_months > policy.max_span_months:
            return (
                f"时间窗口跨度不能超过 {policy.max_span_months} 个月",
                {"max_span_months": policy.max_span_months},
            )
    if (
        policy.max_span_years is not None
        and _exceeds_max_span_years(start_cmp, end_cmp, policy.max_span_years)
        and _exceeds_max_span_years(start_utc, end_utc, policy.max_span_years)
    ):
        return (
            f"时间窗口跨度不能超过 {policy.max_span_years} 年",
            {"max_span_years": policy.max_span_years},
        )
    return None


def _check_year_bounds(
    policy: WindowPolicy,
    start_year: int | None,
    end_year: int | None,
) -> None:
    if policy.min_year is not None:
        if start_year is not None and start_year < policy.min_year:
            raise PydanticCustomError(
                "time_window_out_of_range",
                f"时间窗口年份超出支持范围（最小 {policy.min_year} 年）",
                {"path": "window_start"},
            )
        if end_year is not None and end_year < policy.min_year:
            raise PydanticCustomError(
                "time_window_out_of_range",
                f"时间窗口年份超出支持范围（最小 {policy.min_year} 年）",
                {"path": "window_end"},
            )
    if policy.max_year is not None:
        if start_year is not None and start_year > policy.max_year:
            raise PydanticCustomError(
                "time_window_out_of_range",
                f"时间窗口年份超出支持范围（最大 {policy.max_year} 年）",
                {"path": "window_start"},
            )
        if end_year is not None and end_year > policy.max_year:
            raise PydanticCustomError(
                "time_window_out_of_range",
                f"时间窗口年份超出支持范围（最大 {policy.max_year} 年）",
                {"path": "window_end"},
            )


def _compute_validation_month_span(
    window_start: str,
    window_end: str,
    ws: datetime,
    we: datetime,
    default_zone: tzinfo | None,
) -> tuple[datetime, datetime, int]:
    if default_zone is not None:
        ws_loc = _astimezone_or_fallback(ws, default_zone)
        we_loc = _astimezone_or_fallback(we, default_zone)
        return (
            ws_loc,
            we_loc,
            (we_loc.year - ws_loc.year) * 12 + (we_loc.month - ws_loc.month) + 1,
        )
    ws_orig, ws_exp = _parse_window_bound_preserving_offset(window_start, is_end=False)
    we_orig, we_exp = _parse_window_bound_preserving_offset(window_end, is_end=True)
    same_explicit_offset = (
        ws_exp and we_exp and ws_orig.utcoffset() == we_orig.utcoffset()
    )
    if same_explicit_offset or (not ws_exp and not we_exp):
        return (
            ws,
            we,
            (we_orig.year - ws_orig.year) * 12 + (we_orig.month - ws_orig.month) + 1,
        )
    return ws, we, (we.year - ws.year) * 12 + (we.month - ws.month)


def validate_window_bounds(
    window_start: str | None,
    window_end: str | None,
    policy: WindowPolicy,
    *,
    default_timezone: str | None = None,
) -> None:
    """Validate optional window bounds against a WindowPolicy using Pydantic custom errors."""
    has_start = window_start is not None
    has_end = window_end is not None
    if not (has_start or has_end):
        return
    if policy.require_both_bounds and has_start != has_end:
        raise PydanticCustomError(
            "incomplete_time_window",
            "范围扫描须同时提供 window_start 和 window_end",
            {"path": "window_end" if has_start else "window_start"},
        )

    start_civil_year = (
        _bound_civil_year(window_start.strip()) if window_start is not None else None
    )
    end_civil_year = (
        _bound_civil_year(window_end.strip()) if window_end is not None else None
    )
    _check_year_bounds(policy, start_civil_year, end_civil_year)

    ws = (
        parse_window_bound(
            window_start, is_end=False, default_timezone=default_timezone
        )
        if window_start is not None
        else None
    )
    we = (
        parse_window_bound(window_end, is_end=True, default_timezone=default_timezone)
        if window_end is not None
        else None
    )
    if ws is not None and we is not None and ws > we:
        raise PydanticCustomError(
            "invalid_time_window",
            "window_start 不能晚于 window_end",
            {"path": "window_end"},
        )
    _check_year_bounds(
        policy,
        ws.year if (start_civil_year is None and ws is not None) else None,
        we.year if (end_civil_year is None and we is not None) else None,
    )
    if ws is None or we is None:
        return
    assert window_start is not None and window_end is not None
    default_zone = (
        parse_timezone_name(default_timezone) if default_timezone is not None else None
    )
    month_span_override: int | None = None
    if policy.max_span_months is not None:
        _, _, month_span_override = _compute_validation_month_span(
            window_start, window_end, ws, we, default_zone
        )
    ws_yr = _astimezone_or_fallback(ws, default_zone) if default_zone else ws
    we_yr = _astimezone_or_fallback(we, default_zone) if default_zone else we
    violation = _check_policy_span(
        ws, we, ws_yr, we_yr, policy, month_span_override=month_span_override
    )
    if violation is not None:
        message, constraints = violation
        raise PydanticCustomError(
            "time_window_too_wide", message, {"path": "window_end", **constraints}
        )


class TimeWindowMixin(BaseModel):
    """Shared optional inclusive time-window filter fields backed by SSoT WindowPolicy."""

    input_profile: ClassVar[str | None] = "time_window"
    profile_fields: ClassVar[tuple[str, ...] | None] = (
        "window_start",
        "window_end",
    )
    window_policy: ClassVar[WindowPolicy] = WindowPolicy()

    window_start: str | None = Field(
        default=None,
        description=(
            "Optional inclusive window start (ISO date YYYY-MM-DD or ISO-8601 datetime)."
        ),
    )
    window_end: str | None = Field(
        default=None,
        description=(
            "Optional inclusive window end (ISO date YYYY-MM-DD or ISO-8601 datetime)."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _validate_window_timezone_symmetry(cls, data: object) -> object:
        if not cls.window_policy.reject_mixed_timezone or not isinstance(data, Mapping):
            return data
        ws = data.get("window_start")
        we = data.get("window_end")
        if not (isinstance(ws, str) and isinstance(we, str)):
            return data
        ws_text = ws.strip()
        we_text = we.strip()
        if not ws_text or not we_text:
            return data
        try:
            parse_window_bound(ws_text)
            parse_window_bound(we_text)
        except ValueError:
            return data
        if has_tz_offset(ws_text) != has_tz_offset(we_text):
            raise PydanticCustomError(
                "mixed_time_window_timezone",
                "window_start 与 window_end 不能混用含时区偏移与无时区/纯日期边界；请同时省略时区或同时显式指定时区偏移",
                {"path": "window_end"},
            )
        return data

    @field_validator("window_start", "window_end", mode="before")
    @classmethod
    def _validate_window_bound_syntax(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise PydanticCustomError(
                "invalid_time_window_bound",
                "时间窗口边界须为 YYYY-MM-DD 或 ISO-8601 日期时间字符串",
            )
        text = value.strip()
        if not text:
            raise PydanticCustomError(
                "invalid_time_window_bound",
                "时间窗口边界不能为空字符串；不需要过滤请省略或传 null",
            )
        try:
            parse_window_bound(text)
        except ValueError as exc:
            raise PydanticCustomError(
                "invalid_time_window_bound",
                str(exc),
            ) from None
        return text

    @model_validator(mode="after")
    def _validate_window_policy(self) -> TimeWindowMixin:
        tz_field = self.window_policy.default_timezone_field
        default_tz: str | None = None
        if tz_field is not None:
            raw_tz = getattr(self, tz_field, None)
            if isinstance(raw_tz, str) and raw_tz.strip():
                from fatebridge.utils.timezones import parse_timezone_name

                try:
                    parse_timezone_name(raw_tz.strip())
                    default_tz = raw_tz.strip()
                except ValueError:
                    default_tz = None
        validate_window_bounds(
            self.window_start,
            self.window_end,
            self.window_policy,
            default_timezone=default_tz,
        )
        return self

    @classmethod
    def __get_pydantic_json_schema__(
        cls,
        core_schema: CoreSchema,
        handler: GetJsonSchemaHandler,
    ) -> JsonSchemaValue:
        json_schema = super().__get_pydantic_json_schema__(core_schema, handler)
        resolved = handler.resolve_ref_schema(json_schema)
        policy = cls.window_policy
        policy_dict = policy.to_schema_dict()
        if policy_dict:
            resolved["x-window-policy"] = policy_dict
        clause = policy.describe()
        props = resolved.get("properties")
        if clause and isinstance(props, dict):
            we_prop = props.get("window_end")
            if isinstance(we_prop, dict):
                base_desc = str(we_prop.get("description") or "").strip()
                if clause not in base_desc:
                    we_prop["description"] = (
                        f"{base_desc} {clause}".strip() if base_desc else clause
                    )
        if policy.require_both_bounds:
            pair_rules = [
                {
                    "if": {
                        "required": ["window_start"],
                        "properties": {"window_start": {"type": "string"}},
                    },
                    "then": {
                        "required": ["window_end"],
                        "properties": {"window_end": {"type": "string"}},
                    },
                },
                {
                    "if": {
                        "required": ["window_end"],
                        "properties": {"window_end": {"type": "string"}},
                    },
                    "then": {
                        "required": ["window_start"],
                        "properties": {"window_start": {"type": "string"}},
                    },
                },
            ]
            existing_all_of = resolved.get("allOf")
            if isinstance(existing_all_of, list):
                resolved["allOf"] = [*existing_all_of, *pair_rules]
            else:
                resolved["allOf"] = pair_rules
        return json_schema
