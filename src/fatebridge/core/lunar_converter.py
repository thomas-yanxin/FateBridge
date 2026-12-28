"""Deterministic Lunar-to-Solar date converter over the 1900-2100 supported span."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Literal, TypedDict

from fatebridge.core.almanac import (
    LUNAR_DAY_NAMES,
    LUNAR_MONTH_NAMES,
    LUNAR_PREFIX_START,
    LUNAR_SUPPLEMENT_END,
    LUNAR_SUPPORTED_SOLAR_END,
    LUNAR_SUPPORTED_SOLAR_START,
    LUNAR_YEAR_INFO_CORRECTIONS,
    LunarDate,
    _format_lunar_year,
    _later_lunar_source,
    _load_1900_prefix,
    _load_2100_supplement,
    _lunar_date_from_solar,
    _prefix_lunar_source,
    get_day_ganzhi,
    historical_timezone_advisory,
    lunar_supported_range_message,
)
from fatebridge.utils.data import year_ganzhi
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.timezones import parse_timezone_name

LUNAR_CONVERTER_METHOD_ID = "deterministic_lunar_to_solar_v1"
LUNAR_SUPPORTED_YEAR_MIN = 1899
LUNAR_SUPPORTED_YEAR_MAX = 2100


class LunarSolarCandidate(TypedDict, total=False):
    solar_date: str
    solar_year: int
    solar_month: int
    solar_day: int
    lunar_year: int
    lunar_month: int
    lunar_day: int
    is_leap_month: bool
    month_length_days: int | None
    lunar_year_cn: str
    lunar_month_cn: str
    lunar_day_cn: str
    lunar_display: str
    day_ganzhi: str
    lunar_year_ganzhi: str
    conversion_source: dict[str, str]
    timezone_advisory: dict[str, str | float]


class LunarAuditProvenance(TypedDict):
    method_id: str
    supported_range: dict[str, str]
    corrected_lunar_years: list[int]


class LunarToSolarResult(TypedDict):
    analysis_type: Literal["lunar_to_solar"]
    status: Literal["complete", "partial"]
    leap_month_ambiguous: bool
    lunar_year: int
    lunar_month: int
    lunar_day: int
    is_leap_month_input: bool | None
    timezone: str
    solar_date: str | None
    solar_year: int | None
    solar_month: int | None
    solar_day: int | None
    candidates: list[LunarSolarCandidate]
    lunar_calendar_support: dict[str, object]
    provenance: LunarAuditProvenance


# (solar_start, max_supported_day_in_month, full_month_length_or_None)
_MonthSpan = tuple[date, int, int | None]


@lru_cache(maxsize=1)
def _build_lunar_reverse_index() -> (
    tuple[dict[tuple[int, int, bool], _MonthSpan], dict[int, int]]
):
    """Build exact reverse index from the same tables used by core.almanac."""
    if LunarDate is None:  # pragma: no cover - installed environments supply lunardate
        raise RuntimeError("离线农历换算不可用")

    months: dict[tuple[int, int, bool], _MonthSpan] = {}
    leap_months: dict[int, int] = {}

    # 1. PMO 1900 January prefix (lunar 1899-12, days 1..30)
    prefix = _load_1900_prefix()
    months[(int(prefix["lunar_year"]), int(prefix["lunar_month"]), False)] = (
        LUNAR_PREFIX_START,
        30,
        30,
    )

    # 2. 1900-2099 via lunardate + LUNAR_YEAR_INFO_CORRECTIONS
    for year in range(1900, 2100):
        corrected = LUNAR_YEAR_INFO_CORRECTIONS.get(year)
        if corrected is not None:
            leap_month = corrected & 0xF
            if leap_month:
                leap_months[year] = leap_month
            cursor = LunarDate(year, 1, 1).to_solar_date()
            for month in range(1, 13):
                for is_leap in (False, True) if month == leap_month else (False,):
                    bit = 16 if is_leap else 16 - month
                    length = 29 + ((corrected >> bit) & 1)
                    months[(year, month, is_leap)] = (cursor, length, length)
                    cursor += timedelta(days=length)
        else:
            leap_month = int(LunarDate.leap_month_for_year(year) or 0)
            if leap_month:
                leap_months[year] = leap_month
            for month in range(1, 13):
                for is_leap in (False, True) if month == leap_month else (False,):
                    start = LunarDate(year, month, 1, is_leap).to_solar_date()
                    try:
                        LunarDate(year, month, 30, is_leap).to_solar_date()
                        length = 30
                    except ValueError:
                        length = 29
                    months[(year, month, is_leap)] = (start, length, length)

    # 3. HKO 2100 supplement (lunar 2100, months 1..12 up to 2100-12-31)
    starts, sup_months, sup_leap, sup_year, _ = _load_2100_supplement()
    for idx, month in enumerate(sup_months):
        is_leap = sup_leap[idx]
        if idx + 1 < len(starts):
            length = (starts[idx + 1] - starts[idx]).days
            months[(sup_year, month, is_leap)] = (starts[idx], length, length)
        else:
            # Month 12 begins on 2100-12-31 (supported range ends 2100-12-31).
            supported_days = (LUNAR_SUPPLEMENT_END - starts[idx]).days + 1
            months[(sup_year, month, is_leap)] = (starts[idx], supported_days, None)

    return months, leap_months


def leap_month_for_lunar_year(lunar_year: int) -> int | None:
    """Return the leap month number (1..12) for a lunar year, or None if none."""
    _, leap_months = _build_lunar_reverse_index()
    return leap_months.get(lunar_year)


def _build_candidate(
    *,
    solar_date: date,
    lunar_year: int,
    lunar_month: int,
    lunar_day: int,
    is_leap_month: bool,
    month_length_days: int | None,
    timezone_name: str,
) -> LunarSolarCandidate:
    # Self-check round-trip against forward converter in core.almanac.
    forward = _lunar_date_from_solar(solar_date)
    if (
        forward.year,
        forward.month,
        forward.day,
        bool(forward.isLeapMonth),
    ) != (lunar_year, lunar_month, lunar_day, is_leap_month):
        raise RuntimeError(
            f"农历逆向查表与正向换算不一致: {solar_date.isoformat()} -> {forward}"
        )

    year_cn = _format_lunar_year(lunar_year)
    month_cn = f"{'闰' if is_leap_month else ''}{LUNAR_MONTH_NAMES[lunar_month]}"
    day_cn = LUNAR_DAY_NAMES[lunar_day]
    y_stem, y_branch = year_ganzhi(lunar_year)

    candidate: LunarSolarCandidate = {
        "solar_date": solar_date.isoformat(),
        "solar_year": solar_date.year,
        "solar_month": solar_date.month,
        "solar_day": solar_date.day,
        "lunar_year": lunar_year,
        "lunar_month": lunar_month,
        "lunar_day": lunar_day,
        "is_leap_month": is_leap_month,
        "month_length_days": month_length_days,
        "lunar_year_cn": year_cn,
        "lunar_month_cn": month_cn,
        "lunar_day_cn": day_cn,
        "lunar_display": f"{month_cn}{day_cn}",
        "day_ganzhi": get_day_ganzhi(solar_date.year, solar_date.month, solar_date.day),
        "lunar_year_ganzhi": f"{y_stem}{y_branch}",
    }

    source = _prefix_lunar_source(solar_date) or _later_lunar_source(solar_date)
    if source is not None:
        candidate["conversion_source"] = source

    from fatebridge.utils.civil_clock import local_interval_preimages

    tz = parse_timezone_name(timezone_name)
    start = datetime.combine(solar_date, datetime.min.time())
    if not local_interval_preimages(start, start + timedelta(days=1), tz):
        candidate["timezone_advisory"] = {
            "code": "nonexistent_local_date",
            "message": f"{timezone_name} 跳过了该公历日，无法在当地选择这一天的钟时。",
        }
        return candidate
    noon = start.replace(hour=12, tzinfo=tz)
    advisory = historical_timezone_advisory(noon, timezone_name)
    if advisory is not None:
        candidate["timezone_advisory"] = {
            k: v for k, v in advisory.items() if isinstance(v, (str, float, int))
        }
    return candidate


def lunar_to_solar(
    lunar_year: int,
    lunar_month: int,
    lunar_day: int,
    *,
    is_leap_month: bool | None = None,
    timezone: str = "Asia/Shanghai",
) -> LunarToSolarResult:
    """Convert a lunar calendar date to Gregorian solar date(s) deterministically.

    When `is_leap_month is None` and the lunar year contains a leap month matching
    `lunar_month` where `lunar_day` is valid in both the regular and leap month,
    returns `status="partial"` with `leap_month_ambiguous=True` and both candidates.
    """
    try:
        parse_timezone_name(timezone)
    except ValueError as error:
        raise ParameterError(
            f"无效时区: {timezone!r}",
            [{"path": "timezone", "code": "invalid_timezone"}],
        ) from error

    if not LUNAR_SUPPORTED_YEAR_MIN <= lunar_year <= LUNAR_SUPPORTED_YEAR_MAX:
        raise ParameterError(
            f"农历年份须在 {LUNAR_SUPPORTED_YEAR_MIN}–{LUNAR_SUPPORTED_YEAR_MAX} 之间；"
            + lunar_supported_range_message(),
            [{"path": "lunar_year", "code": "out_of_supported_range"}],
        )
    if not 1 <= lunar_month <= 12:
        raise ParameterError(
            f"农历月份须在 1–12 之间，收到 {lunar_month}",
            [{"path": "lunar_month", "code": "invalid_lunar_month"}],
        )
    if not 1 <= lunar_day <= 30:
        raise ParameterError(
            f"农历日期须在 1–30 之间，收到 {lunar_day}",
            [{"path": "lunar_day", "code": "invalid_lunar_day"}],
        )

    months, leap_months = _build_lunar_reverse_index()
    year_leap_month = leap_months.get(lunar_year)

    if is_leap_month is True and year_leap_month != lunar_month:
        raise ParameterError(
            f"农历 {lunar_year} 年没有闰{lunar_month}月",
            [{"path": "is_leap_month", "code": "invalid_lunar_leap_month"}],
        )

    regular_span = months.get((lunar_year, lunar_month, False))
    leap_span = months.get((lunar_year, lunar_month, True))

    if regular_span is None and leap_span is None:
        raise ParameterError(
            f"农历 {lunar_year} 年 {lunar_month} 月超出离线支持范围；"
            + lunar_supported_range_message(),
            [{"path": "lunar_month", "code": "out_of_supported_range"}],
        )

    if is_leap_month is False:
        assert regular_span is not None
        start, max_supported_day, full_length = regular_span
        if lunar_day > max_supported_day:
            if full_length is None:
                raise ParameterError(
                    f"农历 {lunar_year} 年 {lunar_month} 月第 {lunar_day} 日超出支持范围；"
                    + lunar_supported_range_message(),
                    [{"path": "lunar_day", "code": "out_of_supported_range"}],
                )
            raise ParameterError(
                f"农历 {lunar_year} 年{LUNAR_MONTH_NAMES[lunar_month]}只有 {full_length} 天，没有第 {lunar_day} 日",
                [{"path": "lunar_day", "code": "invalid_lunar_day"}],
            )
        selected = [(False, start + timedelta(days=lunar_day - 1), full_length)]
    elif is_leap_month is True:
        assert leap_span is not None
        start, max_supported_day, full_length = leap_span
        if lunar_day > max_supported_day:
            raise ParameterError(
                f"农历 {lunar_year} 年闰{LUNAR_MONTH_NAMES[lunar_month]}只有 {full_length} 天，没有第 {lunar_day} 日",
                [{"path": "lunar_day", "code": "invalid_lunar_day"}],
            )
        selected = [(True, start + timedelta(days=lunar_day - 1), full_length)]
    else:
        # is_leap_month is None: collect every valid month (regular and/or leap).
        selected = []
        if regular_span is not None:
            r_start, r_max, r_len = regular_span
            if lunar_day <= r_max:
                selected.append((False, r_start + timedelta(days=lunar_day - 1), r_len))
        if leap_span is not None:
            l_start, l_max, l_len = leap_span
            if lunar_day <= l_max:
                selected.append((True, l_start + timedelta(days=lunar_day - 1), l_len))
        if not selected:
            if regular_span is not None and regular_span[2] is None:
                raise ParameterError(
                    f"农历 {lunar_year} 年 {lunar_month} 月第 {lunar_day} 日超出支持范围；"
                    + lunar_supported_range_message(),
                    [{"path": "lunar_day", "code": "out_of_supported_range"}],
                )
            max_len = max(
                span[2] or 0 for span in (regular_span, leap_span) if span is not None
            )
            raise ParameterError(
                f"农历 {lunar_year} 年{LUNAR_MONTH_NAMES[lunar_month]}最大只有 {max_len} 天，没有第 {lunar_day} 日",
                [{"path": "lunar_day", "code": "invalid_lunar_day"}],
            )

    candidates = [
        _build_candidate(
            solar_date=solar_dt,
            lunar_year=lunar_year,
            lunar_month=lunar_month,
            lunar_day=lunar_day,
            is_leap_month=is_leap,
            month_length_days=month_len,
            timezone_name=timezone,
        )
        for is_leap, solar_dt, month_len in selected
    ]

    supported_range = {
        "start": LUNAR_SUPPORTED_SOLAR_START.isoformat(),
        "end": LUNAR_SUPPORTED_SOLAR_END.isoformat(),
    }
    provenance: LunarAuditProvenance = {
        "method_id": LUNAR_CONVERTER_METHOD_ID,
        "supported_range": supported_range,
        "corrected_lunar_years": sorted(LUNAR_YEAR_INFO_CORRECTIONS),
    }

    ambiguous = len(candidates) > 1
    if ambiguous:
        return {
            "analysis_type": "lunar_to_solar",
            "status": "partial",
            "leap_month_ambiguous": True,
            "lunar_year": lunar_year,
            "lunar_month": lunar_month,
            "lunar_day": lunar_day,
            "is_leap_month_input": is_leap_month,
            "timezone": timezone,
            "solar_date": None,
            "solar_year": None,
            "solar_month": None,
            "solar_day": None,
            "candidates": candidates,
            "lunar_calendar_support": {
                "supported": True,
                "supported_range": supported_range,
            },
            "provenance": provenance,
        }

    only = candidates[0]
    return {
        "analysis_type": "lunar_to_solar",
        "status": "complete",
        "leap_month_ambiguous": False,
        "lunar_year": lunar_year,
        "lunar_month": lunar_month,
        "lunar_day": lunar_day,
        "is_leap_month_input": is_leap_month,
        "timezone": timezone,
        "solar_date": only["solar_date"],
        "solar_year": only["solar_year"],
        "solar_month": only["solar_month"],
        "solar_day": only["solar_day"],
        "candidates": candidates,
        "lunar_calendar_support": {
            "supported": True,
            "supported_range": supported_range,
        },
        "provenance": provenance,
    }
