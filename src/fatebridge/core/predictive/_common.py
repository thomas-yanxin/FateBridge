"""西占推运共享常量与跨技法计算函数。"""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from datetime import tzinfo as DateTimeZone
from fractions import Fraction
from typing import Any, Literal, overload

from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.core.astro.birth import (
    AstroBirthInfo,
    GeocentricBirthInfo,
    build_astro_birth_info,
    build_geocentric_birth_info,
    require_resolved_birth_timezone,
)
from fatebridge.core.astro.event_reference import ASC_INDEPENDENT_HOUSES
from fatebridge.core.astro.geometry import (
    Angle,
    _house_for_longitude,
    combine_longitudes_exact,
    is_prograde_house_partition,
    longitude_float,
    native_lahiri_ayanamsha,
    normalize_angle,
)
from fatebridge.core.astro.house_positions import build_ecliptic_house_projection
from fatebridge.core.astro.native_chart import (
    HOUSE_ATTRIBUTES,
    NativeSubject,
    build_native_subject,
)
from fatebridge.core.astro.physical_epoch import PhysicalEpoch
from fatebridge.core.astro.western_points import (
    TIMING_POINT_NAMES,
    longitude_to_point_dict,
    normalize_sign_name,
    point_absolute_position,
    point_attribute_name,
    point_to_dict,
)
from fatebridge.core.batch_cache import batch_cached, freeze_cache_value
from fatebridge.core.ephemeris_runtime import swe
from fatebridge.core.execution_context import current_datetime
from fatebridge.utils.astro_vocab import canonical_body_id
from fatebridge.utils.civil_time import (
    ZonedCalendar,
    parse_strict_datetime_text,
    utc_calendar,
)
from fatebridge.utils.house_systems import normalize_house_system, normalize_zodiac_type
from fatebridge.utils.timezones import (
    parse_timezone_name,
    require_defined_gap_offsets,
    validate_local_clock,
)

TROPICAL_YEAR_DAYS = 365.2425

LOT_LABELS = {
    "lot_of_fortune": "幸运点",
    "lot_of_spirit": "精神点",
    "lot_of_eros": "爱神点",
}
LOT_POINT_NAMES = {
    "lot_of_fortune": "fortune",
    "lot_of_spirit": "spirit",
    "lot_of_eros": "eros",
}
LOT_KEY_BY_POINT_NAME = {value: key for key, value in LOT_POINT_NAMES.items()}
ZR_PHASE_LABELS = {
    "angular": "角宫",
    "succedent": "续宫",
    "cadent": "衰宫",
}


def ensure_predictive_backend_available() -> None:
    if swe is None:
        raise ModuleNotFoundError("Swiss Ephemeris 未安装，无法启用西占推运能力。")


@overload
def build_predictive_birth_info(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_longitude: float,
    birth_latitude: float,
    birth_minute: int = 0,
    birth_second: int | None = 0,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    name: str | None = None,
    birth_place: str | None = None,
) -> AstroBirthInfo: ...


@overload
def build_predictive_birth_info(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_longitude: float | None,
    birth_latitude: float | None,
    birth_minute: int = 0,
    birth_second: int | None = 0,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    name: str | None = None,
    birth_place: str | None = None,
) -> AstroBirthInfo | GeocentricBirthInfo: ...


def build_predictive_birth_info(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    birth_hour: int,
    birth_longitude: float | None,
    birth_latitude: float | None,
    birth_minute: int = 0,
    birth_second: int | None = 0,
    birth_timezone: str | None = None,
    birth_utc_offset: str | None = None,
    name: str | None = None,
    birth_place: str | None = None,
) -> AstroBirthInfo | GeocentricBirthInfo:
    if birth_longitude is None or birth_latitude is None:
        return build_geocentric_birth_info(
            birth_year=birth_year,
            birth_month=birth_month,
            birth_day=birth_day,
            birth_hour=birth_hour,
            birth_minute=birth_minute,
            birth_second=birth_second,
            birth_timezone=birth_timezone,
            birth_utc_offset=birth_utc_offset,
            name=name,
            birth_place=birth_place,
            require_resolved_timezone=True,
        )
    return build_astro_birth_info(
        birth_year=birth_year,
        birth_month=birth_month,
        birth_day=birth_day,
        birth_hour=birth_hour,
        birth_minute=birth_minute,
        birth_second=birth_second,
        birth_timezone=birth_timezone,
        birth_utc_offset=birth_utc_offset,
        birth_longitude=birth_longitude,
        birth_latitude=birth_latitude,
        name=name,
        birth_place=birth_place,
        require_resolved_timezone=True,
    )


def _parse_aware_or_local_analysis_datetime(
    text: str,
    *,
    fallback_tzinfo: DateTimeZone,
) -> datetime:
    parsed_date, (hour_i, min_i, sec_i), offset_s = parse_strict_datetime_text(text)
    second = 0 if sec_i is None else sec_i
    if offset_s is None:
        target = datetime(
            parsed_date.year,
            parsed_date.month,
            parsed_date.day,
            hour_i,
            min_i,
            second,
            tzinfo=fallback_tzinfo,
        )
        validate_local_clock(target, clock_label="分析钟时")
        return target
    if offset_s == "Z":
        offset_delta = timedelta(0)
    else:
        sign = 1 if offset_s[0] == "+" else -1
        parts = [int(p) for p in offset_s[1:].split(":")]
        oh, om = parts[0], parts[1]
        os_sec = parts[2] if len(parts) == 3 else 0
        offset_delta = timedelta(hours=oh, minutes=om, seconds=os_sec) * sign
    return datetime(
        parsed_date.year,
        parsed_date.month,
        parsed_date.day,
        hour_i,
        min_i,
        second,
        tzinfo=timezone(offset_delta),
    )


def build_analysis_datetime(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    analysis_hour: int | None = None,
    analysis_minute: int | None = None,
    analysis_datetime: str | None = None,
) -> datetime:
    """Resolve the target clock independently of the natal clock.

    When `analysis_datetime` is provided, its explicit UTC offset (if any) is
    preserved as an unambiguous physical instant rather than re-interpreting the
    wall clock in `birth_timezone`. When all components are omitted, the frozen
    call clock (`current_datetime`) is returned directly without truncating
    seconds or stripping DST `fold` disambiguation.
    """
    timezone_name = birth_info.timezone
    tzinfo = parse_timezone_name(timezone_name)
    if analysis_datetime is not None:
        return _parse_aware_or_local_analysis_datetime(
            analysis_datetime, fallback_tzinfo=tzinfo
        )
    year, month, day = analysis_year, analysis_month, analysis_day
    all_date_omitted = year is None and month is None and day is None
    if all_date_omitted and analysis_hour is None and analysis_minute is None:
        return current_datetime(tzinfo, timezone_name, now_provider=datetime.now)
    now: datetime | None = None
    if year is None or month is None or day is None:
        now = current_datetime(tzinfo, timezone_name, now_provider=datetime.now)
        year = now.year if year is None else year
        month = now.month if month is None else month
        if day is None:
            day = min(now.day, monthrange(year, month)[1])
    if all_date_omitted:
        assert now is not None
        hour = now.hour if analysis_hour is None else analysis_hour
        minute = now.minute if analysis_minute is None else analysis_minute
        preserve_fold = (
            analysis_hour is None
            and analysis_minute is None
            and year == now.year
            and month == now.month
            and day == now.day
        )
        fold = now.fold if preserve_fold else 0
    else:
        hour = 0 if analysis_hour is None else analysis_hour
        minute = 0 if analysis_minute is None else analysis_minute
        fold = 0
    target = datetime(year, month, day, hour, minute, tzinfo=tzinfo, fold=fold)
    validate_local_clock(
        target,
        clock_label="分析钟时",
        allow_ambiguous=bool(
            all_date_omitted and analysis_hour is None and analysis_minute is None
        ),
    )
    return target


def resolve_local_birthday_anniversary(
    birth_local_datetime: datetime,
    target_year: int,
    *,
    tzinfo: DateTimeZone | None = None,
    clock_policy: Literal["preserve_wall", "compatible"] = "preserve_wall",
) -> datetime:
    """Reconstruct the original birthday; callers select generated-clock policy.

    Strict calendar Firdaria validates the preserved wall clock itself.
    Profections use Temporal-compatible generated anniversaries: earlier on
    backward transitions, forward by the gap on forward transitions.
    """
    target_day = min(
        birth_local_datetime.day,
        monthrange(target_year, birth_local_datetime.month)[1],
    )
    moment = datetime(
        target_year,
        birth_local_datetime.month,
        target_day,
        birth_local_datetime.hour,
        birth_local_datetime.minute,
        birth_local_datetime.second,
        birth_local_datetime.microsecond,
        tzinfo=tzinfo or birth_local_datetime.tzinfo,
    )
    if clock_policy == "compatible":
        require_defined_gap_offsets(moment, clock_label="计算所得的周年钟时")
        moment = ZonedCalendar.from_datetime(moment).require_datetime()
        validate_local_clock(
            moment, allow_ambiguous=True, clock_label="计算所得的周年钟时"
        )
    return moment


@dataclass(frozen=True)
class BirthdayAnniversary:
    analysis_datetime: datetime
    nominal_year: int
    start: datetime


def resolve_last_birthday(
    birth_info: AstroBirthInfo, *, analysis_datetime: datetime
) -> BirthdayAnniversary:
    """Locate the anniversary by exact instant and retain its nominal year.

    A date-line gap can move a December anniversary into January, so the
    displayed year cannot be used to choose the next birthday or the age.
    """
    analysis_utc = utc_calendar(analysis_datetime)
    if analysis_utc < birth_info.utc_calendar:
        raise ValueError("分析时刻不能早于出生时刻。")
    zone = parse_timezone_name(birth_info.timezone)
    analysis_local = ZonedCalendar(analysis_utc, zone).require_datetime()
    birth_local = birth_info.local_datetime
    nominal_year = analysis_local.year
    anniversary = resolve_local_birthday_anniversary(
        birth_info.local_datetime,
        nominal_year,
        tzinfo=analysis_local.tzinfo,
        clock_policy="compatible",
    )
    while analysis_utc < utc_calendar(anniversary):
        nominal_year -= 1
        anniversary = resolve_local_birthday_anniversary(
            birth_info.local_datetime,
            nominal_year,
            tzinfo=analysis_local.tzinfo,
            clock_policy="compatible",
        )
    return BirthdayAnniversary(
        analysis_local,
        nominal_year,
        birth_local if nominal_year == birth_local.year else anniversary,
    )


def next_sign(sign_name: str) -> str:
    return SIGNS[(SIGNS.index(sign_name) + 1) % 12]


def opposite_sign(sign_name: str) -> str:
    return SIGNS[(SIGNS.index(sign_name) + 6) % 12]


def classify_releasing_phase(sign_name: str, fortune_sign: str) -> dict[str, Any]:
    relative_index = ((SIGNS.index(sign_name) - SIGNS.index(fortune_sign)) % 12) + 1
    if relative_index in {1, 4, 7, 10}:
        phase = "angular"
    elif relative_index in {2, 5, 8, 11}:
        phase = "succedent"
    else:
        phase = "cadent"
    return {
        "relative_sign_index": relative_index,
        "phase": phase,
        "phase_label": ZR_PHASE_LABELS[phase],
        "is_peak_period": phase == "angular",
    }


def whole_sign_house_from_asc(asc_sign: str, target_sign: str) -> int:
    return ((SIGNS.index(target_sign) - SIGNS.index(asc_sign)) % 12) + 1


def build_lot_point_dict(
    lot_key: str,
    absolute_degree: Angle,
    *,
    asc_sign: str,
) -> dict[str, Any]:
    point_name = LOT_POINT_NAMES[lot_key]
    payload = longitude_to_point_dict(point_name, absolute_degree)
    sign_name = payload["sign"]
    house = whole_sign_house_from_asc(asc_sign, sign_name)
    payload.update(
        {
            "lot": lot_key,
            "lot_label": LOT_LABELS[lot_key],
            "house": house,
            "house_label": f"第{house}宫",
        }
    )
    return payload


def build_lot_longitudes(natal_subject: NativeSubject) -> dict[str, Fraction]:
    if not is_ascendant_resolved(natal_subject):
        return {}
    sun = point_absolute_position(natal_subject, "sun")
    moon = point_absolute_position(natal_subject, "moon")
    venus = point_absolute_position(natal_subject, "venus")
    asc = point_absolute_position(natal_subject, "ascendant")
    is_day = determine_sect(natal_subject) == "day"
    added, subtracted = (moon, sun) if is_day else (sun, moon)
    fortune = combine_longitudes_exact(asc, added, -subtracted)
    spirit = combine_longitudes_exact(asc, subtracted, -added)
    eros = (
        combine_longitudes_exact(asc, venus, -spirit)
        if is_day
        else combine_longitudes_exact(asc, spirit, -venus)
    )
    return {
        "lot_of_fortune": fortune,
        "lot_of_spirit": spirit,
        "lot_of_eros": eros,
    }


def build_lot_payloads(natal_subject: NativeSubject) -> dict[str, dict[str, Any]]:
    asc_sign = normalize_sign_name(natal_subject.ascendant.sign)
    return {
        lot_key: build_lot_point_dict(
            lot_key, longitude_float(longitude), asc_sign=asc_sign
        )
        for lot_key, longitude in build_lot_longitudes(natal_subject).items()
    }


def build_subject(
    *,
    name: str,
    local_datetime: datetime | None = None,
    longitude: float | None,
    latitude: float | None,
    timezone_name: str,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    physical_epoch: PhysicalEpoch | None = None,
    high_latitude_fallback: str = "error",
) -> NativeSubject:
    ensure_predictive_backend_available()
    normalized_house = normalize_house_system(house_system)
    normalized_zodiac = str(normalize_zodiac_type(zodiac_type))

    return build_native_subject(
        name=name,
        local_datetime=local_datetime,
        longitude=longitude,
        latitude=latitude,
        timezone_name=timezone_name,
        house_system=normalized_house,
        zodiac_type=normalized_zodiac,
        physical_epoch=physical_epoch,
        high_latitude_fallback=high_latitude_fallback,
    )


@batch_cached(
    "astro.natal_subject",
    lambda birth_info, *, house_system="placidus", zodiac_type="tropical", high_latitude_fallback="error", resolve_houses=True: (
        birth_info.name,
        (
            birth_info.local_datetime.isoformat()
            if birth_info.local_datetime is not None
            else None
        ),
        getattr(birth_info, "longitude", None) if resolve_houses else None,
        getattr(birth_info, "latitude", None) if resolve_houses else None,
        birth_info.timezone,
        birth_info.timezone_source,
        freeze_cache_value(birth_info.native_epoch),
        house_system,
        zodiac_type,
        high_latitude_fallback,
    ),
    copy_result=True,
)
def build_natal_subject(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    *,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    high_latitude_fallback: str = "error",
    resolve_houses: bool = True,
) -> NativeSubject:
    require_resolved_birth_timezone(birth_info.timezone_source)
    return build_subject(
        name=birth_info.name,
        local_datetime=(
            birth_info.local_datetime if birth_info.native_epoch is None else None
        ),
        longitude=getattr(birth_info, "longitude", None) if resolve_houses else None,
        latitude=getattr(birth_info, "latitude", None) if resolve_houses else None,
        timezone_name=birth_info.timezone,
        house_system=house_system,
        zodiac_type=zodiac_type,
        physical_epoch=birth_info.native_epoch,
        high_latitude_fallback=high_latitude_fallback,
    )


def determine_sect(subject: NativeSubject) -> str:
    return "day" if subject.is_diurnal else "night"


def sect_label(sect: str) -> str:
    return "日盘" if sect == "day" else "夜盘"


def calculate_age_years(
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
    analysis_datetime: datetime,
) -> float:
    delta = utc_calendar(analysis_datetime).elapsed_since(birth_info.utc_calendar)
    return delta.total_seconds() / (TROPICAL_YEAR_DAYS * 86400.0)


def extract_reference_points(subject: NativeSubject) -> dict[str, dict[str, Any]]:
    return extract_named_points(subject, TIMING_POINT_NAMES)


def extract_named_points(
    subject: NativeSubject,
    point_names: list[str],
) -> dict[str, dict[str, Any]]:
    has_coords = subject.lng is not None and subject.lat is not None
    ascendant_resolved = has_coords and is_ascendant_resolved(subject)
    houses_resolved = has_coords and (
        ascendant_resolved
        or (subject.houses_system_identifier in ASC_INDEPENDENT_HOUSES)
    )
    result = {}
    for point_name in point_names:
        canonical = canonical_body_id(point_name)
        attr_name = point_attribute_name(canonical)
        raw_point = subject.points.get(attr_name)
        if raw_point is None:
            result[canonical] = {
                "id": canonical,
                "label_zh": (
                    "上升"
                    if canonical == "ascendant"
                    else ("中天" if canonical == "midheaven" else canonical)
                ),
                "longitude": None,
                "degree_in_sign": None,
                "sign": None,
                "sign_zh": None,
                "house": None,
                "house_label": None,
                "retrograde": None,
                "status": (
                    "underdetermined_ascendant"
                    if canonical == "ascendant"
                    else "unavailable_geocentric"
                ),
            }
            continue
        point = point_to_dict(canonical, raw_point)
        if canonical == "ascendant" and not ascendant_resolved:
            point = {
                key: value if key in {"id", "label_zh"} else None
                for key, value in point.items()
            }
            point["status"] = "underdetermined_ascendant"
        elif not houses_resolved:
            point.update(house=None, house_label=None)
        result[canonical] = point
    return result


def extract_reference_longitudes(subject: NativeSubject) -> dict[str, float]:
    return extract_named_longitudes(subject, TIMING_POINT_NAMES)


def extract_named_longitudes(
    subject: NativeSubject,
    point_names: list[str],
) -> dict[str, float]:
    has_coords = subject.lng is not None and subject.lat is not None
    ascendant_resolved = has_coords and is_ascendant_resolved(subject)
    result: dict[str, float] = {}
    for point_name in point_names:
        canonical = canonical_body_id(point_name)
        if not has_coords and canonical in {"ascendant", "midheaven"}:
            continue
        if ascendant_resolved or canonical != "ascendant":
            result[canonical] = point_absolute_position(subject, canonical)
    return result


def build_natal_house_locator(
    subject: NativeSubject | None,
) -> Callable[[float], int] | None:
    """Return a house(longitude) projector using subject's natal cusps and natal-epoch ayanamsa."""
    if subject is None or subject.lng is None or subject.lat is None:
        return None
    houses_resolved = is_ascendant_resolved(subject) or (
        subject.houses_system_identifier in ASC_INDEPENDENT_HOUSES
    )
    if not houses_resolved:
        return None
    cusps = [float(getattr(subject, attr).abs_pos) for attr in HOUSE_ATTRIBUTES]
    is_whole_sign = subject.houses_system_identifier == "W"
    if is_prograde_house_partition(cusps):
        kind = "whole_sign" if is_whole_sign else "cusps"
        first_cusp = cusps[0]

        def _locate_prograde(lon: float) -> int:
            return _house_for_longitude(lon, first_cusp, kind, cusps)

        return _locate_prograde

    basis = subject.calculation_basis
    house_projection = build_ecliptic_house_projection(
        julian_day_ut1=basis["julian_day_ut1"],
        julian_day_tt=basis["julian_day_tt"],
        geographic_latitude=subject.lat,
        geographic_longitude=subject.lng,
        house_code=subject.houses_system_identifier.encode("ascii"),
    )
    sidereal = str(subject.zodiac_type).casefold() == "sidereal"
    natal_ayanamsa = (
        float(
            basis.get("ayanamsa_degrees")
            or basis.get("ayanamsha_degrees")
            or native_lahiri_ayanamsha(julian_day_tt=basis["julian_day_tt"])
        )
        if sidereal
        else 0.0
    )

    def _locate_nonprograde(lon: float) -> int:
        trop_lon = (lon + natal_ayanamsa) % 360.0 if sidereal else lon
        return int(house_projection.position(trop_lon))

    return _locate_nonprograde


def normalize_signed_angle(angle: float) -> float:
    normalized = normalize_angle(angle)
    if normalized >= 180.0:
        normalized -= 360.0
    return normalized
