"""Astrology dice analysis service."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fatebridge.core.astro.otherbu import build_otherbu_result
from fatebridge.utils.civil_clock import resolve_civil_clock
from fatebridge.utils.errors import ParameterError, calculation_guard
from fatebridge.utils.house_systems import OfflineHouseSystem


def _normalize_astrodice_result(result: dict[str, Any]) -> dict[str, Any]:
    if result.get("chart") is None:
        result["chart"] = {}
    return result


@calculation_guard("占星骰子分析")
def calculate_otherbu_analysis(
    *,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_latitude: float | str | None = None,
    analysis_longitude: float | str | None = None,
    planet_set: Literal["modern", "classical"] = "modern",
    sign: str | None = None,
    house: int | None = None,
    planet: str | None = None,
    question: str | None = None,
    house_system: OfflineHouseSystem = "equal_mc",
    zodiac_type: str = "tropical",
    fortune_method: str = "sect_reversing",
) -> dict[str, Any]:
    """西洋游戏 / 占星骰子分析工具。"""
    has_full_date = (
        analysis_year is not None
        and analysis_month is not None
        and analysis_day is not None
    )
    has_any_date = any(
        v is not None for v in (analysis_year, analysis_month, analysis_day)
    )
    if has_any_date and not has_full_date:
        raise ParameterError(
            "附加天象盘需要同时提供analysis_year/analysis_month/analysis_day/analysis_hour/analysis_timezone和经纬度",
            [
                {
                    "path": "analysis_year",
                    "code": "missing_required_context",
                    "constraints": {
                        "required_with": [
                            "analysis_year",
                            "analysis_month",
                            "analysis_day",
                            "analysis_hour",
                            "analysis_timezone",
                            "analysis_longitude",
                            "analysis_latitude",
                        ]
                    },
                }
            ],
        )
    date_text = (
        f"{analysis_year:04d}-{analysis_month:02d}-{analysis_day:02d}"
        if (
            analysis_year is not None
            and analysis_month is not None
            and analysis_day is not None
        )
        else None
    )
    time_text = (
        f"{analysis_hour:02d}:{analysis_minute:02d}:{analysis_second:02d}"
        if analysis_hour is not None
        else None
    )
    if analysis_utc_offset is not None:
        if (
            analysis_year is None
            or analysis_month is None
            or analysis_day is None
            or analysis_hour is None
            or not analysis_timezone
        ):
            raise ParameterError(
                "附加天象盘需要同时提供analysis_year/analysis_month/analysis_day/analysis_hour/analysis_timezone和经纬度",
                [
                    {
                        "path": "analysis_year",
                        "code": "missing_required_context",
                        "constraints": {
                            "required_with": [
                                "analysis_year",
                                "analysis_month",
                                "analysis_day",
                                "analysis_hour",
                                "analysis_timezone",
                                "analysis_longitude",
                                "analysis_latitude",
                            ]
                        },
                    }
                ],
            )
        resolve_civil_clock(
            datetime(
                analysis_year,
                analysis_month,
                analysis_day,
                analysis_hour,
                analysis_minute,
                analysis_second,
            ),
            analysis_timezone,
            analysis_utc_offset,
            offset_field="analysis_utc_offset",
        )
    return _normalize_astrodice_result(
        build_otherbu_result(
            date=date_text,
            time=time_text,
            timezone=analysis_timezone,
            latitude=analysis_latitude,
            longitude=analysis_longitude,
            planet_set=planet_set,
            sign=sign,
            house=house,
            planet=planet,
            question=question,
            house_system=house_system,
            zodiac_type=zodiac_type,
            fortune_method=fortune_method,
        )
    )
