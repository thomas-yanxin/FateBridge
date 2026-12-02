"""Output contracts for Astrocartography (ACG), Local Space, Parans, and Relocated Charts."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from fatebridge.core.contracts.astro import ChartAngle, ChartHouse, ChartPerson
from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    AuditOutput,
    OpenJsonValue,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.midpoints import PhysicalEphemerisSource
from fatebridge.core.receipt_models import RunMetadata

AcgAngleName = Literal["mc", "ic", "asc", "dsc"]


class AcgCurvePoint(PartialOutput):
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class AcgLineSamples(PartialOutput):
    asc_curve: list[AcgCurvePoint] | None = None
    dsc_curve: list[AcgCurvePoint] | None = None


class PlanetaryAcgLines(PartialOutput):
    id: str | None = None
    ecliptic_longitude: float | None = Field(default=None, ge=0, lt=360)
    ecliptic_latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude_speed: float | None = None
    retrograde: bool | None = None
    sign: str | None = None
    degree_in_sign: float | None = Field(default=None, ge=0, lt=30)
    ra_deg: float | None = Field(default=None, ge=0, lt=360)
    dec_deg: float | None = Field(default=None, ge=-90, le=90)
    mc_longitude: float | None = Field(default=None, ge=-180, le=180)
    ic_longitude: float | None = Field(default=None, ge=-180, le=180)
    zodiacal_mc_longitude: float | None = Field(default=None, ge=-180, le=180)
    zodiacal_ic_longitude: float | None = Field(default=None, ge=-180, le=180)
    in_mundo_mc_shift_deg: float | None = Field(default=None, ge=-180, le=180)
    zenith_latitude: float | None = Field(default=None, ge=-90, le=90)
    nadir_latitude: float | None = Field(default=None, ge=-90, le=90)
    horizon_max_latitude: float | None = Field(default=None, ge=0, le=90)
    line_samples: AcgLineSamples | None = None


class AcgParan(PartialOutput):
    body_a: str | None = None
    angle_a: AcgAngleName | None = None
    body_b: str | None = None
    angle_b: AcgAngleName | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    crossing_type: Literal["meridian_horizon", "horizon_horizon"] | None = None


class SiteActiveParan(PartialOutput):
    body_a: str | None = None
    angle_a: AcgAngleName | None = None
    body_b: str | None = None
    angle_b: AcgAngleName | None = None
    paran_latitude: float | None = Field(default=None, ge=-90, le=90)
    crossing_longitude: float | None = Field(default=None, ge=-180, le=180)
    latitude_orb_deg: float | None = Field(default=None, ge=0, le=180)
    crossing_distance_km: float | None = Field(default=None, ge=0)
    crossing_type: Literal["meridian_horizon", "horizon_horizon"] | None = None


class SiteAngleAspectHit(PartialOutput):
    body: str | None = None
    angle: Literal["midheaven", "ascendant"] | None = None
    aspect: Literal["sextile", "square", "trine"] | None = None
    exact_angle_deg: float | None = None
    separation_deg: float | None = Field(default=None, ge=0, le=180)
    orb_deg: float | None = Field(default=None, ge=0, le=180)


class SiteLineHit(PartialOutput):
    body: str | None = None
    angle: AcgAngleName | None = None
    angular_orb_deg: float | None = Field(default=None, ge=0, le=180)
    distance_km: float | None = Field(default=None, ge=0)
    signed_lon_delta_deg: float | None = Field(default=None, ge=-180, le=180)


class BodyLineProximity(PartialOutput):
    body: str | None = None
    hour_angle_deg: float | None = Field(default=None, ge=-180, le=180)
    mc_orb_deg: float | None = Field(default=None, ge=0, le=180)
    mc_distance_km: float | None = Field(default=None, ge=0)
    mc_signed_lon_delta_deg: float | None = Field(default=None, ge=-180, le=180)
    ic_orb_deg: float | None = Field(default=None, ge=0, le=180)
    ic_distance_km: float | None = Field(default=None, ge=0)
    ic_signed_lon_delta_deg: float | None = Field(default=None, ge=-180, le=180)
    asc_orb_deg: float | None = Field(default=None, ge=0, le=180)
    asc_distance_km: float | None = Field(default=None, ge=0)
    asc_signed_lon_delta_deg: float | None = Field(default=None, ge=-180, le=180)
    dsc_orb_deg: float | None = Field(default=None, ge=0, le=180)
    dsc_distance_km: float | None = Field(default=None, ge=0)
    dsc_signed_lon_delta_deg: float | None = Field(default=None, ge=-180, le=180)
    zodiacal_mc_orb_deg: float | None = Field(default=None, ge=0, le=180)
    zodiacal_ic_orb_deg: float | None = Field(default=None, ge=0, le=180)
    zodiacal_asc_orb_deg: float | None = Field(default=None, ge=0, le=180)
    zodiacal_dsc_orb_deg: float | None = Field(default=None, ge=0, le=180)
    nearest_angle: AcgAngleName | None = None
    min_orb_deg: float | None = Field(default=None, ge=0, le=180)


class LocalSpaceDirection(PartialOutput):
    body: str | None = None
    azimuth_deg: float | None = Field(default=None, ge=0, lt=360)
    altitude_deg: float | None = Field(default=None, ge=-90, le=90)
    horizon_method: str | None = None


class AcgChartAngle(ChartAngle):
    status: str | None = None


class RelocatedAngles(PartialOutput):
    ascendant: AcgChartAngle | None = None
    descendant: AcgChartAngle | None = None
    midheaven: AcgChartAngle | None = None
    imum_coeli: AcgChartAngle | None = None
    angle_method: str | None = None
    house_system: str | None = None
    fallback_house_system: str | None = None


class RelocatedPlanetPlacement(PartialOutput):
    id: str | None = None
    longitude: float | None = Field(default=None, ge=0, lt=360)
    sign: str | None = None
    sign_zh: str | None = None
    degree_in_sign: float | None = Field(default=None, ge=0, lt=30)
    house: int | None = Field(default=None, ge=1, le=12)
    ecliptic_house_position: float | None = Field(default=None, ge=1, lt=13)


class RelocatedSiteEvaluation(PartialOutput):
    label: str | None = None
    query: str | None = None
    canonical_name: str | None = None
    source: Literal["birth_location", "target_place", "target_coordinate"] | None = None
    timezone: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    min_angular_orb_deg: float | None = Field(default=None, ge=0, le=180)
    min_distance_km: float | None = Field(default=None, ge=0)
    line_hits: list[SiteLineHit] | None = None
    active_parans: list[SiteActiveParan] | None = None
    angle_aspect_hits: list[SiteAngleAspectHit] | None = None
    body_line_proximities: list[BodyLineProximity] | None = None
    local_space: list[LocalSpaceDirection] | None = None
    relocated_angles: RelocatedAngles | None = None
    relocated_houses: list[ChartHouse] | None = None
    relocated_planets: list[RelocatedPlanetPlacement] | None = None


class MatchedCity(PartialOutput):
    id: str | None = None
    canonical_name: str | None = None
    full_name: str | None = None
    country: str | None = None
    continent: str | None = None
    timezone: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    population: int | None = None
    min_angular_orb_deg: float | None = Field(default=None, ge=0, le=180)
    min_distance_km: float | None = Field(default=None, ge=0)
    line_hits: list[SiteLineHit] | None = None
    active_parans: list[SiteActiveParan] | None = None
    local_space: list[LocalSpaceDirection] | None = None
    relocated_angles: RelocatedAngles | None = None


class AstrocartographyProfile(PartialOutput):
    chart_type: str | None = None
    zodiac: str | None = None
    zodiac_label_zh: str | None = None
    ayanamsha: float | None = None
    house_system: str | None = None
    house_system_label_zh: str | None = None
    node_mode: str | None = None
    high_latitude_fallback: str | None = None
    orb_degrees: float | None = Field(default=None, gt=0, le=10)
    paran_latitude_orb_deg: float | None = Field(default=None, gt=0, le=10)
    max_cities: int | None = Field(default=None, ge=1, le=100)
    country: str | None = None
    continent: str | None = None
    body_count: int | None = Field(default=None, ge=1)
    included_bodies: list[str] | None = None
    unavailable_bodies: list[str] | None = None
    gast_degrees: Annotated[float | None, AUDIT_FACT] = Field(
        default=None, ge=0, lt=360
    )
    true_obliquity_degrees: Annotated[float | None, AUDIT_FACT] = None
    engine_precision: str | None = None
    engine_backend: str | None = None
    ephemeris_model: str | None = None
    julian_day_tt: Annotated[float | None, AUDIT_FACT] = None
    julian_day_ut1: Annotated[float | None, AUDIT_FACT] = None


class AstrocartographyProvenance(AuditOutput):
    method_id: str | None = None
    coordinate_frame: str | None = None
    horizon_convention: str | None = None
    azimuth_convention: str | None = None
    earth_radius_km: float | None = None
    curve_latitude_step_deg: float | None = None
    curve_latitude_bounds_deg: list[float] | None = None
    engine_precision: str | None = None
    engine_backend: str | None = None
    ephemeris_model: str | None = None
    horizon_method: str | None = None
    angle_method: str | None = None
    time_scale: str | None = None
    julian_day_tt: float | None = None
    julian_day_ut1: float | None = None
    gast_degrees: float | None = None
    true_obliquity_degrees: float | None = None
    planetary_models: dict[str, str] | None = None
    physical_ephemeris_source: PhysicalEphemerisSource | None = None
    orbital_fallback: dict[str, OpenJsonValue] | None = None
    unavailable_bodies: list[str] | None = None


class AstrocartographyOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    person_info: Annotated[ChartPerson | None, FULL_FACT] = None
    chart_profile: Annotated[AstrocartographyProfile | None, FULL_FACT] = None
    planetary_lines: Annotated[list[PlanetaryAcgLines] | None, FULL_FACT] = None
    parans: Annotated[list[AcgParan] | None, FULL_FACT] = None
    birth_location: Annotated[RelocatedSiteEvaluation | None, FULL_FACT] = None
    target_locations: Annotated[list[RelocatedSiteEvaluation] | None, FULL_FACT] = None
    matched_cities: Annotated[list[MatchedCity] | None, FULL_FACT] = None
    total_matched_cities: Annotated[int | None, FULL_FACT] = None
    calculation_basis: AstrocartographyProvenance | None = AUDIT_FACT
