"""
FateBridge western *lifespan* techniques.

This module hosts deterministic derived techniques with method-specific inputs.
Some read fixed natal tables; others use actual postbirth positions or a target
date. Source conformity and numerical accuracy require separate comparisons.

The techniques:

* build_harmonic_payload — 调波盘 (harmonic chart): natal longitudes
  multiplied by an integer harmonic number, then re-read for conjunctions.
* build_planetary_ages_payload — 行星年龄 (Ptolemy's seven ages):
  a fixed age table mapping each life band to its ruling planet.
* build_triplicity_rulers_payload — 三分主星推运: the sect light's
  triplicity rulers, ordered by sect, divide life into stages.
* build_lunation_phase_payload — 月相推运: actual postbirth Sun–Moon
  crossings mapped to symbolic years through the shared progression clock.
* build_distributions_payload — 界推运 / 分配法: the Ascendant directed
  through the Egyptian bounds, each bound's lord governing one period.
* build_balbillus_payload — Balbillus 129年系统: small-year periods
  shortened by each planet's distance from its exaltation, in zodiacal order.
* build_keypoints_payload — 数字相位推运 (120-year keypoints): planets
  activated by year when it is a multiple of their position- or period-number.

Builders receive method-specific inputs and return plain dict payloads.
Envelope assembly and snapshot rendering live in the service layer, mirroring
western_timing — this module stays computation-only.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from typing import Any

from fatebridge.core import astro_models, ephemeris_runtime
from fatebridge.core.astro import earth_attitude as earth_attitude_mod
from fatebridge.core.astro import runtime, terrestrial_observer
from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.astrology_tables import ELEMENT_BY_SIGN, SIGNS
from fatebridge.core.astro.birth import AstroBirthInfo
from fatebridge.core.astro.clock_observation import observer
from fatebridge.core.astro.earth_attitude import earth_attitude as _ORIG_EARTH_ATTITUDE
from fatebridge.core.astro.earth_attitude import house_earth_attitude_params
from fatebridge.core.astro.ephemeris import _swisseph_planet_state, fast_swe_call
from fatebridge.core.astro.equatorial_directions import (
    PRIMARY_DIRECTION_TIME_KEY_RATES,
    build_primary_direction_equatorial_context,
    primary_direction_houses_armc,
)
from fatebridge.core.astro.geometry import (
    Angle,
    angle_fraction,
    longitude_float,
    native_lahiri_ayanamsha,
    normalize_angle,
    oblique_ascension_for_longitude,
    project_equatorial_to_ecliptic,
)
from fatebridge.core.astro.house_axes import canonical_house_geometry
from fatebridge.core.astro.iers_ut1 import active_ut1
from fatebridge.core.astro.native_chart import NativeSubject, build_native_subject
from fatebridge.core.astro.physical_sources import (
    PhysicalEphemerisTrace,
    PhysicalSourceCohort,
)
from fatebridge.core.astro.reference import PLANET_SWISSEPH_IDS
from fatebridge.core.astro.terrestrial_observer import house_site as _ORIG_HOUSE_SITE
from fatebridge.core.astro.time_scales import (
    SECONDARY_PROGRESSION_YEAR_KEY,
    ephemeris_time,
    secondary_progression_clock_options,
    utc_clock,
    utc_point_from_tt,
)
from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.ut1_epoch import UT1Instant
from fatebridge.core.astro.western_points import (
    ASPECT_DEGREES,
    TIMING_POINT_NAMES,
    TRANSIT_POINT_NAMES,
    collect_aspect_hits,
    longitude_to_point_dict,
    normalize_sign_name,
    planet_label,
    resolve_egyptian_bound,
    sign_label,
    source_arc_positions,
)
from fatebridge.core.ephemeris_runtime import (
    EPHEMERIS_LOCK,
    _ensure_thread_ephemeris_path,
)
from fatebridge.core.ephemeris_runtime import ephemeris_call as _ORIG_EPHEMERIS_CALL
from fatebridge.core.ephemeris_runtime import preserve_ephemeris_path
from fatebridge.core.jpl_ephemeris import configured_jpl_file
from fatebridge.core.lunar_phase_events import phase_crossings_tt
from fatebridge.core.time_window import overlaps_window, parse_window_bound
from fatebridge.utils.civil_time import (
    UTCCalendar,
    ZonedCalendar,
    nominal_calendar_bracket,
    utc_calendar,
)
from fatebridge.utils.timezones import parse_timezone_name

TROPICAL_YEAR_DAYS = 365.2425


def _as_utc(moment: datetime) -> datetime:
    return (
        moment.replace(tzinfo=timezone.utc)
        if moment.tzinfo is None
        else moment.astimezone(timezone.utc)
    )


def _age_instant_utc(
    birth_datetime: datetime,
    age_years: float,
    *,
    year_days: float = TROPICAL_YEAR_DAYS,
) -> datetime:
    return _as_utc(birth_datetime) + timedelta(days=float(age_years) * year_days)


def _age_date_str(
    birth_datetime: datetime,
    age_years: float,
    *,
    year_days: float = TROPICAL_YEAR_DAYS,
) -> str:
    return (birth_datetime + timedelta(days=float(age_years) * year_days)).strftime(
        "%Y-%m-%d"
    )


def _resolve_age_cap(
    max_age_years: float,
    birth_datetime: datetime | None,
    window_start: str | None,
    window_end: str | None,
    *,
    max_age_explicit: bool = False,
    year_days: float = TROPICAL_YEAR_DAYS,
) -> tuple[float, bool]:
    if birth_datetime is None:
        return float(max_age_years), False
    birth_utc = _as_utc(birth_datetime)
    if window_end is not None:
        we_utc = parse_window_bound(window_end, is_end=True)
        if we_utc < birth_utc:
            return 0.0, True
        if max_age_explicit:
            return float(max_age_years), False
        win_end_age = (we_utc - birth_utc).total_seconds() / (86400.0 * year_days)
        return min(200.0, max(float(max_age_years), win_end_age + 0.5)), False
    if window_start is not None:
        if max_age_explicit:
            return float(max_age_years), False
        ws_utc = parse_window_bound(window_start, is_end=False)
        ws_age = max(0.0, (ws_utc - birth_utc).total_seconds() / (86400.0 * year_days))
        return min(200.0, max(float(max_age_years), ws_age + 15.0)), False
    return float(max_age_years), False


def _resolve_window_utc_bounds(
    birth_info: AstroBirthInfo,
    window_start: str | None,
    window_end: str | None,
) -> tuple[datetime, datetime] | None:
    if window_start is not None and window_end is not None:
        ws_utc = parse_window_bound(window_start, is_end=False)
        we_utc = parse_window_bound(window_end, is_end=True)
    elif window_start is not None:
        ws_utc = parse_window_bound(window_start, is_end=False)
        we_utc = ws_utc + timedelta(days=5 * 365)
    else:
        assert window_end is not None
        we_utc = parse_window_bound(window_end, is_end=True)
        ws_utc = we_utc - timedelta(days=5 * 365)
    birth_dt = birth_info.utc_calendar.as_datetime() or _as_utc(
        birth_info.local_datetime
    )
    if we_utc < birth_dt:
        return None
    if ws_utc < birth_dt:
        ws_utc = birth_dt
    return ws_utc, we_utc


def _progressed_utc_at(
    birth_info: AstroBirthInfo, analysis_datetime: datetime
) -> UTCCalendar:
    birth_utc = birth_info.utc_calendar
    delta = utc_calendar(analysis_datetime).elapsed_since(birth_utc)
    elapsed_microseconds = (
        delta.days * 86400 + delta.seconds
    ) * 1_000_000 + delta.microseconds
    return birth_utc.shifted(
        timedelta(
            microseconds=round(
                Fraction(elapsed_microseconds) / SECONDARY_PROGRESSION_YEAR_KEY
            )
        )
    )


# Fixed classical tables.

# Ptolemy's seven ages of man (Tetrabiblos IV.10). Each entry is the *start* age
# of the band in years; the band runs until the next entry's start (Saturn runs
# open-ended to the end of life). The order is the natural planetary speed order
# from fastest (Moon) to slowest (Saturn).
PTOLEMY_SEVEN_AGES: list[tuple[str, float, float | None]] = [
    ("moon", 0.0, 4.0),
    ("mercury", 4.0, 14.0),
    ("venus", 14.0, 22.0),
    ("sun", 22.0, 41.0),
    ("mars", 41.0, 56.0),
    ("jupiter", 56.0, 68.0),
    ("saturn", 68.0, None),
]
# Dorothean triplicity rulers — the standard table used for triplicity life-period
# techniques (distinct from the Ptolemaic variant, which we deliberately do not
# use here). Each element maps to its day ruler, night ruler, and the cooperating
# "participating" ruler.
DOROTHEAN_TRIPLICITY_RULERS: dict[str, dict[str, str]] = {
    "fire": {"day": "sun", "night": "jupiter", "participating": "saturn"},
    "earth": {"day": "venus", "night": "moon", "participating": "mars"},
    "air": {"day": "saturn", "night": "mercury", "participating": "jupiter"},
    "water": {"day": "venus", "night": "mars", "participating": "moon"},
}
ELEMENT_LABELS_ZH: dict[str, str] = {
    "fire": "火象",
    "earth": "土象",
    "air": "风象",
    "water": "水象",
}

# Classical planetary period-years (行星期), used to time triplicity stage handovers.
PLANETARY_PERIOD_YEARS: dict[str, int] = {
    "sun": 19,
    "moon": 25,
    "mercury": 20,
    "venus": 8,
    "mars": 15,
    "jupiter": 12,
    "saturn": 30,
}

# Nominal lifespan (years) divided into triplicity stages (default 75,
# matching the 星阙/Horosa reference default).
TRIPLICITY_DEFAULT_LIFESPAN = 75.0

# House angularity classes (角/续/果宫) for a quick ruler-strength readout.
ANGULAR_HOUSES = {1, 4, 7, 10}
SUCCEDENT_HOUSES = {2, 5, 8, 11}
ANGULARITY_LABELS_ZH = {
    "angular": "角宫·旺",
    "succedent": "续宫·中",
    "cadent": "果宫·衰",
}

# The eight lunar phases, each spanning 45° of Sun–Moon elongation.
LUNAR_PHASES: list[tuple[str, str, float]] = [
    ("new", "新月", 0.0),
    ("crescent", "蛾眉月", 45.0),
    ("first_quarter", "上弦月", 90.0),
    ("gibbous", "盈凸月", 135.0),
    ("full", "满月", 180.0),
    ("disseminating", "亏凸月", 225.0),
    ("last_quarter", "下弦月", 270.0),
    ("balsamic", "残月", 315.0),
]
# Time-key rates for directing the Ascendant in 界推运 (degrees of arc per year).
DISTRIBUTION_TIME_KEY_RATES: dict[str, float] = {
    "ptolemy": 1.0,
    "naibod": 0.98564733,
}


# Small geometry helpers.


def _wrap360(degree: float) -> float:
    """Normalize an angle into the [0, 360) range."""
    return degree % 360.0


def _natal_longitudes(
    natal_reference: dict[str, dict[str, Any]],
    *,
    point_names: list[str] | tuple[str, ...] = TIMING_POINT_NAMES,
) -> dict[str, float]:
    """Map requested point_names to their absolute natal longitudes."""
    longitudes: dict[str, float] = {}
    for point_name in point_names:
        point = natal_reference.get(point_name)
        if point is None:
            continue
        elif point_name == "ascendant" and not is_ascendant_resolved(natal_reference):
            continue
        else:
            longitudes[point_name] = float(point["longitude"])
    return longitudes


def _angularity(house: int | None) -> str | None:
    """Classify a house number as angular / succedent / cadent."""
    if house is None:
        return None
    if house in ANGULAR_HOUSES:
        return "angular"
    if house in SUCCEDENT_HOUSES:
        return "succedent"
    return "cadent"


def _planet_condition(
    point_name: str, natal_reference: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Compact natal placement of point_name for ruler/age readouts."""
    point = natal_reference.get(point_name, {})
    house = point.get("house")
    angularity = _angularity(house)
    return {
        "id": point_name,
        "label_zh": planet_label(point_name),
        "sign": point.get("sign"),
        "sign_zh": point.get("sign_zh"),
        "degree_in_sign": point.get("degree_in_sign"),
        "house": house,
        "house_label": point.get("house_label"),
        "angularity": angularity,
        "angularity_label": ANGULARITY_LABELS_ZH.get(angularity or ""),
        "retrograde": point.get("retrograde"),
    }


# 1. 调波盘 (harmonic chart).


def build_harmonic_payload(
    natal_reference: dict[str, dict[str, Any]],
    *,
    harmonic: int,
    orb_limit: float,
) -> dict[str, Any]:
    """
    Build the harmonic chart: each natal longitude (Sun–Pluto + Asc/MC) is
    multiplied by harmonic and reduced mod 360. Reports harmonic conjunctions
    (resonant_conjunctions) and standard Addey harmonic aspects (0/60/90/120/180°).
    """
    longitudes = _natal_longitudes(natal_reference, point_names=TRANSIT_POINT_NAMES)

    # Keep the product before one display conversion: 7 * float(30/7) can
    # round a value below 30 onto the next sign, and alter orb membership.
    exact_longitudes = {
        point_name: (Fraction(natal_lon) * harmonic) % 360
        for point_name, natal_lon in longitudes.items()
    }
    positions: dict[str, dict[str, Any]] = {}
    for point_name, natal_longitude in longitudes.items():
        exact_longitude = exact_longitudes[point_name]
        displayed_longitude = longitude_float(exact_longitude)
        # note (Claude Code): Preserve ordinary display values and correct rounding across a whole-degree boundary.
        position_longitude = (
            exact_longitude
            if int(displayed_longitude % 30) != int(exact_longitude % 30)
            else displayed_longitude
        )
        position = longitude_to_point_dict(point_name, position_longitude)
        position["natal_absolute_degree"] = round(natal_longitude, 4)
        positions[point_name] = position

    conjunctions = []
    aspects: list[tuple[Fraction, Fraction, dict[str, Any]]] = []
    orb_fraction = Fraction(orb_limit)
    ordered = list(longitudes.keys())
    for index, first_name in enumerate(ordered):
        for second_name in ordered[index + 1 :]:
            difference = (
                exact_longitudes[first_name] - exact_longitudes[second_name]
            ) % 360
            separation = min(difference, 360 - difference)
            if separation <= orb_limit:
                conjunctions.append(
                    (
                        separation,
                        {
                            "points": [first_name, second_name],
                            "points_label": [
                                planet_label(first_name),
                                planet_label(second_name),
                            ],
                            "separation_degree": round(float(separation), 4),
                            "orb": orb_limit,
                        },
                    )
                )
            for aspect_key, aspect_label_text, aspect_degree in ASPECT_DEGREES:
                aspect_orb = abs(separation - Fraction(aspect_degree))
                if aspect_orb <= orb_fraction:
                    aspects.append(
                        (
                            aspect_orb,
                            separation,
                            {
                                "points": [first_name, second_name],
                                "points_label": [
                                    planet_label(first_name),
                                    planet_label(second_name),
                                ],
                                "aspect": aspect_key,
                                "aspect_label": aspect_label_text,
                                "aspect_degree": aspect_degree,
                                "separation_degree": round(float(separation), 4),
                                "orb": round(float(aspect_orb), 4),
                            },
                        )
                    )
    conjunctions.sort(key=lambda item: item[0])
    aspects.sort(key=lambda item: (item[0], item[1]))

    return {
        "harmonic": harmonic,
        "orb_limit": orb_limit,
        "method": "natal_longitude_times_harmonic",
        "method_label": f"{harmonic} 调波（本命黄经 × {harmonic} 取模 360°）",
        "positions": positions,
        "resonant_conjunctions": [row for _, row in conjunctions],
        "aspects": [row for _, _, row in aspects],
        "aspects_total_count": len(aspects),
    }


# 2. 行星年龄 (Ptolemy's seven ages).


def build_planetary_ages_payload(
    natal_reference: dict[str, dict[str, Any]],
    *,
    current_age_years: float | None = None,
) -> dict[str, Any]:
    """
    Build Ptolemy's seven-ages table. Each life band is governed by one of the
    seven traditional planets; when current_age_years is given, the active
    band is flagged.
    """
    bands: list[dict[str, Any]] = []
    active_planet: str | None = None
    for planet, start_age, end_age in PTOLEMY_SEVEN_AGES:
        is_active = (
            current_age_years is not None
            and start_age <= current_age_years
            and (end_age is None or current_age_years < end_age)
        )
        if is_active:
            active_planet = planet
        bands.append(
            {
                "planet": planet,
                "planet_label": planet_label(planet),
                "start_age": start_age,
                "end_age": end_age,
                "duration_years": (
                    None if end_age is None else round(end_age - start_age, 2)
                ),
                "natal_condition": _planet_condition(planet, natal_reference),
                "active": is_active,
            }
        )

    if current_age_years is None:
        status = "reference_date_unspecified"
    elif current_age_years < 0:
        status = "pre_birth"
    else:
        status = "active"

    return {
        "system": "ptolemy_seven_ages",
        "system_label": "托勒密七年龄段",
        "status": status,
        "current_age_years": (
            None if current_age_years is None else round(current_age_years, 2)
        ),
        "active_planet": active_planet,
        "active_planet_label": (
            None if active_planet is None else planet_label(active_planet)
        ),
        "bands": bands,
    }


# 3. 三分主星推运 (triplicity rulers of the sect light).


def build_triplicity_rulers_payload(
    natal_reference: dict[str, dict[str, Any]],
    *,
    sect: str,
    max_age_years: float = TRIPLICITY_DEFAULT_LIFESPAN,
    division: str = "thirds",
) -> dict[str, Any]:
    """
    Divide life into stages governed by the three triplicity rulers of the sect
    light's sign. Ruler order follows sect: a day birth runs day → night →
    participating; a night birth runs night → day → participating.

    division controls how the (nominal) lifespan is split:

    * "thirds" — three equal stages (0–L/3, L/3–2L/3, 2L/3–L).
    * "halves" — main ruler the first half, secondary the second, with the
      participating ruler running across the whole life.

    The age bands divide the nominal max_age_years parameter (default 75, matching
    the Horosa reference).
    """
    light_name = "sun" if sect == "day" else "moon"
    light_point = natal_reference.get(light_name, {})
    light_sign = normalize_sign_name(light_point.get("sign", "") or "")
    element = ELEMENT_BY_SIGN.get(light_sign)
    rulers = DOROTHEAN_TRIPLICITY_RULERS.get(element or "", {})

    if sect == "day":
        ordered_roles = ["day", "night", "participating"]
    else:
        ordered_roles = ["night", "day", "participating"]

    role_labels = {"day": "昼主星", "night": "夜主星", "participating": "共主星"}
    if division == "halves":
        spans = [
            (0.0, max_age_years / 2),
            (max_age_years / 2, max_age_years),
            (0.0, max_age_years),
        ]
        stage_labels = ["主星·上半生", "次星·下半生", "共主星·贯穿"]
    else:
        division = "thirds"
        third = max_age_years / 3
        spans = [(0.0, third), (third, 2 * third), (2 * third, max_age_years)]
        stage_labels = ["前期（早年）", "中期（中年）", "后期（晚年）"]

    stages: list[dict[str, Any]] = []
    for index, role in enumerate(ordered_roles):
        planet = rulers.get(role)
        start_age, end_age = spans[index]
        stages.append(
            {
                "stage": index + 1,
                "stage_label": stage_labels[index],
                "role": role,
                "role_label": role_labels[role],
                "ruler": planet,
                "ruler_label": None if planet is None else planet_label(planet),
                "start_age": round(start_age, 2),
                "end_age": round(end_age, 2),
                "planetary_period_years": (
                    PLANETARY_PERIOD_YEARS.get(planet) if planet else None
                ),
                "natal_condition": (
                    _planet_condition(planet, natal_reference) if planet else None
                ),
            }
        )

    return {
        "system": "dorothean_triplicity",
        "system_label": "多罗修斯三分主星",
        "sect": sect,
        "sect_label": "日盘" if sect == "day" else "夜盘",
        "sect_light": light_name,
        "sect_light_label": planet_label(light_name),
        "sect_light_sign": light_sign,
        "sect_light_sign_label": sign_label(light_sign) if light_sign else None,
        "element": element,
        "element_label": ELEMENT_LABELS_ZH.get(element or ""),
        "max_age_years": max_age_years,
        "division": division,
        "stages": stages,
    }


# 4. 月相推运 (progressed lunation phase).


def _phase_for_elongation(elongation: Angle) -> tuple[str, str]:
    """Return the (key, label) of the lunar phase containing elongation."""
    band = int((angle_fraction(elongation) % 360) // 45)
    key, label, _ = LUNAR_PHASES[band]
    return key, label


@preserve_ephemeris_path()
def build_lunation_phase_payload(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    max_age_years: float,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """
    Solve actual postbirth Sun–Moon crossings, then map raw UTC nominal days
    since birth to symbolic years. No universal synodic rate or cycle is used.
    """
    is_windowed = window_start is not None or window_end is not None
    birth_utc_dt = birth_info.utc_calendar.as_datetime() or _as_utc(
        birth_info.local_datetime
    )
    lunation_year_days = float(SECONDARY_PROGRESSION_YEAR_KEY)
    effective_max_age, pre_birth_window = _resolve_age_cap(
        max_age_years,
        birth_utc_dt,
        window_start if is_windowed else None,
        window_end if is_windowed else None,
        year_days=lunation_year_days,
    )
    if is_windowed and window_end is not None and not pre_birth_window:
        effective_max_age = min(200.0, effective_max_age + 0.5)

    birth_day = birth_info.utc_calendar.julian_day_exact()
    max_age = Fraction(effective_max_age)
    # This is only a search enclosure. Membership below uses the original
    # exact nominal cap, never this calendar rounding or a formatting cap.
    cap_calendar = nominal_calendar_bracket(birth_day + max_age)[1]
    cap_tt = ephemeris_time(cap_calendar).tt
    if cap_tt is None:
        raise ValueError("Progressed lunation window requires a known TT clock")
    trace = PhysicalEphemerisTrace()
    cohort = PhysicalSourceCohort()
    natal_source = natal_subject.calculation_basis["physical_ephemeris_source"]
    natal_factors = {name: natal_source["by_factor"][name] for name in ("sun", "moon")}
    natal_file_ids = {
        identity for factor in natal_factors.values() for identity in factor["file_ids"]
    }
    cohort.add(
        {
            **natal_source,
            "by_factor": natal_factors,
            "files": [
                file for file in natal_source["files"] if file["id"] in natal_file_ids
            ],
        }
    )
    samples: dict[float, Fraction] = {}
    use_fast_lunation = (
        runtime.ephemeris_call is _ORIG_EPHEMERIS_CALL
        and configured_jpl_file() is None
        and runtime.swe is not None
    )
    swe_mod = runtime.swe
    fast_lun_flags = (
        (swe_mod.FLG_SWIEPH | swe_mod.FLG_SPEED) if swe_mod is not None else 0
    )

    def phase_at(jd_tt: float) -> Fraction:
        if jd_tt in samples:
            return samples[jd_tt]
        longitudes: list[Fraction] = []
        speeds: list[float] = []
        if use_fast_lunation and jd_tt != natal_subject.tt.as_float():
            for body_id in (swe_mod.SUN, swe_mod.MOON):
                coords, flag = swe_mod.calc(jd_tt, body_id, fast_lun_flags)
                if flag < 0:
                    raise ValueError("Progressed lunation ephemeris source unavailable")
                longitudes.append(Fraction(float(coords[0]) % 360.0))
                speeds.append(float(coords[3]))
        else:
            for name in ("sun", "moon"):
                result = _swisseph_planet_state(
                    name,
                    julian_day_tt=jd_tt,
                    source_trace=trace,
                    include_declination=False,
                )
                if result is None:
                    raise ValueError("Progressed lunation ephemeris source unavailable")
                state, _model = result
                longitudes.append(Fraction(state["longitude"]))
                speeds.append(state["longitude_speed"])
            cohort.add(trace.snapshot())
        if speeds[1] <= speeds[0]:
            raise ValueError("Progressed lunation requires increasing Moon–Sun motion")
        elongation = (longitudes[1] - longitudes[0]) % 360
        samples[jd_tt] = elongation
        return elongation

    def phase_float_at(jd_tt: float) -> float:
        if jd_tt in samples:
            return float(samples[jd_tt])
        if use_fast_lunation and jd_tt != natal_subject.tt.as_float():
            c_sun, f_sun = swe_mod.calc(jd_tt, swe_mod.SUN, fast_lun_flags)
            c_moon, f_moon = swe_mod.calc(jd_tt, swe_mod.MOON, fast_lun_flags)
            if f_sun < 0 or f_moon < 0:
                raise ValueError("Progressed lunation ephemeris source unavailable")
            if float(c_moon[3]) <= float(c_sun[3]):
                raise ValueError(
                    "Progressed lunation requires increasing Moon–Sun motion"
                )
            return ((float(c_moon[0]) % 360.0) - (float(c_sun[0]) % 360.0)) % 360.0
        return float(phase_at(jd_tt))

    natal_elongation = phase_at(natal_subject.tt.as_float())
    natal_key, natal_label = _phase_for_elongation(natal_elongation)
    timeline: list[dict[str, Any]] = []
    if not pre_birth_window:
        if use_fast_lunation:
            with EPHEMERIS_LOCK:
                _ensure_thread_ephemeris_path()
                crossings = phase_crossings_tt(
                    natal_subject.tt,
                    cap_tt,
                    phase_at,
                    step_degrees=45,
                    include_end=True,
                    phase_float_at=phase_float_at,
                )
        else:
            crossings = phase_crossings_tt(
                natal_subject.tt,
                cap_tt,
                phase_at,
                step_degrees=45,
                include_end=True,
                phase_float_at=phase_float_at,
            )
        for crossing in crossings:
            civil = utc_point_from_tt(crossing.tt)
            age = civil.day - birth_day
            if not 0 < age <= max_age:
                continue
            event_date = _age_date_str(
                birth_info.local_datetime,
                float(age),
                year_days=lunation_year_days,
            )
            crossing_utc = _age_instant_utc(
                birth_info.local_datetime,
                float(age),
                year_days=lunation_year_days,
            )
            if is_windowed and not overlaps_window(
                crossing_utc, crossing_utc, window_start, window_end
            ):
                continue
            key, label, _start_degree = LUNAR_PHASES[crossing.target_elongation // 45]
            timeline.append(
                {
                    "phase": key,
                    "phase_label": label,
                    "ingress_age_years": float(round(age, 3)),
                    "event_date": event_date,
                    "elongation_degree": float(crossing.target_elongation),
                    "progressed_julian_day_tt": crossing.tt.as_float(),
                    "progressed_utc_point": civil.to_record(),
                    "progressed_datetime_utc": civil.as_calendar().isoformat(),
                    "source_root_bracket_tt": [
                        crossing.lower_tt.as_float(),
                        crossing.upper_tt.as_float(),
                    ],
                    "residual_degrees": float(crossing.residual),
                }
            )

    payload: dict[str, Any] = {
        "system": "progressed_lunation_phase",
        "system_label": "次限月相推运",
        "method_id": "fatebridge_secondary_ephemeris_lunation_v1",
        "natal_elongation_degree": round(float(natal_elongation), 4),
        "natal_phase": natal_key,
        "natal_phase_label": natal_label,
        "max_age_years": max_age_years,
        "progression_options": secondary_progression_clock_options(),
        "age_basis": "exact_progressed_utc_nominal_days_from_birth_per_symbolic_year",
        "physical_ephemeris_source": trace.finish(),
        "solver": {
            "method": "daily_full_window_scan_with_bracketed_bisection_native_tt",
            "step_days": 1.0,
            "max_bisection_iterations": 64,
            "window_tt_jd": [natal_subject.tt.as_float(), cap_tt.as_float()],
            "window_membership": "strictly_after_birth_through_exact_nominal_age_cap",
        },
        "phase_ingresses": timeline,
        "phase_ingress_count": len(timeline),
    }
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return payload


# 5. 界推运 / 分配法 (distributions through the Egyptian bounds).


def _bound_segments_from(
    asc_longitude: float, span_degrees: float
) -> list[dict[str, Any]]:
    """
    Walk span_degrees of zodiacal arc forward from asc_longitude, yielding
    one entry per Egyptian bound crossed, with the absolute arc at which the
    directed Ascendant enters that bound.
    """
    segments: list[dict[str, Any]] = []
    origin = Fraction(asc_longitude) % 360
    span = Fraction(span_degrees)
    cursor = Fraction(0)
    while cursor < span:
        directed = (origin + cursor) % 360
        sign_name = SIGNS[int(directed // 30)]
        degree_in_sign = directed % 30
        bound = resolve_egyptian_bound(sign_name, float(degree_in_sign))
        to_boundary = Fraction(bound["segment_end_degree"]) - degree_in_sign
        segments.append(
            {
                "bound": bound,
                "sign": sign_name,
                "enter_arc": cursor,
                "exit_arc": min(cursor + to_boundary, span),
            }
        )
        cursor += to_boundary
    return segments


def _oa_bound_segments_from(
    asc_longitude: float,
    span_oa_degrees: float,
    *,
    latitude: float,
    obliquity: float,
    longitude_origin: float = 0.0,
    zodiac_offset: float = 0.0,
) -> tuple[float, list[dict[str, Any]]] | None:
    """Walk span_oa_degrees of Oblique Ascension forward from asc_longitude through Egyptian bounds."""
    origin_oa = oblique_ascension_for_longitude(
        asc_longitude,
        latitude=latitude,
        obliquity=obliquity,
        longitude_origin=longitude_origin,
        zodiac_offset=zodiac_offset,
    )
    if origin_oa is None:
        return None
    segments: list[dict[str, Any]] = []
    cursor_lon = Fraction(asc_longitude) % 360
    enter_oa = 0.0
    prev_oa = origin_oa
    guard = 0
    while enter_oa < span_oa_degrees and guard < 200:
        guard += 1
        sign_name = SIGNS[int(cursor_lon // 30)]
        degree_in_sign = cursor_lon % 30
        bound = resolve_egyptian_bound(sign_name, float(degree_in_sign))
        to_boundary = Fraction(bound["segment_end_degree"]) - degree_in_sign
        next_lon = (cursor_lon + to_boundary) % 360
        next_oa = oblique_ascension_for_longitude(
            float(next_lon),
            latitude=latitude,
            obliquity=obliquity,
            longitude_origin=longitude_origin,
            zodiac_offset=zodiac_offset,
        )
        if next_oa is None:
            return None
        step_oa = (next_oa - prev_oa) % 360.0
        if step_oa <= 0.0:
            return None
        segments.append(
            {
                "bound": bound,
                "sign": sign_name,
                "enter_arc": enter_oa,
                "exit_arc": min(enter_oa + step_oa, span_oa_degrees),
            }
        )
        enter_oa += step_oa
        cursor_lon = next_lon
        prev_oa = next_oa
    return origin_oa, segments


def build_distributions_payload(
    natal_reference: dict[str, dict[str, Any]],
    *,
    time_key: str,
    max_age_years: float,
    max_age_explicit: bool = False,
    birth_datetime: datetime | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    birth_latitude: float | None = None,
    obliquity: float | None = None,
    longitude_origin: float = 0.0,
    zodiac_offset: float = 0.0,
) -> dict[str, Any]:
    """
    Direct the Ascendant through the Egyptian bounds at the chosen time_key
    rate using exact Oblique Ascension rising times at birth latitude when
    latitude and obliquity are supplied (falling back to zodiacal arc only
    for latitude-less unit calls or circumpolar latitudes).
    """
    is_windowed = window_start is not None or window_end is not None
    rate = DISTRIBUTION_TIME_KEY_RATES.get(time_key, 1.0)
    use_oa = birth_latitude is not None and obliquity is not None
    direction_model = "oblique_ascension" if use_oa else "zodiacal"
    direction_model_label = (
        "斜升度推进（本命纬度上升点历经埃及界限）"
        if use_oa
        else "黄道度数推进（每年 rate° 推进上升黄经）"
    )
    asc_point = natal_reference.get("ascendant", {})
    asc_raw = asc_point.get("longitude")
    if asc_raw is None or not is_ascendant_resolved(natal_reference):
        payload: dict[str, Any] = {
            "system": "distributions_through_bounds",
            "system_label": "界推运（上升历经埃及界限）",
            "status": "underdetermined_ascendant",
            "ascendant_resolved": False,
            "unavailable_reason": "ascendant_required_for_bounds_directions",
            "direction_model": direction_model,
            "direction_model_label": direction_model_label,
            "time_key": time_key,
            "rate_deg_per_year": round(rate, 8),
            "ascendant_absolute_degree": None,
            "max_age_years": max_age_years,
            "periods": [],
        }
        if window_start is not None:
            payload["window_start"] = window_start
        if window_end is not None:
            payload["window_end"] = window_end
        return payload

    effective_max_age, pre_birth = _resolve_age_cap(
        max_age_years,
        birth_datetime,
        window_start if is_windowed else None,
        window_end if is_windowed else None,
        max_age_explicit=max_age_explicit,
    )
    asc_longitude = float(asc_raw)
    periods: list[dict[str, Any]] = []
    if not pre_birth:
        span_degrees = effective_max_age * rate
        longitudes = _natal_longitudes(natal_reference)
        oa_result = (
            _oa_bound_segments_from(
                asc_longitude,
                span_degrees,
                latitude=birth_latitude,
                obliquity=obliquity,
                longitude_origin=longitude_origin,
                zodiac_offset=zodiac_offset,
            )
            if birth_latitude is not None and obliquity is not None
            else None
        )
        if (
            oa_result is not None
            and birth_latitude is not None
            and obliquity is not None
        ):
            origin_oa, segments = oa_result
            contact_arcs: dict[str, float] = {}
            for point_name, natal_lon in longitudes.items():
                if point_name in ("ascendant", "midheaven"):
                    continue
                body_oa = oblique_ascension_for_longitude(
                    natal_lon,
                    latitude=birth_latitude,
                    obliquity=obliquity,
                    longitude_origin=longitude_origin,
                    zodiac_offset=zodiac_offset,
                )
                if body_oa is not None:
                    contact_arcs[point_name] = (body_oa - origin_oa) % 360.0
        else:
            if use_oa:
                direction_model = "zodiacal_circumpolar_fallback"
                direction_model_label = "黄道度数推进（极圈高纬回退）"
            segments = _bound_segments_from(asc_longitude, span_degrees)
            contact_arcs = {
                point_name: float((Fraction(natal_lon) - Fraction(asc_longitude)) % 360)
                for point_name, natal_lon in longitudes.items()
                if point_name not in ("ascendant", "midheaven")
            }

        for segment in segments:
            bound = segment["bound"]
            start_age = float(segment["enter_arc"]) / rate
            end_age = float(segment["exit_arc"]) / rate

            participants: list[dict[str, Any]] = []
            for point_name, contact_arc in contact_arcs.items():
                if (
                    float(segment["enter_arc"])
                    <= contact_arc
                    < float(segment["exit_arc"])
                ):
                    participants.append(
                        {
                            "planet": point_name,
                            "planet_label": planet_label(point_name),
                            "contact_age_years": round(contact_arc / rate, 3),
                        }
                    )
            participants.sort(key=lambda item: item["contact_age_years"])

            period_row: dict[str, Any] = {
                "distributor": bound["bound_lord"],
                "distributor_label": bound["bound_lord_label"],
                "sign": segment["sign"],
                "sign_zh": sign_label(segment["sign"]),
                "bound_start_degree": bound["segment_start_degree"],
                "bound_end_degree": bound["segment_end_degree"],
                "start_age_years": round(start_age, 3),
                "end_age_years": round(end_age, 3),
                "participants": participants,
            }
            if birth_datetime is not None:
                period_row["start_date"] = _age_date_str(
                    birth_datetime, float(start_age)
                )
                period_row["end_date"] = _age_date_str(birth_datetime, float(end_age))
                start_utc = _age_instant_utc(birth_datetime, float(start_age))
                end_utc = _age_instant_utc(birth_datetime, float(end_age)) - timedelta(
                    microseconds=1
                )
                if is_windowed and not overlaps_window(
                    start_utc,
                    end_utc,
                    window_start,
                    window_end,
                ):
                    continue
            periods.append(period_row)

    payload = {
        "system": "distributions_through_bounds",
        "system_label": "界推运（上升历经埃及界限）",
        "direction_model": direction_model,
        "direction_model_label": direction_model_label,
        "time_key": time_key,
        "rate_deg_per_year": round(rate, 8),
        "ascendant_absolute_degree": round(asc_longitude, 4),
        "max_age_years": max_age_years,
        "periods": periods,
    }
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return payload


# 6. Balbillus 129年系统 (旺距削减主限).

# Seven-planet "small years" of the Balbillus 129-year system (Σ = 129).
BALBILLUS_SMALL_YEARS: dict[str, int] = {
    "sun": 19,
    "moon": 25,
    "saturn": 30,
    "jupiter": 12,
    "mars": 15,
    "venus": 8,
    "mercury": 20,
}
# Traditional exaltation degrees (absolute ecliptic longitude).
BALBILLUS_EXALTATION: dict[str, float] = {
    "sun": 19.0,  # Aries 19°
    "moon": 33.0,  # Taurus 3°
    "saturn": 201.0,  # Libra 21°
    "jupiter": 105.0,  # Cancer 15°
    "mars": 298.0,  # Capricorn 28°
    "venus": 357.0,  # Pisces 27°
    "mercury": 165.0,  # Virgo 15°
}
# CCAG VIII.4 p237.16-22 assigns complete small years at exaltation and a
# degree-distance reduction. Keep the declared continuous-angle reading; do
# not fit planet-specific offsets to another program.
BALBILLUS_PLANET_ORDER = [
    "sun",
    "moon",
    "saturn",
    "jupiter",
    "mars",
    "venus",
    "mercury",
]
BALBILLUS_MODES = {"nearest": "最近角距", "forward": "顺黄道距"}


def _balbillus_distance(longitude: float, exaltation: float, mode: str) -> float:
    """Angular distance from a natal longitude to its exaltation degree."""
    raw = _wrap360(longitude - exaltation)
    if mode == "forward":
        return raw
    return min(raw, 360.0 - raw)


def _balbillus_period_years(planet: str, longitude: float | None, mode: str) -> float:
    """Major-period length (years) = small-year × (1 − distance/360)."""
    small_year = BALBILLUS_SMALL_YEARS[planet]
    if longitude is None:
        return float(small_year)
    distance = _balbillus_distance(longitude, BALBILLUS_EXALTATION[planet], mode)
    return small_year * (1.0 - distance / 360.0)


def _balbillus_order(
    longitudes: dict[str, float | None], start_planet: str
) -> list[str]:
    """Seven planets sorted by natal longitude, rotated to start_planet."""
    present = [
        (p, lon)
        for p in BALBILLUS_PLANET_ORDER
        if (lon := longitudes.get(p)) is not None
    ]
    ordered = [p for p, _ in sorted(present, key=lambda item: _wrap360(item[1]))]
    if not ordered:
        ordered = list(BALBILLUS_PLANET_ORDER)
    if start_planet in ordered:
        pivot = ordered.index(start_planet)
        ordered = ordered[pivot:] + ordered[:pivot]
    return ordered


def build_balbillus_payload(
    natal_reference: dict[str, dict[str, Any]],
    *,
    start_planet: str = "sun",
    mode: str = "nearest",
    max_age_years: float = 120.0,
    max_age_explicit: bool = False,
    birth_datetime: datetime | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """
    Build the selected Balbillus time-lord reading. Reduce each small year by
    its distance from exaltation, and subdivide that parent in 129 small-year
    shares. The natal zodiacal sequence is a conditional reading of the text.
    """
    if mode not in BALBILLUS_MODES:
        raise ValueError(f"Unsupported mode: {mode}")
    if start_planet not in BALBILLUS_SMALL_YEARS:
        raise ValueError(f"Unsupported start_planet: {start_planet}")

    is_windowed = window_start is not None or window_end is not None
    effective_max_age, pre_birth = _resolve_age_cap(
        max_age_years,
        birth_datetime,
        window_start if is_windowed else None,
        window_end if is_windowed else None,
        max_age_explicit=max_age_explicit,
    )

    longitudes: dict[str, float | None] = {
        p: (float(natal_reference[p]["longitude"]) if p in natal_reference else None)
        for p in BALBILLUS_PLANET_ORDER
    }
    order = _balbillus_order(longitudes, start_planet)

    periods: list[dict[str, Any]] = []
    cursor = 0.0
    guard = 0
    while not pre_birth and cursor < effective_max_age and guard < 200:
        planet = order[guard % len(order)]
        duration = _balbillus_period_years(planet, longitudes[planet], mode)
        if duration <= 0:
            break
        # CCAG VIII.4 p237.23-p238.2: divide this parent's years into 129
        # shares, allotting each child its unmodified small-year weight.
        # The parent receives its own share first, then the following stars.
        sub_order = order[order.index(planet) :] + order[: order.index(planet)]
        parent_end = cursor + duration
        sub_periods: list[dict[str, Any]] = []
        sub_cursor = cursor
        for sub_planet in sub_order:
            sub_duration = duration * BALBILLUS_SMALL_YEARS[sub_planet] / 129.0
            sub_row: dict[str, Any] = {
                "planet": sub_planet,
                "planet_label": planet_label(sub_planet),
                "start_age_years": round(sub_cursor, 4),
                "duration_years": round(sub_duration, 4),
            }
            if birth_datetime is not None:
                sub_row["start_date"] = _age_date_str(birth_datetime, sub_cursor)
                sub_row["end_date"] = _age_date_str(
                    birth_datetime, sub_cursor + sub_duration
                )
            if is_windowed and birth_datetime is not None:
                sub_start_utc = _age_instant_utc(birth_datetime, sub_cursor)
                sub_end_utc = _age_instant_utc(
                    birth_datetime, sub_cursor + sub_duration
                ) - timedelta(microseconds=1)
                if overlaps_window(
                    sub_start_utc, sub_end_utc, window_start, window_end
                ):
                    sub_periods.append(sub_row)
            else:
                sub_periods.append(sub_row)
            sub_cursor += sub_duration
        period_row: dict[str, Any] = {
            "planet": planet,
            "planet_label": planet_label(planet),
            "start_age_years": round(cursor, 4),
            "duration_years": round(duration, 4),
            "subperiods": sub_periods,
        }
        if birth_datetime is not None:
            period_row["start_date"] = _age_date_str(birth_datetime, cursor)
            period_row["end_date"] = _age_date_str(birth_datetime, parent_end)
        if is_windowed and birth_datetime is not None:
            p_start_utc = _age_instant_utc(birth_datetime, cursor)
            p_end_utc = _age_instant_utc(birth_datetime, parent_end) - timedelta(
                microseconds=1
            )
            if overlaps_window(p_start_utc, p_end_utc, window_start, window_end):
                periods.append(period_row)
        else:
            periods.append(period_row)
        cursor = parent_end
        guard += 1

    payload: dict[str, Any] = {
        "system": "balbillus_129",
        "system_label": "Balbillus 129年系统（旺距削减主限）",
        "start_planet": start_planet,
        "start_planet_label": planet_label(start_planet),
        "mode": mode,
        "mode_label": BALBILLUS_MODES[mode],
        "reduction_model": {
            "method_id": "balbillus_continuous_proportional_v3",
            "formula": "small_years * (1 - distance_degrees / 360)",
            "subperiod_formula": "parent_period * child_small_years / 129",
            "degree_basis": "continuous_ecliptic_longitude",
            "fitted_offsets_used": False,
            "source": {
                "title": "CCAG VIII.4, Balbillus excerpts, pp.237-238",
                "attribution": "Balbillus, transmitted by Palchus; catalogue P. Boudreaux, edition and appendix F. Cumont",
                "edition_year": 1921,
                "publisher": "Mauritius Lamertin, Brussels",
                "printed_pages": [237, 238],
                "critical_apparatus": "p237 note24 corrects manuscript 119 to 129 total shares and 119 to 19 Sun shares; compare the small-year list at lines18-19",
            },
            "source_scope": "Critical-edition small years and 129 subperiod shares with continuous-degree proportional reduction and zodiacal sequence",
            "sequence_model": "natal_longitude_order_conditional_reading",
            "subperiod_model": "parent_period_times_child_small_years_over_129",
        },
        "max_age_years": max_age_years,
        "zodiacal_order": order,
        "periods": periods,
    }
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return payload


# 7. 数字相位推运 (120年关键点 / keypoints).

# Seven-planet period numbers for the keypoints (数字相位) technique.
KEYPOINTS_PERIOD_NUMBERS: dict[str, int] = {
    "saturn": 3,
    "mercury": 8,
    "sun": 18,
    "venus": 5,
    "mars": 7,
    "jupiter": 9,
    "moon": 13,
}
KEYPOINTS_RELEASE_MODES = {"soul": "身（月亮起）", "body": "命（上升起）"}
KEYPOINTS_PLANETS = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn"]


def _factor_pairs(number: int) -> list[list[int]]:
    """Non-trivial factor pairs [a, b] with a ≤ b (empty for primes)."""
    pairs: list[list[int]] = []
    factor = 2
    while factor * factor <= number:
        if number % factor == 0:
            pairs.append([factor, number // factor])
        factor += 1
    return pairs


def build_keypoints_payload(
    natal_reference: dict[str, dict[str, Any]],
    *,
    release_mode: str = "soul",
    max_age_years: int = 120,
    birth_datetime: datetime | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """
    Build the 120-year keypoints timeline. Each planet carries a position-number
    k (signs from the release point) and a period-number; a year activates a
    planet when it is a multiple of that planet's k (position transfer) or of
    its period-number (table activation).
    """
    if release_mode not in KEYPOINTS_RELEASE_MODES:
        release_mode = "soul"
    max_age = max(1, min(120, int(max_age_years)))
    is_windowed = window_start is not None or window_end is not None

    release_key = "ascendant" if release_mode == "body" else "moon"
    release_point = natal_reference.get(release_key, {})
    release_longitude = release_point.get("longitude")
    if release_mode == "body" and (
        release_longitude is None or not is_ascendant_resolved(natal_reference)
    ):
        err_payload: dict[str, Any] = {
            "system": "keypoints_120",
            "system_label": "数字相位推运（120年关键点）",
            "status": "underdetermined_ascendant",
            "ascendant_resolved": False,
            "unavailable_reason": "ascendant_required_for_body_release_mode",
            "release_mode": release_mode,
            "release_mode_label": KEYPOINTS_RELEASE_MODES[release_mode],
            "release_sign_index": None,
            "positions": [],
            "activations": [],
            "activation_count": 0,
        }
        if window_start is not None:
            err_payload["window_start"] = window_start
        if window_end is not None:
            err_payload["window_end"] = window_end
        return err_payload
    if release_longitude is None:
        unavail_payload: dict[str, Any] = {
            "system": "keypoints_120",
            "system_label": "数字相位推运（120年关键点）",
            "status": "unavailable",
            "unavailable_reason": f"missing_release_point_{release_key}",
            "release_mode": release_mode,
            "release_mode_label": KEYPOINTS_RELEASE_MODES[release_mode],
            "release_sign_index": None,
            "positions": [],
            "activations": [],
            "activation_count": 0,
        }
        if window_start is not None:
            unavail_payload["window_start"] = window_start
        if window_end is not None:
            unavail_payload["window_end"] = window_end
        return unavail_payload

    release_sign = int(_wrap360(float(release_longitude)) // 30)
    positions: list[dict[str, Any]] = []
    for planet in KEYPOINTS_PLANETS:
        point = natal_reference.get(planet)
        if point is None:
            continue
        sign_index = int(_wrap360(float(point["longitude"])) // 30)
        position_number = ((sign_index - release_sign) % 12 + 12) % 12 + 1
        positions.append(
            {
                "id": planet,
                "label_zh": planet_label(planet),
                "position_number": position_number,
                "period_number": KEYPOINTS_PERIOD_NUMBERS[planet],
            }
        )

    activations: list[dict[str, Any]] = []
    for age in range(1, max_age + 1):
        position_active = [
            {"id": pos["id"], "label_zh": pos["label_zh"]}
            for pos in positions
            if age % pos["position_number"] == 0
        ]
        period_active = [
            {
                "id": planet,
                "label_zh": planet_label(planet),
                "period_number": KEYPOINTS_PERIOD_NUMBERS[planet],
            }
            for planet in KEYPOINTS_PLANETS
            if age % KEYPOINTS_PERIOD_NUMBERS[planet] == 0
        ]
        if not position_active and not period_active:
            continue
        row: dict[str, Any] = {
            "age": age,
            "house": ((age - 1) % 12) + 1,
            "factors": _factor_pairs(age),
            "position_active": position_active,
            "period_active": period_active,
        }
        if birth_datetime is not None:
            row["date"] = _age_date_str(birth_datetime, float(age - 1))
            pt_utc = _age_instant_utc(birth_datetime, float(age - 1))
            if is_windowed and not overlaps_window(
                pt_utc, pt_utc, window_start, window_end
            ):
                continue
        activations.append(row)

    total_activations = len(activations)
    payload: dict[str, Any] = {
        "system": "keypoints_120",
        "system_label": "数字相位推运（120年关键点）",
        "release_mode": release_mode,
        "release_mode_label": KEYPOINTS_RELEASE_MODES[release_mode],
        "release_sign_index": release_sign,
        "positions": positions,
        "activations": activations,
        "activation_count": total_activations,
    }
    if is_windowed:
        payload["activations_total_count"] = total_activations
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return payload


def build_yearsystem129_payload(
    natal_reference: dict[str, dict[str, Any]],
    *,
    start_planet: str = "sun",
    max_age_years: float = 129.0,
    max_age_explicit: bool = False,
    birth_datetime: datetime | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """
    Build the 129-year system: seven planets each rule their full small-year, in
    zodiacal order from start_planet, cycling until max_age_years.
    """
    if start_planet not in BALBILLUS_SMALL_YEARS:
        raise ValueError(f"Unsupported start_planet: {start_planet}")
    is_windowed = window_start is not None or window_end is not None
    effective_max_age, pre_birth = _resolve_age_cap(
        max_age_years,
        birth_datetime,
        window_start if is_windowed else None,
        window_end if is_windowed else None,
        max_age_explicit=max_age_explicit,
    )
    longitudes: dict[str, float | None] = {
        p: (float(natal_reference[p]["longitude"]) if p in natal_reference else None)
        for p in BALBILLUS_PLANET_ORDER
    }
    order = _balbillus_order(longitudes, start_planet)

    periods: list[dict[str, Any]] = []
    cursor = 0.0
    guard = 0
    while not pre_birth and cursor < effective_max_age and guard < 200:
        planet = order[guard % len(order)]
        duration = float(BALBILLUS_SMALL_YEARS[planet])
        period_row: dict[str, Any] = {
            "planet": planet,
            "planet_label": planet_label(planet),
            "small_year": BALBILLUS_SMALL_YEARS[planet],
            "start_age_years": round(cursor, 4),
            "duration_years": duration,
        }
        if birth_datetime is not None:
            period_row["start_date"] = _age_date_str(birth_datetime, cursor)
            period_row["end_date"] = _age_date_str(birth_datetime, cursor + duration)
        if is_windowed and birth_datetime is not None:
            p_start_utc = _age_instant_utc(birth_datetime, cursor)
            p_end_utc = _age_instant_utc(birth_datetime, cursor + duration) - timedelta(
                microseconds=1
            )
            if overlaps_window(p_start_utc, p_end_utc, window_start, window_end):
                periods.append(period_row)
        else:
            periods.append(period_row)
        cursor += duration
        guard += 1

    payload: dict[str, Any] = {
        "system": "yearsystem129",
        "system_label": "129年系统（七星小年轮值）",
        "sequence_model": "zodiacal",
        "sequence_model_label": "本命黄经序（与 Balbillus 同序；非 horosa 后端逐值核验）",
        "start_planet": start_planet,
        "start_planet_label": planet_label(start_planet),
        "total_cycle_years": sum(BALBILLUS_SMALL_YEARS.values()),
        "max_age_years": max_age_years,
        "zodiacal_order": order,
        "periods": periods,
    }
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return payload


# 9. 行星弧方向 (planetaryarc).


def build_planetary_arc_payload(
    natal_longitudes: dict[str, float],
    progressed_longitudes: dict[str, float],
    *,
    arc_source: str,
    orb_limit: float = 1.0,
    max_hits: int | None = None,
) -> dict[str, Any]:
    """
    Direct the whole natal chart by a single arc: the secondary-progressed motion
    of arc_source (default moon). Every natal point advances by that arc, then
    we read the aspects the directed points make back to the natal chart.

    This generalises the solar arc (which always uses the Sun's progressed motion)
    to any progressing body, and is verifiable against FateBridge's own secondary
    progression: arc = progressed[arc_source] − natal[arc_source].
    """
    if arc_source not in natal_longitudes or arc_source not in progressed_longitudes:
        raise ValueError(f"Unsupported arc_source: {arc_source}")
    arc_degrees, directed_points = source_arc_positions(
        natal_longitudes,
        natal_longitudes[arc_source],
        progressed_longitudes[arc_source],
    )
    aspects = collect_aspect_hits(
        source_longitudes=directed_points,
        target_longitudes=natal_longitudes,
        orb_limit=orb_limit,
    )
    aspects_total_count = len(aspects)
    selected_aspects = aspects[:max_hits] if max_hits is not None else aspects
    positions = {
        name: longitude_to_point_dict(name, longitude_float(degree))
        for name, degree in directed_points.items()
    }
    payload: dict[str, Any] = {
        "system": "planetary_arc",
        "system_label": "行星弧方向",
        "arc_source": arc_source,
        "arc_source_label": planet_label(arc_source),
        "arc_degrees": round(float(arc_degrees), 4),
        "orb_limit": orb_limit,
        "positions": positions,
        "aspects": selected_aspects,
        "aspects_total_count": aspects_total_count,
    }
    if len(selected_aspects) < aspects_total_count:
        payload["aspects_truncated"] = True
    return payload


# 10. 波斯向运 (Persian Directed).

# 向运星 (promissors): only the seven classical planets advance.
PERSIAN_MOVERS = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn"]
# 触发的相位 (Ptolemaic set); 0°/180° are symmetric so they fire once, the rest twice (±).
PERSIAN_ASPECTS = [0, 60, 90, 120, 180]
# Symbolic rate: every mover gains 1° per year; the tropical year used to date the 应期.
PERSIAN_RATE_DEG_PER_YEAR = 1.0
PERSIAN_TROPICAL_YEAR_DAYS = 365.2421904


def build_persian_directed_payload(
    natal_longitudes: dict[str, float],
    house_cusps: list[float],
    *,
    birth_datetime: datetime | None = None,
    max_age_years: float = 90.0,
    max_age_explicit: bool = False,
    max_hits: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    include_angular_cusps: bool = True,
) -> dict[str, Any]:
    """
    波斯向运 / Persian Directed (symbolic 1°/year).

    Faithful port of 星阙 AstroPersianDirected: every classical promissor advances
    +1°/year while the natal chart (every body plus the 12 house cusps) stays fixed; we
    list each age at which a directed promissor reaches a Ptolemaic aspect to a natal
    target, capped at max_age_years and the first max_hits aspects by age.

    Rational arcs determine selection before display rounding. The hit set
    is bounded by the natal objects FateBridge exposes (planets + nodes + 12 cusps); it
    does NOT include 星阙's enriched bodies (asteroids / midpoints / Arabic lots / 四余),
    so the table is a clean subset of 星阙's, not a row-for-row match on a live chart.
    """
    is_windowed = window_start is not None or window_end is not None
    effective_max_age, pre_birth = _resolve_age_cap(
        max_age_years,
        birth_datetime,
        window_start if is_windowed else None,
        window_end if is_windowed else None,
        max_age_explicit=max_age_explicit,
        year_days=PERSIAN_TROPICAL_YEAR_DAYS,
    )

    by_id = {name: Fraction(lon) % 360 for name, lon in natal_longitudes.items()}
    targets = list(by_id.items())
    for index, cusp in enumerate(house_cusps):
        cusp_name = f"house_{index + 1}"
        if not include_angular_cusps and (
            (cusp_name == "house_1" and "ascendant" in by_id)
            or (cusp_name == "house_10" and "midheaven" in by_id)
        ):
            continue
        targets.append((cusp_name, Fraction(cusp) % 360))

    hits: list[tuple[Fraction, dict[str, Any]]] = []
    if not pre_birth:
        for promissor in PERSIAN_MOVERS:
            mover_lon = by_id.get(promissor)
            if mover_lon is None:
                continue
            for target_id, target_lon in targets:
                if target_id == promissor:
                    continue
                for aspect in PERSIAN_ASPECTS:
                    for sign in (1, -1):
                        if aspect in (0, 180) and sign == -1:
                            continue
                        contact = (target_lon + sign * aspect) % 360
                        arc = (contact - mover_lon) % 360
                        age = arc / Fraction(PERSIAN_RATE_DEG_PER_YEAR)
                        if not 0 < age <= effective_max_age:
                            continue
                        date = ""
                        if birth_datetime is not None:
                            date = (
                                birth_datetime
                                + timedelta(
                                    days=float(age) * PERSIAN_TROPICAL_YEAR_DAYS
                                )
                            ).strftime("%Y-%m-%d")
                        hits.append(
                            (
                                age,
                                {
                                    "age": round(float(age) * 100) / 100,
                                    "promissor": promissor,
                                    "promissor_label": planet_label(promissor),
                                    "aspect": aspect,
                                    "significator": target_id,
                                    "date": date,
                                },
                            )
                        )
    hits.sort(key=lambda hit: hit[0])
    if is_windowed and birth_datetime is not None:
        hits = [
            (age, row)
            for age, row in hits
            if overlaps_window(
                pt_utc := _age_instant_utc(
                    birth_datetime,
                    float(age),
                    year_days=PERSIAN_TROPICAL_YEAR_DAYS,
                ),
                pt_utc,
                window_start,
                window_end,
            )
        ]
    selected = [row for _, row in (hits[:max_hits] if max_hits is not None else hits)]
    payload: dict[str, Any] = {
        "system": "persian_directed",
        "system_label": "波斯向运",
        "rate_deg_per_year": PERSIAN_RATE_DEG_PER_YEAR,
        "max_age_years": max_age_years,
        "promissors": list(PERSIAN_MOVERS),
        "target_bodies": list(by_id.keys()),
        "calculation_options": {
            "rate_deg_per_year": PERSIAN_RATE_DEG_PER_YEAR,
            "tropical_year_days": PERSIAN_TROPICAL_YEAR_DAYS,
            "aspect_angles": list(PERSIAN_ASPECTS),
        },
        "aspect_count": len(selected),
        "aspects_total_count": len(hits),
        "aspects": selected,
    }
    if len(selected) < len(hits):
        payload["aspects_truncated"] = True
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return payload


# 11. 年龄推进点 (Age Point / Huber).

# Huber 年龄推进点 traverses the 12 Koch houses from the Ascendant, 6 years per
# house, returning to the Ascendant after a full 72-year cycle (12 × 6).
AGE_POINT_YEARS_PER_HOUSE = 6.0
AGE_POINT_CYCLE_YEARS = 72.0
AGE_POINT_LOW_POINT_RATIO = Fraction(6180339887498949, 10**16)
HUBER_ASPECTS: tuple[tuple[int, str, str], ...] = (
    (0, "conjunction", "合相"),
    (30, "semisextile", "半六合"),
    (60, "sextile", "六合"),
    (90, "square", "刑"),
    (120, "trine", "拱"),
    (150, "quincunx", "梅花"),
    (180, "opposition", "冲"),
)


def _house_containing(
    longitude: float, koch_cusps: list[float]
) -> tuple[int, Fraction]:
    """Return (0-indexed house, fractional position within it) for longitude.

    Houses partition the circle, so exactly one Koch segment [cusp_h, cusp_{h+1})
    contains the point; the fraction is how far along that segment the point sits.
    """
    point = Fraction(longitude) % 360
    for house_index in range(12):
        start = Fraction(koch_cusps[house_index]) % 360
        end = Fraction(koch_cusps[(house_index + 1) % 12]) % 360
        arc = (end - start) % 360
        offset = (point - start) % 360
        if arc > 0 and offset < arc:
            return house_index, offset / arc
    raise ValueError("年龄推进点宫头未覆盖给定黄经，不能补为零岁上升点")


def build_age_point_payload(
    natal_longitudes: dict[str, float],
    koch_cusps: list[float],
    *,
    max_age_years: float = 72.0,
    max_age_explicit: bool = False,
    birth_datetime: datetime | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
) -> dict[str, Any]:
    """
    年龄推进点 / Age Point (Huber).

    Reconstruction of the public Huber technique — 星阙/horosa computes this in a
    closed backend with no readable source or fixture, so this is verified by the
    technique's own geometric invariants (age 0 = Ascendant, age 6 = 2nd cusp, age 72
    = back to the Ascendant, monotone progress through the Koch houses) plus
    ground-truth on a real chart, NOT byte-parity against 星阙.

    The age point leaves the Ascendant and sweeps the 12 Koch houses in zodiacal
    order, spending exactly 6 years in each (linear in time within a house, so the
    angular speed varies with each Koch house's width). contacts gives the exact
    age at which the point conjoins each natal body; points is the per-year
    timeline (position + house), tagged with any conjunction landing that year.
    """
    is_windowed = window_start is not None or window_end is not None
    effective_max_age, pre_birth = _resolve_age_cap(
        max_age_years,
        birth_datetime,
        window_start if is_windowed else None,
        window_end if is_windowed else None,
        max_age_explicit=max_age_explicit,
    )

    cusps = koch_cusps
    years_per_house = Fraction(AGE_POINT_YEARS_PER_HOUSE)
    cycle_years = Fraction(AGE_POINT_CYCLE_YEARS)

    # Exact conjunction ages + all Huber aspect crossings (0/30/60/90/120/150/180°).
    contacts: list[tuple[Fraction, str, float]] = []
    aspect_rows: list[tuple[Fraction, dict[str, Any]]] = []
    if not pre_birth:
        for body, longitude in natal_longitudes.items():
            house_index, fraction = _house_containing(longitude, cusps)
            base_age = (house_index + fraction) * years_per_house
            cycle = 0
            while base_age + cycle * cycle_years <= effective_max_age:
                contact_age = base_age + cycle * cycle_years
                if contact_age > 0:
                    contacts.append((contact_age, body, round(longitude % 360.0, 4)))
                cycle += 1

            for aspect_deg, aspect_key, aspect_label_text in HUBER_ASPECTS:
                offsets = (
                    (aspect_deg,)
                    if aspect_deg in (0, 180)
                    else (aspect_deg, -aspect_deg)
                )
                for offset_deg in offsets:
                    target_lon = (longitude + offset_deg) % 360.0
                    a_house_idx, a_frac = _house_containing(target_lon, cusps)
                    a_base_age = (a_house_idx + a_frac) * years_per_house
                    a_cycle = 0
                    while a_base_age + a_cycle * cycle_years <= effective_max_age:
                        hit_age = a_base_age + a_cycle * cycle_years
                        if hit_age > 0:
                            a_row: dict[str, Any] = {
                                "age": round(float(hit_age), 2),
                                "id": body,
                                "label_zh": planet_label(body),
                                "aspect": aspect_key,
                                "aspect_label": aspect_label_text,
                                "aspect_degree": aspect_deg,
                                "age_point_longitude": round(target_lon % 360.0, 4),
                            }
                            if birth_datetime is not None:
                                a_row["date"] = _age_date_str(
                                    birth_datetime, float(hit_age)
                                )
                            aspect_rows.append((hit_age, a_row))
                        a_cycle += 1
        contacts.sort(key=lambda contact: contact[0])
        aspect_rows.sort(key=lambda item: item[0])

    # Low Points (Talpunkt / 0.618 golden-ratio point within each Koch house).
    low_points: list[dict[str, Any]] = []
    if not pre_birth:
        cycle = 0
        while cycle * cycle_years <= effective_max_age:
            for house_index in range(12):
                lp_age = (
                    cycle * cycle_years
                    + (house_index + AGE_POINT_LOW_POINT_RATIO) * years_per_house
                )
                if not 0 < lp_age <= effective_max_age:
                    continue
                start = Fraction(cusps[house_index]) % 360
                arc = (Fraction(cusps[(house_index + 1) % 12]) - start) % 360
                lp_lon = longitude_float(
                    (start + AGE_POINT_LOW_POINT_RATIO * arc) % 360
                )
                lp_pt = longitude_to_point_dict("age_point", lp_lon)
                lp_row: dict[str, Any] = {
                    "house": house_index + 1,
                    "house_label": f"第{house_index + 1}宫",
                    "age": round(float(lp_age), 2),
                    "ratio": 0.618,
                    "longitude": lp_pt["longitude"],
                    "sign": lp_pt["sign"],
                    "sign_zh": lp_pt["sign_zh"],
                    "degree_in_sign": lp_pt["degree_in_sign"],
                }
                if birth_datetime is not None:
                    lp_row["date"] = _age_date_str(birth_datetime, float(lp_age))
                    lp_utc = _age_instant_utc(birth_datetime, float(lp_age))
                    if is_windowed and not overlaps_window(
                        lp_utc, lp_utc, window_start, window_end
                    ):
                        continue
                low_points.append(lp_row)
            cycle += 1

    # Per-year timeline: position + house, tagged with a conjunction landing that year.
    points: list[dict[str, Any]] = []
    if not pre_birth:
        for age in range(int(effective_max_age) + 1):
            cycle_pos = age % AGE_POINT_CYCLE_YEARS
            house_index = int(cycle_pos // AGE_POINT_YEARS_PER_HOUSE)
            within = (
                Fraction(age) % cycle_years - house_index * years_per_house
            ) / years_per_house
            start = Fraction(cusps[house_index]) % 360
            arc = (Fraction(cusps[(house_index + 1) % 12]) - start) % 360
            longitude = longitude_float((start + within * arc) % 360)
            point = longitude_to_point_dict("age_point", longitude)
            matching_bodies = [
                body for exact_age, body, _ in contacts if round(exact_age) == age
            ]
            aspect_to = matching_bodies[0] if matching_bodies else None
            point_row: dict[str, Any] = {
                "age": age,
                "longitude": point["longitude"],
                "sign": point["sign"],
                "sign_zh": point["sign_zh"],
                "degree_in_sign": point["degree_in_sign"],
                "house": house_index + 1,
                "aspect_to": aspect_to,
                "aspect_to_label": planet_label(aspect_to) if aspect_to else None,
            }
            if len(matching_bodies) > 1:
                point_row["aspect_contacts"] = matching_bodies
            if birth_datetime is not None:
                point_row["date"] = _age_date_str(birth_datetime, float(age))
                pt_utc = _age_instant_utc(birth_datetime, float(age))
                if is_windowed and not overlaps_window(
                    pt_utc, pt_utc, window_start, window_end
                ):
                    continue
            points.append(point_row)

    formatted_contacts: list[dict[str, Any]] = []
    for contact_age, body, longitude in contacts:
        contact_row: dict[str, Any] = {
            "age": round(float(contact_age), 2),
            "id": body,
            "label_zh": planet_label(body),
            "longitude": longitude,
        }
        if birth_datetime is not None:
            contact_row["date"] = _age_date_str(birth_datetime, float(contact_age))
            c_utc = _age_instant_utc(birth_datetime, float(contact_age))
            if is_windowed and not overlaps_window(
                c_utc, c_utc, window_start, window_end
            ):
                continue
        formatted_contacts.append(contact_row)

    formatted_aspects: list[dict[str, Any]] = []
    for hit_age, a_row in aspect_rows:
        if (
            is_windowed
            and birth_datetime is not None
            and not overlaps_window(
                a_utc := _age_instant_utc(birth_datetime, float(hit_age)),
                a_utc,
                window_start,
                window_end,
            )
        ):
            continue
        formatted_aspects.append(a_row)

    payload: dict[str, Any] = {
        "system": "age_point",
        "system_label": "年龄推进点",
        "years_per_house": AGE_POINT_YEARS_PER_HOUSE,
        "cycle_years": AGE_POINT_CYCLE_YEARS,
        "max_age_years": max_age_years,
        "contacts": formatted_contacts,
        "aspects": formatted_aspects,
        "aspect_count": len(formatted_aspects),
        "low_points": low_points,
        "points": points,
        "point_count": len(points),
    }
    if window_start is not None:
        payload["window_start"] = window_start
    if window_end is not None:
        payload["window_end"] = window_end
    return payload


# 12. 恒星推运 (Vedic sidereal secondary progression).


def build_vedic_progression_payload(
    progressed_longitudes: dict[str, float],
    natal_longitudes: dict[str, float],
    *,
    orb_limit: float = 1.5,
    max_hits: int | None = None,
) -> dict[str, Any]:
    """
    恒星推运 / Vedic sidereal secondary progression.

    The same "a day for a year" secondary progression as the tropical version, but
    read in the sidereal zodiac (the caller casts both subjects sidereal, so the
    longitudes arrive already ayanamsa-corrected). We report the directed positions
    and the aspects the progressed points make back to the natal chart.

    星阙/horosa computes this on a closed backend with no fixture, so this is verified
    by progression invariants (the progressed–natal arc equals the secondary motion
    of each body) rather than byte-parity.
    """
    positions = {
        name: longitude_to_point_dict(name, degree)
        for name, degree in progressed_longitudes.items()
    }
    aspects = collect_aspect_hits(
        source_longitudes=progressed_longitudes,
        target_longitudes=natal_longitudes,
        orb_limit=orb_limit,
    )
    aspects_total_count = len(aspects)
    selected_aspects = aspects[:max_hits] if max_hits is not None else aspects
    payload: dict[str, Any] = {
        "system": "vedic_progression",
        "system_label": "恒星推运",
        "zodiac": "sidereal",
        "orb_limit": orb_limit,
        "positions": positions,
        "aspects": selected_aspects,
        "aspects_total_count": aspects_total_count,
    }
    if len(selected_aspects) < aspects_total_count:
        payload["aspects_truncated"] = True
    return payload


# 13. 赤纬推运 (Jayne declination progression).


_DEFAULT_OBLIQUITY_DEGREES = 23.4392911


def _true_obliquity_tt(jd_tt: float | None) -> float:
    if jd_tt is not None and runtime.swe is not None:
        coords, flag = fast_swe_call(
            "calc", jd_tt, runtime.swe.ECL_NUT, runtime.swe.FLG_SWIEPH
        )
        if flag >= 0:
            return float(coords[0])
    return _DEFAULT_OBLIQUITY_DEGREES


def build_jaynes_declination_payload(
    progressed_declinations: dict[str, float],
    natal_declinations: dict[str, float],
    *,
    orb_limit: float = 1.0,
    max_hits: int | None = None,
    progressed_obliquity: float | None = None,
    natal_obliquity: float | None = None,
) -> dict[str, Any]:
    """
    赤纬推运 / Charles Jayne declination progression.

    Compare one secondary-progressed declination with each natal declination.
    Near 0° declination, a pair of nonzero bodies can simultaneously satisfy both
    parallel (|d1 - d2| <= orb) and contraparallel (|d1 + d2| <= orb). Also reports
    Out-of-Bounds flags against each epoch's true obliquity.
    """
    prog_obl = abs(
        _DEFAULT_OBLIQUITY_DEGREES
        if progressed_obliquity is None
        else progressed_obliquity
    )
    nat_obl = abs(
        _DEFAULT_OBLIQUITY_DEGREES if natal_obliquity is None else natal_obliquity
    )
    orb_fraction = Fraction(orb_limit)
    natal_working = {body: Fraction(decl) for body, decl in natal_declinations.items()}
    parallels: list[dict[str, Any]] = []
    for prog_body, prog_decl in progressed_declinations.items():
        prog_working = Fraction(prog_decl)
        prog_oob = abs(prog_decl) > prog_obl
        for natal_body, natal_work in natal_working.items():
            natal_decl_val = natal_declinations[natal_body]
            natal_oob = abs(natal_decl_val) > nat_obl
            candidates: list[tuple[str, Fraction]] = [
                ("parallel", abs(prog_working - natal_work))
            ]
            if prog_working != 0 and natal_work != 0:
                candidates.append(("contraparallel", abs(prog_working + natal_work)))
            for kind, hit_orb in candidates:
                if hit_orb > orb_fraction:
                    continue
                parallels.append(
                    {
                        "progressed": prog_body,
                        "progressed_label": planet_label(prog_body),
                        "natal": natal_body,
                        "natal_label": planet_label(natal_body),
                        "kind": kind,
                        "kind_label": "平行" if kind == "parallel" else "反平行",
                        "progressed_declination": round(prog_decl, 4),
                        "natal_declination": round(natal_decl_val, 4),
                        "progressed_out_of_bounds": prog_oob,
                        "natal_out_of_bounds": natal_oob,
                        "orb": hit_orb,
                    }
                )
    parallels.sort(key=lambda item: item["orb"])
    for parallel in parallels:
        parallel["orb"] = round(float(parallel["orb"]), 4)
    parallels_total_count = len(parallels)
    selected_parallels = parallels[:max_hits] if max_hits is not None else parallels
    natal_oob_bodies = [
        body for body, decl in natal_declinations.items() if abs(decl) > nat_obl
    ]
    prog_oob_bodies = [
        body for body, decl in progressed_declinations.items() if abs(decl) > prog_obl
    ]
    body_declinations = {
        body: {
            "progressed_declination": (
                round(progressed_declinations[body], 4)
                if body in progressed_declinations
                else None
            ),
            "natal_declination": (
                round(natal_declinations[body], 4)
                if body in natal_declinations
                else None
            ),
            "progressed_out_of_bounds": (
                abs(progressed_declinations[body]) > prog_obl
                if body in progressed_declinations
                else None
            ),
            "natal_out_of_bounds": (
                abs(natal_declinations[body]) > nat_obl
                if body in natal_declinations
                else None
            ),
        }
        for body in dict.fromkeys(
            [*progressed_declinations.keys(), *natal_declinations.keys()]
        )
    }
    payload: dict[str, Any] = {
        "system": "jaynes_declination",
        "system_label": "赤纬推运",
        "orb_limit": orb_limit,
        "out_of_bounds": {
            "obliquity_degrees": round(prog_obl, 4),
            "natal_obliquity_degrees": round(nat_obl, 4),
            "natal": natal_oob_bodies,
            "progressed": prog_oob_bodies,
        },
        "body_declinations": body_declinations,
        "parallels": selected_parallels,
        "parallels_total_count": parallels_total_count,
    }
    if len(selected_parallels) < parallels_total_count:
        payload["parallels_truncated"] = True
    return payload


def _can_use_fast_swe_angles(latitude: float) -> bool:
    return (
        abs(latitude) <= 66.4
        and runtime.ephemeris_call is _ORIG_EPHEMERIS_CALL
        and ephemeris_runtime.ephemeris_call is _ORIG_EPHEMERIS_CALL
        and astro_models.earth_attitude is _ORIG_EARTH_ATTITUDE
        and earth_attitude_mod.earth_attitude is _ORIG_EARTH_ATTITUDE
        and astro_models.house_site is _ORIG_HOUSE_SITE
        and terrestrial_observer.house_site is _ORIG_HOUSE_SITE
        and configured_jpl_file() is None
        and active_ut1.get() is None
        and observer.get() is None
        and runtime.swe is not None
    )


def _fast_swe_angle_longitude_locked(
    prog_utc: UTCCalendar,
    *,
    body: str,
    latitude: float,
    longitude: float,
    zodiac_type: str,
) -> float:
    swe = runtime.swe
    assert swe is not None
    clk = utc_clock(prog_utc)
    ut1_inst: UT1Instant
    tt_inst: TTInstant
    if clk.tt is not None:
        tt_inst = clk.tt
        tt_f = tt_inst.as_float()
        ut1 = clk.civil_jd
        flg = swe.FLG_SWIEPH
        for _ in range(4):
            delta = swe.deltat_ex(ut1, flg)
            ut1 = tt_f - delta
        if isinstance(ut1, bool) or not math.isfinite(ut1):
            raise ValueError("UT1 point must be finite and numeric")
        ut1_inst = UT1Instant.from_float(float(ut1))
    else:
        times = ephemeris_time(prog_utc)
        ut1_inst = times.ut1
        if times.tt is None:
            raise ModuleNotFoundError(
                "Swiss Ephemeris is required for progression scan"
            )
        tt_inst = times.tt
        tt_f = tt_inst.as_float()
    house_gast, house_obliquity, house_longitude_origin = house_earth_attitude_params(
        swe, ut1_inst, julian_day_tt=tt_inst
    )
    if abs(latitude) + house_obliquity >= 89.99:
        cusps, angles = _ORIG_EPHEMERIS_CALL(
            "houses_ex",
            ut1_inst,
            latitude,
            longitude,
            b"E",
            _julian_day_tt=tt_inst,
        )
        _, angles, _ = canonical_house_geometry(
            julian_day_ut1=ut1_inst,
            latitude=latitude,
            longitude=longitude,
            house_code=b"E",
            native_cusps=cusps,
            native_angles=angles,
            julian_day_tt=tt_inst,
        )
        lon = float(angles[0] if body == "ascendant" else angles[1])
    else:
        armc = (house_gast + longitude) % 360
        _, angle_values = swe.houses_armc(
            armc,
            latitude,
            house_obliquity,
            b"E",
            0.0,
        )
        raw_angle = angle_values[0] if body == "ascendant" else angle_values[1]
        lon = (
            float((Fraction(raw_angle) + Fraction(house_longitude_origin)) % 360) % 360
        )
    if str(zodiac_type).casefold() == "sidereal":
        swe.set_sid_mode(swe.SIDM_LAHIRI, 0, 0)
        flags, ayan = swe.get_ayanamsa_ex(tt_f, swe.FLG_SWIEPH)
        if flags < 0 or not math.isfinite(ayan):
            raise RuntimeError("Native Lahiri ayanamsha unavailable")
        lon -= float(ayan)
    return normalize_angle(lon)


def _fast_swe_angle_longitude(
    prog_utc: UTCCalendar,
    *,
    body: str,
    latitude: float,
    longitude: float,
    zodiac_type: str,
) -> float:
    with EPHEMERIS_LOCK:
        _ensure_thread_ephemeris_path()
        return _fast_swe_angle_longitude_locked(
            prog_utc,
            body=body,
            latitude=latitude,
            longitude=longitude,
            zodiac_type=zodiac_type,
        )


def _progressed_body_longitude_at(
    birth_info: AstroBirthInfo,
    body: str,
    moment_utc: datetime,
    *,
    house_system: str,
    zodiac_type: str,
) -> float:
    prog_utc = _progressed_utc_at(birth_info, moment_utc)
    if body in PLANET_SWISSEPH_IDS:
        jd_prog = ephemeris_time(prog_utc).jd_tt
        if jd_prog is None:
            raise ModuleNotFoundError(
                "Swiss Ephemeris is required for progression scan"
            )
        state_res = _swisseph_planet_state(
            body, julian_day_tt=jd_prog, include_declination=False
        )
        if state_res is None:
            raise ValueError(f"Progression ephemeris failed for {body}")
        lon = float(state_res[0]["longitude"]) % 360.0
        if str(zodiac_type).casefold() == "sidereal":
            lon = (lon - native_lahiri_ayanamsha(julian_day_tt=jd_prog)) % 360.0
        return lon
    if body in ("ascendant", "midheaven"):
        if _can_use_fast_swe_angles(birth_info.latitude):
            return _fast_swe_angle_longitude(
                prog_utc,
                body=body,
                latitude=birth_info.latitude,
                longitude=birth_info.longitude,
                zodiac_type=zodiac_type,
            )
        prog_local = ZonedCalendar(
            prog_utc, parse_timezone_name(birth_info.timezone)
        ).require_datetime()
        subj = build_native_subject(
            name=birth_info.name,
            local_datetime=prog_local,
            longitude=birth_info.longitude,
            latitude=birth_info.latitude,
            timezone_name=birth_info.timezone,
            house_system=house_system,
            zodiac_type=zodiac_type,
        )
        raw_pos = (
            subj.ascendant.abs_pos if body == "ascendant" else subj.medium_coeli.abs_pos
        )
        return float(raw_pos) % 360.0
    raise ValueError(f"Unsupported progressed body: {body}")


def scan_planetary_arc_events(
    birth_info: AstroBirthInfo,
    natal_subject: NativeSubject,
    *,
    natal_longitudes: dict[str, float],
    arc_source: str,
    window_start: str | None,
    window_end: str | None,
    max_hits: int | None = None,
) -> tuple[list[dict[str, Any]], int]:
    bounds = _resolve_window_utc_bounds(birth_info, window_start, window_end)
    if bounds is None or arc_source not in natal_longitudes:
        return [], 0
    ws_utc, we_utc = bounds
    if we_utc <= ws_utc:
        return [], 0
    total_seconds = (we_utc - ws_utc).total_seconds()
    total_days = total_seconds / 86400.0
    if arc_source == "ascendant":
        if abs(birth_info.latitude) > 63.0:
            step_days = 1.5
        elif abs(birth_info.latitude) > 60.0:
            step_days = 4.0
        else:
            step_days = 8.0
    elif arc_source == "midheaven":
        step_days = 4.0 if abs(birth_info.latitude) > 60.0 else 8.0
    elif arc_source == "moon":
        step_days = 30.0
    else:
        step_days = 60.0
    steps = max(1, min(50_000, int(math.ceil(total_days / step_days))))
    ts = [
        ws_utc + timedelta(seconds=total_seconds * i / steps) for i in range(steps + 1)
    ]
    natal_src_lon = natal_longitudes[arc_source]
    house_sys = natal_subject.houses_system_identifier
    zodiac = natal_subject.zodiac_type
    use_naibod_angles = (
        arc_source in ("ascendant", "midheaven")
        and runtime.swe is not None
        and birth_info.time_scales.tt is not None
    )
    target_specs: list[tuple[float, str, float, str, str, str, float]] = []
    for source_name, source_lon in natal_longitudes.items():
        for target_name, target_lon in natal_longitudes.items():
            for aspect_key, aspect_label_text, aspect_deg in ASPECT_DEGREES:
                angles = (
                    [(target_lon + aspect_deg) % 360.0]
                    if aspect_deg in (0.0, 180.0)
                    else [
                        (target_lon + aspect_deg) % 360.0,
                        (target_lon - aspect_deg) % 360.0,
                    ]
                )
                for tgt in angles:
                    target_arc = (tgt - source_lon) % 360.0
                    target_specs.append(
                        (
                            target_arc,
                            source_name,
                            source_lon,
                            target_name,
                            aspect_key,
                            aspect_label_text,
                            tgt,
                        )
                    )
    target_specs.sort(key=lambda item: item[0])
    target_keys = [item[0] for item in target_specs]

    cap = max_hits
    events: list[dict[str, Any]] = []
    total = 0
    margin = 1e-7
    can_subdivide = arc_source == "ascendant" and abs(birth_info.latitude) <= 66.4

    with ExitStack() as stack:
        if use_naibod_angles:
            pd_ctx = build_primary_direction_equatorial_context(birth_info)
            asc_resolved = is_ascendant_resolved(natal_subject)
            naibod_rate = PRIMARY_DIRECTION_TIME_KEY_RATES["naibod"]
            offset = float(
                getattr(natal_subject, "calculation_basis", {}).get(
                    "ayanamsa_degrees",
                    getattr(natal_subject, "calculation_basis", {}).get(
                        "ayanamsha_degrees", 0.0
                    ),
                )
                or 0.0
            )
            house_code = house_sys.encode("ascii")

            def _arc_at(moment_utc: datetime) -> float:
                delta = utc_calendar(moment_utc).elapsed_since(birth_info.utc_calendar)
                elapsed_us = (
                    delta.days * 86400 + delta.seconds
                ) * 1_000_000 + delta.microseconds
                age_years = float(
                    Fraction(elapsed_us)
                    / (SECONDARY_PROGRESSION_YEAR_KEY * 86_400_000_000)
                )
                prog_armc = (pd_ctx.armc + age_years * naibod_rate) % 360.0
                if asc_resolved:
                    asc_lon, mc_lon, _ = primary_direction_houses_armc(
                        armc=prog_armc,
                        latitude=birth_info.latitude,
                        obliquity=pd_ctx.obliquity,
                        house_code=house_code,
                        longitude_origin=pd_ctx.longitude_origin,
                        zodiac_offset=offset,
                    )
                    lon_val = asc_lon if arc_source == "ascendant" else mc_lon
                else:
                    mc_lon, _ = project_equatorial_to_ecliptic(
                        prog_armc,
                        0.0,
                        obliquity=pd_ctx.obliquity,
                        longitude_origin=pd_ctx.longitude_origin,
                        zodiac_offset=offset,
                    )
                    lon_val = mc_lon
                return (float(lon_val) - natal_src_lon) % 360.0

        else:

            def _arc_at(moment_utc: datetime) -> float:
                return (
                    _progressed_body_longitude_at(
                        birth_info,
                        arc_source,
                        moment_utc,
                        house_system=house_sys,
                        zodiac_type=zodiac,
                    )
                    - natal_src_lon
                ) % 360.0

        arcs = [_arc_at(t) for t in ts]

        def _scan_interval(
            t0: datetime,
            t1: datetime,
            a0: float,
            a1: float,
            is_first: bool,
            depth: int = 0,
        ) -> None:
            nonlocal total
            delta = math.remainder(a1 - a0, 360.0)
            if abs(delta) >= 45.0 and can_subdivide and depth < 4:
                tm = t0 + (t1 - t0) / 2
                am = _arc_at(tm)
                _scan_interval(t0, tm, a0, am, is_first, depth + 1)
                _scan_interval(tm, t1, am, a1, False, depth + 1)
                return
            if abs(delta) >= 90.0:
                return
            lo_arc = a0 if delta >= 0.0 else a0 + delta
            hi_arc = a0 + delta if delta >= 0.0 else a0
            lo_deg = (lo_arc - margin) % 360.0
            hi_deg = (hi_arc + margin) % 360.0
            if lo_deg <= hi_deg:
                candidates = target_specs[
                    bisect_left(target_keys, lo_deg) : bisect_right(target_keys, hi_deg)
                ]
            else:
                candidates = (
                    target_specs[bisect_left(target_keys, lo_deg) :]
                    + target_specs[: bisect_right(target_keys, hi_deg)]
                )
            step_events: list[dict[str, Any]] = []
            need_bisect = cap is None or len(events) < cap
            for (
                _target_arc,
                source_name,
                source_lon,
                target_name,
                aspect_key,
                aspect_label_text,
                tgt,
            ) in candidates:
                r0 = math.remainder((source_lon + a0) - tgt, 360.0)
                r1 = math.remainder((source_lon + a1) - tgt, 360.0)
                if abs(r1 - r0) >= 90.0:
                    continue
                if not ((r0 == 0.0 and is_first) or (r0 * r1 < 0.0) or (r1 == 0.0)):
                    continue
                total += 1
                if not need_bisect:
                    continue
                lo, hi = t0, t1
                f_lo = r0
                for _ in range(24):
                    mid = lo + (hi - lo) / 2
                    arc_m = _arc_at(mid)
                    f_mid = math.remainder((source_lon + arc_m) - tgt, 360.0)
                    if f_mid == 0.0:
                        lo = hi = mid
                        break
                    if (f_lo < 0.0 and f_mid < 0.0) or (f_lo > 0.0 and f_mid > 0.0):
                        lo, f_lo = mid, f_mid
                    else:
                        hi = mid
                t_peak = max(ws_utc, min(we_utc, lo + (hi - lo) / 2))
                arc_p = _arc_at(t_peak)
                step_events.append(
                    {
                        "source": source_name,
                        "source_label": planet_label(source_name),
                        "target": target_name,
                        "target_label": planet_label(target_name),
                        "aspect": aspect_key,
                        "aspect_label": aspect_label_text,
                        "orb": 0.0,
                        "arc_degrees": round(arc_p, 4),
                        "peak_at": t_peak.replace(microsecond=0).strftime(
                            "%Y-%m-%dT%H:%M:%SZ"
                        ),
                    }
                )
            if step_events:
                step_events.sort(key=lambda item: item["peak_at"])
                events.extend(step_events)

        for i in range(steps):
            _scan_interval(ts[i], ts[i + 1], arcs[i], arcs[i + 1], i == 0)
    events.sort(key=lambda item: item["peak_at"])
    return (events[:cap] if cap is not None else events), total


def scan_sidereal_progression_events(
    birth_info: AstroBirthInfo,
    *,
    natal_longitudes: dict[str, float],
    window_start: str | None,
    window_end: str | None,
    max_hits: int | None = None,
) -> tuple[list[dict[str, Any]], int, list[str], list[str]]:
    prog_bodies = [b for b in PLANET_SWISSEPH_IDS if b in natal_longitudes]
    scanned_targets = list(natal_longitudes.keys())
    bounds = _resolve_window_utc_bounds(birth_info, window_start, window_end)
    if bounds is None:
        return [], 0, prog_bodies, scanned_targets
    ws_utc, we_utc = bounds
    if we_utc <= ws_utc:
        return [], 0, prog_bodies, scanned_targets
    total_seconds = (we_utc - ws_utc).total_seconds()
    steps = max(1, int(math.ceil((total_seconds / 86400.0) / 30.0)))
    ts = [
        ws_utc + timedelta(seconds=total_seconds * i / steps) for i in range(steps + 1)
    ]
    series: dict[str, list[float]] = {b: [] for b in prog_bodies}
    for t in ts:
        prog_utc = _progressed_utc_at(birth_info, t)
        jd_prog = ephemeris_time(prog_utc).jd_tt
        if jd_prog is None:
            raise ModuleNotFoundError("Swiss Ephemeris is required for sidereal scan")
        ayan = native_lahiri_ayanamsha(julian_day_tt=jd_prog)
        for b in prog_bodies:
            state_res = _swisseph_planet_state(
                b, julian_day_tt=jd_prog, include_declination=False
            )
            if state_res is None:
                raise ValueError(f"Sidereal progression ephemeris failed for {b}")
            series[b].append((float(state_res[0]["longitude"]) - ayan) % 360.0)

    def _sidereal_at(body: str, moment_utc: datetime) -> float:
        prog_utc = _progressed_utc_at(birth_info, moment_utc)
        jd_prog = ephemeris_time(prog_utc).jd_tt
        assert jd_prog is not None
        state_res = _swisseph_planet_state(
            body, julian_day_tt=jd_prog, include_declination=False
        )
        assert state_res is not None
        return (
            float(state_res[0]["longitude"])
            - native_lahiri_ayanamsha(julian_day_tt=jd_prog)
        ) % 360.0

    events: list[dict[str, Any]] = []
    for source_name in prog_bodies:
        lons = series[source_name]
        for target_name, target_lon in natal_longitudes.items():
            for aspect_key, aspect_label_text, aspect_deg in ASPECT_DEGREES:
                angles = (
                    [(target_lon + aspect_deg) % 360.0]
                    if aspect_deg in (0.0, 180.0)
                    else [
                        (target_lon + aspect_deg) % 360.0,
                        (target_lon - aspect_deg) % 360.0,
                    ]
                )
                for tgt in angles:
                    res = [math.remainder(lon - tgt, 360.0) for lon in lons]
                    for i in range(steps):
                        r0, r1 = res[i], res[i + 1]
                        if abs(r1 - r0) >= 90.0:
                            continue
                        if (r0 == 0.0 and i == 0) or (r0 * r1 < 0.0) or (r1 == 0.0):
                            lo, hi = ts[i], ts[i + 1]
                            f_lo = r0
                            for _ in range(24):
                                mid = lo + (hi - lo) / 2
                                lon_m = _sidereal_at(source_name, mid)
                                f_mid = math.remainder(lon_m - tgt, 360.0)
                                if f_mid == 0.0:
                                    lo = hi = mid
                                    break
                                if (f_lo < 0.0 and f_mid < 0.0) or (
                                    f_lo > 0.0 and f_mid > 0.0
                                ):
                                    lo, f_lo = mid, f_mid
                                else:
                                    hi = mid
                            t_peak = max(ws_utc, min(we_utc, lo + (hi - lo) / 2))
                            events.append(
                                {
                                    "source": source_name,
                                    "source_label": planet_label(source_name),
                                    "target": target_name,
                                    "target_label": planet_label(target_name),
                                    "aspect": aspect_key,
                                    "aspect_label": aspect_label_text,
                                    "orb": 0.0,
                                    "peak_at": t_peak.replace(microsecond=0).strftime(
                                        "%Y-%m-%dT%H:%M:%SZ"
                                    ),
                                }
                            )
    events.sort(key=lambda item: item["peak_at"])
    total = len(events)
    return (
        (events[:max_hits] if max_hits is not None else events),
        total,
        prog_bodies,
        scanned_targets,
    )


def _refine_extremum(
    t_a: datetime,
    t_b: datetime,
    fn: Any,
    *,
    find_max: bool,
) -> tuple[datetime, float]:
    phi = (math.sqrt(5.0) - 1.0) / 2.0
    lo, hi = t_a, t_b
    for _ in range(24):
        span = hi - lo
        m1 = hi - phi * span
        m2 = lo + phi * span
        v1 = fn(m1)
        v2 = fn(m2)
        if (v1 < v2) == find_max:
            lo = m1
        else:
            hi = m2
    t_ext = lo + (hi - lo) / 2
    return t_ext, float(fn(t_ext))


def scan_declination_parallel_events(
    birth_info: AstroBirthInfo,
    *,
    natal_declinations: dict[str, float],
    bodies: list[str],
    window_start: str | None,
    window_end: str | None,
    max_hits: int | None = None,
) -> tuple[list[dict[str, Any]], int]:
    bounds = _resolve_window_utc_bounds(birth_info, window_start, window_end)
    if bounds is None:
        return [], 0
    ws_utc, we_utc = bounds
    if we_utc <= ws_utc:
        return [], 0
    total_seconds = (we_utc - ws_utc).total_seconds()
    steps = max(1, int(math.ceil((total_seconds / 86400.0) / 30.0)))
    ts = [
        ws_utc + timedelta(seconds=total_seconds * i / steps) for i in range(steps + 1)
    ]
    tracked = [b for b in bodies if b in natal_declinations]
    series: dict[str, list[float]] = {b: [] for b in tracked}
    for t in ts:
        prog_utc = _progressed_utc_at(birth_info, t)
        jd_prog = ephemeris_time(prog_utc).jd_tt
        if jd_prog is None:
            raise ModuleNotFoundError(
                "Swiss Ephemeris is required for declination scan"
            )
        for b in tracked:
            state_res = _swisseph_planet_state(
                b, julian_day_tt=jd_prog, include_declination=True
            )
            if state_res is None or state_res[0].get("declination") is None:
                raise ValueError(f"Declination ephemeris failed for {b}")
            series[b].append(float(state_res[0]["declination"]))

    def _decl_at(body: str, moment_utc: datetime) -> float:
        prog_utc = _progressed_utc_at(birth_info, moment_utc)
        jd_prog = ephemeris_time(prog_utc).jd_tt
        assert jd_prog is not None
        state_res = _swisseph_planet_state(
            body, julian_day_tt=jd_prog, include_declination=True
        )
        assert state_res is not None and state_res[0].get("declination") is not None
        return float(state_res[0]["declination"])

    events: list[dict[str, Any]] = []
    for prog_body in tracked:
        decls = series[prog_body]
        # Refine turning points (solstice / station extrema) so double roots split cleanly.
        samples: list[tuple[datetime, float, bool]] = [
            (ts[k], decls[k], False) for k in range(len(ts))
        ]
        if len(ts) >= 3:
            for k in range(1, len(ts) - 1):
                d_prev = decls[k] - decls[k - 1]
                d_next = decls[k + 1] - decls[k]
                if d_prev * d_next <= 0.0 and (d_prev != 0.0 or d_next != 0.0):
                    t_ext, v_ext = _refine_extremum(
                        ts[k - 1],
                        ts[k + 1],
                        lambda m, pb=prog_body: _decl_at(pb, m),
                        find_max=(d_prev >= 0.0),
                    )
                    samples.append((t_ext, v_ext, True))
        samples.sort(key=lambda item: item[0])
        bts = [item[0] for item in samples]
        bdecls = [item[1] for item in samples]
        bext = [item[2] for item in samples]
        bsteps = len(bts) - 1

        for natal_body, natal_decl in natal_declinations.items():
            checks: list[tuple[str, float]] = [("parallel", natal_decl)]
            if natal_decl != 0.0:
                checks.append(("contraparallel", -natal_decl))
            for kind, target_decl in checks:
                res = [d - target_decl for d in bdecls]
                seen_peaks: list[datetime] = []
                for i in range(bsteps):
                    r0, r1 = res[i], res[i + 1]
                    if (r0 == 0.0 and i == 0) or (r0 * r1 < 0.0) or (r1 == 0.0):
                        lo, hi = bts[i], bts[i + 1]
                        f_lo = r0
                        for _ in range(24):
                            mid = lo + (hi - lo) / 2
                            f_mid = _decl_at(prog_body, mid) - target_decl
                            if f_mid == 0.0:
                                lo = hi = mid
                                break
                            if (f_lo < 0.0 and f_mid < 0.0) or (
                                f_lo > 0.0 and f_mid > 0.0
                            ):
                                lo, f_lo = mid, f_mid
                            else:
                                hi = mid
                        t_peak = max(ws_utc, min(we_utc, lo + (hi - lo) / 2))
                        if any(
                            abs((t_peak - p).total_seconds()) < 1.0 for p in seen_peaks
                        ):
                            continue
                        seen_peaks.append(t_peak)
                        prog_peak = _decl_at(prog_body, t_peak)
                        events.append(
                            {
                                "progressed": prog_body,
                                "progressed_label": planet_label(prog_body),
                                "natal": natal_body,
                                "natal_label": planet_label(natal_body),
                                "kind": kind,
                                "kind_label": (
                                    "平行" if kind == "parallel" else "反平行"
                                ),
                                "progressed_declination": round(prog_peak, 4),
                                "natal_declination": round(natal_decl, 4),
                                "orb": 0.0,
                                "peak_at": t_peak.replace(microsecond=0).strftime(
                                    "%Y-%m-%dT%H:%M:%SZ"
                                ),
                            }
                        )
                for i in range(1, bsteps):
                    if bext[i] and abs(res[i]) <= 1e-4:
                        t_peak = max(ws_utc, min(we_utc, bts[i]))
                        if any(
                            abs((t_peak - p).total_seconds()) < 1.0 for p in seen_peaks
                        ):
                            continue
                        seen_peaks.append(t_peak)
                        events.append(
                            {
                                "progressed": prog_body,
                                "progressed_label": planet_label(prog_body),
                                "natal": natal_body,
                                "natal_label": planet_label(natal_body),
                                "kind": kind,
                                "kind_label": (
                                    "平行" if kind == "parallel" else "反平行"
                                ),
                                "progressed_declination": round(bdecls[i], 4),
                                "natal_declination": round(natal_decl, 4),
                                "orb": 0.0,
                                "peak_at": t_peak.replace(microsecond=0).strftime(
                                    "%Y-%m-%dT%H:%M:%SZ"
                                ),
                            }
                        )
    events.sort(key=lambda item: item["peak_at"])
    total = len(events)
    return (events[:max_hits] if max_hits is not None else events), total


def scan_declination_oob_ingresses(
    birth_info: AstroBirthInfo,
    *,
    bodies: list[str],
    window_start: str | None,
    window_end: str | None,
) -> list[dict[str, Any]]:
    """Detect Out-of-Bounds entry/exit crossings (|declination| == obliquity) over a window."""
    bounds = _resolve_window_utc_bounds(birth_info, window_start, window_end)
    if bounds is None:
        return []
    ws_utc, we_utc = bounds
    if we_utc <= ws_utc:
        return []
    total_seconds = (we_utc - ws_utc).total_seconds()
    steps = max(1, int(math.ceil((total_seconds / 86400.0) / 30.0)))
    ts = [
        ws_utc + timedelta(seconds=total_seconds * i / steps) for i in range(steps + 1)
    ]
    jds: list[float] = []
    obls: list[float] = []
    for t in ts:
        jd_prog = ephemeris_time(_progressed_utc_at(birth_info, t)).jd_tt
        if jd_prog is None:
            raise ModuleNotFoundError("Swiss Ephemeris is required for OOB scan")
        jds.append(jd_prog)
        obls.append(_true_obliquity_tt(jd_prog))

    def _oob_diff(body: str, moment_utc: datetime) -> tuple[float, float, float]:
        jd_prog = ephemeris_time(_progressed_utc_at(birth_info, moment_utc)).jd_tt
        assert jd_prog is not None
        state_res = _swisseph_planet_state(
            body, julian_day_tt=jd_prog, include_declination=True
        )
        assert state_res is not None and state_res[0].get("declination") is not None
        decl = float(state_res[0]["declination"])
        obl = _true_obliquity_tt(jd_prog)
        return abs(decl) - obl, decl, obl

    ingresses: list[dict[str, Any]] = []
    for body in bodies:
        if body == "sun":
            continue
        diffs: list[float] = []
        for idx, jd_prog in enumerate(jds):
            state_res = _swisseph_planet_state(
                body, julian_day_tt=jd_prog, include_declination=True
            )
            if state_res is None or state_res[0].get("declination") is None:
                break
            diffs.append(abs(float(state_res[0]["declination"])) - obls[idx])
        if len(diffs) != len(jds):
            continue
        samples: list[tuple[datetime, float]] = [
            (ts[k], diffs[k]) for k in range(len(ts))
        ]
        if len(ts) >= 3:
            for k in range(1, len(ts) - 1):
                d_prev = diffs[k] - diffs[k - 1]
                d_next = diffs[k + 1] - diffs[k]
                if d_prev * d_next <= 0.0 and (d_prev != 0.0 or d_next != 0.0):
                    t_ext, v_ext = _refine_extremum(
                        ts[k - 1],
                        ts[k + 1],
                        lambda m, b=body: _oob_diff(b, m)[0],
                        find_max=(d_prev >= 0.0),
                    )
                    samples.append((t_ext, v_ext))
        samples.sort(key=lambda item: item[0])
        bts = [item[0] for item in samples]
        bdiffs = [item[1] for item in samples]
        bsteps = len(bts) - 1
        seen_at: list[datetime] = []
        for i in range(bsteps):
            d0, d1 = bdiffs[i], bdiffs[i + 1]
            if (d0 == 0.0 and i == 0) or (d0 * d1 < 0.0) or (d1 == 0.0):
                lo, hi = bts[i], bts[i + 1]
                f_lo = d0
                for _ in range(24):
                    mid = lo + (hi - lo) / 2
                    f_mid, _, _ = _oob_diff(body, mid)
                    if f_mid == 0.0:
                        lo = hi = mid
                        break
                    if (f_lo < 0.0 and f_mid < 0.0) or (f_lo > 0.0 and f_mid > 0.0):
                        lo, f_lo = mid, f_mid
                    else:
                        hi = mid
                t_cross = max(ws_utc, min(we_utc, lo + (hi - lo) / 2))
                if any(abs((t_cross - p).total_seconds()) < 1.0 for p in seen_at):
                    continue
                seen_at.append(t_cross)
                _, decl_cross, obl_cross = _oob_diff(body, t_cross)
                transition = "enter" if d1 > d0 else "exit"
                ingresses.append(
                    {
                        "id": body,
                        "label_zh": planet_label(body),
                        "transition": transition,
                        "hemisphere": "north" if decl_cross >= 0.0 else "south",
                        "declination": round(decl_cross, 4),
                        "obliquity_degrees": round(obl_cross, 4),
                        "at": t_cross.replace(microsecond=0).strftime(
                            "%Y-%m-%dT%H:%M:%SZ"
                        ),
                    }
                )
    ingresses.sort(key=lambda item: item["at"])
    return ingresses


__all__ = [
    "build_harmonic_payload",
    "build_planetary_ages_payload",
    "build_triplicity_rulers_payload",
    "build_lunation_phase_payload",
    "build_distributions_payload",
    "build_balbillus_payload",
    "build_keypoints_payload",
    "build_yearsystem129_payload",
    "build_planetary_arc_payload",
    "build_persian_directed_payload",
    "build_age_point_payload",
    "build_vedic_progression_payload",
    "build_jaynes_declination_payload",
    "scan_planetary_arc_events",
    "scan_sidereal_progression_events",
    "scan_declination_parallel_events",
    "scan_declination_oob_ingresses",
    "AGE_POINT_YEARS_PER_HOUSE",
    "AGE_POINT_CYCLE_YEARS",
    "PERSIAN_MOVERS",
    "PERSIAN_ASPECTS",
    "PERSIAN_RATE_DEG_PER_YEAR",
    "PERSIAN_TROPICAL_YEAR_DAYS",
    "PTOLEMY_SEVEN_AGES",
    "DOROTHEAN_TRIPLICITY_RULERS",
    "LUNAR_PHASES",
    "DISTRIBUTION_TIME_KEY_RATES",
    "BALBILLUS_SMALL_YEARS",
    "BALBILLUS_EXALTATION",
    "KEYPOINTS_PERIOD_NUMBERS",
]
