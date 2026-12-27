"""Output contracts for core astrology, Hellenistic, relationship, and midpoint charts."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, ValidationInfo, model_validator

from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    AuditOutput,
    OpenJsonValue,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.common import (
    PersonInfo,
    UTCDefinitionEvidence,
    WesternUTCRepresentation,
)
from fatebridge.core.contracts.midpoints import (
    ApparentPositionPolicy,
    EarthRotationPolicy,
    MidpointAnalysis,
    PhysicalEphemerisSource,
    PhysicalFactorSource,
    SectorEvidence,
    SectorProfile,
    SolarEphemerisReference,
    SpecialtyTimeSensitivity,
)
from fatebridge.core.receipt_models import Object, RunMetadata
from fatebridge.utils.astro_vocab import TransitBodyName


class EphemerisReferencePoints(AuditOutput):
    policy_id: str | None = None
    body_centers: list[str] | None = None
    system_barycenters: list[str] | None = None
    theoretical_points: list[str] | None = None
    approximate_points: list[str] | None = None
    unresolved_points: list[str] | None = None
    derived_points: list[str] | None = None
    center_body_correction_applied: Literal[False] | None = None
    source_url: str | None = None
    source_section: str | None = None
    additional_source_urls: list[str] | None = None
    note_zh: str | None = None
    scope: str | None = None


class Dignity(PartialOutput):
    dignity: str | None = None
    status_zh: str | None = None
    scope: str | None = None


class ChartPoint(PartialOutput):
    longitude: Annotated[float | None, FULL_FACT] = Field(default=None, ge=0, lt=360)
    degree_in_sign: float | None = Field(default=None, ge=0, lt=30)
    sign: str | None = None
    sign_zh: str | None = None


class PlanetLongitudeRange(PartialOutput):
    start: float | None = Field(default=None, ge=0, lt=360)
    end: float | None = Field(default=None, ge=0, lt=360)
    min: float | None = Field(default=None, ge=0, lt=360)
    max: float | None = Field(default=None, ge=0, lt=360)
    span_degrees: float | None = Field(default=None, ge=0, le=360)


class OrbRange(PartialOutput):
    min: float | None = Field(default=None, ge=0, le=180)
    max: float | None = Field(default=None, ge=0, le=180)


class ChartPlanet(ChartPoint):
    id: Annotated[str | None, FULL_FACT] = None
    longitude: float | None = Field(default=None, ge=0, lt=360)
    longitude_range: PlanetLongitudeRange | None = None
    sign_invariant: bool | None = None
    sign_candidates: list[str] | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude_speed: float | None = None
    retrograde: bool | None = None
    stationary: bool | None = None
    declination: float | None = Field(default=None, ge=-90, le=90)
    out_of_bounds: bool | None = None
    house: int | None = None
    ecliptic_house_position: float | None = Field(default=None, ge=1, lt=13)
    element: str | None = None
    modality: str | None = None
    dignity: Dignity | None = None
    su28: str | None = None
    nakshatra: str | None = None
    sector13: int | None = None
    sector13_evidence: SectorEvidence | None = None
    antipodal_midpoint: bool | None = None
    flipped_for_sun_elongation: bool | None = None

    @model_validator(mode="after")
    def _require_longitude_or_range(self, info: ValidationInfo) -> "ChartPlanet":
        if (
            info.context
            and info.context.get("full_result")
            and self.longitude is None
            and self.longitude_range is None
        ):
            raise ValueError("完整结果缺少必要事实：longitude")
        return self


PlanetsField = Annotated[
    list[ChartPlanet] | None,
    Field(
        min_length=7,
        json_schema_extra={
            "x-fatebridge-full-result-unique-by": "id",
            "x-fatebridge-full-result-identities": [
                "sun",
                "moon",
                "mercury",
                "venus",
                "mars",
                "jupiter",
                "saturn",
            ],
        },
    ),
]

RequiredPlanetsField = Annotated[
    list[ChartPlanet] | None,
    Field(
        min_length=7,
        json_schema_extra={
            "x-fatebridge-full-result": "non_null",
            "x-fatebridge-full-result-unique-by": "id",
            "x-fatebridge-full-result-identities": [
                "sun",
                "moon",
                "mercury",
                "venus",
                "mars",
                "jupiter",
                "saturn",
            ],
        },
    ),
]


class ChartAngle(PartialOutput):
    longitude: float | None = Field(default=None, ge=0, lt=360)
    sign: str | None = None
    sign_zh: str | None = None


class ChartHouse(PartialOutput):
    cusp_longitude: float | None = Field(default=None, ge=0, lt=360)
    house: int | None = None
    sign: str | None = None
    sign_zh: str | None = None


class ChartAspect(PartialOutput):
    source: str | None = None
    target: str | None = None
    aspect: str | None = None
    orb: float | None = Field(default=None, ge=0, le=180)
    orb_range: OrbRange | None = None
    invariant: bool | None = None
    present_at_samples: list[str] | None = None
    exact_angle: float | None = Field(default=None, ge=0, le=180)
    orb_limit: float | None = Field(default=None, ge=0, le=180)
    separation: float | None = Field(default=None, ge=0, le=180)
    applying: bool | None = None
    rule_id: str | None = None


class FixedStarNature(PartialOutput):
    planet: str | None = None
    qualifier: str | None = None


class FixedStar(PartialOutput):
    nature_components: list[FixedStarNature] | None = None
    nature_source_region: str | None = None
    star_latitude: float | None = None
    nature_source_url: str | None = None
    astrometry_source_url: str | None = None
    catalogue_identifier: str | None = None
    cn: str | None = None
    nature: list[str] | None = None
    orb: float | None = None
    point: str | None = None
    star: str | None = None
    star_longitude: float | None = None


class FixedStarProfile(PartialOutput):
    nature_ruleset_id: str | None = None
    swisseph_version: str | None = None
    orb_limit: float | None = Field(default=None, ge=0, le=180)
    model_id: str | None = None
    status: str | None = None
    catalogue_id: str | None = None
    catalogue_size: int | None = None
    catalogue_epoch: str | None = None
    julian_day_tt: float | None = None
    longitude_frame: str | None = None
    conjunction_basis: str | None = None
    latitude_used_for_conjunction: bool | None = None
    space_motion: str | None = None
    astrometry_source: str | None = None
    nature_source_url: str | None = None
    native_flags: list[int] | None = None
    earth_flags: int | None = None
    earth_ephemeris_model: str | None = None
    unavailable_reason: str | None = None
    note_zh: str | None = None


class PlanetaryHours(PartialOutput):
    weekday_clock_basis: str | None = None
    weekday_opening_sunrise_label: str | None = None
    weekday_policy: str | None = None
    day_ruler: str | None = None
    hour_number: int | None = Field(default=None, ge=1, le=12)
    hour_ruler: str | None = None
    is_day: bool | None = None
    planetary_day_start_utc: str | None = None
    arc_start_utc: str | None = None
    arc_end_utc: str | None = None
    hour_start_utc: str | None = None
    hour_end_utc: str | None = None
    arc_start_jd_ut1: float | None = None
    arc_end_jd_ut1: float | None = None
    rule_id: str | None = None
    sunrise_convention: str | None = None
    event_model: str | None = None
    ephemeris_models: list[str] | None = None
    ephemeris_sources: dict[str, SolarEphemerisReference] | None = None
    ephemeris_source_policy: str | None = None
    equatorial_frame: str | None = None
    time_scale: str | None = None
    sequence_source: str | None = None
    sequence_source_url: str | None = None
    source_scope: str | None = None


class ChartAspectPolicy(PartialOutput):
    rule_id: str | None = None
    planet_orbs: dict[str, float] | None = None
    fallback_orb: float | None = Field(default=None, ge=0, le=180)
    combination: str | None = None
    exact_angles: dict[str, float] | None = None
    sextile_square_scale: float | None = Field(default=None, gt=0, le=1)


class TopocentricProjectionBranch(PartialOutput):
    above_horizon: bool | None = None
    reflected_western: bool | None = None
    candidate_scope: str | None = None
    root_selection: str | None = None
    selected_root_degrees: float | None = Field(default=None, ge=0, le=90)
    candidate_root_degrees: list[float] | None = None
    candidate_positions: list[float] | None = None
    computed_root_bracket_width_degrees: str | None = None
    geographic_latitude_used: float | None = Field(default=None, ge=-90, le=90)
    geographic_latitude_input: float | None = Field(default=None, ge=-90, le=90)
    rotation_axis_latitude_used: float | None = Field(default=None, ge=-90, le=90)
    latitude_clamped: bool | None = None


class HouseProjectionPrecisionCheck(PartialOutput):
    tropical_longitude: float | None = None
    native_tropical_longitude: float | None = None
    native_position: float | None = None
    delivered_position: float | None = None
    house: int | None = Field(default=None, ge=1, le=12)
    phase_degrees: float | None = Field(default=None, ge=0, lt=360)
    phase_degrees_decimal: str | None = None
    working_decimal_digits: list[int] | None = None
    action: str | None = None
    topocentric_branch: TopocentricProjectionBranch | None = None


class HouseProjectionPrecision(PartialOutput):
    method_id: str | None = None
    phase_forward_offset_arcseconds: float | None = None
    boundary_policy: str | None = None
    input_precision_scope: str | None = None
    maximum_physical_error_arcseconds: float | None = None
    checks: list[HouseProjectionPrecisionCheck] | None = None
    status: str | None = None
    branch_policy: str | None = None
    native_inverse_latitude_limit_degrees: float | None = None
    latitude_clamped: bool | None = None


class HousePositionProjection(AuditOutput):
    method: str | None = None
    library_version: str | None = None
    factor_source_versions: dict[str, str] | None = None
    factor_source_urls: dict[str, str] | None = None
    reason: str | None = None
    armc: float | None = None
    geographic_latitude: float | None = None
    rotation_axis_latitude: float | None = None
    true_obliquity: float | None = None
    house_code: str | None = None
    input_frame: str | None = None
    backend_longitude_origin: float | None = None
    backend_frame: str | None = None
    input_ecliptic_latitude: float | None = None
    source_url: str | None = None
    source_section: str | None = None
    scope: str | None = None
    precision: HouseProjectionPrecision | None = None
    note_zh: str | None = None


class RelationshipDerivation(AuditOutput):
    method_id: str | None = None
    variant: str | None = None
    source_url: str | None = None
    source_kind: str | None = None
    positions_from_single_instant: bool | None = None
    time_policy: str | None = None
    time_source_scope: str | None = None
    geographic_policy: str | None = None
    longitude_unwrapping: str | None = None
    midpoint_jd_ut1: float | None = None
    input_julian_days_ut1: list[float] | None = None
    midpoint_longitude: float | None = Field(default=None, ge=-180, lt=180)
    midpoint_latitude: float | None = Field(default=None, ge=-90, le=90)
    mc_target_tropical: float | None = Field(default=None, ge=0, lt=360)
    mc_actual_tropical: float | None = Field(default=None, ge=0, lt=360)
    mc_residual_degrees: float | None = Field(default=None, ge=0, le=1e-5)
    time_correction_seconds_ut1: float | None = None
    mc_target_policy: str | None = None
    longitude_policy: str | None = None
    latitude_policy: str | None = None
    house_policy: str | None = None
    mercury_venus_policy: str | None = None
    recipe: str | None = None
    base_davison_variant: str | None = None


class AngleGeometryInputs(PartialOutput):
    geographic_latitude: float | None = None
    rotation_axis_latitude: float | None = None
    armc: float | None = None
    obliquity: float | None = None
    frame: str | None = None


class GeographicPoleAngleDefinition(PartialOutput):
    status: str | None = None
    ascendant_definition: str | None = None
    fixed_direction_diurnal_rising_defined: bool | None = Field(
        default=None,
        description="False for the frozen model's rotation-pole convention. A geographic pole need not coincide with the selected CIP after polar motion; in that case this geographic-coordinate record makes no daily rise/set assertion.",
    )
    reference_meridian: str | None = None
    geometry_inputs: AngleGeometryInputs | None = None
    dependent_quantities: list[str] | None = None
    note_zh: str | None = None
    source_urls: list[str] | None = None


class OrbitalFallback(PartialOutput):
    approximate_planets: list[str] | None = None
    time_argument: str | None = None
    source_path: str | None = None
    method_reference_url: str | None = None
    factor_time_arguments: dict[str, str] | None = None
    julian_day_tt: float | None = None
    tt_source: str | None = None
    library: str | None = None
    library_version: str | None = None
    additional_source_urls: list[str] | None = None
    position_convention: str | None = None
    longitude_motion_method: str | None = None
    factor_longitude_motion_methods: dict[str, str] | None = None
    uncomputed_motion_reasons: dict[str, str] | None = None
    longitude_motion_origin_rate_degrees_per_day: float | None = None
    note_zh: str | None = None
    candidate_file_year: int | None = None
    candidate_file_utc_calendar_year: int | None = None
    candidate_file_plan_basis: str | None = None
    candidate_files: list[str] | None = Field(
        default=None,
        description="Candidate planet/Moon data segments for the requested CE year, including adjacent-year boundaries. This list is not a file-integrity or loaded-model check.",
    )


class EasternDirectionPrecision(PartialOutput):
    method_id: str | None = None
    working_decimal_digits: list[int] | None = None
    convergence_degrees: str | None = None
    geographic_latitude: float | None = None
    rotation_axis_latitude: float | None = None
    armc: float | None = None
    true_obliquity: float | None = None
    house_auxiliary_tt: float | None = None
    eastern_selector: str | None = None
    intersection_normal_norm: float | None = None
    tropical_model_ascendant: float | None = None
    model_longitude_origin: float | None = None
    input_precision_scope: str | None = None
    maximum_physical_error_arcseconds: float | None = None
    source_url: str | None = None
    source_scope: str | None = None
    native_common_ascendant: float | None = None
    delivered_ascendant: float | None = None
    ascendant_action: str | None = None
    corrected_cusps: list[int] | None = None
    house_cusp_scope: str | None = None
    coordinate_frame: str | None = None
    native_cusps: list[float] | None = None
    delivered_cusps: list[float] | None = None


class HouseAxisConvention(PartialOutput):
    policy_id: str | None = None
    house_code: str | None = None
    longitude_frame: str | None = None
    public_midheaven_definition: str | None = None
    public_ascendant_definition: str | None = None
    public_midheaven: float | None = Field(default=None, ge=0, lt=360)
    native_house_midheaven: float | None = Field(default=None, ge=0, lt=360)
    public_ascendant: float | None = Field(default=None, ge=0, lt=360)
    native_house_ascendant: float | None = Field(default=None, ge=0, lt=360)
    meridian_branch_separation_degrees: float | None = Field(default=None, ge=0, le=180)
    ascendant_branch_separation_degrees: float | None = Field(
        default=None, ge=0, le=180
    )
    native_cusps_and_projection_retained: bool | None = None
    eastern_direction_precision: EasternDirectionPrecision | None = None
    source_url: str | None = None
    source_section: str | None = None
    note_zh: str | None = None


class TropicalRotationMotion(PartialOutput):
    method_id: str | None = None
    epoch_jd_tt: float | None = None
    native_version: str | None = None
    binding_version: str | None = None
    source_function: str | None = None
    source_url: str | None = None
    step_days: float | None = None
    scope: str | None = None
    status: str | None = None
    reason: str | None = None
    nutation_obliquity_rate_degrees_per_day: float | None = None


class LunarSpatialAberrationMotion(PartialOutput):
    method_id: str | None = None
    status: str | None = None
    source_function: str | None = None
    native_backward_step_days: float | None = None
    longitude_speed_correction: float | None = None
    observer_beta_held_fixed: bool | None = None
    positions_unchanged: bool | None = None
    scope: str | None = None


class LunarObserverVelocitySample(PartialOutput):
    epoch_jd_tt: float | None = None
    velocity_au_per_native_argument_day: list[float] | None = None
    is_center: bool | None = None


class LunarFixedFrameSourceMotion(PartialOutput):
    method_id: str | None = None
    epoch_jd_tt: float | None = None
    ephemeris_model: str | None = None
    fixed_frame_id: str | None = None
    fixed_frame_epoch_jd_tt: float | None = None
    input_frame_held_fixed: bool | None = None
    input_velocity_time_variable: str | None = None
    full_fixed_frame_apparent_position_au: list[float] | None = None
    full_fixed_frame_velocity_au_per_native_argument_day: list[float] | None = None
    status: str | None = None
    reason: str | None = None
    source_function: str | None = None
    preaberration_source: str | None = None
    scope: str | None = None
    acceleration_steps_days: list[float] | None = None
    selected_step_days: float | None = None
    acceleration_agreement_line_au_per_day2: float | None = None
    observer_agreement_line_arcsec_per_day: float | None = None
    position_reproduction_line_arcsec: float | None = None
    positions_unchanged: bool | None = None
    source_window: dict[str, OpenJsonValue] | None = None
    selected_stencil: str | None = None
    stencil_offsets: list[int] | None = None
    stencil_integer_weights: list[int] | None = None
    stencil_divisor: int | None = None
    sample_count: int | None = None
    acceleration_estimates_au_per_day2: list[list[float]] | None = None
    acceleration_samples: list[LunarObserverVelocitySample] | None = None
    acceleration_difference_au_per_day2: float | None = None
    observer_derivative_disagreement_arcsec_per_day: float | None = None
    center_native_states_reproduced_exactly: bool | None = None
    center_file_context_reproduced_exactly: bool | None = None
    full_fixed_frame_longitude_speed_degrees_per_day: float | None = None
    native_fixed_frame_longitude_speed_degrees_per_day: float | None = None
    observer_beta_jvp_longitude_speed_degrees_per_day: float | None = None
    source_position_reproduction_arcsec: float | None = None
    source_radius_reproduction_error_au: float | None = None
    longitude_speed_correction: float | None = None


class LunarLightTimeMotion(PartialOutput):
    method_id: str | None = None
    native_version: str | None = None
    binding_version: str | None = None
    ephemeris_model: str | None = None
    epoch_jd_tt: float | None = None
    source_url: str | None = None
    source_function: str | None = None
    scope: str | None = None
    status: str | None = None
    reason: str | None = None
    frame_method: str | None = None
    longitude_origin_invariance: str | None = None
    light_time_days: float | None = None
    light_time_derivative: float | None = None
    longitude_speed_correction: float | None = None
    spatial_aberration: LunarSpatialAberrationMotion | None = None
    fixed_frame_source_derivative: LunarFixedFrameSourceMotion | None = None
    latitude_reproduction_error_degrees: float | None = None
    radius_reproduction_error_au: float | None = None
    source_factors: list[str] | None = None
    source_contexts: dict[str, PhysicalFactorSource] | None = None


class DirectionalMotionEstimate(PartialOutput):
    sample_count: int | None = None
    forward_rate: float | None = None
    backward_rate: float | None = None


class DirectionalMotionCheck(PartialOutput):
    method_id: str | None = None
    step_days: float | None = None
    central_step_days: float | None = None
    estimates: list[DirectionalMotionEstimate] | None = None
    central_rates: list[float] | None = None
    forward_rate: float | None = None
    backward_rate: float | None = None
    disagreement_arcsec_per_day: float | None = None
    passed: bool | None = None


class PositionMotionAttempt(PartialOutput):
    selected_stencil: str | None = None
    steps_days: list[float] | None = None
    rates: list[float] | None = None
    pair_differences_arcsec_per_day: list[float] | None = None
    directional_checks: list[DirectionalMotionCheck] | None = None
    consecutive_converged_pairs: int | None = None
    status: str | None = None


class PositionMotionRefinementBudget(PartialOutput):
    method_id: str | None = None
    epoch_ulp_days: float | None = None
    coordinate_quantization_degrees: float | None = None
    minimum_epoch_ulps: int | None = None
    directional_l1_norm: float | None = None
    estimated_roundoff_floor_days: float | None = None
    minimum_step_days: float | None = None
    scope: str | None = None


class RetardedEpochSampling(PartialOutput):
    symmetric_stabilized_attempt: PositionMotionAttempt | None = None
    acceptance_scope: str | None = None
    refinement_budget: PositionMotionRefinementBudget | None = None
    directional_guard_method_id: str | None = None
    method_id: str | None = None
    unstabilized_attempt: PositionMotionAttempt | None = None
    candidate_steps_days: list[float] | None = None
    required_consecutive_converged_pairs: int | None = None
    consecutive_converged_pairs: int | None = None
    one_sided_checks: list[DirectionalMotionCheck] | None = None
    sample_count: int | None = None
    maximum_epoch_remainder_days: float | None = None
    maximum_sampling_shift_arcseconds: float | None = None
    displayed_native_position_changed: bool | None = None
    scope: str | None = None


CenterFileCell = Annotated[
    str,
    Field(
        pattern=r"^center_files_(solar_direction|solar_cell_([0-9]|[1-9][0-9]|100))$"
    ),
]


class MotionSourceFileWindow(PartialOutput):
    slot: int | None = None
    filename: str | None = None
    start_jd_tt: float | None = None
    end_jd_tt: float | None = None


class CenterFileReplay(PartialOutput):
    method_id: str | None = None
    center_native_state_reproduced_exactly: bool | None = None
    source_context: PhysicalFactorSource | None = None
    center_windows: list[MotionSourceFileWindow] | None = None
    replay_anchor_jd_tt: list[float] | None = None
    sample_count: int | None = None
    ineligible_sample_count: int | None = None
    displayed_native_position_changed: bool | None = None
    scope: str | None = None


class SolarBranchGeometry(PartialOutput):
    method_id: str | None = None
    source_url: str | None = None
    status: str | None = None
    cell: int | CenterFileCell | None = Field(
        default=None,
        description="Solar mass cell index, or an explicitly named replayed-center-file cell; a file-cell label is not a solar radius fraction.",
    )
    impact_solar_radius_fraction: float | None = None
    cross_product_impact_fraction: float | None = None
    arithmetic_margin_fraction: float | None = None
    scope: str | None = None


class SolarBranchSide(PartialOutput):
    direction: int | None = None
    node_cells: list[int | CenterFileCell | None] | None = None
    eligible: bool | None = None


class SolarBranchEstimate(PartialOutput):
    direction: int | None = None
    sample_count: int | None = None
    rate: float | None = None


class SolarBranchLevel(PartialOutput):
    step_days: float | None = None
    sides: list[SolarBranchSide] | None = None
    estimates: list[SolarBranchEstimate] | None = None
    eligible_directions: list[int] | None = None
    passed: bool | None = None
    rate: float | None = None
    disagreement_arcsec_per_day: float | None = None


class DecimalApparentReduction(PartialOutput):
    method_id: Literal["native_geometric_decimal_apparent_reduction_v2"] | None = None
    ephemeris_model: Literal["swieph", "jpl"] | None = None
    center_interpolation_branch: SolarBranchGeometry | None = None
    precision_decimal_digits: Literal[50] | None = None
    frame_basis_bodies: list[str] | None = None
    sample_count: int | None = None
    maximum_frame_orthogonality_error: float | None = None
    maximum_epoch_remainder_days: float | None = None
    center_sampling_shift_arcseconds: float | None = None
    displayed_native_position_changed: Literal[False] | None = None
    scope: str | None = None


class SolarBranchMotion(PartialOutput):
    decimal_reduction: DecimalApparentReduction | None = None
    center_file_replay: CenterFileReplay | None = None
    refinement_budget: PositionMotionRefinementBudget | None = None
    method_id: str | None = None
    source_function: str | None = None
    center: SolarBranchGeometry | None = None
    status: str | None = None
    levels: list[SolarBranchLevel] | None = None
    required_consecutive_levels: int | None = None
    convergence_line_arcsec_per_day: float | None = None
    scope: str | None = None
    selected_step_days: float | None = None
    eligible_directions: list[int] | None = None
    selected_rate: float | None = None
    steps_days: list[float] | None = None
    candidate_steps_days: list[float] | None = None
    rates: list[float] | None = None
    pair_differences_arcsec_per_day: list[float] | None = None
    consecutive_converged_pairs: int | None = None
    probe_count: int | None = None


class CompletePositionMotion(PartialOutput):
    decimal_reduction_previous_attempt: SolarBranchMotion | None = None
    source_branch_motion: SolarBranchMotion | None = None
    center_file_replay_attempts: list[SolarBranchMotion] | None = None
    refinement_budget: PositionMotionRefinementBudget | None = None
    sun_extension_previous_attempt: PositionMotionAttempt | None = None
    directional_guard_method_id: str | None = None
    directional_checks: list[DirectionalMotionCheck] | None = None
    method_id: str | None = None
    native_version: str | None = None
    binding_version: str | None = None
    ephemeris_model: str | None = None
    epoch_jd_tt: float | None = None
    reference_frame: str | None = None
    steps_days: list[float] | None = None
    candidate_steps_days: list[float] | None = None
    selection_policy: str | None = None
    selected_stencil: str | None = None
    primary_attempt: PositionMotionAttempt | None = None
    sampling_stabilization: RetardedEpochSampling | None = None
    pair_differences_arcsec_per_day: list[float] | None = None
    chosen_step_days: float | None = None
    convergence_line_arcsec_per_day: float | None = None
    source_url: str | None = None
    numerical_source_url: str | None = None
    scope: str | None = None
    status: str | None = None
    reason: str | None = None
    step_rates_degrees_per_day: list[float] | None = None
    step_difference_arcsec_per_day: float | None = None
    source_contexts: dict[str, PhysicalFactorSource] | None = None


class LunarSourceFileWindow(PartialOutput):
    slot: int | None = None
    filename: str | None = None
    start_jd_tt: float | None = None
    end_jd_tt: float | None = None
    de_number: int | None = None


class LunarSourceWindow(PartialOutput):
    method_id: str | None = None
    epoch_jd_tt: float | None = None
    ephemeris_model: str | None = None
    native_version: str | None = None
    binding_version: str | None = None
    source_url: str | None = None
    source_function: str | None = None
    scope: str | None = None
    status: str | None = None
    reason: str | None = None
    light_time_days: float | None = None
    retarded_jd_tt: float | None = None
    selected_windows: list[LunarSourceFileWindow] | None = None
    selected_windows_after_recomputation: list[LunarSourceFileWindow] | None = None
    initial_spherical_coordinates: list[float] | None = None
    coherent_spherical_coordinates: list[float] | None = None
    initial_native_state: list[float] | None = None
    coherent_native_state: list[float] | None = None
    requested_coordinate_flags: int | None = None
    coordinate_kind: str | None = None
    source_contexts: dict[str, PhysicalFactorSource] | None = None


class SiderealOriginMotion(PartialOutput):
    method_id: str | None = None
    epoch_jd_tt: float | None = None
    native_version: str | None = None
    binding_version: str | None = None
    source_url: str | None = None
    source_function: str | None = None
    sidereal_mode: str | None = None
    native_divisor_days: float | None = None
    positions_unchanged: bool | None = None
    scope: str | None = None
    status: str | None = None
    reason: str | None = None
    previous_epoch_jd_tt: float | None = None
    actual_binary64_interval_days: float | None = None
    previous_origin_degrees: float | None = None
    current_origin_degrees: float | None = None
    previous_returned_flags: int | None = None
    current_returned_flags: int | None = None
    requested_origin_flags: int | None = None
    raw_difference_degrees: float | None = None
    principal_difference_degrees: float | None = None
    whole_turns_removed: int | None = None
    longitude_speed_correction: float | None = None
    center_origin_reproduced_exactly: bool | None = None


class LongitudeMotionPolicy(PartialOutput):
    method_id: str | None = None
    tropical_rotation: TropicalRotationMotion | None = None
    lunar_light_time: LunarLightTimeMotion | None = None
    traditional_sidereal_origin_wrap: SiderealOriginMotion | None = None
    lunar_source_windows: dict[str, LunarSourceWindow] | None = None
    complete_position_derivatives: dict[str, CompletePositionMotion] | None = None
    display_frame: str | None = None
    display_rotation_correction_applied: bool | None = None
    display_longitude_offset_speed_degrees_per_day: float | None = None
    scope: str | None = None


class OpaqueSolarConvention(PartialOutput):
    observer: Literal["earth_geocenter"] | None = None
    solar_radius_m: Literal[695700000] | None = None
    deflection: (
        Literal["finite_source_solar_monopole_except_intercepted_opaque_rays"] | None
    ) = None
    tangent_boundary: Literal["exterior"] | None = None
    opaque_intersection_arithmetic: Literal["exact_supplied_binary64_states"] | None = (
        None
    )
    deflection_limiter: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    aberration: Literal["erfa_ab"] | None = None
    light_speed_au_day: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    inside_solar_disk: Literal["nonobservable_mathematical_extension"] | None = None


class OpaqueSolarLightTimeSolution(PartialOutput):
    method_id: Literal["exact_source_light_cone_adjacent_tt_v1"] | None = None
    selected_endpoint: Literal["first_nonnegative_f"] | None = None
    lower_jd_tt: float | None = Field(default=None, allow_inf_nan=False)
    upper_jd_tt: float | None = Field(default=None, allow_inf_nan=False)
    lower_residual_seconds: float | None = Field(
        default=None, le=0, allow_inf_nan=False
    )
    upper_residual_seconds: float | None = Field(
        default=None, ge=0, allow_inf_nan=False
    )
    bracket_width_seconds: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    exact_root: bool | None = None
    lower_target_barycentric_icrs_au_au_day: list[float] | None = Field(
        default=None, min_length=6, max_length=6
    )


class OpaqueSolarPosition(PartialOutput):
    body: Annotated[TransitBodyName | None, FULL_FACT] = None
    longitude: Annotated[float | None, FULL_FACT] = Field(
        default=None, ge=0, lt=360, allow_inf_nan=False
    )
    latitude: Annotated[float | None, FULL_FACT] = Field(
        default=None, ge=-90, le=90, allow_inf_nan=False
    )
    distance_au: Annotated[float | None, FULL_FACT] = Field(
        default=None, gt=0, allow_inf_nan=False
    )
    apparent_icrs_unit_direction: Annotated[list[float] | None, FULL_FACT] = Field(
        default=None, min_length=3, max_length=3
    )
    solar_disc_intercepted: Annotated[bool | None, FULL_FACT] = None
    solar_deflection_applied: Annotated[bool | None, FULL_FACT] = None
    emission_jd_tt: Annotated[float | None, FULL_FACT] = Field(
        default=None, allow_inf_nan=False
    )
    solar_passage_jd_tt: Annotated[float | None, FULL_FACT] = Field(
        default=None, allow_inf_nan=False
    )
    light_time_iterations: Annotated[int | None, FULL_FACT] = Field(
        default=None, ge=1, le=20
    )
    light_time_solution: Annotated[OpaqueSolarLightTimeSolution | None, FULL_FACT] = (
        None
    )
    target_barycentric_icrs_au_au_day: Annotated[list[float] | None, FULL_FACT] = Field(
        default=None, min_length=6, max_length=6
    )
    solar_barycentric_icrs_au_au_day: Annotated[list[float] | None, FULL_FACT] = Field(
        default=None, min_length=6, max_length=6
    )
    input_state_return_flags: Annotated[list[int] | None, FULL_FACT] = Field(
        default=None, min_length=2, max_length=2
    )


class OpaqueSolarPositions(PartialOutput):
    status: Literal["computed"] | None = None
    method_id: Literal["finite_source_opaque_solar_apparent_positions_v1"] | None = None
    apparent_model: Literal["opaque_solar"] | None = None
    scope: Literal["standalone_positions_only"] | None = None
    frame: Literal["IAU2006/2000A_true_ecliptic_of_date"] | None = None
    jd_tt: float | None = Field(default=None, allow_inf_nan=False)
    positions: list[OpaqueSolarPosition] | None = Field(
        default=None, min_length=10, max_length=10
    )
    earth_barycentric_icrs_au_au_day: list[float] | None = Field(
        default=None, min_length=6, max_length=6
    )
    sun_at_observation_barycentric_icrs_au_au_day: list[float] | None = Field(
        default=None, min_length=6, max_length=6
    )
    input_state_return_flags: list[int] | None = Field(
        default=None, min_length=2, max_length=2
    )
    physical_ephemeris_source: PhysicalEphemerisSource | None = None
    ephemeris_reference_points: EphemerisReferencePoints | None = None
    convention: OpaqueSolarConvention | None = None
    natal_chart_recomputed: Literal[False] | None = None
    speeds_and_derived_chart_assessed: Literal[False] | None = None


class ChartProfile(PartialOutput):
    utc_definition: UTCDefinitionEvidence | None = None
    ephemeris_reference_points: EphemerisReferencePoints | None = None
    apparent_position_policy: ApparentPositionPolicy | None = None
    longitude_motion: LongitudeMotionPolicy | None = None
    ephemeris_model_scope: str | None = None
    nonphysical_factor_models: dict[str, str] | None = None
    physical_ephemeris_source: PhysicalEphemerisSource | None = None
    fixed_stars: FixedStarProfile | None = None
    house_axis_convention: HouseAxisConvention | None = None
    earth_rotation: EarthRotationPolicy | None = None
    planetary_models: dict[str, str] | None = None
    unavailable_bodies: list[str] | None = None
    orbital_fallback: OrbitalFallback | None = None
    sidereal_planetary_methods: dict[str, str] | None = None
    angle_definition: GeographicPoleAngleDefinition | None = None
    house_overlay_policy: str | None = None
    derivation_policy: RelationshipDerivation | None = None
    aspect_policy: ChartAspectPolicy | None = None
    aspects_total_count: int | None = None
    aspects_returned_count: int | None = None
    aspects_truncated: bool | None = None
    house_position_projection: HousePositionProjection | None = None
    coordinate_precision: str | None = None
    midpoint_coordinate_source: str | None = None
    midpoint_antipodal_policy: str | None = None
    calendar: str | None = None
    time_scale: str | None = None
    julian_day_tt: float | None = None
    julian_day_ut1: float | None = None
    future_leap_seconds_assumed_unchanged: bool | None = None
    horizon_method: str | None = None
    angle_method: str | None = None
    sect_convention: str | None = None
    ayanamsa_degrees: float | None = None
    ayanamsa_mean_degrees: float | None = None
    ayanamsa_includes_nutation: bool | None = None
    sidereal_position_method: str | None = None
    sidereal_house_method: str | None = None
    high_latitude_fallback: str | None = None
    node_mode: str | None = None
    reference_frame: str | None = None
    unavailable_extra_bodies: dict[str, str] | None = None
    chart_type: Annotated[str | None, FULL_FACT] = None
    engine_backend: Annotated[str | None, FULL_FACT] = None
    engine_precision: str | None = None
    ephemeris_model: str | None = None
    house_system: str | None = None
    house_system_code: int | None = None
    house_system_label_zh: str | None = None
    house_system_source: str | None = None
    tradition: bool | None = None
    zodiac: str | None = None
    zodiac_label_zh: str | None = None
    analysis_focus: str | None = None


class ClassicalLot(PartialOutput):
    almuten: str | None = None
    cn: str | None = None
    degree_in_sign: float | None = None
    dispositor: str | None = None
    longitude: float | None = None
    sign: str | None = None
    sign_zh: str | None = None


class EssentialDignities(PartialOutput):
    bound_lord: str | None = None
    debilities: list[str] | None = None
    dignities: list[str] | None = None
    face_lord: str | None = None
    labels_zh: list[str] | None = None
    peregrine: bool | None = None
    score: int | None = None
    known_score: int | None = None
    unknown_dignities: list[str] | None = None
    triplicity_ruler: str | None = None


class Melothesia(PartialOutput):
    body_parts: list[str] | None = None
    position: str | None = None


class OrientalityPolicy(PartialOutput):
    model: Literal["ecliptic_longitude_phase"] | None = None
    arithmetic: Literal["exact_supplied_finite_angles"] | None = None
    conjunction: Literal["unknown_at_exact_coincidence"] | None = None
    opposition: Literal["oriental_legacy_half_open_tie"] | None = None
    nonzero_deadband: Literal["none"] | None = None
    physical_rise_set_verified: Literal[False] | None = None
    heliacal_visibility_verified: Literal[False] | None = None


class ClassicalPlanet(PartialOutput):
    above_horizon: bool | None = None
    angularity: str | None = None
    combustion: str | None = None
    dodekatemorion: str | None = None
    essential: EssentialDignities | None = None
    in_halb: bool | None = None
    joy: bool | None = None
    melothesia: Melothesia | None = None
    ninth_part: str | None = None
    orientality: str | None = None
    out_of_bounds: bool | None = None
    retrograde: bool | None = None
    sect_placement: str | None = None


class PtolemyTerm(PartialOutput):
    lord: str | None = None
    start_degree: int | None = Field(default=None, ge=0, lt=30)
    end_degree: int | None = Field(default=None, gt=0, le=30)
    chapter_ref: str | None = None


class PtolemyPlanet(PartialOutput):
    longitude: float | None = Field(default=None, ge=0, lt=360)
    sign: str | None = None
    degree_in_sign: float | None = Field(default=None, ge=0, lt=30)
    domicile_lord: str | None = None
    in_domicile: bool | None = None
    in_exaltation: bool | None = None
    in_depression: bool | None = None
    triplicity_primary: str | None = None
    triplicity_co_ruler: str | None = None
    natural_sect: str | None = None
    terms: dict[str, PtolemyTerm] | None = None


class PtolemyFortune(PartialOutput):
    formula: str | None = None
    longitude: float | None = Field(default=None, ge=0, lt=360)
    sign: str | None = None
    degree_in_sign: float | None = Field(default=None, ge=0, lt=30)
    source_url: str | None = None


class PtolemySignRelationship(PartialOutput):
    source: str | None = None
    target: str | None = None
    sign_a: str | None = None
    sign_b: str | None = None
    separation_signs: int | None = None
    same_sign: bool | None = None
    sign_aspect: str | None = None
    aspect_quality: str | None = None
    commanding_sign: str | None = None
    obeying_sign: str | None = None
    beholding_equal_power: bool | None = None
    disjunct: bool | None = None
    chapter_refs: list[str] | None = None


class PtolemyLayer(PartialOutput):
    orientality_policy: OrientalityPolicy | None = None
    term_policy: str | None = None
    term_source_url: str | None = None
    term_transcription_note: str | None = None
    sign_relationships: list[PtolemySignRelationship] | None = None
    sign_relationship_policy: str | None = None
    lot_of_fortune: PtolemyFortune | None = None
    ruleset_id: str | None = None
    author: str | None = None
    edition: str | None = None
    source_url: str | None = None
    chapters: dict[str, str] | None = None
    status: str | None = None
    scope: str | None = None
    planets: dict[str, PtolemyPlanet] | None = None


class AlmutenPoint(PartialOutput):
    degree_in_sign: float | None = None
    sign: str | None = None
    totals: dict[str, int] | None = None
    winner: str | None = None


AlmutenPointId = Literal["sun", "moon", "ascendant", "fortune", "syzygy"]


class AlmutenMethodSource(PartialOutput):
    title: str | None = None
    author: str | None = None
    edition: str | None = None
    url: str | None = None
    section: str | None = None
    scope: str | None = None


class AlmutenFigurisMethod(PartialOutput):
    method_id: str | None = None
    source_profile: str | None = None
    scope: str | None = None
    dignity_weights: (
        dict[Literal["domicile", "exaltation", "triplicity", "term", "face"], int]
        | None
    ) = None
    triplicity_policy: str | None = None
    is_day: bool | None = None
    bounds_policy: str | None = None
    face_policy: str | None = None
    tie_break_policy: str | None = None
    tie_break_order: list[str] | None = None
    expected_points: list[AlmutenPointId] | None = None
    included_points: list[AlmutenPointId] | None = None
    missing_points: list[AlmutenPointId] | None = None
    historical_method_status: Literal["selected_mixed_subset"] | None = None
    source_refs: list[AlmutenMethodSource] | None = None


class AlmutenFiguris(PartialOutput):
    status: Literal["partial"] | None = None
    unknown_points: list[AlmutenPointId] | None = None
    known_totals: dict[str, int] | None = None
    method: AlmutenFigurisMethod | None = None
    points: dict[str, AlmutenPoint] | None = None
    totals: dict[str, int] | None = None
    winner: str | None = None


class DispositorChain(PartialOutput):
    chain: list[str] | None = None
    terminal: str | None = None
    terminal_type: str | None = None


class Dispositors(PartialOutput):
    chains: dict[str, DispositorChain] | None = None
    final_dispositors: list[str] | None = None
    mutual_receptions: list[list[str]] | None = None


class SyzygySolver(PartialOutput):
    method: str | None = None
    target_elongation: float | None = None
    residual_degrees: float | None = Field(default=None, ge=0, lt=1e-6)
    strictly_before_birth: bool | None = None


class SyzygySampleSource(PartialOutput):
    body: str | None = None
    stage: str | None = None
    model: str | None = None
    status: str | None = None
    file_ids: list[str] | None = None
    sample_count: int | None = Field(default=None, ge=1)
    minimum_jd_tt: float | None = None
    maximum_jd_tt: float | None = None


class SyzygyEphemerisSource(PartialOutput):
    model: str | None = None
    method_id: str | None = None
    models_by_body: dict[str, list[str]] | None = None
    models_stable: bool | None = None
    sample_contexts: list[SyzygySampleSource] | None = None
    physical_ephemeris_source: PhysicalEphemerisSource | None = None
    scope: str | None = None
    note_zh: str | None = None


class Syzygy(PartialOutput):
    degree_in_sign: float | None = Field(default=None, ge=0, lt=30)
    julian_day_ut1: float | None = None
    julian_day_tt: float | None = None
    event_datetime_utc: str | None = None
    utc_representation: WesternUTCRepresentation | None = None
    longitude: float | None = Field(default=None, ge=0, lt=360)
    tropical_longitude: float | None = Field(default=None, ge=0, lt=360)
    sign: str | None = None
    type: str | None = None
    zodiac: str | None = None
    solver: SyzygySolver | None = None
    ephemeris_source: SyzygyEphemerisSource | None = None


class TemperamentCandidateHumor(PartialOutput):
    humor: str | None = None
    cn: str | None = None


class Temperament(PartialOutput):
    status: Literal["determined", "tied", "partial"] | None = None
    unknown_components: (
        list[
            Literal[
                "ascendant_sign",
                "ascendant_ruler",
                "sun_sign",
                "moon_sign",
            ]
        ]
        | None
    ) = None
    known_tally: dict[str, int] | None = None
    cn: str | None = None
    humor: str | None = None
    hygral: str | None = None
    tally: dict[str, int] | None = None
    thermal: str | None = None
    thermal_tie: bool | None = None
    hygral_tie: bool | None = None
    candidate_humors: list[TemperamentCandidateHumor] | None = None


class TopicAlmuten(PartialOutput):
    sign: str | None = None
    winner: str | None = None


class SolarConditionPolicy(PartialOutput):
    rule_id: str | None = None
    source_edition: str | None = None
    source_url: str | None = None
    printed_page: int | None = None
    cazimi_limit_exact_degrees: str | None = None
    combust_limit_degrees: float | None = None
    under_beams_limit_degrees: float | None = None
    combust_requires_same_sign: bool | None = None
    interval_policy: str | None = None
    zodiac_policy: str | None = None
    printed_example_discrepancy: str | None = None
    full_page_acceptance: bool | None = None


class Classical(PartialOutput):
    orientality_policy: OrientalityPolicy | None = None
    solar_condition_policy: SolarConditionPolicy | None = None
    obliquity: float | None = None
    source_profile: str | None = None
    ptolemy: PtolemyLayer | None = None
    almuten_figuris: AlmutenFiguris | None = None
    dispositors: Dispositors | None = None
    lots: dict[str, ClassicalLot] | None = None
    planets: dict[str, ClassicalPlanet] | None = None
    sect: str | None = None
    syzygy: Syzygy | None = None
    temperament: Temperament | None = None
    topic_almutens: dict[str, TopicAlmuten] | None = None


class Bonification(PartialOutput):
    bonified_by: list[str] | None = None
    maltreated_by: list[str] | None = None


class Overcoming(PartialOutput):
    overcome: str | None = None
    overcomer: str | None = None


class Translation(PartialOutput):
    from_: str | None = Field(default=None, alias="from")
    translator: str | None = None
    to: str | None = None


class Collection(PartialOutput):
    from_: list[str] | None = Field(default=None, alias="from")
    collector: str | None = None


class NodalBending(PartialOutput):
    planet: str | None = None
    bending: str | None = None
    orb: float | None = None


class PtolemyLatitudeCondition(PartialOutput):
    status: str | None = None
    latitude_a: float | None = None
    latitude_b: float | None = None
    source_url: str | None = None
    policy: str | None = None


class AspectMotion(PartialOutput):
    ptolemy_latitude_condition: PtolemyLatitudeCondition | None = None
    source: str | None = None
    target: str | None = None
    aspect: str | None = None
    exact_angle: float | None = None
    separation: float | None = None
    orb: float | None = None
    relative_longitude_speed: float | None = None
    phase: (
        Literal["applying", "separating", "exact", "stationary", "unavailable"] | None
    ) = None


class AspectApplicationPolicy(PartialOutput):
    rule_id: str | None = None
    method: str | None = None
    speed_unit: str | None = None
    scope: str | None = None
    source_url: str | None = None


class LightConfigurationPolicy(PartialOutput):
    rule_id: str | None = None
    source_edition: str | None = None
    source_url: str | None = None
    translation_definition_page: int | None = None
    collection_judgement_page: int | None = None
    weight_order: list[str] | None = None
    status: str | None = None
    unverified_conditions: list[str] | None = None


class ClassicalPatterns(PartialOutput):
    light_configuration_policy: LightConfigurationPolicy | None = None
    aspect_motion: list[AspectMotion] | None = None
    application_policy: AspectApplicationPolicy | None = None
    aversions: list[list[str]] | None = None
    besiegement: dict[str, str] | None = None
    bonification: dict[str, Bonification] | None = None
    collection_of_light: list[Collection] | None = None
    nodal_bending: list[NodalBending] | None = None
    overcoming: list[Overcoming] | None = None
    sect_benefic: str | None = None
    sect_malefic: str | None = None
    translation_of_light: list[Translation] | None = None


class GrandTrinePattern(PartialOutput):
    bodies: list[str] | None = None
    element: str | None = None
    elements: list[str] | None = None


class KitePattern(PartialOutput):
    bodies: list[str] | None = None
    apex: str | None = None
    focus: str | None = None
    wings: list[str] | None = None


class TSquarePattern(PartialOutput):
    bodies: list[str] | None = None
    apex: str | None = None
    opposition: list[str] | None = None


class GrandCrossPattern(PartialOutput):
    bodies: list[str] | None = None
    oppositions: list[list[str]] | None = None


class YodPattern(PartialOutput):
    bodies: list[str] | None = None
    apex: str | None = None
    base: list[str] | None = None


class StelliumPattern(PartialOutput):
    sign: str | None = None
    bodies: list[str] | None = None
    count: int | None = None
    span_degrees: float | None = None


class AspectPatterns(PartialOutput):
    grand_trines: list[GrandTrinePattern] | None = None
    t_squares: list[TSquarePattern] | None = None
    grand_crosses: list[GrandCrossPattern] | None = None
    yods: list[YodPattern] | None = None
    kites: list[KitePattern] | None = None
    stelliums: list[StelliumPattern] | None = None


class DeclinationAspect(PartialOutput):
    source: str | None = None
    target: str | None = None
    aspect: Literal["parallel", "contra_parallel"] | None = None
    orb: float | None = None


class LunarPhase(PartialOutput):
    phase: str | None = None
    phase_label_zh: str | None = None
    elongation_degrees: float | None = None
    waxing: bool | None = None
    illumination_fraction: float | None = None
    illumination_source: str | None = None


class Hellenistic(PartialOutput):
    angular_planets: list[str] | None = None
    ascendant_ruler: str | None = None
    lot_of_fortune: ChartPoint | None = None
    hermetic_lots: dict[str, ClassicalLot] | None = None
    sect: str | None = None


class ThirteenSector(PartialOutput):
    cusp_longitude: float | None = None
    end_longitude: float | None = None
    width_degrees: float | None = None
    sector: int | None = None
    sign: str | None = None


class Midpoint(PartialOutput):
    opposite_longitude: float | None = None
    antipodal_inputs: bool | None = None
    computed_from_unrounded: bool | None = None
    degree_in_sign: float | None = None
    id_a: str | None = None
    id_b: str | None = None
    longitude: float | None = None
    sign: str | None = None
    sign_zh: str | None = None


class MidpointAspect(PartialOutput):
    aspect: str | None = None
    midpoint: str | None = None
    orb: float | None = None
    planet: str | None = None


class RelativeMidpointHit(PartialOutput):
    aspect: str | None = None
    orb: float | None = None
    midpoint: Midpoint | None = None


class RelativeContact(PartialOutput):
    aspect: str | None = None
    orb: float | None = None
    target: str | None = None


class DirectionalContacts(PartialOutput):
    id: str | None = None
    objects: list[RelativeContact] | None = None


class RelativeAntiscia(PartialOutput):
    source: str | None = None
    target: str | None = None
    aspect: Literal["antiscia", "contra_antiscia"] | None = None
    orb: float | None = None


class SynastryAspect(PartialOutput):
    aspect: str | None = None
    source: str | None = None
    source_chart: str | None = None
    orb: float | None = None
    target: str | None = None
    target_chart: str | None = None


class BirthClockConversion(PartialOutput):
    ruleset_id: str | None = None
    author: str | None = None
    input_clock_basis: str | None = None
    input_wall_datetime: str | None = None
    longitude_east_degrees: float | None = None
    longitude_offset_seconds: float | None = None
    equation_of_time_seconds: float | None = None
    sun_apparent_right_ascension_degrees: float | None = None
    greenwich_apparent_sidereal_degrees: float | None = None
    solar_ephemeris_model: str | None = None
    solar_ephemeris_policy: str | None = None
    input_calendar: str | None = None
    solar_ephemeris_models_observed: list[str] | None = None
    solar_model_call_count: int | None = None
    solar_reference: str | None = None
    equatorial_frame: str | None = None
    sidereal_time_model: str | None = None
    earth_rotation_policy_id: str | None = None
    target_julian_day_ut1: float | None = None
    julian_day_ut1: float | None = None
    converted_utc: str | None = None
    time_scale_method: str | None = None
    future_leap_seconds_assumed_unchanged: bool | None = None
    ut1_roundtrip_error_seconds: float | None = None
    input_clock_roundtrip_error_seconds: float | None = None
    numerical_resolution_seconds: float | None = None
    measured_eop_applied: bool | None = None
    swisseph_version: str | None = None
    source_url: str | None = None
    source_code_url: str | None = None
    source_sections: str | None = None


class ChartTrueSolar(PartialOutput):
    applied: bool | None = None
    changes_instant: bool | None = None
    correction_minutes: float | None = Field(default=None, allow_inf_nan=False)


class PlaceResolutionSummary(PartialOutput):
    resolved_name: str | None = None
    precision: str | None = None
    match_source: (
        Literal[
            "exact_alias", "preferred_alias", "qualified_match", "province_fallback"
        ]
        | None
    ) = None
    advisory: str | None = None


class ChartPerson(PersonInfo):
    timezone_source: (
        Literal["birth_timezone", "birth_place", "solar_clock_conversion"] | None
    ) = None
    coordinate_source: Literal["explicit", "birth_place", "none"] | None = None
    place_resolution: PlaceResolutionSummary | None = None
    birth_latitude: float | None = None
    birth_longitude: float | None = None
    birth_place: str | None = None
    birth_timezone: str | None = None
    location_source: str | None = None
    name: str | None = None
    birth_datetime: str | None = None
    solar_datetime: str | None = None
    utc_datetime: str | None = None
    clock_conversion: BirthClockConversion | None = None
    true_solar: ChartTrueSolar | None = None


class Chart(PartialOutput):
    aspect_evidence: list[ChartAspect] | None = None
    angles: dict[str, ChartAngle] | None = None
    aspects: list[ChartAspect] | None = None
    aspects_truncated: bool | None = None
    birth_time_window: dict[str, OpenJsonValue] | None = None
    coverage: dict[str, OpenJsonValue] | None = None
    minor_aspects: list[ChartAspect] | None = None
    balance_basis: str | None = None
    chart_profile: ChartProfile | None = None
    element_balance: dict[str, float] | None = None
    houses: list[ChartHouse] | None = None
    modality_balance: dict[str, float] | None = None
    person_info: ChartPerson | None = None
    planets: list[ChartPlanet] | None = None


class InnerOuter(PartialOutput):
    chart: Chart | None = None
    chart_profile: ChartProfile | None = None


class RelationshipProfile(PartialOutput):
    relative_midpoint_policy: str | None = None
    derivation_policy: RelationshipDerivation | None = None
    davison_variant: str | None = None
    chart_type: str | None = None
    engine_backend: str | None = None
    engine_precision: str | None = None
    house_system: str | None = None
    house_system_label_zh: str | None = None
    mode_status: str | None = None
    primary_layer: str | None = None
    relative_mode_label_zh: str | None = None
    relative_mode_normalized: str | None = None
    zodiac_label_zh: str | None = None
    zodiac_mode: str | None = None


class LocalAngles(PartialOutput):
    ascendant: float | None = None
    midheaven: float | None = None


class LocalHouse(PartialOutput):
    house: int | None = None
    cusp_longitude: float | None = None
    sign: str | None = None
    sign_zh: str | None = None


class LocalObject(PartialOutput):
    house: int | None = None
    ecliptic_house_position: float | None = None
    ecliptic_house_phase_degrees_ratio: str | None = Field(
        default=None,
        description="原生宫位模型的工作相位（有理数文本，现代度）；保留细微边界供反向分宫，不代表物理精度或唯一性获证",
    )
    id: str | None = None
    longitude: float | None = None
    declination: float | None = None
    right_ascension: float | None = None
    sign: str | None = None
    degree_in_sign: float | None = None
    su28: str | None = None
    su28_boundary_distance: float | None = None
    su28_degree: float | None = None
    su28_method: str | None = None
    su28_width: float | None = None


class LocalChart(PartialOutput):
    angles: LocalAngles | None = None
    houses: list[LocalHouse] | None = None
    objects: list[LocalObject] | None = None
    ok: bool | None = None


class LocalChartBundle(PartialOutput):
    chart: LocalChart | None = None
    params: Object | None = None


class ConditionEvidence(PartialOutput):
    condition: Literal["domicile", "exaltation", "detriment", "fall"] | None = None
    matched: bool | None = None
    basis_signs: list[str] | None = None
    ruleset_id: str | None = None
    source_url: str | None = None
    derivation: str | None = None
    status: str | None = None


class SignCondition(PartialOutput):
    status: str | None = None
    conditions: list[str] | None = None
    condition_evidence: list[ConditionEvidence] | None = AUDIT_FACT
    domicile_ruler: str | None = None
    dispositor_status: str | None = None
    unassessed: list[str] | None = None
    note: str | None = AUDIT_FACT


class SymbolicHouse(PartialOutput):
    house: int | None = None
    sign: str | None = None
    domicile_ruler: str | None = None


class HouseCondition(PartialOutput):
    status: str | None = None
    joy_house_number: int | None = None
    in_joy: bool | None = None
    ruleset_id: str | None = AUDIT_FACT
    scope: str | None = AUDIT_FACT


class TriplicityRulers(PartialOutput):
    primary: str | None = None
    co_ruler: str | None = None


class TriplicityCondition(PartialOutput):
    status: str | None = None
    ruleset_id: str | None = None
    sect: str | None = None
    assigned_rulers: list[str] | None = Field(
        default=None,
        description="Robbins I.18 overall triangle assignment; distinct from governance under a named day/night condition.",
    )
    in_assigned_group: bool | None = Field(
        default=None,
        description="Membership in the overall assignment. Null means the rolled body is outside the seven-planet reference scope.",
    )
    roles_by_sect: (
        dict[
            str,
            Literal[
                "primary",
                "co_ruler",
                "assigned_not_selected",
                "not_assigned",
                "outside_seven_planet_scope",
            ],
        ]
        | None
    ) = Field(
        default=None,
        description="Separate day/night conditional roles; assigned_not_selected preserves overall membership without selecting the named primary/co-ruler role.",
    )
    rulers_by_sect: dict[str, TriplicityRulers] | None = None
    matches_by_sect: dict[str, bool | None] | None = Field(
        default=None,
        description="Match to the returned primary or explicit co-ruler under each named condition. False does not negate overall triangle assignment or all dignity; null means outside seven-planet scope.",
    )
    match_definition: str | None = None
    scope: str | None = None


class PlanetSectAssignments(PartialOutput):
    morning_star: Literal["day", "night"] | None = None
    evening_star: Literal["day", "night"] | None = None


class PlanetSectCondition(PartialOutput):
    status: (
        Literal[
            "natural_assignment_without_chart_sect",
            "conditional_on_solar_phase_not_in_roll",
            "outside_seven_planet_scope",
        ]
        | None
    ) = None
    ruleset_id: str | None = None
    natural_sect: Literal["day", "night"] | None = Field(
        default=None,
        description="Robbins I.7 natural assignment. Mercury is unresolved without its solar phase; outer planets and nodes are outside this seven-planet rule.",
    )
    assignments_by_solar_phase: PlanetSectAssignments | None = None
    solar_phase: None = Field(
        default=None, description="Not encoded by the rolled faces."
    )
    applied_chart_sect: None = Field(
        default=None,
        description="No actual day/night chart sect is inferred from dice or transferred from optional sky.",
    )
    matches_chart_sect: None = Field(
        default=None,
        description="Unassessed because a natural planet assignment alone cannot establish agreement with chart sect.",
    )
    scope: str | None = None


class FortuneDefinition(PartialOutput):
    method: Literal["sect_reversing", "ptolemy_iii10"] | None = None
    formula: str | None = None
    sect_applied: Literal["day", "night"] | None = None
    author: str | None = None
    edition: str | None = None
    source_url: str | None = None
    source_path: str | None = None
    source_kind: Literal["primary_text_translation", "runtime_convention"] | None = None
    scope: str | None = None


class AstrologyChartOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Literal["complete", "partial"] | None = None
    unavailable_fields: list[str] | None = None
    sampling_policy: str | None = None
    evaluated_instants: list[str] | None = None
    angles: dict[str, ChartAngle] | None = None
    antiscia_contacts: list[RelativeAntiscia] | None = None
    apparent_model_positions: OpaqueSolarPositions | None = None
    aspect_evidence: list[ChartAspect] | None = None
    aspect_patterns: AspectPatterns | None = None
    aspects: list[ChartAspect] | None = None
    time_sensitive_aspects: list[ChartAspect] | None = None
    aspects_truncated: bool | None = None
    birth_time_window: dict[str, OpenJsonValue] | None = None
    coverage: dict[str, OpenJsonValue] | None = None
    minor_aspects: list[ChartAspect] | None = None
    balance_basis: str | None = None
    chart_profile: Annotated[ChartProfile | None, FULL_FACT] = None
    classical: Classical | None = None
    classical_patterns: ClassicalPatterns | None = None
    declination_aspects: list[DeclinationAspect] | None = None
    element_balance: dict[str, float] | None = None
    fixed_stars: list[FixedStar] | None = None
    houses: list[ChartHouse] | None = None
    lunar_phase: LunarPhase | None = None
    modality_balance: dict[str, float] | None = None
    person_info: ChartPerson | None = None
    planetary_hours: PlanetaryHours | None = None
    planets: RequiredPlanetsField = None


class ThirteenSectorChartOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    angles: dict[str, ChartAngle] | None = None
    antiscia_contacts: list[RelativeAntiscia] | None = None
    aspect_evidence: list[ChartAspect] | None = None
    aspect_patterns: AspectPatterns | None = None
    aspects: list[ChartAspect] | None = None
    aspects_truncated: bool | None = None
    birth_time_window: dict[str, OpenJsonValue] | None = None
    coverage: dict[str, OpenJsonValue] | None = None
    minor_aspects: list[ChartAspect] | None = None
    balance_basis: str | None = None
    chart_profile: Annotated[ChartProfile | None, FULL_FACT] = None
    classical: Classical | None = None
    classical_patterns: ClassicalPatterns | None = None
    declination_aspects: list[DeclinationAspect] | None = None
    element_balance: dict[str, float] | None = None
    fixed_stars: list[FixedStar] | None = None
    houses: list[ChartHouse] | None = None
    lunar_phase: LunarPhase | None = None
    modality_balance: dict[str, float] | None = None
    person_info: ChartPerson | None = None
    planetary_hours: PlanetaryHours | None = None
    planets: RequiredPlanetsField = None
    thirteen_sectors: Annotated[list[ThirteenSector] | None, FULL_FACT] = None
    sector_profile: SectorProfile | None = AUDIT_FACT
    birth_time_sensitivity: SpecialtyTimeSensitivity | None = None


class HellenisticChartOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    angles: dict[str, ChartAngle] | None = None
    antiscia_contacts: list[RelativeAntiscia] | None = None
    aspect_evidence: list[ChartAspect] | None = None
    aspect_patterns: AspectPatterns | None = None
    aspects: list[ChartAspect] | None = None
    aspects_truncated: bool | None = None
    birth_time_window: dict[str, OpenJsonValue] | None = None
    coverage: dict[str, OpenJsonValue] | None = None
    minor_aspects: list[ChartAspect] | None = None
    balance_basis: str | None = None
    chart_profile: Annotated[ChartProfile | None, FULL_FACT] = None
    classical: Classical | None = None
    classical_patterns: ClassicalPatterns | None = None
    declination_aspects: list[DeclinationAspect] | None = None
    element_balance: dict[str, float] | None = None
    fixed_stars: list[FixedStar] | None = None
    hellenistic: Annotated[Hellenistic | None, FULL_FACT] = None
    houses: list[ChartHouse] | None = None
    lunar_phase: LunarPhase | None = None
    modality_balance: dict[str, float] | None = None
    person_info: ChartPerson | None = None
    planetary_hours: PlanetaryHours | None = None
    planets: RequiredPlanetsField = None


class HamburgMidpointChartOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    base_chart: Annotated[Chart | None, FULL_FACT] = None
    chart_profile: Annotated[ChartProfile | None, FULL_FACT] = None
    planets: PlanetsField = None
    midpoint_aspects: list[MidpointAspect] | None = None
    midpoints: Annotated[list[Midpoint] | None, FULL_FACT] = None
    midpoint_analysis: MidpointAnalysis | None = None


class CompositeProgressionContext(PartialOutput):
    analysis_datetime: str | None = None
    composite_progression_method: str | None = None
    tertiary_month_basis: str | None = None
    tertiary_house_method: str | None = None
    inner_progressed_datetime: str | None = None
    outer_progressed_datetime: str | None = None
    davison_progressed_datetime: str | None = None
    month_key_numerator: int | None = None
    month_key_denominator: int | None = Field(default=None, gt=0)


class RelationshipChartOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Literal["complete", "partial"] | None = None
    birth_time_window: dict[str, OpenJsonValue] | None = None
    coverage: dict[str, OpenJsonValue] | None = None
    unavailable_fields: list[str] | None = None
    time_sensitive_aspects: list[ChartAspect] | None = None
    chart: Chart | None = None
    natal_composite_chart: Chart | None = None
    progression_context: CompositeProgressionContext | None = None
    composite_tertiary_to_natal_aspects: list[DirectionalContacts] | None = None
    composite_to_inner_aspects: list[DirectionalContacts] | None = None
    composite_to_outer_aspects: list[DirectionalContacts] | None = None
    in_to_out_antiscia: list[RelativeAntiscia] | None = None
    in_to_out_aspects: list[DirectionalContacts] | None = None
    in_to_out_contra_antiscia: list[RelativeAntiscia] | None = None
    in_to_out_midpoint: dict[str, list[RelativeMidpointHit]] | None = None
    inner: InnerOuter | None = None
    inner_chart: Chart | None = None
    marks_charts: dict[str, Chart] | None = None
    out_to_in_antiscia: list[RelativeAntiscia] | None = None
    out_to_in_aspects: list[DirectionalContacts] | None = None
    out_to_in_contra_antiscia: list[RelativeAntiscia] | None = None
    out_to_in_midpoint: dict[str, list[RelativeMidpointHit]] | None = None
    outer: InnerOuter | None = None
    outer_chart: Chart | None = None
    relationship_profile: Annotated[RelationshipProfile | None, FULL_FACT] = None
    synastry_aspects: list[SynastryAspect] | None = None
