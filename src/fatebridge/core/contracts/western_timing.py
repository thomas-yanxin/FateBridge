"""Output contracts for Western predictive timing (returns, transits, directions, profection, time-lords)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from fatebridge.core.contracts.astro import (
    ChartHouse,
    _AspectOrb,
    _AspectPair,
    _HouseLabel,
    _NamedId,
    _SignPair,
    _StatusUnavailable,
)
from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    AuditOutput,
    OpenJsonValue,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.midpoints import _EquatorialCoords
from fatebridge.core.contracts.western import (
    AspectHit,
    NatalReference,
    ProgressionCalculationOptions,
    WesternCalculationBasis,
    WesternPoint,
    WesternTimingAnalysisContext,
    _AspectEventFields,
    _HouseSystemFields,
    _PlanetLabel,
    _SystemLabel,
    _WesternAnglesAspects,
    _WesternOutputEnvelope,
    _WindowedHouseSystem,
)
from fatebridge.core.contracts.western_events import (
    PlanetReturn,
    WesternEventAnalysisContext,
)
from fatebridge.core.receipt_models import RunMetadata


class _TimingOutputEnvelope(_WesternOutputEnvelope):
    analysis_context: WesternTimingAnalysisContext | None = None


class _TimingCalcOutputEnvelope(_TimingOutputEnvelope):
    calculation_basis: WesternCalculationBasis | None = None


class _TimingFullContextEnvelope(_WesternOutputEnvelope):
    analysis_context: Annotated[WesternTimingAnalysisContext | None, FULL_FACT] = None


class _ProfectionCoreFields(PartialOutput):
    age_years: int | None = None
    year_start: str | None = None
    year_end: str | None = None
    activated_house: int | None = None
    activated_sign: str | None = None
    activated_sign_label: str | None = None
    lord: str | None = None
    lord_label: str | None = None


class _ProfectionExtendedFields(_ProfectionCoreFields):
    monthly_house: int | None = None
    monthly_sign: str | None = None
    monthly_sign_label: str | None = None
    profections: list[AnnualProfectionEntry] | None = None


class _ReturnCoreFields(_WesternAnglesAspects, _HouseSystemFields):
    return_datetime: str | None = None
    return_datetime_utc: str | None = None
    planets: dict[str, WesternPoint] | None = None
    houses: list[ChartHouse] | None = None
    ascendant_natal_house: int | None = None
    ascendant_natal_house_label: str | None = None
    aspects_truncated: bool | None = None
    solver: ReturnSolver | None = None


class _SolarReturnExtra(PartialOutput):
    muntha: ReturnMuntha | None = None
    lord_of_year: str | None = None
    lord_of_year_label: str | None = None


class _FirdariaCore(PartialOutput):
    sect: str | None = None
    sect_label: str | None = None
    current_major: FirdariaMajor | None = None
    current_sub: FirdariaPeriod | None = None


class _DecennialsCore(PartialOutput):
    base_order: list[str] | None = None
    resolved_start_planet: str | None = None
    resolved_start_planet_label: str | None = None
    current_level_1: DecennialPeriod | None = None
    current_level_2: DecennialPeriod | None = None
    current_level_3: DecennialPeriod | None = None


class _ReleasingCore(_StatusUnavailable):
    ascendant_resolved: bool | None = None
    spirit: ReleasingTrack | None = None
    fortune: ReleasingTrack | None = None
    eros: ReleasingTrack | None = None


class ReturnSolver(AuditOutput):
    method_id: str | None = None
    julian_day_tt: float | None = None
    target_longitude: float | None = None
    solved_longitude: float | None = None
    residual_arcseconds: float | None = None
    event_not_after_analysis: bool | None = None


class Location(PartialOutput):
    longitude: float | None = None
    latitude: float | None = None
    timezone: str | None = None


class CoordinateEntry(PartialOutput):
    key: str | None = None
    label: str | None = None
    coordinate_degrees: float | None = None
    coordinate_system: str | None = None
    coordinate_label: str | None = None
    arc_applied_degrees: float | None = None


class CoordinateContext(PartialOutput):
    promissor_natal: CoordinateEntry | None = None
    promissor_current: CoordinateEntry | None = None
    significator_natal: CoordinateEntry | None = None
    aspect_target: CoordinateEntry | None = None
    current_orb_degrees: float | None = None


class _DirectionModeFields(PartialOutput):
    direction_mode: str | None = None
    direction_mode_label: str | None = None
    pd_direction_mode: str | None = None
    coordinate_system: str | None = None
    coordinate_label: str | None = None


class _ProgressionYearFields(PartialOutput):
    analysis_datetime: str | None = None
    location: Location | None = None
    annual_profection: ProfectionChart | None = None
    monthly_profections: list[MonthlyProfection] | None = None
    year_start: str | None = None
    year_end: str | None = None


class PrimaryDirectionHit(_DirectionModeFields):
    promissor: str | None = None
    promissor_label: str | None = None
    significator: str | None = None
    significator_label: str | None = None
    aspect: str | None = None
    aspect_label: str | None = None
    aspect_degree: float | None = None
    aspect_variant_degrees: float | None = None
    arc_degrees: float | None = None
    arc_applied_degrees: float | None = None
    event_age_years: float | None = None
    event_datetime: str | None = None
    relative_years_from_current: float | None = None
    relative_arc_from_current: float | None = None
    distance_from_current_years: float | None = None
    timing_phase: str | None = None
    timing_phase_label: str | None = None
    coordinate_context: CoordinateContext | None = None


class BoundsEntry(WesternPoint):
    bound_lord: str | None = None
    bound_lord_label: str | None = None
    segment_start_degree: float | None = None
    segment_end_degree: float | None = None


class BoundsOverlay(_SystemLabel):
    enabled: bool | None = None
    points: dict[str, BoundsEntry] | None = None
    lots: dict[str, BoundsEntry] | None = None


class SignChange(_NamedId):
    from_sign: str | None = None
    from_sign_label: str | None = None
    to_sign: str | None = None
    to_sign_label: str | None = None


class CoordinateDiagnostic(_EquatorialCoords):
    projection: str | None = None
    projection_label: str | None = None
    hour_angle_degrees: float | None = None
    semiarc_degrees: float | None = None
    nocturnal_semiarc_degrees: float | None = None
    quadrant: str | None = None
    quadrant_label: str | None = None
    mundane_position_degrees: float | None = None
    circumpolar: bool | None = None


class PrimaryDirections(_DirectionModeFields, _WindowedHouseSystem):
    significators: list[str] | None = None
    method: str | None = None
    canonical_method: str | None = None
    method_label: str | None = None
    time_key: str | None = None
    time_key_label: str | None = None
    time_key_rate: float | None = None
    pd_type: Literal["direct", "converse"] | None = None
    coordinate_backend: str | None = None
    coordinate_precision: str | None = None
    coordinate_diagnostics: dict[str, CoordinateDiagnostic] | None = None
    coordinate_points: dict[str, CoordinateEntry] | None = None
    coordinate_lots: dict[str, CoordinateEntry] | None = None
    current_coordinate_points: dict[str, CoordinateEntry] | None = None
    current_coordinate_lots: dict[str, CoordinateEntry] | None = None
    natal_coordinate_points: dict[str, CoordinateEntry] | None = None
    natal_coordinate_lots: dict[str, CoordinateEntry] | None = None
    directed_coordinate_points: dict[str, CoordinateEntry] | None = None
    directed_coordinate_lots: dict[str, CoordinateEntry] | None = None
    current_age_years: float | None = None
    current_arc_degrees: float | None = None
    current_arc_absolute_degrees: float | None = None
    aspect_angles: list[int] | None = None
    promissors: list[str] | None = None
    timeline: list[PrimaryDirectionHit] | None = None
    total_timeline_count: int | None = None
    current_window: list[PrimaryDirectionHit] | None = None
    current_window_total_count: int | None = None
    exact_window: list[PrimaryDirectionHit] | None = None
    exact_window_total_count: int | None = None
    past_window: list[PrimaryDirectionHit] | None = None
    past_window_total_count: int | None = None
    future_window: list[PrimaryDirectionHit] | None = None
    future_window_total_count: int | None = None
    aspects: list[PrimaryDirectionHit] | None = None
    aspects_total_count: int | None = None
    aspects_truncated: bool | None = None
    exact_aspects: list[PrimaryDirectionHit] | None = None
    exact_aspects_total_count: int | None = None
    exact_aspects_truncated: bool | None = None
    coordinate_hits: list[PrimaryDirectionHit] | None = None
    approximation: str | None = None
    approximation_label: str | None = None
    analysis_datetime: str | None = None
    bounds_overlay: BoundsOverlay | None = None
    directed_points: dict[str, WesternPoint] | None = None
    directed_lots: dict[str, WesternPoint] | None = None
    directed_houses: list[ChartHouse] | None = None
    directed_ascendant: WesternPoint | None = None
    directed_midheaven: WesternPoint | None = None
    sign_changes: list[SignChange] | None = None
    skipped_circumpolar_count: int | None = None
    asc_sign: str | None = None


class ProfectionCalculationOptions(PartialOutput):
    annual_basis: str | None = None
    monthly_basis: str | None = None
    anniversary_clock_policy: str | None = None
    timezone: str | None = None


class AnnualProfectionEntry(_ProfectionCoreFields):
    pass


class ProfectionChart(_ProfectionExtendedFields, _WindowedHouseSystem):
    calculation_options: ProfectionCalculationOptions | None = None


class MonthlyProfection(_SignPair, _HouseLabel):
    month_index: int | None = None
    start: str | None = None
    end: str | None = None
    active: bool | None = None
    lord: str | None = None
    lord_label: str | None = None


class HouseEmphasis(_HouseLabel):
    count: int | None = None


class SolarArcCalculationOptions(PartialOutput):
    arc_method: str | None = None
    angle_method: str | None = None
    progression: ProgressionCalculationOptions | None = None


class TransitIngress(PartialOutput):
    kind: str | None = None
    id: str | None = None
    from_sign: str | None = None
    to_sign: str | None = None
    from_house: int | None = None
    to_house: int | None = None
    at: str | None = None
    retrograde: bool | None = None


class TransitAspectEvent(_AspectPair, _AspectOrb):
    is_exact: bool | None = None
    retrograde: bool | None = None
    applying: bool | None = None
    peak_at: str | None = None
    peak_at_earliest: str | None = None
    peak_at_latest: str | None = None
    entry_at: str | None = None
    entry_at_earliest: str | None = None
    entry_at_latest: str | None = None
    exit_at: str | None = None
    exit_at_earliest: str | None = None
    exit_at_latest: str | None = None


class ReturnMuntha(_SignPair):
    profected_age: int | None = None
    natal_house: int | None = None
    return_house: int | None = None
    lord: str | None = None
    lord_label: str | None = None


class ReturnWindowEntry(_ReturnCoreFields):
    pass


class SolarReturnWindowEntry(ReturnWindowEntry, _SolarReturnExtra):
    pass


class _ReturnChartCommon(_ReturnCoreFields, _WindowedHouseSystem):
    calculation_basis: WesternCalculationBasis | None = None
    returns_total_count: int | None = None
    returns_truncated: bool | None = None


class ReturnChart(_ReturnChartCommon):
    returns_in_window: list[ReturnWindowEntry] | None = None


class SolarReturnChart(_ReturnChartCommon, _SolarReturnExtra):
    returns_in_window: list[SolarReturnWindowEntry] | None = None


class TransitChart(_WesternAnglesAspects, _WindowedHouseSystem):
    calculation_basis: WesternCalculationBasis | None = None
    analysis_datetime: str | None = None
    location: Location | None = None
    orb_limit: float | None = None
    exact_orb_limit: float | None = None
    natal_reference: NatalReference | None = None
    transit_reference: dict[str, WesternPoint] | None = None
    house_emphasis: list[HouseEmphasis] | None = None
    aspects_truncated: bool | None = None
    exact_aspects: list[AspectHit] | None = None
    exact_aspects_total_count: int | None = None
    scanned_bodies: list[str] | None = None
    ingresses: list[TransitIngress] | None = None
    ingresses_total_count: int | None = None
    aspect_events: list[TransitAspectEvent] | None = None
    aspect_events_total_count: int | None = None
    aspect_events_truncated: bool | None = None
    grazing_events: list[TransitAspectEvent] | None = None


class SolarArcChart(_WesternAnglesAspects, _AspectEventFields, _WindowedHouseSystem):
    calculation_basis: WesternCalculationBasis | None = None
    solar_ephemeris_models: list[str] | None = AUDIT_FACT
    calculation_options: SolarArcCalculationOptions | None = None
    arc_degrees: float | None = None


class ChartForYear(_WesternAnglesAspects, _ProgressionYearFields, _WindowedHouseSystem):
    pass


class SecondaryProgressionChart(_WesternAnglesAspects):
    calculation_basis: WesternCalculationBasis | None = None
    calculation_options: ProgressionCalculationOptions | None = None
    progressed_datetime: str | None = None
    positions: dict[str, WesternPoint] | None = None
    houses: list[ChartHouse] | None = None
    aspects_truncated: bool | None = None


class FirdariaPeriod(_PlanetLabel):
    start: str | None = None
    end: str | None = None
    start_display: str | None = None
    end_display: str | None = None


class FirdariaMajor(FirdariaPeriod):
    years: float | None = None
    subperiods: list[FirdariaPeriod] | None = None
    nominal_start_age: int | None = None
    nominal_end_age: int | None = None


class FirdariaCalculationOptions(PartialOutput):
    night_order: str | None = None
    year_basis: str | None = None
    subperiod_basis: str | None = None
    timezone: str | None = None


class Firdaria(_FirdariaCore, _WindowedHouseSystem):
    timeline: list[FirdariaMajor] | None = None
    calculation_options: FirdariaCalculationOptions | None = None


class DecennialExactOffset(PartialOutput):
    numerator: int | None = None
    denominator: int | None = Field(default=None, gt=0)


class DecennialCalculationOptions(PartialOutput):
    start_mode: str | None = None
    order_type: str | None = None
    day_method: str | None = None
    calendar_type: str | None = None
    time_basis: str | None = None
    timestamp_rounding: str | None = None
    offset_minutes_rounding: str | None = None
    timezone: str | None = None


class DecennialPeriod(_PlanetLabel):
    key: str | None = None
    level: int | None = None
    date: str | None = None
    nominal: str | None = None
    start: str | None = None
    end: str | None = None
    active: bool | None = None
    start_offset_minutes: int | None = None
    end_offset_minutes: int | None = None
    start_offset_exact_minutes: DecennialExactOffset | None = None
    end_offset_exact_minutes: DecennialExactOffset | None = None
    sublevel: list[DecennialPeriod] | None = None


class Decennials(_DecennialsCore, _WindowedHouseSystem):
    timeline: list[DecennialPeriod] | None = None
    calculation_options: DecennialCalculationOptions | None = None


class ReleasingPeriod(_SignPair):
    ruler: str | None = None
    ruler_label: str | None = None
    level: int | None = None
    duration_value: float | None = Field(
        default=None,
        description="Nominal full-sign duration before parent truncation, in duration_unit: 360-day years at L1, 30-day months at L2, calendar days at L3. Actual interval is start/end.",
    )
    duration_unit: str | None = None
    duration_unit_label: str | None = None
    start: str | None = None
    end: str | None = None
    is_loosening_of_bond: bool | None = None
    is_post_loosening_of_bond: bool | None = None
    is_culmination: bool | None = None
    parent_sign: str | None = None
    parent_sign_label: str | None = None
    is_active: bool | None = None
    phase: str | None = None
    phase_label: str | None = None
    relative_sign_index: int | None = None
    is_peak_period: bool | None = None


class SignLabel(_SignPair):
    pass


class ReleasingTrack(_StatusUnavailable):
    ascendant_resolved: bool | None = None
    base_point: str | None = None
    base_point_label: str | None = None
    release_start_sign: str | None = None
    release_start_sign_label: str | None = None
    start_sign_adjusted: bool | None = None
    angular_reference_sign: str | None = None
    lot: WesternPoint | None = None
    peak_signs: list[SignLabel] | None = None
    current_level_1: ReleasingPeriod | None = None
    current_level_2: ReleasingPeriod | None = None
    current_level_3: ReleasingPeriod | None = None
    current_level_4: ReleasingPeriod | None = None
    level_1_timeline: list[ReleasingPeriod] | None = None
    level_2_timeline: list[ReleasingPeriod] | None = None
    level_3_timeline: list[ReleasingPeriod] | None = None
    level_4_timeline: list[ReleasingPeriod] | None = None


class ReleasingCalculationBasis(AuditOutput):
    method_id: str | None = None
    source_authors: list[str] | None = None
    source_title: str | None = None
    source_date: str | None = None
    source_url: str | None = None
    year_basis: str | None = None
    year_days: float | None = None
    interval_time_basis: str | None = None
    angular_reference_point: str | None = None
    angular_reference_sign: str | None = None
    spirit_same_sign_rule: str | None = None
    published_levels: list[int] | None = None
    status: str | None = None


class ZodiacalReleasing(_ReleasingCore, _WindowedHouseSystem):
    calculation_basis: ReleasingCalculationBasis | WesternCalculationBasis | None = None


class Returns(PartialOutput):
    solar_return: SolarReturnChart | None = None
    lunar_return: ReturnChart | None = None


class Directions(PartialOutput):
    given_year: ChartForYear | None = None
    primary_directions: PrimaryDirections | None = None
    primary_direction_chart: PrimaryDirections | None = None
    secondary_progression: SecondaryProgressionChart | None = None
    tertiary_progression: TertiaryProgressionChart | None = None
    solar_arc: SolarArcChart | None = None


class TimeLords(PartialOutput):
    annual_profection: ProfectionChart | None = None
    monthly_profections: list[MonthlyProfection] | None = None
    firdaria: Firdaria | None = None
    decennials: Decennials | None = None
    zodiacal_releasing: ZodiacalReleasing | None = None


class Transits(PartialOutput):
    current_transit: TransitChart | None = None


class WesternTimingOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    calculation_basis: WesternCalculationBasis | None = None
    analysis_context: Annotated[WesternTimingAnalysisContext | None, FULL_FACT] = None
    analysis_type: str | None = None
    directions: Directions | None = None
    natal_reference: Annotated[NatalReference | None, FULL_FACT] = None
    returns: Returns | None = None
    time_lords: TimeLords | None = None
    transits: Transits | None = None


class SolarReturnOutput(SolarReturnChart, _TimingFullContextEnvelope):
    planets: Annotated[dict[str, WesternPoint] | None, FULL_FACT] = None
    return_datetime: Annotated[str | None, FULL_FACT] = None


class LunarReturnOutput(ReturnChart, _TimingFullContextEnvelope):
    planets: Annotated[dict[str, WesternPoint] | None, FULL_FACT] = None
    return_datetime: Annotated[str | None, FULL_FACT] = None


class TransitBirthTimeCoverage(PartialOutput):
    mode: Literal["birth_time_unknown", "birth_time_window"] | None = None
    window: list[str] | None = None
    sample_count: int | None = None
    sampling_method: Literal["birth_window_endpoints"] | None = Field(
        default=None,
        description="Matches agree across the evaluated birth-time endpoints. Reported ranges span those samples only.",
    )
    sampled_birth_datetimes: list[str] | None = None
    omitted: list[str] | None = None


class TransitChartOutput(TransitChart, _TimingFullContextEnvelope):
    status: Literal["complete", "partial"] | None = None
    birth_time_window: dict[str, OpenJsonValue] | None = None
    coverage: TransitBirthTimeCoverage | None = None
    unavailable_fields: list[str] | None = None


class SolarArcOutput(SolarArcChart, _TimingOutputEnvelope):
    arc_degrees: Annotated[float | None, FULL_FACT] = None


class ChartForYearOutput(ChartForYear, _TimingCalcOutputEnvelope):
    annual_profection: Annotated[ProfectionChart | None, FULL_FACT] = None


class SecondaryProgressionOutput(SecondaryProgressionChart, _TimingOutputEnvelope):
    pass


class TertiaryProgressionChart(SecondaryProgressionChart):
    pass


class TertiaryProgressionOutput(TertiaryProgressionChart, _TimingOutputEnvelope):
    pass


class ProfectionOutput(ProfectionChart, _TimingCalcOutputEnvelope):
    activated_house: Annotated[int | None, FULL_FACT] = None


class PrimaryDirectionsOutput(PrimaryDirections, _TimingCalcOutputEnvelope):
    current_arc_degrees: Annotated[float | None, FULL_FACT] = None
    current_window: Annotated[list[PrimaryDirectionHit] | None, FULL_FACT] = None


class PrimaryDirectionsChartOutput(PrimaryDirections, _TimingCalcOutputEnvelope):
    current_arc_degrees: Annotated[float | None, FULL_FACT] = None
    directed_points: Annotated[dict[str, WesternPoint] | None, FULL_FACT] = None


class ZodiacalReleasingOutput(ZodiacalReleasing, _TimingFullContextEnvelope):
    pass


class FirdariaOutput(Firdaria, _TimingCalcOutputEnvelope):
    current_major: Annotated[FirdariaMajor | None, FULL_FACT] = None
    sect: Annotated[str | None, FULL_FACT] = None


class DecennialsOutput(Decennials, _TimingCalcOutputEnvelope):
    current_level_1: Annotated[DecennialPeriod | None, FULL_FACT] = None
    resolved_start_planet: Annotated[str | None, FULL_FACT] = None


class WesternReturnOutput(
    _ReturnChartCommon, _SolarReturnExtra, _SystemLabel, _WesternOutputEnvelope
):
    """Unified output contract for solar, lunar, and planetary returns."""

    analysis_context: Annotated[
        WesternTimingAnalysisContext | WesternEventAnalysisContext | None,
        FULL_FACT,
    ] = None
    ephemeris_model: str | None = AUDIT_FACT
    reference_datetime: str | None = None
    returns: list[PlanetReturn] | None = None
    returns_in_window: list[SolarReturnWindowEntry | ReturnWindowEntry] | None = None


class HellenisticTimingOutput(
    _ProfectionExtendedFields,
    _FirdariaCore,
    _DecennialsCore,
    _ReleasingCore,
    _WindowedHouseSystem,
    _TimingFullContextEnvelope,
):
    """Unified output contract for profection, zodiacal_releasing, firdaria, and decennials."""

    calculation_basis: ReleasingCalculationBasis | WesternCalculationBasis | None = None
    calculation_options: (
        ProfectionCalculationOptions
        | FirdariaCalculationOptions
        | DecennialCalculationOptions
        | None
    ) = None
    timeline: list[FirdariaMajor | DecennialPeriod] | None = None


class PrimaryDirectionsUnifiedOutput(PrimaryDirections, _TimingCalcOutputEnvelope):
    """Unified output contract for primary directions table and chart modes."""

    analysis_context: Annotated[WesternTimingAnalysisContext | None, FULL_FACT] = None
    current_arc_degrees: Annotated[float | None, FULL_FACT] = None


class WesternProgressionOutput(
    _WesternAnglesAspects,
    _AspectEventFields,
    _ProgressionYearFields,
    _WindowedHouseSystem,
    _TimingFullContextEnvelope,
):
    """Unified output contract for the three progression modes."""

    calculation_basis: WesternCalculationBasis | None = None
    solar_ephemeris_models: list[str] | None = AUDIT_FACT
    calculation_options: (
        SolarArcCalculationOptions | ProgressionCalculationOptions | None
    ) = None
    progressed_datetime: str | None = None
    arc_degrees: float | None = None
    houses: list[ChartHouse] | None = None
