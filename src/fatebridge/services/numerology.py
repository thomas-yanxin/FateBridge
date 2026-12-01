"""Chinese numerology (Canping and Heluo) services."""

from __future__ import annotations

from typing import Any

from fatebridge.core.heluo.heluo import build_heluo_result
from fatebridge.core.heluo.judgment import (
    DEFAULT_MONTH_ASSIGNMENT,
    MonthAssignmentMethod,
)
from fatebridge.core.numerology.canping_result import build_canping_result
from fatebridge.utils.errors import calculation_guard


@calculation_guard("邵子参评数分析")
def calculate_canping_analysis(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int = 0,
    birth_second: int | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_latitude: float | str | None = None,
    birth_longitude: float | str | None = None,
    gender: str | None = None,
    method: str = "gu",
    dayun_method: str = "bazi_appendix_v1",
    analysis_datetime: str | None = None,
    use_true_solar_time: bool = True,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """邵子参评数 / 金锁银匙分析工具。"""
    return build_canping_result(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_latitude=birth_latitude,
        birth_longitude=birth_longitude,
        gender=gender,
        method=method,
        dayun_method=dayun_method,
        analysis_datetime=analysis_datetime,
        use_true_solar_time=use_true_solar_time,
        window_start=window_start,
        window_end=window_end,
    )


@calculation_guard("河洛理数分析")
def calculate_heluo_analysis(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_minute: int = 0,
    birth_second: int | None = None,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    birth_latitude: float | str | None = None,
    birth_longitude: float | str | None = None,
    gender: str | None = None,
    use_true_solar_time: bool = True,
    analysis_year: int | None = None,
    month_index: int | None = None,
    day_index: int | None = None,
    month_assignment_method: MonthAssignmentMethod = DEFAULT_MONTH_ASSIGNMENT,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """河洛理数分析工具。"""
    return build_heluo_result(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_latitude=birth_latitude,
        birth_longitude=birth_longitude,
        gender=gender,
        use_true_solar_time=use_true_solar_time,
        analysis_year=analysis_year,
        month_index=month_index,
        day_index=day_index,
        month_assignment_method=month_assignment_method,
        window_start=window_start,
        window_end=window_end,
    )
