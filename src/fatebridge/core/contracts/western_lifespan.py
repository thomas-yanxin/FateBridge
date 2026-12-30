"""Output contracts for Western lifespan techniques (harmonic, ages, lunation, bounds, progressions)."""

from __future__ import annotations

from typing import Annotated

from fatebridge.core.contracts.astro import (
    Chart,
    ChartAspect,
    ChartProfile,
    Hellenistic,
    Midpoint,
    MidpointAspect,
    PlanetsField,
    ThirteenSector,
    _AspectOrb,
    _ChartCoreFields,
    _HouseLabel,
    _LonId,
    _NamedId,
    _SignPair,
    _WindowRange,
)
from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.common import CivilPointEvidence
from fatebridge.core.contracts.midpoints import (
    MidpointAnalysis,
    PhysicalEphemerisSource,
    SectorProfile,
    SpecialtyTimeSensitivity,
)
from fatebridge.core.contracts.western import (
    AspectHit,
    ProgressionCalculationOptions,
    ProgressionClockOptions,
    SolarArcEvent,
    SystemOutput,
    WesternCalculationBasis,
    WesternLifespanAnalysisContext,
    WesternPoint,
    _AspectEventFields,
    _PlanetLabel,
    _WesternOutputEnvelope,
)
from fatebridge.core.receipt_models import Object


class _LifespanOutputEnvelope(_WesternOutputEnvelope):
    analysis_context: WesternLifespanAnalysisContext | None = None


class _HarmonicFields(PartialOutput):
    orb_limit: float | None = None
    method: str | None = None
    method_label: str | None = None
    aspects_total_count: int | None = None


class _PlanetaryAgesFields(PartialOutput):
    active_planet: str | None = None
    active_planet_label: str | None = None
    current_age_years: float | None = None


class _LunationPhaseFields(_WindowRange):
    method_id: str | None = None
    age_basis: str | None = None
    physical_ephemeris_source: PhysicalEphemerisSource | None = None
    solver: LunationPhaseSolver | None = None
    max_age_years: float | None = None
    natal_elongation_degree: float | None = None
    natal_phase_label: str | None = None
    phase_ingresses: list[PhaseIngress] | None = None
    phase_ingress_count: int | None = None


class _DistributionsFields(_WindowRange):
    ascendant_absolute_degree: float | None = None
    direction_model: str | None = None
    direction_model_label: str | None = None
    max_age_years: float | None = None
    time_key: str | None = None


class _BalbillusFields(_WindowRange):
    max_age_years: float | None = None
    mode: str | None = None
    mode_label: str | None = None
    start_planet: str | None = None
    start_planet_label: str | None = None
    reduction_model: Object | None = None
    zodiacal_order: list[str] | None = None


class _Year129Fields(_WindowRange):
    max_age_years: float | None = None
    sequence_model: str | None = None
    sequence_model_label: str | None = None
    start_planet: str | None = None
    start_planet_label: str | None = None
    zodiacal_order: list[str] | None = None
    total_cycle_years: int | None = None


class _KeypointsFields(_WindowRange):
    release_mode: str | None = None
    release_mode_label: str | None = None
    release_sign_index: int | None = None
    activations: list[KeypointActivation] | None = None
    activation_count: int | None = None
    activations_total_count: int | None = None


class _PersianFields(_WindowRange):
    aspect_count: int | None = None
    aspects_total_count: int | None = None
    aspects_truncated: bool | None = None
    max_age_years: float | None = None
    promissors: list[str] | None = None
    target_bodies: list[str] | None = None


class _AgePointFields(_WindowRange):
    cycle_years: float | None = None
    max_age_years: float | None = None
    years_per_house: float | None = None
    points: list[AgePointPosition] | None = None
    point_count: int | None = None
    aspect_count: int | None = None
    low_points: list[AgePointLowPoint] | None = None


class _DeclinationFields(_WindowRange):
    ephemeris_model: str | None = AUDIT_FACT
    ephemeris_models: list[str] | None = AUDIT_FACT
    progressed_datetime: str | None = None
    out_of_bounds: DeclinationOutOfBounds | None = None
    out_of_bounds_events: list[OutOfBoundsEvent] | None = None
    body_declinations: dict[str, Object] | None = None
    parallels: list[DeclinationParallel] | None = None
    parallels_total_count: int | None = None
    parallels_truncated: bool | None = None
    aspect_events_total_count: int | None = None
    aspect_events_truncated: bool | None = None


class _TriplicityFields(PartialOutput):
    division: str | None = None
    element: str | None = None
    element_label: str | None = None
    max_age_years: float | None = None
    sect: str | None = None
    sect_label: str | None = None
    sect_light: str | None = None
    sect_light_label: str | None = None
    sect_light_sign: str | None = None
    sect_light_sign_label: str | None = None


class HarmonicConjunction(PartialOutput):
    points: list[str] | None = None
    points_label: list[str] | None = None
    separation_degree: float | None = None
    orb: float | None = None


class HarmonicAspect(_AspectOrb):
    points: list[str] | None = None
    points_label: list[str] | None = None
    aspect_label: str | None = None
    aspect_degree: float | None = None
    separation_degree: float | None = None


class HarmonicChart(_HarmonicFields):
    harmonic: Annotated[int | None, FULL_FACT] = None
    positions: Annotated[dict[str, WesternPoint] | None, FULL_FACT] = None
    resonant_conjunctions: Annotated[list[HarmonicConjunction] | None, FULL_FACT] = None
    aspects: list[HarmonicAspect] | None = None


class _AgePointCoords(_SignPair):
    age: float | None = None
    date: str | None = None
    longitude: float | None = None
    degree_in_sign: float | None = None
    house: int | None = None


class AgeBand(_PlanetLabel):
    start_age: float | None = None
    end_age: float | None = None
    duration_years: float | None = None
    active: bool | None = None
    natal_condition: WesternPoint | None = None


class PlanetaryAges(SystemOutput, _PlanetaryAgesFields):
    bands: Annotated[list[AgeBand] | None, FULL_FACT] = None


class PhaseIngress(PartialOutput):
    phase: str | None = None
    phase_label: str | None = None
    elongation_degree: float | None = None
    ingress_age_years: float | None = None
    event_date: str | None = None
    progressed_julian_day_tt: float | None = None
    progressed_utc_point: CivilPointEvidence | None = None
    progressed_datetime_utc: str | None = None
    source_root_bracket_tt: list[float] | None = None
    residual_degrees: float | None = None


class LunationPhaseSolver(PartialOutput):
    method: str | None = None
    step_days: float | None = None
    max_bisection_iterations: int | None = None
    window_tt_jd: list[float] | None = None
    window_membership: str | None = None


class LunationPhase(SystemOutput, _LunationPhaseFields):
    progression_options: ProgressionClockOptions | None = None
    natal_phase: Annotated[str | None, FULL_FACT] = None


class DistributionParticipant(_PlanetLabel):
    contact_age_years: float | None = None


class DistributionPeriod(PartialOutput):
    distributor: str | None = None
    distributor_label: str | None = None
    sign: str | None = None
    sign_zh: str | None = None
    bound_start_degree: float | None = None
    bound_end_degree: float | None = None
    start_age_years: float | None = None
    end_age_years: float | None = None
    start_date: str | None = None
    end_date: str | None = None
    participants: list[DistributionParticipant] | None = None


class Distributions(SystemOutput, _DistributionsFields):
    rate_deg_per_year: float | None = None
    periods: Annotated[list[DistributionPeriod] | None, FULL_FACT] = None


class AgePeriod(_PlanetLabel):
    start_age_years: float | None = None
    duration_years: float | None = None
    small_year: float | None = None
    start_date: str | None = None
    end_date: str | None = None


class BalbillusPeriod(AgePeriod):
    subperiods: list[AgePeriod] | None = None


class Balbillus(SystemOutput, _BalbillusFields):
    periods: Annotated[list[BalbillusPeriod] | None, FULL_FACT] = None


class YearSystem129(SystemOutput, _Year129Fields):
    periods: Annotated[list[AgePeriod] | None, FULL_FACT] = None


class KeypointPosition(_NamedId):
    position_number: int | None = None
    period_number: int | None = None


class KeypointActivation(PartialOutput):
    age: int | None = None
    date: str | None = None
    house: int | None = None
    factors: list[list[int]] | None = None
    position_active: list[KeypointPosition] | None = None
    period_active: list[KeypointPosition] | None = None


class Keypoints(SystemOutput, _KeypointsFields):
    positions: Annotated[list[KeypointPosition] | None, FULL_FACT] = None


class PlanetaryArc(SystemOutput, _AspectEventFields, _WindowRange):
    progressed_datetime: str | None = None
    progression_options: ProgressionCalculationOptions | None = None
    arc_degrees: Annotated[float | None, FULL_FACT] = None
    arc_source: str | None = None
    arc_source_label: str | None = None
    orb_limit: float | None = None
    aspects: list[AspectHit] | None = None
    aspects_total_count: int | None = None


class PersianHit(PartialOutput):
    age: float | None = None
    aspect: int | None = None
    date: str | None = None
    promissor: str | None = None
    promissor_label: str | None = None
    significator: str | None = None


class PersianCalculationOptions(PartialOutput):
    rate_deg_per_year: float | None = None
    tropical_year_days: float | None = None
    aspect_angles: list[int] | None = None


class PersianDirected(SystemOutput, _PersianFields):
    rate_deg_per_year: Annotated[float | None, FULL_FACT] = None
    calculation_options: PersianCalculationOptions | None = None
    aspects: list[PersianHit] | None = None


class AgePointPosition(_AgePointCoords):
    aspect_to: str | None = None
    aspect_to_label: str | None = None
    aspect_contacts: list[str] | None = None


class AgePointContact(_NamedId, _LonId):
    age: float | None = None
    date: str | None = None


class AgePointAspect(_NamedId):
    age: float | None = None
    date: str | None = None
    aspect: str | None = None
    aspect_label: str | None = None
    aspect_degree: int | None = None
    age_point_longitude: float | None = None


class AgePointLowPoint(_AgePointCoords, _HouseLabel):
    ratio: float | None = None


class AgePoint(SystemOutput, _AgePointFields):
    contacts: Annotated[list[AgePointContact] | None, FULL_FACT] = None
    aspects: list[AgePointAspect] | None = None


class VedicProgression(SystemOutput, _AspectEventFields, _WindowRange):
    progressed_datetime: str | None = None
    calculation_options: ProgressionCalculationOptions | None = None
    orb_limit: float | None = None
    zodiac: Annotated[str | None, FULL_FACT] = None
    aspects: list[AspectHit] | None = None
    aspects_total_count: int | None = None
    scanned_movers: list[str] | None = None
    scanned_targets: list[str] | None = None


class DeclinationParallel(PartialOutput):
    kind: str | None = None
    kind_label: str | None = None
    natal: str | None = None
    natal_label: str | None = None
    natal_declination: float | None = None
    progressed: str | None = None
    progressed_label: str | None = None
    progressed_declination: float | None = None
    progressed_out_of_bounds: bool | None = None
    natal_out_of_bounds: bool | None = None
    orb: float | None = None
    peak_at: str | None = None


class DeclinationOutOfBounds(PartialOutput):
    obliquity_degrees: float | None = None
    natal_obliquity_degrees: float | None = None
    natal: list[str] | None = None
    progressed: list[str] | None = None


class OutOfBoundsEvent(_NamedId):
    transition: str | None = None
    hemisphere: str | None = None
    declination: float | None = None
    obliquity_degrees: float | None = None
    at: str | None = None


class JaynesDeclination(SystemOutput, _DeclinationFields):
    calculation_basis: WesternCalculationBasis | None = None
    calculation_options: ProgressionClockOptions | None = None
    orb_limit: Annotated[float | None, FULL_FACT] = None
    aspect_events: list[DeclinationParallel] | None = None


class TriplicityStage(PartialOutput):
    stage: int | None = None
    stage_label: str | None = None
    role: str | None = None
    role_label: str | None = None
    ruler: str | None = None
    ruler_label: str | None = None
    start_age: float | None = None
    end_age: float | None = None
    planetary_period_years: float | None = None
    natal_condition: WesternPoint | None = None


class TriplicityRulers(SystemOutput, _TriplicityFields):
    stages: Annotated[list[TriplicityStage] | None, FULL_FACT] = None


class HarmonicChartOutput(HarmonicChart, _LifespanOutputEnvelope):
    calculation_basis: WesternCalculationBasis | None = None
    chart_profile: ChartProfile | None = None


class PlanetaryAgesOutput(PlanetaryAges, _LifespanOutputEnvelope):
    status: str | None = None


class TriplicityRulerPeriodsOutput(TriplicityRulers, _LifespanOutputEnvelope):
    pass


class LunarPhaseProgressionsOutput(LunationPhase, _LifespanOutputEnvelope):
    pass


class BoundsDirectionsOutput(Distributions, _LifespanOutputEnvelope):
    pass


class BalbillusPeriodsOutput(Balbillus, _LifespanOutputEnvelope):
    pass


class NumericAspectPeriodsOutput(Keypoints, _LifespanOutputEnvelope):
    pass


class PlanetaryPeriods129YearsOutput(YearSystem129, _LifespanOutputEnvelope):
    pass


class PlanetaryArcDirectionsOutput(PlanetaryArc, _LifespanOutputEnvelope):
    pass


class PersianDirectionsOutput(PersianDirected, _LifespanOutputEnvelope):
    pass


class AgePointOutput(AgePoint, _LifespanOutputEnvelope):
    pass


class SiderealProgressionsOutput(VedicProgression, _LifespanOutputEnvelope):
    pass


class DeclinationProgressionsOutput(JaynesDeclination, _LifespanOutputEnvelope):
    pass


WESTERN_LIFESPAN_TECHNIQUE_OUTPUT_MODELS: dict[str, type[ProjectedOutput]] = {
    "planetary_ages": PlanetaryAgesOutput,
    "triplicity_ruler_periods": TriplicityRulerPeriodsOutput,
    "lunar_phase_progressions": LunarPhaseProgressionsOutput,
    "bounds_directions": BoundsDirectionsOutput,
    "balbillus_periods": BalbillusPeriodsOutput,
    "numeric_aspect_periods": NumericAspectPeriodsOutput,
    "planetary_periods_129_years": PlanetaryPeriods129YearsOutput,
    "planetary_arc_directions": PlanetaryArcDirectionsOutput,
    "persian_directions": PersianDirectionsOutput,
    "age_point": AgePointOutput,
    "sidereal_progressions": SiderealProgressionsOutput,
    "declination_progressions": DeclinationProgressionsOutput,
}


class WesternLifespanTechniqueOutput(
    SystemOutput,
    _PlanetaryAgesFields,
    _TriplicityFields,
    _LunationPhaseFields,
    _DistributionsFields,
    _BalbillusFields,
    _Year129Fields,
    _KeypointsFields,
    _PersianFields,
    _AgePointFields,
    _DeclinationFields,
    _LifespanOutputEnvelope,
):
    """Unified output contract covering all 12 parameterized Western lifespan timing techniques."""

    analysis_context: Annotated[WesternLifespanAnalysisContext | None, FULL_FACT] = None
    analysis_type: Annotated[str | None, FULL_FACT] = None
    status: str | None = None
    bands: list[AgeBand] | None = None
    stages: list[TriplicityStage] | None = None
    progression_options: (
        ProgressionClockOptions | ProgressionCalculationOptions | None
    ) = None
    natal_phase: str | None = None
    rate_deg_per_year: float | None = None
    periods: list[DistributionPeriod | BalbillusPeriod | AgePeriod] | None = None
    positions: list[KeypointPosition] | dict[str, WesternPoint] | None = None
    calculation_options: (
        ProgressionCalculationOptions
        | ProgressionClockOptions
        | PersianCalculationOptions
        | None
    ) = None
    arc_degrees: float | None = None
    arc_source: str | None = None
    arc_source_label: str | None = None
    orb_limit: float | None = None
    zodiac: str | None = None
    aspects: list[AspectHit | PersianHit | AgePointAspect] | None = None
    aspect_events: list[SolarArcEvent | DeclinationParallel] | None = None
    scanned_movers: list[str] | None = None
    scanned_targets: list[str] | None = None
    contacts: list[AgePointContact] | None = None


class WesternSpecializedChartOutput(
    _ChartCoreFields, _HarmonicFields, _LifespanOutputEnvelope
):
    """Unified output contract for thirteen_sector, hellenistic, hamburg_midpoint, and harmonic charts."""

    aspects: list[ChartAspect] | list[HarmonicAspect] | None = None
    planets: PlanetsField = None
    thirteen_sectors: list[ThirteenSector] | None = None
    sector_profile: SectorProfile | None = AUDIT_FACT
    birth_time_sensitivity: SpecialtyTimeSensitivity | None = None
    hellenistic: Hellenistic | None = None
    base_chart: Chart | None = None
    midpoint_aspects: list[MidpointAspect] | None = None
    midpoints: list[Midpoint] | None = None
    midpoint_analysis: MidpointAnalysis | None = None
    calculation_basis: WesternCalculationBasis | None = None
    harmonic: int | None = None
    positions: dict[str, WesternPoint] | None = None
    resonant_conjunctions: list[HarmonicConjunction] | None = None
