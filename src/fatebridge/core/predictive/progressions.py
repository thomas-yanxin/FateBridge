"""次限法（二次推运）与三限法（三次推运）。"""

from __future__ import annotations

from datetime import datetime, timedelta
from fractions import Fraction
from typing import Any

from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.equatorial_directions import directed_midheaven_longitude
from fatebridge.core.astro.geometry import (
    _house_for_longitude,
    is_prograde_house_partition,
)
from fatebridge.core.astro.native_chart import HOUSE_ATTRIBUTES, NativeSubject
from fatebridge.core.astro.parts import _build_houses
from fatebridge.core.astro.time_scales import (
    SECONDARY_PROGRESSION_YEAR_KEY,
    TERTIARY_MONTH_KEYS,
    ProgressionClockOptions,
    TertiaryHouseMethod,
    TertiaryMonthBasis,
    TertiaryProgressionClockOptions,
    secondary_progression_clock_options,
    tertiary_progression_clock_options,
)
from fatebridge.core.astro.western_points import (
    TRANSIT_POINT_NAMES,
    collect_aspect_hits,
    longitude_to_point_dict,
)
from fatebridge.core.ephemeris_runtime import swe
from fatebridge.core.predictive._common import (
    build_subject,
    extract_named_longitudes,
    extract_named_points,
)
from fatebridge.core.predictive.primary_directions import (
    PRIMARY_DIRECTION_TIME_KEY_RATES,
    build_primary_direction_equatorial_context,
    primary_direction_houses_armc,
)
from fatebridge.utils.civil_time import UTCCalendar, ZonedCalendar, utc_calendar
from fatebridge.utils.timezones import format_local_time_or_utc, parse_timezone_name


class ProgressionCalculationOptions(ProgressionClockOptions):
    house_method: str


class TertiaryProgressionCalculationOptions(TertiaryProgressionClockOptions):
    house_method: str


def _elapsed_microseconds(
    birth_utc: UTCCalendar,
    analysis_datetime: datetime,
) -> int:
    delta = utc_calendar(analysis_datetime).elapsed_since(birth_utc)
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def calculate_secondary_progression_clock(
    birth_info: AstroBirthInfo,
    *,
    analysis_datetime: datetime,
) -> tuple[UTCCalendar, ProgressionClockOptions]:
    birth_utc = birth_info.utc_calendar
    elapsed_microseconds = _elapsed_microseconds(birth_utc, analysis_datetime)
    # Astrolog's documented fixed mean-tropical key, not a measured solar year.
    # The day/year unit cancels: divide elapsed microseconds by the exact key.
    progressed_utc = birth_utc.shifted(
        timedelta(
            microseconds=round(
                Fraction(elapsed_microseconds) / SECONDARY_PROGRESSION_YEAR_KEY
            )
        )
    )
    return progressed_utc, secondary_progression_clock_options()


def calculate_tertiary_progression_clock(
    birth_info: AstroBirthInfo,
    *,
    analysis_datetime: datetime,
    month_basis: TertiaryMonthBasis = "tropical_month",
) -> tuple[UTCCalendar, TertiaryProgressionClockOptions]:
    if month_basis not in TERTIARY_MONTH_KEYS:
        raise ValueError(f"Unsupported tertiary month_basis: {month_basis!r}")
    birth_utc = birth_info.utc_calendar
    elapsed_microseconds = _elapsed_microseconds(birth_utc, analysis_datetime)
    key = TERTIARY_MONTH_KEYS[month_basis]
    progressed_utc = birth_utc.shifted(
        timedelta(microseconds=round(Fraction(elapsed_microseconds) / key))
    )
    return progressed_utc, tertiary_progression_clock_options(month_basis)


def _build_progressed_chart_payload(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    progressed_utc: UTCCalendar,
    clock_options: ProgressionClockOptions | TertiaryProgressionClockOptions,
    key_fraction: Fraction,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    high_latitude_fallback: str = "error",
    preferred_house_method: str = "naibod_in_ra",
    name_suffix: str = "progressed",
) -> dict[str, Any]:
    progressed_local = ZonedCalendar(
        progressed_utc, parse_timezone_name(birth_info.timezone)
    ).require_datetime()
    progressed_subject = build_subject(
        name=f"{birth_info.name}-{name_suffix}",
        local_datetime=progressed_local,
        longitude=birth_info.longitude,
        latitude=birth_info.latitude,
        timezone_name=birth_info.timezone,
        house_system=house_system,
        zodiac_type=zodiac_type,
        high_latitude_fallback=high_latitude_fallback,
    )
    positions = extract_named_points(progressed_subject, TRANSIT_POINT_NAMES)
    progressed_houses: list[dict[str, Any]] | None = None

    use_naibod = (
        preferred_house_method == "naibod_in_ra"
        and swe is not None
        and birth_info.time_scales.tt is not None
    )
    if use_naibod:
        pd_ctx = build_primary_direction_equatorial_context(birth_info)
        elapsed_us = _elapsed_microseconds(birth_info.utc_calendar, analysis_datetime)
        progressed_units = float(Fraction(elapsed_us) / (key_fraction * 86_400_000_000))
        prog_armc = (
            pd_ctx.armc + progressed_units * PRIMARY_DIRECTION_TIME_KEY_RATES["naibod"]
        ) % 360.0
        offset = float(
            progressed_subject.calculation_basis.get(
                "ayanamsa_degrees",
                progressed_subject.calculation_basis.get("ayanamsha_degrees", 0.0),
            )
            or 0.0
        )
        if is_ascendant_resolved(natal_subject):
            asc_lon, mc_lon, cusps = primary_direction_houses_armc(
                armc=prog_armc,
                latitude=birth_info.latitude,
                obliquity=pd_ctx.obliquity,
                house_code=natal_subject.houses_system_identifier.encode("ascii"),
                longitude_origin=pd_ctx.longitude_origin,
                zodiac_offset=offset,
            )
            asc_dict = {
                **longitude_to_point_dict("ascendant", asc_lon),
                "house": 1,
                "house_label": "第1宫",
            }
            if is_prograde_house_partition(cusps):
                progressed_houses = _build_houses(
                    asc_lon,
                    house_system,
                    house_cusps=cusps,
                    midheaven=mc_lon,
                )
                for pt_name, pt in positions.items():
                    if pt_name in {"ascendant", "midheaven"}:
                        continue
                    lon_val = pt.get("longitude")
                    if lon_val is not None:
                        h_num = _house_for_longitude(
                            float(lon_val),
                            asc_lon,
                            house_system,
                            house_cusps=cusps,
                        )
                        pt["house"] = h_num
                        pt["house_label"] = f"第{h_num}宫"
            else:
                progressed_houses = []
            mc_house = (
                _house_for_longitude(mc_lon, asc_lon, house_system, house_cusps=cusps)
                if progressed_houses
                else 10
            )
        else:
            mc_lon = directed_midheaven_longitude(
                armc=prog_armc,
                obliquity=pd_ctx.obliquity,
                longitude_origin=pd_ctx.longitude_origin,
                zodiac_offset=offset,
            )
            asc_dict = positions["ascendant"]
            progressed_houses = []
            mc_house = None
        mc_dict = {
            **longitude_to_point_dict("midheaven", mc_lon),
            "house": mc_house,
            "house_label": f"第{mc_house}宫" if mc_house is not None else None,
        }
        positions["ascendant"] = asc_dict
        positions["midheaven"] = mc_dict
        house_method = "naibod_in_ra"
    else:
        asc_dict = positions["ascendant"]
        mc_dict = positions["midheaven"]
        if preferred_house_method == "quotidian_at_progressed_utc":
            if is_ascendant_resolved(progressed_subject):
                cusps = [
                    float(getattr(progressed_subject, attr).abs_pos)
                    for attr in HOUSE_ATTRIBUTES
                ]
                asc_lon_raw = asc_dict.get("longitude")
                mc_lon_raw = mc_dict.get("longitude")
                if (
                    asc_lon_raw is not None
                    and mc_lon_raw is not None
                    and is_prograde_house_partition(cusps)
                ):
                    progressed_houses = _build_houses(
                        float(asc_lon_raw),
                        house_system,
                        house_cusps=cusps,
                        midheaven=float(mc_lon_raw),
                    )
                else:
                    progressed_houses = []
            else:
                progressed_houses = []
            house_method = "quotidian_at_progressed_utc"
        else:
            house_method = "quotidian_at_progressed_UTC"

    prog_longitudes = {
        name: float(pt["longitude"])
        for name, pt in positions.items()
        if pt.get("longitude") is not None
    }
    natal_longitudes = extract_named_longitudes(natal_subject, TRANSIT_POINT_NAMES)
    hits = collect_aspect_hits(
        source_longitudes=prog_longitudes,
        target_longitudes=natal_longitudes,
        orb_limit=orb_limit,
    )
    hits_total_count = len(hits)
    selected_hits = hits[:max_hits] if max_hits is not None else hits
    calculation_options: dict[str, Any] = {
        **clock_options,
        "house_method": house_method,
    }
    payload: dict[str, Any] = {
        "calculation_options": calculation_options,
        "calculation_basis": progressed_subject.calculation_basis,
        "progressed_datetime": format_local_time_or_utc(progressed_local),
        "sun": positions["sun"],
        "moon": positions["moon"],
        "ascendant": asc_dict,
        "midheaven": mc_dict,
        "positions": positions,
        **({"houses": progressed_houses} if progressed_houses is not None else {}),
        "aspects": selected_hits,
        "aspects_total_count": hits_total_count,
        "subject": progressed_subject,
    }
    if len(selected_hits) < hits_total_count:
        payload["aspects_truncated"] = True
    return payload


def build_secondary_progression_payload(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    progressed_utc, clock_options = calculate_secondary_progression_clock(
        birth_info, analysis_datetime=analysis_datetime
    )
    return _build_progressed_chart_payload(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        progressed_utc=progressed_utc,
        clock_options=clock_options,
        key_fraction=SECONDARY_PROGRESSION_YEAR_KEY,
        house_system=house_system,
        zodiac_type=zodiac_type,
        orb_limit=orb_limit,
        max_hits=max_hits,
        high_latitude_fallback=high_latitude_fallback,
        preferred_house_method="naibod_in_ra",
        name_suffix="progressed",
    )


def build_tertiary_progression_payload(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    analysis_datetime: datetime,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    high_latitude_fallback: str = "error",
    month_basis: TertiaryMonthBasis = "tropical_month",
    house_method: TertiaryHouseMethod = "quotidian_at_progressed_utc",
) -> dict[str, Any]:
    progressed_utc, clock_options = calculate_tertiary_progression_clock(
        birth_info, analysis_datetime=analysis_datetime, month_basis=month_basis
    )
    return _build_progressed_chart_payload(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        progressed_utc=progressed_utc,
        clock_options=clock_options,
        key_fraction=TERTIARY_MONTH_KEYS[month_basis],
        house_system=house_system,
        zodiac_type=zodiac_type,
        orb_limit=orb_limit,
        max_hits=max_hits,
        high_latitude_fallback=high_latitude_fallback,
        preferred_house_method=house_method,
        name_suffix="tertiary",
    )
