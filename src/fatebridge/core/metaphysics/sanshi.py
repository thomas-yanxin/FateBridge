"""San Shi United (三式合一：奇门 + 太乙 + 大六壬) local aggregation."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from fatebridge.core.metaphysics.common import BRANCH_SLUG_TO_ZH, MetaphysicsSeed
from fatebridge.core.metaphysics.liureng import ShehaiMethod, build_liureng_board
from fatebridge.core.metaphysics.ren_calendar import (
    MonthGeneralMode,
    require_ren_calendar,
)
from fatebridge.core.metaphysics.ren_diurnal import DiurnalMode
from fatebridge.core.metaphysics.ren_gods import DEFAULT_GUIREN_PROFILE, GuirenProfile
from fatebridge.core.metaphysics.sanshi_correspondences import (
    CornerLodging,
    palace_correspondences,
)
from fatebridge.core.metaphysics.seed import (
    build_analysis_seed,
    build_metaphysics_analysis_context,
)
from fatebridge.core.metaphysics.taiyi import (
    build_taiyi_board,
)
from fatebridge.core.metaphysics.taiyi import (
    civil_clock_resolution as taiyi_civil_clock_resolution,
)
from fatebridge.core.metaphysics.taiyi import noble_source_assessment
from fatebridge.core.qimen import build_qimen_with_options, qimen_civil_clock_resolution
from fatebridge.utils.coordinates import parse_geo_coordinate
from fatebridge.utils.data import EARTHLY_BRANCHES
from fatebridge.utils.formatting import create_pillar_dict
from fatebridge.utils.places import DEFAULT_BIRTH_TIMEZONE


def _build_taiyi_with_options(
    seed: MetaphysicsSeed, options: dict[str, Any] | None
) -> dict[str, Any]:
    normalized = dict(options or {})
    unknown = set(normalized) - {
        "calculation_mode",
        "hour_profile",
        "month_profile",
        "year_profile",
        "day_profile",
        "shiji_profile",
        "table_policy",
    }
    if unknown:
        raise ValueError("未实现的太乙选项：" + ", ".join(sorted(unknown)))
    mode = normalized.get("calculation_mode", "year")
    if not isinstance(mode, str) or mode not in {
        "year",
        "month",
        "day",
        "hour",
        "minute",
        "fate",
    }:
        raise ValueError(
            "太乙calculation_mode仅支持year、month、day、hour、minute、fate"
        )
    kwargs: dict[str, Any] = {
        "gender": "unknown",
        "calculation_mode": mode,
        "hour_profile": normalized.get("hour_profile"),
        "month_profile": normalized.get("month_profile"),
        "year_profile": normalized.get("year_profile"),
        "shiji_profile": normalized.get("shiji_profile"),
    }
    if normalized.get("day_profile") is not None:
        kwargs["day_profile"] = normalized["day_profile"]
    if normalized.get("table_policy") is not None:
        kwargs["table_policy"] = normalized["table_policy"]
    return build_taiyi_board(seed, **kwargs)


def _resolve_liuren_yue(value: str | None) -> str | None:
    if value is None:
        return None
    if value in BRANCH_SLUG_TO_ZH:
        return BRANCH_SLUG_TO_ZH[value]
    if value in EARTHLY_BRANCHES:
        return value
    raise ValueError(f"liuren_yue 须为英文地支枚举 (zi..hai)，收到: {value!r}")


def build_sanshiunited_result(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_latitude: float | str | None = None,
    analysis_longitude: float | str | None = None,
    qimen_options: dict[str, Any] | None = None,
    taiyi_options: dict[str, Any] | None = None,
    liuren_yue: str | None = None,
    liuren_is_diurnal: bool | None = None,
    liuren_guiren_profile: GuirenProfile = DEFAULT_GUIREN_PROFILE,
    liuren_diurnal_mode: DiurnalMode = "clock",
    liuren_month_general_mode: MonthGeneralMode = "solar_term",
    liuren_shehai_method: ShehaiMethod = "depth_first",
    liuren_harm_include_terminal: bool = False,
    use_true_solar_time: bool = False,
    true_solar_explicit: bool = True,
    corner_lodging: CornerLodging = "both",
) -> dict[str, Any]:
    date_text = f"{analysis_year:04d}-{analysis_month:02d}-{analysis_day:02d}"
    time_text = f"{analysis_hour:02d}:{analysis_minute:02d}:{analysis_second:02d}"
    timezone_name = analysis_timezone or DEFAULT_BIRTH_TIMEZONE
    parsed_latitude = parse_geo_coordinate(analysis_latitude, axis="latitude")
    parsed_longitude = parse_geo_coordinate(analysis_longitude, axis="longitude")
    liuren_yue_zh = _resolve_liuren_yue(liuren_yue)
    input_normalized: dict[str, Any] = {
        "analysis_year": analysis_year,
        "analysis_month": analysis_month,
        "analysis_day": analysis_day,
        "analysis_hour": analysis_hour,
        "analysis_minute": analysis_minute,
        "date": date_text,
        "time": time_text,
        "timezone": timezone_name,
        "latitude": parsed_latitude,
        "longitude": parsed_longitude,
        "qimen_options": qimen_options or {},
        "taiyi_options": taiyi_options or {},
        "liuren_yue": liuren_yue_zh,
        "liuren_is_diurnal": liuren_is_diurnal,
        "liuren_guiren_profile": liuren_guiren_profile,
        "liuren_diurnal_mode": liuren_diurnal_mode,
        "liuren_month_general_mode": liuren_month_general_mode,
        "liuren_shehai_method": liuren_shehai_method,
        "liuren_harm_include_terminal": liuren_harm_include_terminal,
        "use_true_solar_time": bool(use_true_solar_time),
        "corner_lodging": corner_lodging,
    }
    base_seed = build_analysis_seed(
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
        analysis_hour=analysis_hour,
        analysis_minute=analysis_minute,
        analysis_second=analysis_second,
        analysis_timezone=timezone_name,
        analysis_utc_offset=analysis_utc_offset,
        analysis_longitude=parsed_longitude,
        use_true_solar_time=bool(use_true_solar_time),
        true_solar_explicit=true_solar_explicit,
    )
    ren_policy = require_ren_calendar(
        base_seed,
        month_general_override=liuren_yue_zh,
        month_general_mode=liuren_month_general_mode,
        analysis_utc_offset=analysis_utc_offset,
    )
    ren_seed = replace(
        base_seed,
        calendar_context={
            **base_seed.calendar_context,
            "ren_calendar_policy": ren_policy,
        },
    )

    qimen = build_qimen_with_options(base_seed, qimen_options)
    taiyi = _build_taiyi_with_options(base_seed, taiyi_options)
    if analysis_utc_offset is not None:
        qimen["calendar_policy"]["civil_clock_resolution"] = (
            qimen_civil_clock_resolution(base_seed, analysis_utc_offset)
        )
        taiyi_res = taiyi_civil_clock_resolution(base_seed, analysis_utc_offset)
        taiyi["calendar_rules"]["civil_clock_resolution"] = taiyi_res
        taiyi["calendar_summary"]["civil_clock_resolution"] = dict(taiyi_res)
    liureng = build_liureng_board(
        ren_seed,
        gender="unknown",
        month_general_override=liuren_yue_zh,
        is_diurnal_override=liuren_is_diurnal,
        guiren_profile=liuren_guiren_profile,
        shehai_method=liuren_shehai_method,
        harm_include_terminal=liuren_harm_include_terminal,
        diurnal_mode=liuren_diurnal_mode,
        month_general_mode=liuren_month_general_mode,
        latitude=parsed_latitude,
    )

    correspondences = palace_correspondences(
        taiyi, qimen, liureng, corner_lodging=corner_lodging
    )
    noble_assessment = noble_source_assessment(
        base_seed.pillars["day"][0],
        liureng,
        taiyi_mode=taiyi["calendar_summary"]["calculation_mode"],
    )
    analysis_context = {
        **input_normalized,
        **build_metaphysics_analysis_context(base_seed),
    }
    four_pillars = create_pillar_dict(base_seed.pillars)

    return {
        "analysis_type": "三式合一",
        "analysis_context": analysis_context,
        "four_pillars": four_pillars,
        "qimen": qimen,
        "taiyi": taiyi,
        "liuren": liureng,
        "synthesis": {
            "method": "sanshi_correspondence_v2",
            "status": "implemented",
            "time_scopes": {
                "taiyi": taiyi["ruleset"]["time_granularity"],
                "qimen": "casting_time",
                "liuren": "casting_time",
            },
            "common_input": {
                "date": input_normalized["date"],
                "time": input_normalized["time"],
                "timezone": input_normalized["timezone"],
            },
            "facts": [
                {
                    "technique": "taiyi",
                    "field": "taiyi.core_board.main_calculation",
                    "value": taiyi["core_board"]["main_calculation"],
                },
                {
                    "technique": "qimen",
                    "field": "qimen.ju_text",
                    "value": qimen["ju_text"],
                },
                {
                    "technique": "liuren",
                    "field": "liuren.patterns",
                    "value": liureng.get("patterns", []),
                },
            ],
            "palace_correspondences": correspondences,
            "noble_source_assessment": noble_assessment,
        },
    }
