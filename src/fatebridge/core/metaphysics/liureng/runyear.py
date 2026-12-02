"""Liuren annual runyear (行年) and natal/annual placement."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Literal

from dateutil.tz import resolve_imaginary

from fatebridge.core.almanac import (
    LUNAR_SUPPLEMENT_END,
    LUNAR_SUPPLEMENT_START,
    LunarDate,
    get_bazi_year,
    get_lunar_context,
    get_solar_terms_for_year,
    localize_datetime,
)
from fatebridge.core.metaphysics.common import (
    MetaphysicsSeed,
    liuqin_against_day,
)
from fatebridge.core.metaphysics.ren_calendar import xun_dun_stems
from fatebridge.core.time_window import overlaps_window, parse_local_window_bound
from fatebridge.utils.birth_input import canonical_gender
from fatebridge.utils.civil_time import gregorian_date_parts
from fatebridge.utils.data import (
    EARTHLY_BRANCHES,
    SEXAGENARY_INDEX,
    branch_element_text,
    sexagenary_index_for,
    sexagenary_text,
    stem_element_text,
)


def natal_year_ganzhi(birth_lunar_year: int) -> str:
    if type(birth_lunar_year) is not int:
        raise ValueError("本命需要有效的出生农历年")
    return sexagenary_text(birth_lunar_year - 4)


def build_year_fate(
    board: dict[str, Any],
    *,
    day_ganzhi: str,
    birth_lunar_year: int,
    runyear_ganzhi: str | None,
    runyear_reason: str | None = None,
) -> dict[str, Any]:
    if day_ganzhi not in SEXAGENARY_INDEX:
        raise ValueError("年命上神需要有效的占日干支")
    rows = board["twelve_board"]
    if (
        len(rows) != 12
        or {row["earth_branch"] for row in rows} != set(EARTHLY_BRANCHES)
        or {row["sky_branch"] for row in rows} != set(EARTHLY_BRANCHES)
    ):
        raise ValueError("年命上神需要完整且不重复的天地盘")
    by_earth = {row["earth_branch"]: row for row in rows}
    dun = xun_dun_stems(day_ganzhi)
    day_element = stem_element_text(day_ganzhi[0])

    def placement(subject: str | None) -> dict[str, Any]:
        if subject is None:
            return {
                "status": "not_calculated",
                "subject_ganzhi": None,
                "earth_branch": None,
                "sky_branch": None,
                "god": None,
                "upper_dun_stem": None,
                "upper_ganzhi": None,
                "upper_relation": None,
                "upper_xun_kong": None,
                "earth_xun_kong": None,
                "reason": runyear_reason or "行年未计算",
            }
        if subject not in SEXAGENARY_INDEX:
            raise ValueError("年命落盘需要有效干支")
        earth = subject[1]
        row = by_earth[earth]
        sky = row["sky_branch"]
        stem = dun.get(sky)
        return {
            "status": "calculated",
            "subject_ganzhi": subject,
            "earth_branch": earth,
            "sky_branch": sky,
            "god": row["god"],
            "upper_dun_stem": stem,
            "upper_ganzhi": f"{stem}{sky}" if stem else None,
            "upper_relation": liuqin_against_day(day_element, branch_element_text(sky)),
            "upper_xun_kong": sky not in dun,
            "earth_xun_kong": earth not in dun,
            "reason": None,
        }

    return {
        "ruleset_id": "tanyuan_year_fate_v1",
        "source_title": "袁树珊大六壬探原·年命",
        "day_ganzhi": day_ganzhi,
        "guiren_profile": board["meta"]["guiren_profile"],
        "natal": placement(natal_year_ganzhi(birth_lunar_year)),
        "annual": placement(runyear_ganzhi),
    }


def build_liureng_runyear(
    seed: MetaphysicsSeed,
    gender: str,
    birth_year: int,
    *,
    birth_lunar_year: int,
    age_reference_timezone: str | None = None,
    birth_year_boundary: Literal["lunar_new_year", "lichun"] = "lunar_new_year",
) -> dict[str, Any]:
    age_zone = age_reference_timezone or seed.timezone
    analysis_civil = localize_datetime(seed.input_datetime, seed.timezone)
    target_civil = localize_datetime(analysis_civil, age_zone)
    if birth_year_boundary == "lichun":
        target_lunar_year = get_bazi_year(target_civil, age_zone)
        age_basis = "立春年差加一；立春交节换岁"
        boundary_label = "立春"
    else:
        target_lunar = get_lunar_context(target_civil, timezone_name=age_zone)
        if target_lunar is None:
            raise ValueError("行年需要分析日期的农历年")
        raw_lunar_year = target_lunar["year"]
        if not isinstance(raw_lunar_year, int):
            raise ValueError("行年需要有效的农历年")
        target_lunar_year = raw_lunar_year
        age_basis = "农历年差加一；正月初一换岁"
        boundary_label = "正月初一00:00"
    age = target_lunar_year - birth_lunar_year + 1
    if birth_lunar_year not in (birth_year - 1, birth_year) or age < 1:
        raise ValueError("行年分析日期不能早于出生年")
    normalized_gender = canonical_gender(gender)
    basis = {
        "age": age,
        "gender": normalized_gender,
        "age_basis": age_basis,
        "rule_id": "liuren.runyear_bingyin_renshen",
        "source_section": "大六壬探原·年命",
        "birth_lunar_year": birth_lunar_year,
        "age_calendar": {
            "policy": "one_timezone_lunar_year_age_v1",
            "timezone": age_zone,
            "analysis_civil_datetime": target_civil.isoformat(),
            "birth_lunar_year": birth_lunar_year,
            "analysis_lunar_year": target_lunar_year,
            "year_boundary": boundary_label,
        },
    }
    if normalized_gender == "unknown":
        return {
            **basis,
            "ganzhi": None,
            "status": "not_calculated",
            "reason": "未提供男女行年分支，不默认套用男式",
        }
    start_index = (
        sexagenary_index_for("壬申")
        if normalized_gender == "female"
        else sexagenary_index_for("丙寅")
    )
    direction = -1 if normalized_gender == "female" else 1
    runyear_ganzhi = sexagenary_text(start_index + direction * (age - 1))
    return {**basis, "ganzhi": runyear_ganzhi, "status": "calculated"}


def lunar_new_year_date(lunar_year: int) -> date:
    """Return the Gregorian solar date for Lunar 1/1 of the given lunar year."""
    if lunar_year == 2100:
        return LUNAR_SUPPLEMENT_START
    if LunarDate is None:
        raise ValueError("离线农历换算不可用")
    if not 1900 <= lunar_year <= 2099:
        raise ValueError(f"农历年 {lunar_year} 超出离线历表范围 (1900-2100)")
    solar = LunarDate(lunar_year, 1, 1).to_solar_date()
    if not isinstance(solar, date):
        raise ValueError("离线农历换算返回非日期结果")
    return solar


def _lichun_moment(year: int, timezone_name: str) -> datetime:
    lichun = next(
        term
        for term in get_solar_terms_for_year(year, timezone_name)
        if term.name == "立春"
    )
    return lichun.moment


def build_liureng_runyear_timeline(
    board: dict[str, Any],
    *,
    gender: str,
    birth_lunar_year: int,
    day_ganzhi: str,
    window_start: str | None,
    window_end: str | None,
    birth_year_boundary: Literal["lunar_new_year", "lichun"] = "lunar_new_year",
    age_reference_timezone: str | None = None,
) -> list[dict[str, Any]]:
    """Build window-filtered lunar-year timeline entries (empty when unbounded)."""
    if window_start is None and window_end is None:
        return []
    if day_ganzhi not in SEXAGENARY_INDEX:
        raise ValueError("年命上神需要有效的占日干支")
    rows = board["twelve_board"]
    if (
        len(rows) != 12
        or {row["earth_branch"] for row in rows} != set(EARTHLY_BRANCHES)
        or {row["sky_branch"] for row in rows} != set(EARTHLY_BRANCHES)
    ):
        raise ValueError("年命上神需要完整且不重复的天地盘")

    zone_name = age_reference_timezone or "Asia/Shanghai"
    ws_local = (
        parse_local_window_bound(window_start, zone_name, is_end=False)
        if window_start is not None
        else None
    )
    we_local = (
        parse_local_window_bound(window_end, zone_name, is_end=True)
        if window_end is not None
        else None
    )
    min_lunar = max(birth_lunar_year, 1900)
    max_lunar = min(birth_lunar_year + 120, 2100)
    if ws_local is not None:
        min_lunar = max(min_lunar, ws_local.year - 1)
    if we_local is not None:
        max_lunar = min(max_lunar, we_local.year + 1)
    if min_lunar > max_lunar:
        return []

    by_earth = {row["earth_branch"]: row for row in rows}
    dun = xun_dun_stems(day_ganzhi)
    day_element = stem_element_text(day_ganzhi[0])
    normalized_gender = canonical_gender(gender)

    timeline: list[dict[str, Any]] = []
    for ly in range(min_lunar, max_lunar + 1):
        age = ly - birth_lunar_year + 1
        if age < 1:
            continue
        if birth_year_boundary == "lichun":
            win_start_dt = _lichun_moment(ly, zone_name)
            win_end_dt = _lichun_moment(ly + 1, zone_name) - timedelta(microseconds=1)
            start_date = win_start_dt.date()
            end_date = win_end_dt.date()
        else:
            start_date = lunar_new_year_date(ly)
            end_date = (
                LUNAR_SUPPLEMENT_END
                if ly == 2100
                else lunar_new_year_date(ly + 1) - timedelta(days=1)
            )
            win_start_dt_opt = resolve_imaginary(
                localize_datetime(
                    datetime(
                        start_date.year, start_date.month, start_date.day, 0, 0, 0
                    ),
                    zone_name,
                )
            )
            win_end_dt_opt = resolve_imaginary(
                localize_datetime(
                    datetime(
                        end_date.year, end_date.month, end_date.day, 23, 59, 59, 999999
                    ),
                    zone_name,
                )
            )
            assert isinstance(win_start_dt_opt, datetime) and isinstance(
                win_end_dt_opt, datetime
            )
            win_start_dt, win_end_dt = win_start_dt_opt, win_end_dt_opt
        if not overlaps_window(win_start_dt, win_end_dt, ws_local, we_local):
            continue
        if normalized_gender == "unknown":
            timeline.append(
                {
                    "lunar_year": ly,
                    "age": age,
                    "start_date": start_date.isoformat(),
                    "end_date": end_date.isoformat(),
                    "status": "not_calculated",
                    "ganzhi": None,
                    "earth_branch": None,
                    "sky_branch": None,
                    "god": None,
                    "upper_dun_stem": None,
                    "upper_ganzhi": None,
                    "upper_relation": None,
                    "upper_xun_kong": None,
                    "earth_xun_kong": None,
                    "reason": "未提供男女行年分支，不默认套用男式",
                }
            )
            continue
        start_index = sexagenary_index_for(
            "壬申" if normalized_gender == "female" else "丙寅"
        )
        direction = -1 if normalized_gender == "female" else 1
        ganzhi = sexagenary_text(start_index + direction * (age - 1))
        earth = ganzhi[1]
        row = by_earth[earth]
        sky = row["sky_branch"]
        stem = dun.get(sky)
        timeline.append(
            {
                "lunar_year": ly,
                "age": age,
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "status": "calculated",
                "ganzhi": ganzhi,
                "earth_branch": earth,
                "sky_branch": sky,
                "god": row["god"],
                "upper_dun_stem": stem,
                "upper_ganzhi": f"{stem}{sky}" if stem else None,
                "upper_relation": liuqin_against_day(
                    day_element, branch_element_text(sky)
                ),
                "upper_xun_kong": sky not in dun,
                "earth_xun_kong": earth not in dun,
                "reason": None,
            }
        )
    return timeline
