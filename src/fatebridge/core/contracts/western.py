"""Shared output contract base models for Western timing, event, and lifespan astrology."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from fatebridge.core.contracts.astro import (
    EphemerisReferencePoints,
    HouseAxisConvention,
    HousePositionProjection,
    LongitudeMotionPolicy,
)
from fatebridge.core.contracts.base import (
    FULL_FACT,
    AuditOutput,
    OpenJsonValue,
    PartialOutput,
)
from fatebridge.core.contracts.common import (
    AnalysisContext,
    UTCDefinitionEvidence,
    WesternUTCRepresentation,
)
from fatebridge.core.contracts.midpoints import (
    ApparentPositionPolicy,
    EarthRotationPolicy,
    PhysicalEphemerisSource,
)


class WesternPoint(PartialOutput):
    id: str | None = None
    label_zh: str | None = None
    degree_in_sign: float | None = Field(default=None, ge=0, lt=30)
    longitude: float | None = Field(default=None, ge=0, lt=360)
    sign: str | None = None
    sign_zh: str | None = None
    house: int | None = None
    house_label: str | None = None
    retrograde: bool | None = None
    natal_absolute_degree: float | None = None
    lot: str | None = None
    lot_label: str | None = None
    angularity: str | None = None
    angularity_label: str | None = None


class WesternCalculationBasis(AuditOutput):
    utc_definition: UTCDefinitionEvidence | None = None
    angle_definition: dict[str, OpenJsonValue] | None = None
    utc_representation: WesternUTCRepresentation | None = None
    apparent_position_policy: ApparentPositionPolicy | None = None
    ephemeris_reference_points: EphemerisReferencePoints | None = None
    longitude_motion: LongitudeMotionPolicy | None = None
    physical_ephemeris_source: PhysicalEphemerisSource | None = None
    house_axis_convention: HouseAxisConvention | None = None
    earth_rotation: EarthRotationPolicy | None = None
    house_position_projection: HousePositionProjection | None = None
    engine_backend: str | None = None
    engine_precision: str | None = None
    ephemeris_model: str | None = None
    ephemeris_models: list[str] | None = None
    calendar: str | None = None
    time_scale: str | None = None
    julian_day_tt: float | None = None
    julian_day_ut1: float | None = None
    future_leap_seconds_assumed_unchanged: bool | None = None
    horizon_method: str | None = None
    ayanamsa_model: str | None = None
    ayanamsa_degrees: float | None = None
    ephemeris_source_identity: dict[str, OpenJsonValue] | None = None
    requested_house_system: str | None = None
    effective_house_system: str | None = None
    high_latitude_fallback_applied: bool | None = None


class WesternTimingAnalysisContext(AnalysisContext):
    name: str | None = None
    birth_datetime: str | None = None
    birth_place: str | None = None
    analysis_location: str | dict[str, OpenJsonValue] | None = None
    age_years: float | None = None
    house_system: str | None = None
    house_system_code: str | int | None = None
    house_system_label_zh: str | None = None
    natal_house_system: str | None = None
    requested_house_system: str | None = None
    high_latitude_fallback_applied: bool | None = None
    zodiac_type: str | None = None
    orb_profile: str | None = None


class WesternLifespanAnalysisContext(PartialOutput):
    tool: str | None = None
    engine: str | None = None
    birth_datetime: str | None = None
    analysis_datetime: str | None = None
    age_years: float | None = None
    timezone: str | None = None
    house_system: str | None = None
    house_system_code: str | int | None = None
    house_system_label_zh: str | None = None
    zodiac_type: str | None = None
    sect: str | None = None
    sect_label: str | None = None
    max_age_years: float | None = None
    ayanamsa: str | None = None


class WesternEventAnalysisContext(PartialOutput):
    tool: str | None = None
    engine: str | None = None
    analysis_year: int | None = None
    analysis_datetime: str | None = None
    birth_datetime: str | None = None
    reference_datetime: str | None = None
    timezone: str | None = None
    chart_timezone: str | None = None
    location: str | dict[str, OpenJsonValue] | None = None
    house_system: str | None = None
    house_system_code: str | int | None = None
    house_system_label_zh: str | None = None
    zodiac_type: str | None = None
    orb_profile: str | None = None
    input_calendar: str | None = None
    input_clock_basis: str | None = None
    input_date: str | dict[str, OpenJsonValue] | None = None
    input_hour_origin: str | None = None
    ut1_source: str | None = None
    category: str | None = None
    category_label: str | None = None
    radicality_context: dict[str, OpenJsonValue] | None = None
    topic_id: str | None = None
    topic_label: str | None = None
    ingress_term: str | None = None
    ingress_term_label: str | None = None
    ingress_longitude: float | None = None
    ingress_datetime_utc: str | None = None
    ingress_datetime_local: str | None = None


class NatalReference(PartialOutput):
    calculation_basis: WesternCalculationBasis | None = None
    ascendant: WesternPoint | None = None
    midheaven: WesternPoint | None = None
    sun: WesternPoint | None = None
    moon: WesternPoint | None = None
    mercury: WesternPoint | None = None
    venus: WesternPoint | None = None
    mars: WesternPoint | None = None
    jupiter: WesternPoint | None = None
    saturn: WesternPoint | None = None
    uranus: WesternPoint | None = None
    neptune: WesternPoint | None = None
    pluto: WesternPoint | None = None
    sect: Literal["day", "night"] | None = None
    sect_label: str | None = None
    lots: dict[str, WesternPoint] | None = None


class AspectHit(PartialOutput):
    source: str | None = None
    source_label: str | None = None
    target: str | None = None
    target_label: str | None = None
    aspect: str | None = None
    aspect_label: str | None = None
    orb: float | None = None
    applying: bool | None = None


class SystemOutput(PartialOutput):
    calculation_basis: WesternCalculationBasis | None = None
    system: str | None = None
    system_label: str | None = None


class ProgressionClockOptions(PartialOutput):
    method: str | None = None
    year_basis: str | None = None
    year_key_numerator: int | None = None
    year_key_denominator: int | None = Field(default=None, gt=0)
    month_basis: str | None = None
    month_key_numerator: int | None = None
    month_key_denominator: int | None = Field(default=None, gt=0)
    time_basis: str | None = None
    timestamp_rounding: str | None = None


class ProgressionCalculationOptions(ProgressionClockOptions):
    house_method: str | None = None


class SolarArcEvent(PartialOutput):
    source: str | None = None
    source_label: str | None = None
    target: str | None = None
    target_label: str | None = None
    aspect: str | None = None
    aspect_label: str | None = None
    orb: float | None = None
    arc_degrees: float | None = None
    peak_at: str | None = None
