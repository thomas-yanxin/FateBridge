"""Guolao timing module: 小限 (Small Limit), 月限 (Month Limit), and 洞微大限 (Dongwei Daxian)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fatebridge.core.almanac import fast_lunar_dict
from fatebridge.core.astro.birth import AstroBirthInfo, require_resolved_birth_timezone
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.guolao import classical, ephemeris, guolao, moira
from fatebridge.utils.civil_time import ZonedCalendar, utc_calendar
from fatebridge.utils.data import year_ganzhi
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.timezones import is_unspecified_local_time

MonthBasis = Literal["jie_month", "chinese_lunar_utc8"]


def _calendar_clock(instant: datetime, recorded: datetime) -> datetime:
    zone = recorded.tzinfo
    assert zone is not None
    clock = ZonedCalendar(utc_calendar(instant), zone).as_datetime()
    if clock is None:
        raise ValueError("目标时刻在出生时区的日历标签超出datetime范围")
    return clock


def _jie_month_number(sun_longitude: float) -> tuple[int, str]:
    idx = int(((sun_longitude - 315.0) % 360.0) // 30.0)
    return idx + 1, "寅卯辰巳午未申酉戌亥子丑"[idx]


def enrich_guolao_timing(
    payload: dict[str, Any],
    birth: AstroBirthInfo,
    analysis_datetime: datetime | None,
    *,
    zodiacal: int | str | None = None,
    month_basis: str | None = None,
) -> None:
    """Compute target transit sky, 小限, 洞微大限 active period, and optional 月限."""
    if analysis_datetime is None:
        if month_basis is not None:
            raise ValueError("月限须显式提供目标时刻")
        return
    require_resolved_birth_timezone(birth.timezone_source)
    if month_basis not in (None, "jie_month", "chinese_lunar_utc8"):
        raise ValueError("须显式选择jie_month或chinese_lunar_utc8月序政策")
    if analysis_datetime.tzinfo is None or analysis_datetime.utcoffset() is None:
        raise ValueError("果老目标时刻 analysis_datetime 须带明确时区偏移")

    target_calendar = utc_calendar(analysis_datetime)
    target_utc = target_calendar.as_datetime()
    if target_utc is None:
        offset = analysis_datetime.utcoffset()
        assert offset is not None
        instant = analysis_datetime.replace(tzinfo=timezone(offset))
    else:
        instant = target_utc
    recorded = birth.recorded_datetime or birth.local_datetime
    birth_cal = (
        birth.effective_utc_calendar if birth.is_leap_second else utc_calendar(recorded)
    )
    if target_calendar < birth_cal:
        raise ValueError("果老目标时刻不能早于记录的出生时刻")

    mansion_frame = payload.get("mansion_frame", "modern_equatorial")
    calendar_clock = _calendar_clock(instant, recorded)
    calendar_datetime = (
        None
        if is_unspecified_local_time(calendar_clock)
        else calendar_clock.isoformat()
    )

    target_scales = ephemeris_time(instant)
    if target_scales.tt is None:
        raise RuntimeError("果老目标时刻缺少可用 TT 星历")
    target_jd_tt = target_scales.tt.as_float()
    birth_year_num = ephemeris.fast_lichun_year(
        recorded, payload["profile"]["julian_day_tt"]
    )
    target_year_num = ephemeris.fast_lichun_year(calendar_clock, target_jd_tt)
    year_stem, year_branch = year_ganzhi(target_year_num)

    birth_gods = payload["god_positions"]
    life = payload["life_palace"]
    branch = classical.small_limit_branch(
        life["branch"], birth_gods["year_branch"], year_branch
    )
    palace_by_branch = {p["branch"]: p for p in payload["palaces"]}
    palace = palace_by_branch[branch]

    context = replace(
        birth,
        local_datetime=instant,
        utc_datetime=target_utc or instant,
        recorded_datetime=instant,
        applied_true_solar=False,
        solar_datetime=None,
        solar_correction_minutes=0,
        clock_conversion=None,
        native_epoch=None,
    )
    raw = ephemeris.positions(
        context,
        hsys="whole_sign",
        zodiacal=zodiacal,
        observer_geometry=False,
        mansion_frame=mansion_frame,
    )
    bodies = []
    for name, state in list(raw["states"].items()) + list(raw["extra"].items()):
        body = guolao.body_placement(
            name,
            state,
            raw["boundaries"],
            raw["ayanamsha"],
            mansion_frame=mansion_frame,
        )
        body["natal_functional_palace"] = palace_by_branch[body["palace_branch"]][
            "palace"
        ]
        bodies.append(body)

    # 洞微百六限 current period by elapsed Julian years (natal tropical seasonal solar degree)
    target_age = (target_jd_tt - payload["profile"]["julian_day_tt"]) / 365.25
    natal_sun = next(b for b in payload["bodies"] if b["id"] == "sun")
    sun_deg_in_palace = natal_sun["longitude"] % 30.0
    dongwei = classical.dongwei_daxian(
        life_branch_str=life["branch"],
        sun_degree_in_palace=sun_deg_in_palace,
        birth_year=guolao.fractional_birth_year(birth),
        birth_utc=birth_cal.as_datetime(),
        target_age=max(0.0, target_age),
    )
    payload["dongwei_daxian"] = dongwei

    small_limit = {
        "branch": branch,
        "natal_functional_palace": palace["palace"],
        "palace_lord": palace["lord"],
        "life_branch": life["branch"],
        "birth_year_stem": birth_gods["year_stem"],
        "birth_year_branch": birth_gods["year_branch"],
        "target_year_stem": year_stem,
        "target_year_branch": year_branch,
        "year_boundary_basis": birth_gods["year_boundary_basis"],
        "source_id": guolao.EDITION,
        "locator": "馆藏卷1–2·定小限例（图像9）",
        "method": "birth_year_branch_on_life_palace_reverse_to_target_year_branch",
        "placement_classical_acceptance": False,
    }

    payload["timing"] = {
        "status": "complete",
        "analysis_datetime": target_calendar.isoformat(),
        "calendar_datetime": calendar_datetime,
        "calendar_timezone": birth.timezone,
        "calendar": "proleptic_gregorian",
        "small_limit": small_limit,
        "transit_bodies": bodies,
        "mansion_boundaries": raw["boundaries"],
        "profile": {
            "julian_day_tt": raw["julian_day_tt"],
            "julian_day_ut1": raw["julian_day_ut1"],
            "time_conversion": raw["time_conversion"],
            "future_leap_seconds_assumed_unchanged": raw[
                "future_leap_seconds_assumed_unchanged"
            ],
            "ephemeris_models": raw["models"],
            "ayanamsa_degrees": raw["ayanamsha"],
            "zodiac": raw["zodiac_info"]["zodiac"],
            "position_basis": "geocentric_apparent_target_sky",
            "mansion_basis": payload["lunar_mansion_system"],
            "purple_model": moira.PURPLE_CLOUDS_MODEL_ID,
        },
        "limitations": [],
    }

    if month_basis == "jie_month":
        birth_sun_lon = next(
            b["longitude"] for b in payload["bodies"] if b["id"] == "sun"
        )
        target_sun_lon = raw["states"]["sun"]["longitude"]
        bm_num, bm_br = _jie_month_number(birth_sun_lon)
        tm_num, tm_br = _jie_month_number(target_sun_lon)
        m_branch = classical.month_limit_branch(branch, bm_num, tm_num)
        m_palace = palace_by_branch[m_branch]
        payload["timing"]["month_limit"] = {
            "status": "complete",
            "model_id": "guolao_month_limit_jie_v1",
            "source_id": guolao.EDITION,
            "month_basis": month_basis,
            "annual_branch": branch,
            "birth_month": {"month_number": bm_num, "month_branch": bm_br},
            "target_month": {"month_number": tm_num, "month_branch": tm_br},
            "branch": m_branch,
            "natal_functional_palace": m_palace["palace"],
            "palace_lord": m_palace["lord"],
        }
    elif month_basis == "chinese_lunar_utc8":
        utc8 = timezone(timedelta(hours=8))
        birth_utc_dt = birth_cal.as_datetime()
        birth_utc8 = (
            birth_utc_dt.astimezone(utc8)
            if birth_utc_dt is not None
            else recorded.astimezone(utc8)
        )
        target_utc8 = instant.astimezone(utc8)
        try:
            b_lunar = fast_lunar_dict(birth_utc8.date())
            t_lunar = fast_lunar_dict(target_utc8.date())
        except (ValueError, ParameterError) as exc:
            raise ParameterError(
                "chinese_lunar_utc8 月限仅支持 1900-2100 年公历日期。",
                [{"path": "analysis_date", "code": "out_of_supported_range"}],
            ) from exc
        bm_num = max(1, min(12, int(b_lunar.get("month", 1))))
        tm_num = max(1, min(12, int(t_lunar.get("month", 1))))
        m_branch = classical.month_limit_branch(branch, bm_num, tm_num)
        m_palace = palace_by_branch[m_branch]
        payload["timing"]["month_limit"] = {
            "status": "complete",
            "model_id": "guolao_month_limit_lunar_utc8_v1",
            "source_id": guolao.EDITION,
            "month_basis": month_basis,
            "annual_branch": branch,
            "birth_month": {
                "month_number": bm_num,
                "is_leap_month": bool(b_lunar.get("is_leap_month")),
            },
            "target_month": {
                "month_number": tm_num,
                "is_leap_month": bool(t_lunar.get("is_leap_month")),
            },
            "branch": m_branch,
            "natal_functional_palace": m_palace["palace"],
            "palace_lord": m_palace["lord"],
        }
