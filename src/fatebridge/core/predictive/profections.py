"""岁运（年主星）推运法（Annual Profections）。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.astrology_tables import RULER_BY_SIGN, SIGNS
from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.native_chart import NativeSubject
from fatebridge.core.astro.western_points import (
    TIMING_POINT_NAMES,
    collect_aspect_hits,
    normalize_sign_name,
    planet_label,
    sign_label,
)
from fatebridge.core.predictive._common import (
    build_subject,
    extract_reference_longitudes,
    extract_reference_points,
    resolve_last_birthday,
    resolve_local_birthday_anniversary,
)
from fatebridge.core.time_window import overlaps_window, parse_window_bound
from fatebridge.utils.civil_time import ZonedCalendar, utc_calendar
from fatebridge.utils.timezones import format_local_time_or_utc, parse_timezone_name

_TIMING_POINT_NAME_SET = frozenset(TIMING_POINT_NAMES)


def monthly_profection_segment(
    year_start: datetime, year_end: datetime, month_offset: int
) -> tuple[datetime, datetime]:
    """Return the [start, end) of the month_offset-th equal twelfth.

    Divide elapsed UTC time into twelfths, then display in the starting zone.
    Derive each boundary from the full interval so microsecond rounding never
    accumulates and the last boundary remains exactly year_end.
    """
    year = ZonedCalendar.from_datetime(year_start)
    span = utc_calendar(year_end).elapsed_since(year.utc)
    start = year.utc.shifted(span * month_offset / 12)
    end = year.utc.shifted(span * (month_offset + 1) / 12)
    return (
        ZonedCalendar(start, year.zone).require_datetime(),
        ZonedCalendar(end, year.zone).require_datetime(),
    )


def monthly_profection_index(
    year_start: datetime, year_end: datetime, moment: datetime
) -> int:
    """Index (0–11) of the equal-twelfth segment that contains moment."""
    instant = utc_calendar(moment)
    for index in range(11, 0, -1):
        start, _ = monthly_profection_segment(year_start, year_end, index)
        if instant >= utc_calendar(start):
            return index
    return 0


def build_annual_profection_payload(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    anniversary = resolve_last_birthday(birth_info, analysis_datetime=analysis_datetime)
    analysis_datetime = anniversary.analysis_datetime
    last_birthday = anniversary.start
    age_years_int = anniversary.nominal_year - birth_info.local_datetime.year
    activated_house = (age_years_int % 12) + 1

    next_birthday = resolve_local_birthday_anniversary(
        birth_info.local_datetime,
        anniversary.nominal_year + 1,
        tzinfo=last_birthday.tzinfo,
        clock_policy="compatible",
    )
    months_since_birthday = monthly_profection_index(
        last_birthday, next_birthday, analysis_datetime
    )
    monthly_house = ((activated_house - 1 + months_since_birthday) % 12) + 1

    payload: dict[str, Any] = {
        "age_years": age_years_int,
        "year_start": last_birthday.isoformat(),
        "year_end": next_birthday.isoformat(),
        "calculation_options": {
            "annual_basis": "civil_birth_anniversary",
            "monthly_basis": "equal_UTC_twelfths",
            "anniversary_clock_policy": "compatible",
            "timezone": birth_info.timezone,
        },
        "activated_house": activated_house,
        "activated_sign": None,
        "activated_sign_label": None,
        "lord": None,
        "lord_label": None,
        "monthly_house": monthly_house,
        "monthly_sign": None,
        "monthly_sign_label": None,
    }
    asc_resolved = is_ascendant_resolved(natal_subject)
    asc_index: int | None = None
    if not asc_resolved:
        payload.update(
            status="underdetermined_ascendant",
            ascendant_resolved=False,
            unavailable_reason="ascendant_required_for_profection_sign_and_lord",
        )
    else:
        asc_sign = normalize_sign_name(natal_subject.ascendant.sign)
        asc_index = SIGNS.index(asc_sign)
        activated_sign = SIGNS[(asc_index + activated_house - 1) % 12]
        lord = RULER_BY_SIGN[activated_sign]
        monthly_sign = SIGNS[(asc_index + monthly_house - 1) % 12]
        payload.update(
            activated_sign=activated_sign,
            activated_sign_label=sign_label(activated_sign),
            lord=lord,
            lord_label=planet_label(lord),
            monthly_sign=monthly_sign,
            monthly_sign_label=sign_label(monthly_sign),
        )

    if window_start is not None or window_end is not None:
        zone = parse_timezone_name(birth_info.timezone)
        ws_utc = (
            utc_calendar(parse_window_bound(window_start, is_end=False))
            if window_start is not None
            else birth_info.utc_calendar
        )
        we_utc = (
            utc_calendar(parse_window_bound(window_end, is_end=True))
            if window_end is not None
            else ws_utc.shifted(timedelta(days=5 * 365))
        )
        ws_local = ZonedCalendar(ws_utc, zone).require_datetime()
        we_local = ZonedCalendar(we_utc, zone).require_datetime()
        birth_year = birth_info.local_datetime.year
        start_nom = max(birth_year, ws_local.year - 1)
        end_nom = max(start_nom, we_local.year + 1)
        profections: list[dict[str, Any]] = []
        for nom_year in range(start_nom, end_nom + 1):
            y_start = (
                birth_info.local_datetime
                if nom_year == birth_year
                else resolve_local_birthday_anniversary(
                    birth_info.local_datetime,
                    nom_year,
                    tzinfo=zone,
                    clock_policy="compatible",
                )
            )
            y_end = resolve_local_birthday_anniversary(
                birth_info.local_datetime,
                nom_year + 1,
                tzinfo=zone,
                clock_policy="compatible",
            )
            if not overlaps_window(
                y_start.isoformat(),
                y_end.isoformat(),
                window_start,
                window_end,
                end_exclusive=True,
            ):
                continue
            y_age = nom_year - birth_year
            y_house = (y_age % 12) + 1
            row: dict[str, Any] = {
                "age_years": y_age,
                "year_start": y_start.isoformat(),
                "year_end": y_end.isoformat(),
                "activated_house": y_house,
                "activated_sign": None,
                "activated_sign_label": None,
                "lord": None,
                "lord_label": None,
            }
            if asc_index is not None:
                y_sign = SIGNS[(asc_index + y_house - 1) % 12]
                y_lord = RULER_BY_SIGN[y_sign]
                row.update(
                    activated_sign=y_sign,
                    activated_sign_label=sign_label(y_sign),
                    lord=y_lord,
                    lord_label=planet_label(y_lord),
                )
            profections.append(row)
        payload["profections"] = profections
        if window_start is not None:
            payload["window_start"] = window_start
        if window_end is not None:
            payload["window_end"] = window_end
    return payload


def build_monthly_profections_payload(
    *,
    annual_house: int,
    asc_sign: str | None,
    year_start: datetime,
    year_end: datetime,
    analysis_datetime: datetime,
) -> list[dict[str, Any]]:
    timeline: list[dict[str, Any]] = []
    asc_index = SIGNS.index(asc_sign) if asc_sign is not None else None
    instant = utc_calendar(analysis_datetime)
    for month_offset in range(12):
        start, end = monthly_profection_segment(year_start, year_end, month_offset)
        house = ((annual_house - 1 + month_offset) % 12) + 1
        entry: dict[str, Any] = {
            "month_index": month_offset + 1,
            "house": house,
            "house_label": f"第{house}宫",
            "sign": None,
            "sign_zh": None,
            "lord": None,
            "lord_label": None,
            "start": format_local_time_or_utc(start),
            "end": format_local_time_or_utc(end),
            "active": utc_calendar(start) <= instant < utc_calendar(end),
        }
        if asc_index is not None:
            sign_name = SIGNS[(asc_index + house - 1) % 12]
            ruler = RULER_BY_SIGN[sign_name]
            entry.update(
                sign=sign_name,
                sign_zh=sign_label(sign_name),
                lord=ruler,
                lord_label=planet_label(ruler),
            )
        else:
            entry["status"] = "underdetermined_ascendant"
        timeline.append(entry)
    return timeline


def build_given_year_payload(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    annual_profection: dict[str, Any],
    analysis_longitude: float,
    analysis_latitude: float,
    analysis_timezone: str,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    analysis_subject: NativeSubject | None = None,
    transit_hits: list[dict[str, Any]] | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    zone = parse_timezone_name(analysis_timezone)
    year_start_iso = annual_profection.get("year_start")
    year_end_iso = annual_profection.get("year_end")
    if isinstance(year_start_iso, str) and isinstance(year_end_iso, str):
        analysis_utc = utc_calendar(analysis_datetime)
        if analysis_utc < birth_info.utc_calendar:
            raise ValueError("分析时刻不能早于出生时刻。")
        last_birthday_utc = ZonedCalendar.from_isoformat(year_start_iso).utc
        year_end_utc = ZonedCalendar.from_isoformat(year_end_iso).utc
    else:
        anniversary = resolve_last_birthday(
            birth_info,
            analysis_datetime=analysis_datetime,
        )
        analysis_utc = utc_calendar(anniversary.analysis_datetime)
        last_birthday_utc = utc_calendar(anniversary.start)
        year_end_utc = utc_calendar(
            resolve_local_birthday_anniversary(
                birth_info.local_datetime,
                anniversary.nominal_year + 1,
                tzinfo=anniversary.start.tzinfo,
                clock_policy="compatible",
            )
        )
    analysis_local = ZonedCalendar(analysis_utc, zone).require_datetime()
    last_birthday = ZonedCalendar(last_birthday_utc, zone).require_datetime()
    year_end = ZonedCalendar(year_end_utc, zone).require_datetime()
    given_year_subject = analysis_subject or build_subject(
        name=f"{birth_info.name}-given-year",
        local_datetime=analysis_local,
        longitude=analysis_longitude,
        latitude=analysis_latitude,
        timezone_name=analysis_timezone,
        house_system=house_system,
        zodiac_type=zodiac_type,
        high_latitude_fallback=high_latitude_fallback,
    )
    natal_asc_resolved = is_ascendant_resolved(natal_subject)
    given_year_asc_resolved = is_ascendant_resolved(given_year_subject)
    asc_sign_name = (
        normalize_sign_name(natal_subject.ascendant.sign)
        if natal_asc_resolved
        else None
    )
    is_windowed = window_start is not None or window_end is not None
    if is_windowed:
        birth_zone = parse_timezone_name(birth_info.timezone)
        ws_utc = (
            utc_calendar(parse_window_bound(window_start, is_end=False))
            if window_start is not None
            else birth_info.utc_calendar
        )
        we_utc = (
            utc_calendar(parse_window_bound(window_end, is_end=True))
            if window_end is not None
            else ws_utc.shifted(timedelta(days=366))
        )
        ws_local = ZonedCalendar(ws_utc, birth_zone).require_datetime()
        we_local = ZonedCalendar(we_utc, birth_zone).require_datetime()
        birth_year = birth_info.local_datetime.year
        start_nom = max(birth_year, ws_local.year - 1)
        end_nom = max(start_nom, we_local.year + 1)
        monthly_profections: list[dict[str, Any]] = []
        for nom_year in range(start_nom, end_nom + 1):
            y_start_birth = (
                birth_info.local_datetime
                if nom_year == birth_year
                else resolve_local_birthday_anniversary(
                    birth_info.local_datetime,
                    nom_year,
                    tzinfo=birth_zone,
                    clock_policy="compatible",
                )
            )
            y_end_birth = resolve_local_birthday_anniversary(
                birth_info.local_datetime,
                nom_year + 1,
                tzinfo=birth_zone,
                clock_policy="compatible",
            )
            if not overlaps_window(
                y_start_birth.isoformat(),
                y_end_birth.isoformat(),
                window_start,
                window_end,
                end_exclusive=True,
            ):
                continue
            y_house = ((nom_year - birth_year) % 12) + 1
            y_start_disp = ZonedCalendar(
                utc_calendar(y_start_birth), zone
            ).require_datetime()
            y_end_disp = ZonedCalendar(
                utc_calendar(y_end_birth), zone
            ).require_datetime()
            year_months = build_monthly_profections_payload(
                annual_house=y_house,
                asc_sign=asc_sign_name,
                year_start=y_start_disp,
                year_end=y_end_disp,
                analysis_datetime=analysis_local,
            )
            monthly_profections.extend(
                entry
                for entry in year_months
                if overlaps_window(
                    entry["start"],
                    entry["end"],
                    window_start,
                    window_end,
                    end_exclusive=True,
                )
            )
    else:
        monthly_profections = build_monthly_profections_payload(
            annual_house=annual_profection["activated_house"],
            asc_sign=asc_sign_name,
            year_start=last_birthday,
            year_end=year_end,
            analysis_datetime=analysis_local,
        )
    if transit_hits is not None:
        hits = [
            hit
            for hit in transit_hits
            if hit["source"] in _TIMING_POINT_NAME_SET
            and hit["target"] in _TIMING_POINT_NAME_SET
        ]
    else:
        source_longitudes = extract_reference_longitudes(given_year_subject)
        target_longitudes = extract_reference_longitudes(natal_subject)
        hits = collect_aspect_hits(
            source_longitudes=source_longitudes,
            target_longitudes=target_longitudes,
            orb_limit=orb_limit,
        )
    hits_total_count = len(hits)
    selected_hits = hits[:max_hits] if max_hits is not None else hits
    reference = extract_reference_points(given_year_subject)
    payload: dict[str, Any] = {
        "analysis_datetime": format_local_time_or_utc(analysis_local),
        "year_start": format_local_time_or_utc(last_birthday),
        "year_end": format_local_time_or_utc(year_end),
        "sun": reference["sun"],
        "moon": reference["moon"],
        "ascendant": reference["ascendant"],
        "midheaven": reference["midheaven"],
        "annual_profection": annual_profection,
        "monthly_profections": monthly_profections,
        "aspects": selected_hits,
        "aspects_total_count": hits_total_count,
        "location": {
            "longitude": analysis_longitude,
            "latitude": analysis_latitude,
            "timezone": analysis_timezone,
        },
    }
    from fatebridge.utils.house_systems import (
        house_system_fields,
        house_system_name_for_letter,
    )

    hs_id = getattr(given_year_subject, "houses_system_identifier", None)
    eff_hs = house_system_name_for_letter(hs_id) if isinstance(hs_id, str) else None
    if eff_hs:
        payload.update(house_system_fields(eff_hs))
    if given_year_subject.calculation_basis.get("high_latitude_fallback_applied"):
        payload["requested_house_system"] = given_year_subject.calculation_basis.get(
            "requested_house_system"
        )
        payload["high_latitude_fallback_applied"] = True
    if not natal_asc_resolved or not given_year_asc_resolved:
        payload.update(
            status="underdetermined_ascendant",
            natal_ascendant_resolved=natal_asc_resolved,
            ascendant_resolved=given_year_asc_resolved,
            unavailable_reason="ascendant_required_for_profection_signs_and_ascendant_hits",
        )
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return payload
