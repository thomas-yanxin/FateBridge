"""Assemble Western predictive chart results."""

from __future__ import annotations

from collections.abc import Mapping
from contextvars import ContextVar
from datetime import datetime
from typing import Any

from fatebridge.core.astro.angle_definitions import is_ascendant_resolved
from fatebridge.core.astro.astrology_lifespan import (
    _true_obliquity_tt,
    build_age_point_payload,
    build_balbillus_payload,
    build_distributions_payload,
    build_harmonic_payload,
    build_jaynes_declination_payload,
    build_keypoints_payload,
    build_lunation_phase_payload,
    build_persian_directed_payload,
    build_planetary_ages_payload,
    build_planetary_arc_payload,
    build_triplicity_rulers_payload,
    build_vedic_progression_payload,
    build_yearsystem129_payload,
    scan_declination_oob_ingresses,
    scan_declination_parallel_events,
    scan_planetary_arc_events,
    scan_sidereal_progression_events,
)
from fatebridge.core.astro.birth import AstroBirthInfo, build_astro_birth_info
from fatebridge.core.astro.ephemeris import _swisseph_planet_state
from fatebridge.core.astro.native_chart import NativeSubject
from fatebridge.core.astro.profiles import summarize_observed_models
from fatebridge.core.astro.reference import PLANET_SWISSEPH_IDS
from fatebridge.core.astro.time_scales import ephemeris_time
from fatebridge.core.astro.western_points import (
    TRANSIT_POINT_NAMES,
    point_absolute_position,
)
from fatebridge.core.predictive._common import (
    build_analysis_datetime,
    build_natal_subject,
    calculate_age_years,
    determine_sect,
    extract_named_longitudes,
    extract_named_points,
    extract_reference_longitudes,
    extract_reference_points,
    sect_label,
)
from fatebridge.core.predictive.primary_directions import (
    build_primary_direction_equatorial_context,
)
from fatebridge.core.predictive.progressions import (
    build_secondary_progression_payload,
    calculate_secondary_progression_clock,
)
from fatebridge.utils.civil_time import UTCCalendar
from fatebridge.utils.house_systems import (
    canonical_house_system_name,
    house_system_fields,
    normalize_zodiac_type,
)

# Natal targets FateBridge directs in 波斯向运: the ten visible bodies plus the 12
# house cusps (added by the core builder). This is the clean subset 星阙 shares —
# it deliberately omits 星阙's enriched objects (asteroids / midpoints / Arabic lots
# / 四余 / lunar nodes), which live in other FateBridge layers, not the natal chart.
PERSIAN_TARGET_BODIES = [
    "sun",
    "moon",
    "mercury",
    "venus",
    "mars",
    "jupiter",
    "saturn",
    "uranus",
    "neptune",
    "pluto",
]
# Bodies carried by the declination progression (赤纬推运) — the ten visible planets;
# nodes/angles sit on the ecliptic and aren't used for declination parallels.
DECLINATION_BODIES = [name for name in PLANET_SWISSEPH_IDS if name != "north_node"]
# Ordered Koch house cusps (1st-12th) — 年龄推进点 sweeps these; index 0 = Ascendant.
HOUSE_CUSP_POINTS = [f"house_{index}" for index in range(1, 13)]


def _prepare_chart(
    *,
    house_system: str,
    zodiac_type: str,
    **birth_kwargs: Any,
) -> tuple[AstroBirthInfo, NativeSubject, dict[str, Any], str]:
    """Build birth info, natal subject, natal reference, and sect from kwargs."""
    house_system = canonical_house_system_name(house_system)
    birth_info = build_astro_birth_info(
        require_resolved_timezone=True,
        birth_year=birth_kwargs["birth_year"],
        birth_month=birth_kwargs["birth_month"],
        birth_day=birth_kwargs["birth_day"],
        birth_hour=birth_kwargs["birth_hour"],
        birth_minute=birth_kwargs.get("birth_minute", 0),
        birth_second=birth_kwargs.get("birth_second", 0),
        birth_timezone=birth_kwargs.get("birth_timezone"),
        birth_utc_offset=birth_kwargs.get("birth_utc_offset"),
        birth_longitude=birth_kwargs.get("birth_longitude"),
        birth_latitude=birth_kwargs.get("birth_latitude"),
        name=birth_kwargs.get("name"),
        birth_place=birth_kwargs.get("birth_place"),
    )
    subject = build_natal_subject(
        birth_info,
        house_system=house_system,
        zodiac_type=zodiac_type,
        high_latitude_fallback=str(
            birth_kwargs.get("high_latitude_fallback") or "error"
        ),
    )
    natal_reference: dict[str, Any] = dict(extract_reference_points(subject))
    sect = determine_sect(subject)
    natal_reference["sect"] = sect
    natal_reference["sect_label"] = sect_label(sect)
    return birth_info, subject, natal_reference, sect


def _analysis_context(
    *,
    label: str,
    birth_info: AstroBirthInfo,
    sect: str,
    house_system: str,
    zodiac_type: str,
) -> dict[str, object]:
    return {
        "tool": label,
        "birth_datetime": birth_info.local_datetime.isoformat(),
        "timezone": birth_info.timezone,
        **house_system_fields(house_system),
        "zodiac_type": str(normalize_zodiac_type(zodiac_type)),
        "sect": sect,
        "sect_label": sect_label(sect),
        "engine": "fatebridge-offline",
    }


def _envelope(
    *,
    analysis_type: str,
    context: dict[str, object],
    natal_reference: dict[str, Any],
    payload: dict[str, object],
    calculation_basis: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "analysis_type": analysis_type,
        "engine": "fatebridge-offline",
        "analysis_context": context,
        "natal_reference": natal_reference,
        **payload,
    }
    if calculation_basis is not None and "calculation_basis" not in out:
        out["calculation_basis"] = dict(calculation_basis)
    return out


def calculate_harmonic_chart(
    *,
    harmonic: int = 9,
    orb_limit: float = 2.0,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成调波盘（本命黄经 × 调波数）与同频合相。"""
    label = "调波盘"
    birth_info, _subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    harmonic_reference = extract_named_points(_subject, TRANSIT_POINT_NAMES)
    payload = build_harmonic_payload(
        harmonic_reference, harmonic=harmonic, orb_limit=orb_limit
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    return _envelope(
        analysis_type="西占调波盘",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=_subject.calculation_basis,
    )


def calculate_planetary_ages(
    *,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成托勒密七年龄段；给定参照日期则标注当前所处年龄段。"""
    label = "行星年龄"
    birth_info, _subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    current_age: float | None = None
    analysis_datetime: datetime | None = None
    if (
        analysis_year is not None
        or analysis_month is not None
        or analysis_day is not None
    ):
        analysis_datetime = build_analysis_datetime(
            birth_info,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
        )
        current_age = calculate_age_years(birth_info, analysis_datetime)
    payload = build_planetary_ages_payload(
        natal_reference, current_age_years=current_age
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    if analysis_datetime is not None:
        context["analysis_datetime"] = analysis_datetime.isoformat()
    return _envelope(
        analysis_type="西占行星年龄",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=_subject.calculation_basis,
    )


def calculate_triplicity_rulers(
    *,
    max_age_years: float = 75.0,
    division: str = "thirds",
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成区间光体三分主星划分的人生阶段。"""
    label = "三分主星推运"
    birth_info, _subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    payload = build_triplicity_rulers_payload(
        natal_reference, sect=sect, max_age_years=max_age_years, division=division
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    return _envelope(
        analysis_type="西占三分主星推运",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=_subject.calculation_basis,
    )


def calculate_lunation_phase(
    *,
    max_age_years: float = 90.0,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成次限月相推运八相时间轴。"""
    label = "月相推运"
    birth_info, subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    payload = build_lunation_phase_payload(
        birth_info,
        subject,
        max_age_years=max_age_years,
        window_start=window_start,
        window_end=window_end,
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    return _envelope(
        analysis_type="西占月相推运",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=subject.calculation_basis,
    )


def calculate_distributions(
    *,
    time_key: str = "ptolemy",
    max_age_years: float = 90.0,
    max_age_explicit: bool = False,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成界推运（上升历经埃及界限）的分配主星时间轴。"""
    label = "界推运"
    birth_info, subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    pd_context = (
        build_primary_direction_equatorial_context(birth_info)
        if birth_info.time_scales.tt is not None
        else None
    )
    offset = float(subject.calculation_basis.get("ayanamsa_degrees", 0.0) or 0.0)
    payload = build_distributions_payload(
        natal_reference,
        time_key=time_key,
        max_age_years=max_age_years,
        max_age_explicit=max_age_explicit,
        birth_datetime=birth_info.local_datetime,
        window_start=window_start,
        window_end=window_end,
        birth_latitude=birth_info.latitude,
        obliquity=pd_context.obliquity if pd_context is not None else None,
        longitude_origin=pd_context.longitude_origin if pd_context is not None else 0.0,
        zodiac_offset=offset,
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    return _envelope(
        analysis_type="西占界推运",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=subject.calculation_basis,
    )


def calculate_balbillus(
    *,
    start_planet: str = "sun",
    mode: str = "nearest",
    max_age_years: float = 120.0,
    max_age_explicit: bool = False,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成 Balbillus 129 年系统主限与子限时间轴。"""
    label = "Balbillus 129年系统"
    birth_info, _subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    payload = build_balbillus_payload(
        natal_reference,
        start_planet=start_planet,
        mode=mode,
        max_age_years=max_age_years,
        max_age_explicit=max_age_explicit,
        birth_datetime=birth_info.local_datetime,
        window_start=window_start,
        window_end=window_end,
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    return _envelope(
        analysis_type="西占Balbillus 129年系统",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=_subject.calculation_basis,
    )


def calculate_keypoints(
    *,
    release_mode: str = "soul",
    max_age_years: int = 120,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成数字相位推运（120 年关键点）激活时间轴。"""
    label = "数字相位推运"
    birth_info, _subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    payload = build_keypoints_payload(
        natal_reference,
        release_mode=release_mode,
        max_age_years=max_age_years,
        birth_datetime=birth_info.local_datetime,
        window_start=window_start,
        window_end=window_end,
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    return _envelope(
        analysis_type="西占数字相位推运",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=_subject.calculation_basis,
    )


def calculate_yearsystem129(
    *,
    start_planet: str = "sun",
    max_age_years: float = 129.0,
    max_age_explicit: bool = False,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成 129 年系统（七星小年轮值）时间轴。"""
    label = "129年系统"
    birth_info, _subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    payload = build_yearsystem129_payload(
        natal_reference,
        start_planet=start_planet,
        max_age_years=max_age_years,
        max_age_explicit=max_age_explicit,
        birth_datetime=birth_info.local_datetime,
        window_start=window_start,
        window_end=window_end,
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    return _envelope(
        analysis_type="西占129年系统",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=_subject.calculation_basis,
    )


def calculate_planetary_arc(
    *,
    arc_source: str = "moon",
    orb_limit: float = 1.0,
    max_hits: int | None = None,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成行星弧方向盘（以 arc_source 的次限弧推动全盘）。"""
    label = "行星弧方向"
    birth_info, natal_subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    analysis_datetime = build_analysis_datetime(
        birth_info,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
    )
    progression = build_secondary_progression_payload(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    natal_longitudes = extract_reference_longitudes(natal_subject)
    progressed_longitudes = {
        name: float(pt["longitude"])
        for name, pt in progression["positions"].items()
        if pt.get("longitude") is not None
    }
    payload = build_planetary_arc_payload(
        natal_longitudes,
        progressed_longitudes,
        arc_source=arc_source,
        orb_limit=orb_limit,
        max_hits=max_hits,
    )
    payload["progressed_datetime"] = progression["progressed_datetime"]
    payload["progression_options"] = progression["calculation_options"]
    if window_start is not None or window_end is not None:
        arc_events, arc_events_total = scan_planetary_arc_events(
            birth_info,
            natal_subject,
            natal_longitudes=natal_longitudes,
            arc_source=payload["arc_source"],
            window_start=window_start,
            window_end=window_end,
            max_hits=max_hits,
        )
        payload["aspect_events"] = arc_events
        payload["aspect_events_total_count"] = arc_events_total
        if len(arc_events) < arc_events_total:
            payload["aspect_events_truncated"] = True
        if window_start is not None:
            payload["window_start"] = window_start
        if window_end is not None:
            payload["window_end"] = window_end
    age_years = calculate_age_years(birth_info, analysis_datetime)
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    context["analysis_datetime"] = analysis_datetime.isoformat()
    context["age_years"] = round(age_years, 4)
    return _envelope(
        analysis_type="西占行星弧方向",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=natal_subject.calculation_basis,
    )


def calculate_persian_directed(
    *,
    max_age_years: float = 90.0,
    max_age_explicit: bool = False,
    max_hits: int | None = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成波斯向运盘（符号 1°/年，向运星触及本命的应期表）。"""
    label = "波斯向运"
    birth_info, natal_subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    asc_resolved = is_ascendant_resolved(natal_subject)
    persian_targets = [*PERSIAN_TARGET_BODIES, "midheaven"]
    if asc_resolved:
        persian_targets.append("ascendant")
    natal_longitudes = extract_named_longitudes(natal_subject, persian_targets)
    house_cusps = (
        [
            point_absolute_position(natal_subject, point_name)
            for point_name in HOUSE_CUSP_POINTS
        ]
        if asc_resolved
        else []
    )
    payload = build_persian_directed_payload(
        natal_longitudes,
        house_cusps,
        birth_datetime=birth_info.local_datetime,
        max_age_years=max_age_years,
        max_age_explicit=max_age_explicit,
        max_hits=max_hits,
        window_start=window_start,
        window_end=window_end,
        include_angular_cusps=False,
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    context["max_age_years"] = max_age_years
    return _envelope(
        analysis_type="西占波斯向运",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=natal_subject.calculation_basis,
    )


def calculate_age_point(
    *,
    max_age_years: float = 72.0,
    max_age_explicit: bool = False,
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成年龄推进点盘（Huber Age Point，固定使用 Koch 宫，6 年/宫，72 年回归上升）。"""
    label = "年龄推进点"
    house_system = "koch"
    birth_info, natal_subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    age_point_targets = [*PERSIAN_TARGET_BODIES, "north_node", "midheaven"]
    if is_ascendant_resolved(natal_subject):
        age_point_targets.append("ascendant")
    natal_longitudes = extract_named_longitudes(natal_subject, age_point_targets)
    koch_cusps = [
        point_absolute_position(natal_subject, point_name)
        for point_name in HOUSE_CUSP_POINTS
    ]
    payload = build_age_point_payload(
        natal_longitudes,
        koch_cusps,
        max_age_years=max_age_years,
        max_age_explicit=max_age_explicit,
        birth_datetime=birth_info.local_datetime,
        window_start=window_start,
        window_end=window_end,
    )
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    context["max_age_years"] = max_age_years
    return _envelope(
        analysis_type="西占年龄推进点",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=natal_subject.calculation_basis,
    )


def calculate_vedicprog(
    *,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    orb_limit: float = 1.5,
    max_hits: int | None = None,
    house_system: str = "placidus",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """原生Lahiri恒星黄道次限，推运点与同一黄道本命点比较（固定使用 sidereal）。"""
    label = "恒星推运"
    birth_info, natal_subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type="sidereal", **birth_kwargs
    )
    analysis_datetime = build_analysis_datetime(
        birth_info,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
    )
    age_years = calculate_age_years(birth_info, analysis_datetime)
    progression = build_secondary_progression_payload(
        birth_info,
        natal_subject,
        analysis_datetime=analysis_datetime,
        house_system=house_system,
        zodiac_type="sidereal",
    )
    natal_longitudes = extract_reference_longitudes(natal_subject)
    progressed_longitudes = {
        name: float(pt["longitude"])
        for name, pt in progression["positions"].items()
        if pt.get("longitude") is not None
    }
    payload = build_vedic_progression_payload(
        progressed_longitudes,
        natal_longitudes,
        orb_limit=orb_limit,
        max_hits=max_hits,
    )
    payload["progressed_datetime"] = progression["progressed_datetime"]
    payload["calculation_options"] = progression["calculation_options"]
    if window_start is not None or window_end is not None:
        prog_events, prog_events_total, scanned_movers, scanned_targets = (
            scan_sidereal_progression_events(
                birth_info,
                natal_longitudes=natal_longitudes,
                window_start=window_start,
                window_end=window_end,
                max_hits=max_hits,
            )
        )
        payload["aspect_events"] = prog_events
        payload["aspect_events_total_count"] = prog_events_total
        payload["scanned_movers"] = scanned_movers
        payload["scanned_targets"] = scanned_targets
        if len(prog_events) < prog_events_total:
            payload["aspect_events_truncated"] = True
        if window_start is not None:
            payload["window_start"] = window_start
        if window_end is not None:
            payload["window_end"] = window_end
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type="sidereal",
    )
    context["ayanamsa"] = "Lahiri (Swiss Ephemeris native)"
    context["analysis_datetime"] = analysis_datetime.isoformat()
    context["age_years"] = round(age_years, 4)
    return _envelope(
        analysis_type="西占恒星推运",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
        calculation_basis=natal_subject.calculation_basis,
    )


_DECLINATION_MODELS_CTX: ContextVar[set[str] | None] = ContextVar(
    "_DECLINATION_MODELS_CTX", default=None
)


def _body_declinations(utc: datetime | UTCCalendar) -> dict[str, float]:
    """Equatorial declination of each tracked body at a UTC moment (swisseph)."""
    times = ephemeris_time(utc)
    declinations: dict[str, float] = {}
    sink = _DECLINATION_MODELS_CTX.get()
    for body in DECLINATION_BODIES:
        state = _swisseph_planet_state(body, julian_day_tt=times.jd_tt)
        if state is not None and state[0].get("declination") is not None:
            declinations[body] = float(state[0]["declination"])
            if sink is not None and state[1]:
                sink.add(state[1])
    return declinations


def calculate_jaynesprog(
    *,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    orb_limit: float = 1.0,
    max_hits: int | None = None,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    window_start: str | None = None,
    window_end: str | None = None,
    **birth_kwargs: Any,
) -> dict[str, Any]:
    """生成赤纬推运盘（二次推运后看赤纬平行/反平行）。"""
    label = "赤纬推运"
    birth_info, natal_subject, natal_reference, sect = _prepare_chart(
        house_system=house_system, zodiac_type=zodiac_type, **birth_kwargs
    )
    analysis_datetime = build_analysis_datetime(
        birth_info,
        analysis_year=analysis_year,
        analysis_month=analysis_month,
        analysis_day=analysis_day,
    )
    age_years = calculate_age_years(birth_info, analysis_datetime)
    progressed_utc, clock_options = calculate_secondary_progression_clock(
        birth_info, analysis_datetime=analysis_datetime
    )
    observed_models: set[str] = set()
    natal_model = natal_subject.calculation_basis.get("ephemeris_model")
    if isinstance(natal_model, str) and natal_model:
        observed_models.add(natal_model)
    token = _DECLINATION_MODELS_CTX.set(observed_models)
    try:
        natal_declinations = {
            body: float(point.declination)
            for body in DECLINATION_BODIES
            if (point := natal_subject.points.get(body)) is not None
            and point.declination is not None
        }
        if len(natal_declinations) < len(DECLINATION_BODIES):
            natal_declinations = _body_declinations(birth_info.utc_calendar)
        prog_obl = _true_obliquity_tt(ephemeris_time(progressed_utc).jd_tt)
        nat_obl = _true_obliquity_tt(natal_subject.tt.as_float())
        prog_declinations = _body_declinations(progressed_utc)
    finally:
        _DECLINATION_MODELS_CTX.reset(token)
    payload = build_jaynes_declination_payload(
        prog_declinations,
        natal_declinations,
        orb_limit=orb_limit,
        max_hits=max_hits,
        progressed_obliquity=prog_obl,
        natal_obliquity=nat_obl,
    )
    summary_model, sorted_models = summarize_observed_models(observed_models)
    if summary_model is not None:
        payload["ephemeris_model"] = summary_model
    if sorted_models:
        payload["ephemeris_models"] = sorted_models
    payload["calculation_basis"] = {
        **dict(natal_subject.calculation_basis),
        **({"ephemeris_model": summary_model} if summary_model is not None else {}),
        **({"ephemeris_models": sorted_models} if sorted_models else {}),
    }
    payload["progressed_datetime"] = progressed_utc.isoformat()
    payload["calculation_options"] = clock_options
    if window_start is not None or window_end is not None:
        par_events, par_events_total = scan_declination_parallel_events(
            birth_info,
            natal_declinations=natal_declinations,
            bodies=DECLINATION_BODIES,
            window_start=window_start,
            window_end=window_end,
            max_hits=max_hits,
        )
        payload["aspect_events"] = par_events
        payload["aspect_events_total_count"] = par_events_total
        if len(par_events) < par_events_total:
            payload["aspect_events_truncated"] = True
        payload["out_of_bounds_events"] = scan_declination_oob_ingresses(
            birth_info,
            bodies=DECLINATION_BODIES,
            window_start=window_start,
            window_end=window_end,
        )
        if window_start is not None:
            payload["window_start"] = window_start
        if window_end is not None:
            payload["window_end"] = window_end
    context = _analysis_context(
        label=label,
        birth_info=birth_info,
        sect=sect,
        house_system=house_system,
        zodiac_type=zodiac_type,
    )
    context["analysis_datetime"] = analysis_datetime.isoformat()
    context["age_years"] = round(age_years, 4)
    return _envelope(
        analysis_type="西占赤纬推运",
        context=context,
        natal_reference=natal_reference,
        payload=payload,
    )


def calculate_western_lifespan_technique(
    *,
    technique: str,
    house_system: str = "placidus",
    zodiac_type: str = "tropical",
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    window_start: str | None = None,
    window_end: str | None = None,
    division: str = "thirds",
    time_key: str = "ptolemy",
    start_planet: str = "sun",
    mode: str = "nearest",
    release_mode: str = "soul",
    arc_source: str = "moon",
    max_age_years: float | None = None,
    max_age_explicit: bool = False,
    orb_limit: float | None = None,
    max_hits: int | None = None,
    **birth_kwargs: object,
) -> dict[str, object]:
    """Dispatch a unified western_lifespan_technique call to the matching domain implementation."""
    explicit_max_age = max_age_explicit or (max_age_years is not None)
    if technique == "planetary_ages":
        return calculate_planetary_ages(
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            house_system=house_system,
            zodiac_type=zodiac_type,
            **birth_kwargs,
        )
    if technique == "triplicity_ruler_periods":
        return calculate_triplicity_rulers(
            max_age_years=75.0 if max_age_years is None else float(max_age_years),
            division=division,
            house_system=house_system,
            zodiac_type=zodiac_type,
            **birth_kwargs,
        )
    if technique == "lunar_phase_progressions":
        return calculate_lunation_phase(
            max_age_years=90.0 if max_age_years is None else float(max_age_years),
            house_system=house_system,
            zodiac_type=zodiac_type,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    if technique == "bounds_directions":
        return calculate_distributions(
            time_key=time_key,
            max_age_years=90.0 if max_age_years is None else float(max_age_years),
            max_age_explicit=explicit_max_age,
            house_system=house_system,
            zodiac_type=zodiac_type,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    if technique == "balbillus_periods":
        return calculate_balbillus(
            start_planet=start_planet,
            mode=mode,
            max_age_years=120.0 if max_age_years is None else float(max_age_years),
            max_age_explicit=explicit_max_age,
            house_system=house_system,
            zodiac_type=zodiac_type,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    if technique == "numeric_aspect_periods":
        return calculate_keypoints(
            release_mode=release_mode,
            max_age_years=120 if max_age_years is None else int(max_age_years),
            house_system=house_system,
            zodiac_type=zodiac_type,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    if technique == "planetary_periods_129_years":
        return calculate_yearsystem129(
            start_planet=start_planet,
            max_age_years=129.0 if max_age_years is None else float(max_age_years),
            max_age_explicit=explicit_max_age,
            house_system=house_system,
            zodiac_type=zodiac_type,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    if technique == "planetary_arc_directions":
        return calculate_planetary_arc(
            arc_source=arc_source,
            orb_limit=1.0 if orb_limit is None else float(orb_limit),
            max_hits=max_hits,
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            house_system=house_system,
            zodiac_type=zodiac_type,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    if technique == "persian_directions":
        return calculate_persian_directed(
            max_age_years=90.0 if max_age_years is None else float(max_age_years),
            max_age_explicit=explicit_max_age,
            max_hits=max_hits,
            house_system=house_system,
            zodiac_type=zodiac_type,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    if technique == "age_point":
        return calculate_age_point(
            max_age_years=72.0 if max_age_years is None else float(max_age_years),
            max_age_explicit=explicit_max_age,
            zodiac_type=zodiac_type,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    if technique == "sidereal_progressions":
        return calculate_vedicprog(
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            orb_limit=1.5 if orb_limit is None else float(orb_limit),
            max_hits=max_hits,
            house_system=house_system,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    if technique == "declination_progressions":
        return calculate_jaynesprog(
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            orb_limit=1.0 if orb_limit is None else float(orb_limit),
            max_hits=max_hits,
            house_system=house_system,
            zodiac_type=zodiac_type,
            window_start=window_start,
            window_end=window_end,
            **birth_kwargs,
        )
    raise ValueError(f"Unsupported western lifespan technique: {technique!r}")
