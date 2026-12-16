"""黄道释放（Zodiacal Releasing）推运法。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, tzinfo
from typing import Any

from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.astrology_tables import RULER_BY_SIGN, SIGNS
from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.native_chart import NativeSubject
from fatebridge.core.astro.western_points import planet_label, sign_label
from fatebridge.core.predictive._common import (
    LOT_LABELS,
    LOT_POINT_NAMES,
    build_lot_payloads,
    classify_releasing_phase,
    next_sign,
    opposite_sign,
)
from fatebridge.core.time_window import overlaps_window, parse_window_bound
from fatebridge.utils.civil_time import UTCCalendar, ZonedCalendar, utc_calendar
from fatebridge.utils.timezones import format_local_time_or_utc, parse_timezone_name

# 各星座的释放年数（黄道释放法）
ZR_SIGN_PERIODS = {
    "aries": 15,
    "taurus": 8,
    "gemini": 20,
    "cancer": 25,
    "leo": 19,
    "virgo": 20,
    "libra": 8,
    "scorpio": 15,
    "sagittarius": 12,
    "capricorn": 27,
    "aquarius": 30,
    "pisces": 12,
}

# 各层级的单位天数及标签
ZR_LEVEL_UNIT_DAYS = {
    1: 360.0,
    2: 30.0,
    3: 2.5,
    4: 5.0 / 24.0,
}
# Labels name the granularity of one step at each level. They must match
# ZR_LEVEL_UNIT_DAYS above: L3 steps are 2.5 days (day-scale, NOT weeks) and L4
# steps are 5 hours (hour-scale, NOT days) under the standard /12 fractal
# subdivision, so calling them "weeks"/"days" misrepresented the magnitude.
ZR_LEVEL_UNIT_LABELS = {
    1: "years",
    2: "months",
    3: "days",
    4: "hours",
}
ZR_LEVEL_UNIT_LABELS_ZH = {
    1: "年",
    2: "月",
    3: "日",
    4: "时",
}


def build_zodiacal_releasing_period(
    *,
    sign_name: str,
    period_start: UTCCalendar,
    period_end: UTCCalendar,
    fortune_sign: str,
    parent_sign: str,
    level: int,
    analysis_utc: UTCCalendar,
    is_loosening_of_bond: bool = False,
    is_post_loosening_of_bond: bool = False,
) -> dict[str, Any]:
    ruler = RULER_BY_SIGN[sign_name]
    phase = classify_releasing_phase(sign_name, fortune_sign)
    # Nominal full-sign duration in the displayed unit, before parent clipping.
    # L3's small-year count multiplies 2.5 days; L4 multiplies 5 hours.
    duration_value = float(ZR_SIGN_PERIODS[sign_name])
    if level == 3:
        duration_value *= ZR_LEVEL_UNIT_DAYS[level]
    elif level == 4:
        duration_value *= ZR_LEVEL_UNIT_DAYS[level] * 24
    return {
        "sign": sign_name,
        "sign_zh": sign_label(sign_name),
        "ruler": ruler,
        "ruler_label": planet_label(ruler),
        "level": level,
        "duration_value": duration_value,
        "duration_unit": ZR_LEVEL_UNIT_LABELS[level],
        "duration_unit_label": ZR_LEVEL_UNIT_LABELS_ZH[level],
        "start": period_start,
        "end": period_end,
        "is_loosening_of_bond": is_loosening_of_bond,
        "is_post_loosening_of_bond": is_post_loosening_of_bond,
        "is_culmination": phase["relative_sign_index"] == 10,
        "parent_sign": parent_sign,
        "parent_sign_label": sign_label(parent_sign),
        "is_active": period_start <= analysis_utc < period_end,
        **phase,
    }


def build_releasing_level_preview(
    *,
    start_sign: str,
    period_start: UTCCalendar,
    fortune_sign: str,
    parent_sign: str,
    level: int,
    analysis_utc: UTCCalendar,
    preview_after_active: int = 4,
    max_periods: int = 24,
) -> list[dict[str, Any]]:
    periods: list[dict[str, Any]] = []
    current_sign = start_sign
    cursor = period_start
    active_found = False
    future_slots_remaining = preview_after_active

    for _ in range(max_periods):
        duration_days = ZR_SIGN_PERIODS[current_sign] * ZR_LEVEL_UNIT_DAYS[level]
        next_cursor = cursor.shifted(timedelta(days=duration_days))
        period = build_zodiacal_releasing_period(
            sign_name=current_sign,
            period_start=cursor,
            period_end=next_cursor,
            fortune_sign=fortune_sign,
            parent_sign=parent_sign,
            level=level,
            analysis_utc=analysis_utc,
        )
        periods.append(period)
        if period["is_active"]:
            active_found = True
        elif active_found:
            future_slots_remaining -= 1
            if future_slots_remaining <= 0:
                break
        cursor = next_cursor
        current_sign = next_sign(current_sign)

    return periods


def build_releasing_level_within_interval(
    *,
    start_sign: str,
    period_start: UTCCalendar,
    period_end: UTCCalendar,
    fortune_sign: str,
    parent_sign: str,
    level: int,
    analysis_utc: UTCCalendar,
    max_periods: int = 48,
) -> list[dict[str, Any]]:
    periods: list[dict[str, Any]] = []
    current_sign = start_sign
    cursor = period_start
    cycle_start_sign = start_sign
    loosing_used = False
    pending_loosing_of_bond = False

    for _ in range(max_periods):
        if cursor >= period_end:
            break
        duration_days = ZR_SIGN_PERIODS[current_sign] * ZR_LEVEL_UNIT_DAYS[level]
        next_cursor = min(period_end, cursor.shifted(timedelta(days=duration_days)))
        is_loosening_of_bond = pending_loosing_of_bond
        pending_loosing_of_bond = False
        periods.append(
            build_zodiacal_releasing_period(
                sign_name=current_sign,
                period_start=cursor,
                period_end=next_cursor,
                fortune_sign=fortune_sign,
                parent_sign=parent_sign,
                level=level,
                analysis_utc=analysis_utc,
                is_loosening_of_bond=is_loosening_of_bond,
                is_post_loosening_of_bond=loosing_used and not is_loosening_of_bond,
            )
        )
        cursor = next_cursor
        next_sign_name = next_sign(current_sign)
        if (
            level > 1
            and not loosing_used
            and next_sign_name == cycle_start_sign
            and cursor < period_end
        ):
            current_sign = opposite_sign(cycle_start_sign)
            loosing_used = True
            pending_loosing_of_bond = True
        else:
            current_sign = next_sign_name

    return periods


def clean_releasing_period(
    period: dict[str, Any] | None,
    *,
    display_timezone: tzinfo,
    omit_labels: bool = False,
) -> dict[str, Any] | None:
    if period is None:
        return None
    cleaned = {
        **period,
        "start": format_local_time_or_utc(
            ZonedCalendar(period["start"], display_timezone).require_datetime()
        ),
        "end": format_local_time_or_utc(
            ZonedCalendar(period["end"], display_timezone).require_datetime()
        ),
    }
    if omit_labels:
        for label_key in (
            "sign_zh",
            "ruler_label",
            "duration_unit_label",
            "parent_sign_label",
            "phase_label",
        ):
            cleaned.pop(label_key, None)
    return cleaned


def clean_releasing_timeline(
    periods: list[dict[str, Any]],
    *,
    display_timezone: tzinfo,
    omit_labels: bool = False,
) -> list[dict[str, Any]]:
    # clean_releasing_period only returns None for a None input; periods here are
    # always real dicts, so the filter keeps every entry and satisfies the type.
    cleaned = [
        clean_releasing_period(
            period, display_timezone=display_timezone, omit_labels=omit_labels
        )
        for period in periods
    ]
    return [period for period in cleaned if period is not None]


def peak_signs_from_fortune(fortune_sign: str) -> list[dict[str, str]]:
    fortune_index = SIGNS.index(fortune_sign)
    offsets = [0, 3, 6, 9]
    signs = [SIGNS[(fortune_index + offset) % 12] for offset in offsets]
    return [
        {
            "sign": sign_name,
            "sign_zh": sign_label(sign_name),
        }
        for sign_name in signs
    ]


def _filter_periods_to_window(
    periods: list[dict[str, Any]],
    window_start: str | None,
    window_end: str | None,
) -> list[dict[str, Any]]:
    return [
        period
        for period in periods
        if overlaps_window(
            period["start"].isoformat(),
            period["end"].isoformat(),
            window_start,
            window_end,
            end_exclusive=True,
        )
    ]


def _build_l1_window_and_current(
    *,
    start_sign: str,
    birth_utc: UTCCalendar,
    fortune_sign: str,
    analysis_utc: UTCCalendar,
    window_start: str | None,
    window_end: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    we_utc = (
        utc_calendar(parse_window_bound(window_end, is_end=True))
        if window_end is not None
        else None
    )
    ws_utc = (
        utc_calendar(parse_window_bound(window_start, is_end=False))
        if window_start is not None
        else None
    )
    fallback_end = (
        max(analysis_utc, ws_utc).shifted(timedelta(days=5 * 360))
        if we_utc is None and ws_utc is not None
        else we_utc
    )
    target_end = (
        max(analysis_utc, fallback_end) if fallback_end is not None else analysis_utc
    )
    window_l1: list[dict[str, Any]] = []
    current_l1: dict[str, Any] | None = None
    current_sign = start_sign
    cursor = birth_utc
    for _ in range(48):
        if cursor > target_end and current_l1 is not None:
            break
        if (
            fallback_end is not None
            and cursor > fallback_end
            and analysis_utc < birth_utc
        ):
            break
        duration_days = ZR_SIGN_PERIODS[current_sign] * ZR_LEVEL_UNIT_DAYS[1]
        next_cursor = cursor.shifted(timedelta(days=duration_days))
        period = build_zodiacal_releasing_period(
            sign_name=current_sign,
            period_start=cursor,
            period_end=next_cursor,
            fortune_sign=fortune_sign,
            parent_sign=start_sign,
            level=1,
            analysis_utc=analysis_utc,
        )
        if period["is_active"]:
            current_l1 = period
        if overlaps_window(
            cursor.isoformat(),
            next_cursor.isoformat(),
            window_start,
            window_end,
            end_exclusive=True,
        ):
            window_l1.append(period)
        cursor = next_cursor
        current_sign = next_sign(current_sign)
    return window_l1, current_l1


def build_zodiacal_releasing_for_lot(
    lot_key: str,
    lot_payload: dict[str, Any],
    *,
    birth_utc: UTCCalendar,
    analysis_utc: UTCCalendar,
    display_timezone: tzinfo,
    start_sign: str,
    fortune_sign: str,
    window_start: str | None = None,
    window_end: str | None = None,
    max_level: int | None = None,
) -> dict[str, Any]:
    is_windowed = window_start is not None or window_end is not None
    effective_max_level = (
        max_level if max_level is not None else (2 if is_windowed else 4)
    )
    effective_ws = window_start
    effective_we = window_end
    if is_windowed:
        analysis_dt = analysis_utc.as_datetime()
        birth_dt = birth_utc.as_datetime()
        if window_start is not None and window_end is None:
            ws_dt = parse_window_bound(window_start, is_end=False)
            if effective_max_level >= 4:
                we_cap = ws_dt + timedelta(days=90) - timedelta(microseconds=1)
                effective_we = we_cap.isoformat()
            elif effective_max_level == 3:
                anchor_dt = (
                    max(analysis_dt, ws_dt) if analysis_dt is not None else ws_dt
                )
                we_cap = anchor_dt + timedelta(days=5 * 365) - timedelta(microseconds=1)
                effective_we = we_cap.isoformat()
        elif window_end is not None and window_start is None:
            we_dt = parse_window_bound(window_end, is_end=True)
            if effective_max_level >= 4:
                ws_cap = we_dt - timedelta(days=90) + timedelta(microseconds=1)
                effective_ws = (
                    max(birth_dt, ws_cap) if birth_dt is not None else ws_cap
                ).isoformat()
            elif effective_max_level == 3:
                ws_cap = we_dt - timedelta(days=5 * 365) + timedelta(microseconds=1)
                effective_ws = (
                    max(birth_dt, ws_cap) if birth_dt is not None else ws_cap
                ).isoformat()

    if is_windowed:
        level_one_timeline, current_level_1 = _build_l1_window_and_current(
            start_sign=start_sign,
            birth_utc=birth_utc,
            fortune_sign=fortune_sign,
            analysis_utc=analysis_utc,
            window_start=effective_ws,
            window_end=effective_we,
        )
        level_two_timeline: list[dict[str, Any]] = []
        if effective_max_level >= 2:
            for l1 in level_one_timeline:
                sub = build_releasing_level_within_interval(
                    start_sign=l1["sign"],
                    period_start=l1["start"],
                    period_end=l1["end"],
                    fortune_sign=fortune_sign,
                    parent_sign=l1["sign"],
                    level=2,
                    analysis_utc=analysis_utc,
                )
                level_two_timeline.extend(
                    _filter_periods_to_window(sub, effective_ws, effective_we)
                )

        level_three_timeline: list[dict[str, Any]] = []
        if effective_max_level >= 3:
            for l2 in level_two_timeline:
                sub = build_releasing_level_within_interval(
                    start_sign=l2["sign"],
                    period_start=l2["start"],
                    period_end=l2["end"],
                    fortune_sign=fortune_sign,
                    parent_sign=l2["sign"],
                    level=3,
                    analysis_utc=analysis_utc,
                )
                level_three_timeline.extend(
                    _filter_periods_to_window(sub, effective_ws, effective_we)
                )

        level_four_timeline: list[dict[str, Any]] = []
        if effective_max_level >= 4:
            for l3 in level_three_timeline:
                sub = build_releasing_level_within_interval(
                    start_sign=l3["sign"],
                    period_start=l3["start"],
                    period_end=l3["end"],
                    fortune_sign=fortune_sign,
                    parent_sign=l3["sign"],
                    level=4,
                    analysis_utc=analysis_utc,
                    max_periods=64,
                )
                level_four_timeline.extend(
                    _filter_periods_to_window(sub, effective_ws, effective_we)
                )

        current_level_2 = None
        current_level_3 = None
        current_level_4 = None
        if current_level_1 is not None and effective_max_level >= 2:
            c2_list = build_releasing_level_within_interval(
                start_sign=current_level_1["sign"],
                period_start=current_level_1["start"],
                period_end=current_level_1["end"],
                fortune_sign=fortune_sign,
                parent_sign=current_level_1["sign"],
                level=2,
                analysis_utc=analysis_utc,
            )
            current_level_2 = next(
                (item for item in c2_list if item["is_active"]), None
            )
        if current_level_2 is not None and effective_max_level >= 3:
            c3_list = build_releasing_level_within_interval(
                start_sign=current_level_2["sign"],
                period_start=current_level_2["start"],
                period_end=current_level_2["end"],
                fortune_sign=fortune_sign,
                parent_sign=current_level_2["sign"],
                level=3,
                analysis_utc=analysis_utc,
            )
            current_level_3 = next(
                (item for item in c3_list if item["is_active"]), None
            )
        if current_level_3 is not None and effective_max_level >= 4:
            c4_list = build_releasing_level_within_interval(
                start_sign=current_level_3["sign"],
                period_start=current_level_3["start"],
                period_end=current_level_3["end"],
                fortune_sign=fortune_sign,
                parent_sign=current_level_3["sign"],
                level=4,
                analysis_utc=analysis_utc,
                max_periods=64,
            )
            current_level_4 = next(
                (item for item in c4_list if item["is_active"]), None
            )
    else:
        level_one_timeline = build_releasing_level_preview(
            start_sign=start_sign,
            period_start=birth_utc,
            fortune_sign=fortune_sign,
            parent_sign=start_sign,
            level=1,
            analysis_utc=analysis_utc,
        )
        current_level_1 = next(
            (item for item in level_one_timeline if item["is_active"]), None
        )

        level_two_timeline = []
        current_level_2 = None
        if current_level_1 is not None and effective_max_level >= 2:
            level_two_timeline = build_releasing_level_within_interval(
                start_sign=current_level_1["sign"],
                period_start=current_level_1["start"],
                period_end=current_level_1["end"],
                fortune_sign=fortune_sign,
                parent_sign=current_level_1["sign"],
                level=2,
                analysis_utc=analysis_utc,
            )
            current_level_2 = next(
                (item for item in level_two_timeline if item["is_active"]), None
            )

        level_three_timeline = []
        current_level_3 = None
        if current_level_2 is not None and effective_max_level >= 3:
            level_three_timeline = build_releasing_level_within_interval(
                start_sign=current_level_2["sign"],
                period_start=current_level_2["start"],
                period_end=current_level_2["end"],
                fortune_sign=fortune_sign,
                parent_sign=current_level_2["sign"],
                level=3,
                analysis_utc=analysis_utc,
            )
            current_level_3 = next(
                (item for item in level_three_timeline if item["is_active"]),
                None,
            )

        level_four_timeline = []
        current_level_4 = None
        if current_level_3 is not None and effective_max_level >= 4:
            level_four_timeline = build_releasing_level_within_interval(
                start_sign=current_level_3["sign"],
                period_start=current_level_3["start"],
                period_end=current_level_3["end"],
                fortune_sign=fortune_sign,
                parent_sign=current_level_3["sign"],
                level=4,
                analysis_utc=analysis_utc,
                max_periods=64,
            )
            current_level_4 = next(
                (item for item in level_four_timeline if item["is_active"]),
                None,
            )

    track: dict[str, Any] = {
        "base_point": LOT_POINT_NAMES[lot_key],
        "base_point_label": LOT_LABELS[lot_key],
        "lot": lot_payload,
        "release_start_sign": start_sign,
        "release_start_sign_label": sign_label(start_sign),
        "start_sign_adjusted": start_sign != lot_payload["sign"],
        "angular_reference_sign": fortune_sign,
        "peak_signs": peak_signs_from_fortune(fortune_sign),
        "current_level_1": clean_releasing_period(
            current_level_1, display_timezone=display_timezone
        ),
    }
    if effective_max_level >= 2:
        track["current_level_2"] = clean_releasing_period(
            current_level_2, display_timezone=display_timezone
        )
    if effective_max_level >= 3:
        track["current_level_3"] = clean_releasing_period(
            current_level_3, display_timezone=display_timezone
        )
    if effective_max_level >= 4:
        track["current_level_4"] = clean_releasing_period(
            current_level_4, display_timezone=display_timezone
        )

    cleaned_l1 = clean_releasing_timeline(
        level_one_timeline, display_timezone=display_timezone, omit_labels=is_windowed
    )
    cleaned_l2 = (
        clean_releasing_timeline(
            level_two_timeline,
            display_timezone=display_timezone,
            omit_labels=is_windowed,
        )
        if effective_max_level >= 2
        else []
    )
    cleaned_l3 = (
        clean_releasing_timeline(
            level_three_timeline,
            display_timezone=display_timezone,
            omit_labels=is_windowed,
        )
        if effective_max_level >= 3
        else []
    )
    cleaned_l4 = (
        clean_releasing_timeline(
            level_four_timeline,
            display_timezone=display_timezone,
            omit_labels=is_windowed,
        )
        if effective_max_level >= 4
        else []
    )

    track["level_1_timeline"] = cleaned_l1
    if effective_max_level >= 2:
        track["level_2_timeline"] = cleaned_l2
    if effective_max_level >= 3:
        track["level_3_timeline"] = cleaned_l3
    if effective_max_level >= 4:
        track["level_4_timeline"] = cleaned_l4
    return track


def _unresolved_lot_payload(lot_key: str) -> dict[str, Any]:
    return {
        "id": LOT_POINT_NAMES[lot_key],
        "label_zh": LOT_LABELS[lot_key],
        "lot": lot_key,
        "lot_label": LOT_LABELS[lot_key],
        "sign": None,
        "sign_zh": None,
        "degree_in_sign": None,
        "longitude": None,
        "house": None,
        "house_label": None,
        "status": "underdetermined_ascendant",
    }


def _unresolved_releasing_track(
    lot_key: str,
    *,
    is_windowed: bool = False,
    effective_max_level: int = 4,
) -> dict[str, Any]:
    track: dict[str, Any] = {
        "status": "underdetermined_ascendant",
        "ascendant_resolved": False,
        "unavailable_reason": "lot_requires_resolved_ascendant",
        "base_point": LOT_POINT_NAMES[lot_key],
        "base_point_label": LOT_LABELS[lot_key],
        "lot": _unresolved_lot_payload(lot_key),
        "release_start_sign": None,
        "release_start_sign_label": None,
        "start_sign_adjusted": False,
        "angular_reference_sign": None,
        "peak_signs": [],
        "current_level_1": None,
    }
    if effective_max_level >= 2:
        track["current_level_2"] = None
    if effective_max_level >= 3:
        track["current_level_3"] = None
    if effective_max_level >= 4:
        track["current_level_4"] = None
    track["level_1_timeline"] = []
    if effective_max_level >= 2:
        track["level_2_timeline"] = []
    if effective_max_level >= 3:
        track["level_3_timeline"] = []
    if effective_max_level >= 4:
        track["level_4_timeline"] = []
    return track


def _zr_calculation_basis(fortune_sign: str | None) -> dict[str, Any]:
    return {
        "method_id": "brennan_schaim_zodiacal_releasing_2019_v1",
        "source_authors": ["Chris Brennan", "Leisa Schaim"],
        "source_title": "Zodiacal Releasing: An Ancient Timing Technique, episode192",
        "source_date": "2019-02-11",
        "year_basis": "egyptian_360_day",
        "year_days": ZR_LEVEL_UNIT_DAYS[1],
        "interval_time_basis": "elapsed_utc_days",
        "angular_reference_point": LOT_POINT_NAMES["lot_of_fortune"],
        "angular_reference_sign": fortune_sign,
        "spirit_same_sign_rule": "advance_spirit_one_sign",
        "published_levels": [1, 2, 3, 4],
    }


def build_zodiacal_releasing_payload(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    natal_lots: Mapping[str, dict[str, Any]] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    lots: Sequence[str] | None = None,
    max_level: int | None = None,
) -> dict[str, Any]:
    selected_lots = (
        tuple(dict.fromkeys(lots))
        if lots is not None
        else (
            "spirit",
            "fortune",
            "eros",
        )
    )
    lot_key_map = {
        "spirit": "lot_of_spirit",
        "fortune": "lot_of_fortune",
        "eros": "lot_of_eros",
    }
    is_windowed = window_start is not None or window_end is not None
    effective_max_level = (
        max_level if max_level is not None else (2 if is_windowed else 4)
    )

    if not is_ascendant_resolved(natal_subject):
        basis = _zr_calculation_basis(None)
        basis["status"] = "underdetermined_ascendant"
        unresolved_payload: dict[str, Any] = {
            "status": "underdetermined_ascendant",
            "ascendant_resolved": False,
            "unavailable_reason": "lot_of_fortune_and_lot_of_spirit_require_resolved_ascendant",
            "calculation_basis": basis,
        }
        if window_start is not None:
            unresolved_payload["window_start"] = window_start
        if window_end is not None:
            unresolved_payload["window_end"] = window_end
        for lot_name in selected_lots:
            unresolved_payload[lot_name] = _unresolved_releasing_track(
                lot_key_map[lot_name],
                is_windowed=is_windowed,
                effective_max_level=effective_max_level,
            )
        return unresolved_payload

    birth_utc = birth_info.utc_calendar
    analysis_utc = utc_calendar(analysis_datetime)
    display_timezone = parse_timezone_name(birth_info.timezone)
    resolved_lots = (
        {key: dict(value) for key, value in natal_lots.items()}
        if natal_lots is not None
        else build_lot_payloads(natal_subject)
    )
    fortune_sign = resolved_lots["lot_of_fortune"]["sign"]
    spirit_start_sign = resolved_lots["lot_of_spirit"]["sign"]
    if spirit_start_sign == fortune_sign:
        spirit_start_sign = next_sign(spirit_start_sign)
    eros_start_sign = resolved_lots["lot_of_eros"]["sign"]
    start_sign_map = {
        "spirit": spirit_start_sign,
        "fortune": fortune_sign,
        "eros": eros_start_sign,
    }
    payload: dict[str, Any] = {
        "calculation_basis": _zr_calculation_basis(fortune_sign),
    }
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    for lot_name in selected_lots:
        lot_key = lot_key_map[lot_name]
        payload[lot_name] = build_zodiacal_releasing_for_lot(
            lot_key,
            resolved_lots[lot_key],
            birth_utc=birth_utc,
            analysis_utc=analysis_utc,
            display_timezone=display_timezone,
            start_sign=start_sign_map[lot_name],
            fortune_sign=fortune_sign,
            window_start=window_start,
            window_end=window_end,
            max_level=max_level,
        )
    return payload
