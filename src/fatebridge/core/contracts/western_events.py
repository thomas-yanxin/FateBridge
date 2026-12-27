"""Output contracts for Western event astrology (mundane ingress, planetary returns, horary, electional)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from fatebridge.core.contracts.astro import (
    BirthClockConversion,
    EphemerisReferencePoints,
    FixedStarProfile,
    LongitudeMotionPolicy,
    PlanetaryHours,
    SolarConditionPolicy,
)
from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    AuditOutput,
    OpenJsonValue,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.common import (
    C04UT1Evidence,
    WesternUTCRepresentation,
)
from fatebridge.core.contracts.midpoints import (
    ApparentPositionPolicy,
    PhysicalEphemerisSource,
)
from fatebridge.core.contracts.western import (
    SystemOutput,
    WesternCalculationBasis,
    WesternEventAnalysisContext,
    WesternPoint,
)
from fatebridge.core.receipt_models import Object, RunMetadata


class LillyDignity(PartialOutput):
    rule_id: str | None = None
    status: str | None = None
    id: str | None = None
    longitude: float | None = None
    sign: str | None = None
    degree_in_sign: float | None = None
    chart_sect: str | None = None
    dignities: list[str] | None = None
    unknown_dignities: list[str] | None = None
    debilities: list[str] | None = None
    peregrine: bool | None = None
    lords: dict[str, str | None] | None = None
    bound_start_degree: int | None = None
    bound_end_degree: int | None = None
    exaltation_degree_in_sign: int | None = None
    source_pages: list[int] | None = None
    boundary_policy: str | None = None


class LillyReception(PartialOutput):
    rule_id: str | None = None
    receiver: str | None = None
    guest: str | None = None
    guest_longitude: float | None = None
    guest_sign: str | None = None
    chart_sect: str | None = None
    allowed_dignities: list[str] | None = None
    dignities: list[str] | None = None
    unknown_dignities: list[str] | None = None
    receives: bool | None = None
    source_pages: list[int] | None = None


class LillyPairReception(PartialOutput):
    rule_id: str | None = None
    status: str | None = None
    directions: list[LillyReception] | None = None
    mutual: bool | None = None
    mutual_same_kind: list[str] | None = None


class LillyCondition(PartialOutput):
    code: str | None = None
    passed: bool | None = None
    status: str | None = None
    source_pages: list[int] | None = None
    detail: str | None = None


class LillyHouseCondition(PartialOutput):
    occupied_house: int | None = None
    house_class: str | None = None
    p48_strength_rank: int | None = None
    p48_rank_condition: str | None = None
    p115_house_points: int | None = None
    points_scope: str | None = None
    assignment_policy: str | None = None
    house_system: str | None = None
    zodiac_type: str | None = None
    source_method_scope: str | None = None
    source_url: str | None = None
    source_pages: list[int] | None = None


class LillyHouseAssignment(PartialOutput):
    rule_id: str | None = None
    source_url: str | None = None
    source_pages: list[int] | None = None
    status: str | None = None
    unavailable_reason: str | None = None
    geometric_house: int | None = None
    assigned_house: int | None = None
    changed_from_geometric_house: bool | None = None
    five_degree_limit: int | None = None
    boundary_policy: str | None = None
    assignment_policy: str | None = None
    house_system: str | None = None
    zodiac_type: str | None = None
    source_method_scope: str | None = None
    source_exception: str | None = None
    longitude: float | None = None
    lower_cusp: float | None = None
    next_cusp: float | None = None
    previous_cusp_gap_degrees: float | None = None
    next_cusp_gap_degrees: float | None = None
    previous_cusp_gap_exact_degrees: str | None = None
    next_cusp_gap_exact_degrees: str | None = None
    assigned_p115_house_points: int | None = None
    assigned_p145_house_points: int | None = None


class HoraryPlanet(WesternPoint):
    house_assignment: LillyHouseAssignment | None = None
    geometric_house: int | None = None
    ruled_house: int | None = None
    house_condition: LillyHouseCondition | None = None
    longitude_speed: float | None = None
    dignities: list[str] | None = None
    essential_condition: LillyDignity | None = None


class HoraryAspect(PartialOutput):
    orb_profile: str | None = None
    orb_limit: float | None = None
    separation: float | None = None
    ray_degrees: int | None = None
    after_days: float | None = None
    julian_day_tt: float | None = None
    root_bracket_tt: list[float] | None = None
    moon_longitude: float | None = None
    other_longitude: float | None = None
    moon_latitude: float | None = None
    other_latitude: float | None = None
    datetime_utc: str | None = None
    inside_current_orb: bool | None = None
    angle: float | None = None
    aspect: str | None = None
    aspect_label: str | None = None
    orb: float | None = None
    other: str | None = None
    other_label: str | None = None
    applying: bool | None = None
    phase: str | None = None


class HoraryMotionBasis(PartialOutput):
    future_speed_policy: dict[str, OpenJsonValue] | None = None
    ephemeris_reference_points: EphemerisReferencePoints | None = None
    longitude_motion: LongitudeMotionPolicy | None = None
    status: str | None = None
    method_id: str | None = None
    constant_velocity_projection: bool | None = None
    degrees_left_in_sign: float | None = None
    sign_exit_after_days: float | None = None
    sign_exit_julian_day_tt: float | None = None
    sign_exit_root_bracket_tt: list[float] | None = None
    start_julian_day_tt: float | None = None
    contacts: list[HoraryAspect] | None = None
    ambiguous_boundary_contacts: list[HoraryAspect] | None = None
    void_of_course: bool | None = None
    unavailable_reason: str | None = None
    source_url: str | None = None
    source_scope: str | None = None
    time_scale: str | None = None
    scan_step_days: float | None = None
    scan_guard_days: int | None = None
    monotonicity_evidence: str | None = None
    physical_ephemeris_source: PhysicalEphemerisSource | None = None
    longitude_frame: str | None = None
    datetime_utc: str | None = None


class HoraryMoon(PartialOutput):
    motion_basis: HoraryMotionBasis | None = None
    degrees_left_in_sign: float | None = None
    next_aspect: HoraryAspect | None = None
    sign: str | None = None
    sign_zh: str | None = None
    longitude_speed: float | None = None
    void_of_course: bool | None = None


class LillyDirectedSignRelationship(PartialOutput):
    method_id: str | None = None
    caster: str | None = None
    receiver: str | None = None
    caster_sign: str | None = None
    receiver_sign: str | None = None
    forward_sign_steps: int | None = None
    distinct_bodies: bool | None = None
    relation_status: (
        Literal["ray", "co_present", "listed_inconjunct", "not_in_either_table"] | None
    ) = None
    sign_ray: Literal["sextile", "square", "trine", "opposition"] | None = None
    ray_direction: Literal["dexter", "sinister"] | None = None
    listed_inconjunct: bool | None = None
    selected_degree_aspect: str | None = None
    selected_degree_aspect_agrees: bool | None = None
    coordinate_scope: str | None = None
    source_pages: list[int] | None = None
    source_url: str | None = None
    boundary_policy: str | None = None
    direction_policy: str | None = None
    quantitative_bonus_added: Literal[False] | None = None


class HorarySignificators(PartialOutput):
    querent: HoraryPlanet | None = None
    quesited: HoraryPlanet | None = None
    moon_co_significator: HoraryPlanet | None = None
    directed_sign_relationship: LillyDirectedSignRelationship | None = None


class LillyRoute(PartialOutput):
    mode: str | None = None
    actors: list[str] | None = None
    condition_epoch: str | None = None
    status: str | None = None
    conditions: list[LillyCondition] | None = None
    receptions: list[LillyReception] | None = None
    full_path_accepted: bool | None = None
    source_planet: str | None = None
    target_planet: str | None = None
    carrier: str | None = None
    collector: str | None = None
    aspect: HoraryAspect | None = None
    next_lunar_contact: HoraryAspect | None = None


class LillyConditionalReading(PartialOutput):
    premise_satisfied: bool | None = None
    source_pages: list[int] | None = None


class PlanetaryEventState(PartialOutput):
    longitude: float | None = None
    latitude: float | None = None
    speed: float | None = None
    speed_native: float | None = None
    speed_light_time_correction: float | None = None
    speed_spatial_aberration_correction: float | None = None
    speed_lunar_source_remainder_correction: float | None = None
    speed_sidereal_origin_wrap_correction: float | None = None
    speed_rotation_correction: float | None = None
    speed_analytic_frame_correction: float | None = None
    speed_position_derivative_correction: float | None = None
    speed_display_offset_correction: float | None = None


class PlanetaryEvent(PartialOutput):
    kind: str | None = None
    bodies: list[str] | None = None
    julian_day_tt: float | None = None
    root_bracket_tt: list[float] | None = None
    epoch_relation: str | None = None
    states: dict[str, PlanetaryEventState] | None = None
    state_brackets: dict[str, list[PlanetaryEventState]] | None = None
    ray_degrees: int | None = None
    direction: int | None = None
    topology: str | None = None
    aspect: str | None = None
    datetime_utc: str | None = None


class PlanetaryUnresolvedInterval(PartialOutput):
    kind: str | None = None
    bodies: list[str] | None = None
    interval_tt: list[float] | None = None


class PlanetaryEventHistory(PartialOutput):
    apparent_position_policy: ApparentPositionPolicy | None = None
    ephemeris_reference_points: EphemerisReferencePoints | None = None
    longitude_motion: LongitudeMotionPolicy | None = None
    status: str | None = None
    method_id: str | None = None
    constant_velocity_projection: bool | None = None
    time_scale: str | None = None
    question_julian_day_tt: float | None = None
    window_tt: list[float] | None = None
    scan_step_days: float | None = None
    bodies: list[str] | None = None
    question_states: dict[str, PlanetaryEventState] | None = None
    events: list[PlanetaryEvent] | None = None
    unresolved_intervals: list[PlanetaryUnresolvedInterval] | None = None
    completeness_scope: str | None = None
    physical_ephemeris_source: PhysicalEphemerisSource | None = None
    longitude_frame: str | None = None
    unavailable_reason: str | None = None
    unavailable_code: str | None = None


class EventReception(PartialOutput):
    julian_day_tt: float | None = None
    root_bracket_tt: list[float] | None = None
    chart_sect: str | None = None
    reception: LillyReception | None = None
    endpoint_receptions: list[LillyReception] | None = None
    boundary_uncertainty: bool | None = None


class LillyEventPath(PartialOutput):
    mode: str | None = None
    actors: list[str] | None = None
    conditions: list[LillyCondition] | None = None
    sequence_conditions_satisfied: bool | None = None
    status: str | None = None
    event_receptions: list[EventReception] | None = None
    full_path_accepted: bool | None = None
    prior_principal_contact: PlanetaryEvent | None = None
    prior_carrier_contact: PlanetaryEvent | None = None
    future_contact: PlanetaryEvent | None = None
    transitions: list[PlanetaryEvent] | None = None
    intervening_contacts: list[PlanetaryEvent] | None = None
    collection_contacts: list[PlanetaryEvent] | None = None


class RefranationPattern(PartialOutput):
    applicant: str | None = None
    recipient: str | None = None
    station: PlanetaryEvent | None = None
    source_pages: list[int] | None = None
    scope: str | None = None


class ProhibitionPattern(PartialOutput):
    interposer: str | None = None
    applicant: str | None = None
    recipient: str | None = None
    first_contact: PlanetaryEvent | None = None
    second_contact: PlanetaryEvent | None = None
    source_pages: list[int] | None = None
    scope: str | None = None


class FrustrationPattern(PartialOutput):
    applicant: str | None = None
    recipient: str | None = None
    intervening_planet: str | None = None
    intervening_contact: PlanetaryEvent | None = None
    principal_contact: PlanetaryEvent | None = None
    source_pages: list[int] | None = None


class LillyEventPaths(PartialOutput):
    status: str | None = None
    paths: list[LillyEventPath] | None = None
    refranation_patterns: list[RefranationPattern] | None = None
    prohibition_patterns: list[ProhibitionPattern] | None = None
    frustration_patterns: list[FrustrationPattern] | None = None
    reception_epoch_policy: str | None = None
    source_pages: list[int] | None = None
    scope: str | None = None
    unavailable_reason: str | None = None


class LillyDwellingClause(PartialOutput):
    rule_id: str | None = None
    source_url: str | None = None
    source_pages: list[int] | None = None
    quesited_occupied_house: int | None = None
    quesited_in_first_house: bool | None = None
    dwelling_alone_sufficient: bool | None = None
    distinct_lunar_transfer_actors: bool | None = None
    moon_last_contact_is_quesited: bool | None = None
    moon_next_contact_is_querent: bool | None = None
    moon_separating_from_prior_source_ray_now: bool | None = None
    moon_applying_to_next_recipient_ray_now: bool | None = None
    lunar_sequence_subconditions_satisfied: bool | None = None
    named_necessary_conditions_satisfied: bool | None = None
    prior_lunar_contact: PlanetaryEvent | None = None
    next_lunar_contact: PlanetaryEvent | None = None
    matching_p126_event_path_indexes: list[int] | None = None
    event_history_status: str | None = None
    event_history_unavailable_reason: str | None = None
    event_history_window_tt: list[float] | None = None
    event_history_completeness_scope: str | None = None
    scope: str | None = None


class LillyConditions(PartialOutput):
    rule_id: str | None = None
    chart_sect: str | None = None
    coordinate_scope: str | None = None
    principal_reception: LillyPairReception | None = None
    p112_mutual_reception: LillyConditionalReading | None = None
    p126_127_dwelling: LillyDwellingClause | None = None
    routes: list[LillyRoute] | None = None
    event_paths: LillyEventPaths | None = None
    same_body_not_bilateral: bool | None = None
    scope: str | None = None


class HoraryRouteEvaluation(PartialOutput):
    mode: str | None = None
    actors: list[str] | None = None
    has_future_contact: bool | None = None
    unverified_conditions: list[str] | None = None
    refuted_conditions: list[str] | None = None


class HoraryPerfection(PartialOutput):
    before_ingress: bool | None = None
    intervening_contacts_count: int | None = None
    sequence_conditions_unverified: bool | None = None
    perfection_routes: list[str] | None = None
    verified_routes: list[HoraryRouteEvaluation] | None = None
    candidate_routes: list[HoraryRouteEvaluation] | None = None
    refuted_routes: list[HoraryRouteEvaluation] | None = None
    unverified_conditions: list[str] | None = None
    obstructions: list[str] | None = None
    principal_reception: LillyPairReception | None = None
    event_path_summary: list[dict[str, OpenJsonValue]] | None = None
    lilly_conditions: LillyConditions | None = None
    event_history: PlanetaryEventHistory | None = None
    status: str | None = None
    missing_conditions: list[str] | None = None


class HoraryStricture(PartialOutput):
    code: str | None = None
    detail: str | None = None
    source_pages: list[int] | None = None
    status: str | None = None
    exception_satisfied: bool | None = None
    exception_applicable: bool | None = None
    attributed_variant: bool | None = None


class LillyRadicalityReportedContext(PartialOutput):
    figure_origin: str | None = None
    very_young_querent_reported: bool | None = None
    rising_description_agreement_reported: bool | None = None
    age_degree_agreement_reported: bool | None = None
    event_time_certain_reported: bool | None = None
    principal_significators_very_strong_reported: bool | None = None
    seventh_cusp_afflicted_reported: bool | None = None
    seventh_lord_impeded_reported: bool | None = None
    seventh_lord_unfortunate_reported: bool | None = None
    equal_fortune_infortune_testimonies_reported: bool | None = None
    figure_origin_source: str | None = None
    provided_fields: list[str] | None = None
    verification_scope: str | None = None


class LillyHourAffinity(PartialOutput):
    hour_ruler: str | None = None
    ascendant_sign: str | None = None
    ascendant_lord: str | None = None
    chart_sect: str | None = None
    same_ruler: bool | None = None
    ascendant_triplicity: bool | None = None
    same_own_nature: bool | None = None
    selected_triplicity_lord: str | None = None
    listed_triplicity_lords: list[str] | None = None
    hour_ruler_in_any_listed_triplicity: bool | None = None
    hour_ruler_own_nature: list[str] | None = None
    ascendant_lord_own_nature: list[str] | None = None
    supported_under_declared_policy: bool | None = None
    triplicity_policy: str | None = None
    nature_policy: str | None = None
    source_pages: list[int] | None = None


class LillyRadicalityHourInputs(PartialOutput):
    status: str | None = None
    unavailable_reason: str | None = None
    hour: PlanetaryHours | None = None
    horizon_policy: str | None = None
    actual_solar_backend_verified: bool | None = None
    source_method_acceptance: bool | None = None
    epoch_jd_ut1: float | None = None
    geometric_chart_sect: str | None = None
    hour_and_geometric_sect_differ: bool | None = None
    sect_comparison_policy: str | None = None


class LillyConsideration(PartialOutput):
    code: str | None = None
    condition: str | None = None
    source_pages: list[int] | None = None
    condition_present: bool | None = None
    applicable: bool | None = None
    exception_satisfied: bool | None = None
    exception_applicable: bool | None = None
    attributed_variant: bool | None = None
    status: str | None = None
    inputs: dict[str, OpenJsonValue] | None = None


class HoraryDegreeGate(PartialOutput):
    early: bool | None = None
    late: bool | None = None
    early_exception_satisfied: bool | None = None
    late_exception_satisfied: bool | None = None
    certain_timed_event_exception: bool | None = None


class HoraryRadicality(PartialOutput):
    method_id: str | None = None
    source_url: str | None = None
    source_pages: list[int] | None = None
    clause_count: int | None = None
    clauses: list[LillyConsideration] | None = None
    hour_inputs: LillyRadicalityHourInputs | None = None
    hour_affinity: LillyHourAffinity | None = None
    reported_context: LillyRadicalityReportedContext | None = None
    ascendant_degree_gate: HoraryDegreeGate | None = None
    unknown_clauses: list[str] | None = None
    status: str | None = None
    house_policy: str | None = None
    house_system: str | None = None
    zodiac_type: str | None = None
    source_method_scope: str | None = None
    safe_to_judge: bool | None = None
    strictures: list[HoraryStricture] | None = None


class LillyOrbTable(PartialOutput):
    profile_id: str | None = None
    source_url: str | None = None
    source_pages: list[int] | None = None
    full_orbs_degrees: dict[str, float] | None = None
    moieties_degrees: dict[str, float] | None = None
    available_profiles: list[str] | None = None
    pair_rule: str | None = None
    boundary_convention: str | None = None
    default_selection_basis: str | None = None


class LillyFortitudeSample(PartialOutput):
    offset_days: float | None = None
    longitude: float | None = None


class LillyFortitudeMotion(PartialOutput):
    nominal_coordinate_check: str | None = None
    nominal_coordinate_roundoff_allowance_degrees: float | None = None
    direction: str | None = None
    daily_motion_degrees: float | None = None
    daily_motion_exact_degrees: str | None = None
    status: str | None = None
    samples: list[LillyFortitudeSample] | None = None
    instantaneous_speed_degrees_per_day: float | None = None
    source_model: str | None = None


class LillyFortitudeInputs(PartialOutput):
    status: str | None = None
    reason: str | None = None
    epoch_jd_tt: float | None = None
    motion: dict[str, LillyFortitudeMotion] | None = None
    north_node_longitude: float | None = None
    node_model: str | None = None
    star_longitudes: dict[str, float] | None = None
    star_position_policy: str | None = None
    daily_motion_policy: str | None = None
    day_interval_tt: list[float] | None = None
    longitude_frame: str | None = None
    physical_ephemeris_source: PhysicalEphemerisSource | None = None
    stars_profile: FixedStarProfile | None = None


class LillyFortitudeRow(PartialOutput):
    code: str | None = None
    group: str | None = None
    condition: str | None = None
    label_zh: str | None = None
    points: int | None = None
    applicable: bool | None = None
    satisfied: bool | None = None
    contribution: int | None = None
    status: str | None = None
    inputs: dict[str, OpenJsonValue] | None = None
    source_pages: list[int] | None = None


class LillyFortitudeAppliedCondition(PartialOutput):
    code: str | None = None
    label_zh: str | None = None
    contribution: int | None = None
    source_pages: list[int] | None = None


class LillyFortitudeSummary(PartialOutput):
    status: str | None = None
    known_fortitudes: int | None = None
    known_debilities: int | None = None
    known_balance: int | None = None
    literal_table_balance: int | None = None
    unknown_rows: list[str] | None = None
    applied_conditions: list[LillyFortitudeAppliedCondition] | None = None
    row_count: int | None = None


class LillyFortitudePlanet(LillyFortitudeSummary):
    rows: list[LillyFortitudeRow] | None = None
    inactive_row_codes: list[str] | None = None


class LillyFortitudes(PartialOutput):
    method_id: str | None = None
    source_url: str | None = None
    source_edition: str | None = None
    source_pages: list[int] | None = None
    row_count_per_planet: int | None = None
    row_catalog: dict[str, dict[str, OpenJsonValue]] | None = None
    planets: dict[str, LillyFortitudePlanet] | None = None
    summary: dict[str, LillyFortitudeSummary] | None = None
    physical_inputs: LillyFortitudeInputs | None = None
    solar_policy: dict[str, OpenJsonValue] | None = None
    zodiac_type: str | None = None
    house_system: str | None = None
    source_method_scope: str | None = None
    aggregation_policy: str | None = None
    source_conflicts: list[str] | None = None


class LillyFortuneFormula(PartialOutput):
    expression: str | None = None
    reverses_at_night: bool | None = None
    ascendant: float | None = None
    sun: float | None = None
    moon: float | None = None
    uses_physical_ascendant_not_first_cusp: bool | None = None
    source_pages: list[int] | None = None
    scope: str | None = None


class LillyFortune(LillyFortitudeSummary):
    method_id: str | None = None
    source_url: str | None = None
    source_pages: list[int] | None = None
    longitude: float | None = None
    exact_longitude: str | None = None
    sign: str | None = None
    degree_in_sign: float | None = None
    formula: LillyFortuneFormula | None = None
    house_assignment: LillyHouseAssignment | None = None
    bound_lord: str | None = None
    solar_state: str | None = None
    rows: list[LillyFortitudeRow] | None = None
    source_method_scope: str | None = None
    interpretation_policies: list[str] | None = None


class HoraryRuleProfile(AuditOutput):
    sign_relationship_policy: str | None = None
    radicality_policy: str | None = None
    cusp_virtue_policy: str | None = None
    fortune_policy: str | None = None
    fortitudes_policy: str | None = None
    orb_table: LillyOrbTable | None = None
    house_axis_policy: str | None = None
    essential_dignity_policy: str | None = None
    rule_id: str | None = None
    source_edition: str | None = None
    source_url: str | None = None
    chapter_pages: list[int] | None = None
    instantaneous_phase: str | None = None
    orb_policy: str | None = None
    moon_policy: str | None = None
    contact_status: str | None = None


class HoraryAntisciaContact(PartialOutput):
    source: str | None = None
    target: str | None = None
    aspect: str | None = None
    orb: float | None = Field(default=None, ge=0, le=180)


class Horary(SystemOutput):
    reference_geometry: dict[str, OpenJsonValue] | None = None
    backend_convention: dict[str, OpenJsonValue] | None = None
    fortune: LillyFortune | None = None
    fortitudes: LillyFortitudes | None = None
    calculation_basis: WesternCalculationBasis | None = None
    ephemeris_source_identity: dict[str, OpenJsonValue] | None = AUDIT_FACT
    rule_profile: HoraryRuleProfile | None = None
    category: str | None = None
    category_label: str | None = None
    turned_from_house: int | None = None
    turned_house: int | None = None
    ascendant: WesternPoint | None = None
    moon: HoraryMoon | None = None
    significators: Annotated[HorarySignificators | None, FULL_FACT] = None
    planets: dict[str, HoraryPlanet] | None = None
    chart_almuten: dict[str, OpenJsonValue] | None = None
    antiscia_contacts: list[HoraryAntisciaContact] | None = None
    perfection: HoraryPerfection | None = None
    quesited_house: int | None = None
    radicality: HoraryRadicality | None = None


class CivilDateParts(PartialOutput):
    year: int | None = None
    month: int | None = None
    day: int | None = None


class CivilClockParts(PartialOutput):
    hour: int | None = None
    minute: int | None = None
    second: int | None = None


class WesternCivilCalendarConversion(PartialOutput):
    method_id: str | None = None
    input_calendar: str | None = None
    input_date: CivilDateParts | None = None
    input_clock: CivilClockParts | None = None
    normalized_calendar: str | None = None
    normalized_local_datetime: str | None = None
    normalized_date_representable: bool | None = None
    normalized_local_datetime_scope: str | None = None
    date_label_jdn: int | None = None
    date_label_jdn_scope: str | None = None
    same_label_gregorian_date_valid: bool | None = None
    same_label_gregorian_offset_days: int | None = None
    calendar_conversion_performed: bool | None = None
    clock_preserved: bool | None = None
    automatic_regional_reform_applied: bool | None = None
    year_numbering: str | None = None
    calendar_selection_source: str | None = None
    timezone_order: str | None = None
    historical_clock_reconstruction_performed: bool | None = None
    scope: str | None = None


class WesternHourOriginConversion(PartialOutput):
    method_id: str | None = None
    input_hour_origin: str | None = None
    input_calendar: str | None = None
    input_date: CivilDateParts | None = None
    input_clock: CivilClockParts | None = None
    source_date_label_jdn: int | None = None
    source_date_gregorian_representable: bool | None = None
    calendar_normalized_label: str | None = None
    normalized_wall_calendar: str | None = None
    normalized_wall_datetime: str | None = None
    normalized_date_label_jdn: int | None = None
    day_carry: int | None = None
    nominal_label_shift_minutes: int | None = None
    normalization_performed: bool | None = None
    physical_duration_applied: bool | None = None
    timezone_applied: bool | None = None
    source_clock_identification_performed: bool | None = None
    selection_source: str | None = None
    rule_source: str | None = None
    rule_source_url: str | None = None
    source_pages: list[int] | None = None
    scope: str | None = None


class EventSolarObservation(PartialOutput):
    phase: str | None = None
    julian_day_ut1: float | None = None
    julian_day_tt: float | None = None
    source_index: int | None = None


class EventSolarSources(PartialOutput):
    status: str | None = None
    physical_ephemeris_sources: list[PhysicalEphemerisSource] | None = None
    has_unidentified_sources: bool | None = None
    observations: list[EventSolarObservation] | None = None
    scope: str | None = None


class EventSolarConversion(BirthClockConversion):
    solar_source_comparison: EventSolarSources | None = None


class EventClockChartComparison(PartialOutput):
    status: str | None = None
    chart_sun_source: PhysicalEphemerisSource | None = None
    has_unidentified_sources: bool | None = None
    scope: str | None = None


class WesternEventClockConversion(PartialOutput):
    ut1_reference: C04UT1Evidence | None = None
    method_id: str | None = None
    input_hour_origin: str | None = None
    hour_origin_conversion: WesternHourOriginConversion | None = None
    input_clock_basis: str | None = None
    input_wall_datetime: str | None = None
    input_granularity: str | None = None
    input_timezone: str | None = None
    effective_civil_timezone: str | None = None
    timezone_selection_source: str | None = None
    chart_timezone: str | None = None
    converted_utc: str | None = None
    utc_representation: WesternUTCRepresentation | None = None
    julian_day_tt: float | None = None
    julian_day_ut1: float | None = None
    time_scale_method: str | None = None
    modeled_solar_conversion_performed: bool | None = None
    source_clock_identification_performed: bool | None = None
    solar_conversion: EventSolarConversion | None = None
    clock_chart_source_comparison: EventClockChartComparison | None = None
    scope: str | None = None


class ReturnMoment(PartialOutput):
    datetime_utc: str | None = None
    datetime_local: str | None = None
    julian_day_tt: float | None = None
    utc_representation: WesternUTCRepresentation | None = None


class PlanetReturn(PartialOutput):
    id: str | None = None
    label_zh: str | None = None
    natal_position: WesternPoint | None = None
    most_recent_return: ReturnMoment | None = None
    next_return: ReturnMoment | None = None
    returns_in_window: list[ReturnMoment] | None = None
    returns_total_count: int | None = None
    returns_truncated: bool | None = None


class ExtraReturns(SystemOutput):
    ephemeris_model: str | None = AUDIT_FACT
    calculation_basis: WesternCalculationBasis | None = None
    reference_datetime: str | None = None
    returns: Annotated[list[PlanetReturn] | None, FULL_FACT] = None
    window_start: str | None = None
    window_end: str | None = None


class Mundane(SystemOutput):
    calculation_basis: WesternCalculationBasis | None = None
    ingress_term: Annotated[str | None, FULL_FACT] = None
    ingress_datetime_local: str | None = None
    ingress_datetime_utc: str | None = None
    ascendant: WesternPoint | None = None
    midheaven: WesternPoint | None = None
    points: Annotated[dict[str, WesternPoint] | None, FULL_FACT] = None


class ElectionFactor(PartialOutput):
    code: str | None = None
    id: str | None = None
    resolved_hit_axes: list[str] | None = None


class ElectionPlanet(PartialOutput):
    id: str | None = None
    sign: str | None = None
    longitude: float | None = None
    longitude_speed: float | None = None
    retrograde: bool | None = None
    house: int | None = None
    dignity: str | None = None
    dignity_scope: str | None = None


class ElectionAxes(PartialOutput):
    ascendant_longitude: float | None = None
    midheaven_longitude: float | None = None
    first_house_cusp: float | None = None
    tenth_house_cusp: float | None = None
    policy: str | None = None


class ElectionMoon(PartialOutput):
    sign: str | None = None
    sign_zh: str | None = None
    longitude: float | None = None
    void_of_course: bool | None = None
    phase: str | None = None
    elongation_degrees: float | None = None
    solar_condition: str | None = None
    motion_basis: HoraryMotionBasis | None = None
    next_applying_aspect: dict[str, OpenJsonValue] | None = None


class ElectionAscendant(PartialOutput):
    sign: str | None = None
    sign_zh: str | None = None
    longitude: float | None = None
    ruler: str | None = None
    ruler_label: str | None = None
    ruler_dignity: str | None = None


class ElectionUnresolvedFactor(PartialOutput):
    code: str | None = None
    reason: str | None = None


class ElectionHouseSignificator(PartialOutput):
    house: int | None = None
    reference_point: str | None = None
    role_in_source: str | None = None
    longitude: float | None = None
    sign: str | None = None
    ruler: str | None = None
    ruler_state: ElectionPlanet | None = None


class ElectionMarriageParty(PartialOutput):
    role_in_source: str | None = None
    natural_significator: str | None = None
    lunar_contact_role: str | None = None
    lunar_significator: str | None = None
    contact_order_established: bool | None = None
    contact: PlanetaryEvent | None = None


class ElectionMarriageSignificators(PartialOutput):
    method_id: str | None = None
    status: str | None = None
    author: str | None = None
    edition: str | None = None
    source_url: str | None = None
    source_pages: list[int] | None = None
    facsimile_url: str | None = None
    facsimile_pdf_pages: list[int] | None = None
    source_basis: str | None = None
    house_system: str | None = None
    zodiac_type: str | None = None
    houses: list[ElectionHouseSignificator] | None = None
    parties: list[ElectionMarriageParty] | None = None
    event_history: PlanetaryEventHistory | None = None
    scope: str | None = None


class ElectionCandidateWindow(PartialOutput):
    datetime: str | None = None
    offset_hours: int | None = None
    moon_void_of_course: bool | None = None
    planetary_hour_match: bool | None = None
    factor_codes: list[str] | None = None
    unresolved_factor_codes: list[str] | None = None


class Election(PartialOutput):
    reference_geometry: dict[str, OpenJsonValue] | None = None
    backend_convention: dict[str, OpenJsonValue] | None = None
    system: str | None = None
    system_label: str | None = None
    significator: str | None = None
    significator_label: str | None = None
    planets: dict[str, ElectionPlanet] | None = None
    axes: ElectionAxes | None = None
    calculation_basis: WesternCalculationBasis | None = None
    moon: ElectionMoon | None = None
    ascendant: ElectionAscendant | None = None
    unresolved_factors: list[ElectionUnresolvedFactor] | None = None
    marriage_significators: ElectionMarriageSignificators | None = None
    topic_id: str | None = None
    topic_label: str | None = None
    topic_house: int | None = None
    factors: list[ElectionFactor] | None = None
    candidate_windows: list[ElectionCandidateWindow] | None = None
    candidate_windows_total_count: int | None = None
    candidate_windows_truncated: bool | None = None


class MundaneIngressChartOutput(Mundane, ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: WesternEventAnalysisContext | None = None
    analysis_type: str | None = None
    engine: str | None = None


class PlanetaryReturnsOutput(ExtraReturns, ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: WesternEventAnalysisContext | None = None
    analysis_type: str | None = None
    engine: str | None = None


class HoraryChartOutput(Horary, ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: WesternEventAnalysisContext | None = None
    analysis_type: str | None = None
    calendar_conversion: WesternCivilCalendarConversion | None = None
    clock_conversion: WesternEventClockConversion | None = None
    engine: str | None = None
    perfection: Annotated[HoraryPerfection | None, FULL_FACT] = None


class EvaluateElectionTimeOutput(Election, ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: WesternEventAnalysisContext | None = None
    analysis_type: str | None = None
    calendar_conversion: WesternCivilCalendarConversion | None = None
    clock_conversion: WesternEventClockConversion | None = None
    engine: str | None = None
    system: Annotated[str | None, FULL_FACT] = None
    topic_id: Annotated[str | None, FULL_FACT] = None
    moon: Annotated[ElectionMoon | None, FULL_FACT] = None
    planetary_hour: dict[str, OpenJsonValue] | None = None
    planetary_hour_match: bool | None = None


class WesternEventChartOutput(SystemOutput, ProjectedOutput):
    """Unified output contract for horary, election, and mundane ingress charts."""

    run_metadata: RunMetadata | None = None
    analysis_context: Annotated[WesternEventAnalysisContext | None, FULL_FACT] = None
    analysis_type: str | None = None
    calendar_conversion: WesternCivilCalendarConversion | None = None
    clock_conversion: WesternEventClockConversion | None = None
    engine: str | None = None
    calculation_basis: WesternCalculationBasis | None = None
    # shared / overlapping shape across event_kind variants
    reference_geometry: dict[str, OpenJsonValue] | None = None
    backend_convention: dict[str, OpenJsonValue] | None = None
    ascendant: WesternPoint | ElectionAscendant | None = None
    midheaven: WesternPoint | None = None
    moon: HoraryMoon | ElectionMoon | None = None
    planets: dict[str, HoraryPlanet] | dict[str, ElectionPlanet] | None = None
    # horary
    fortune: LillyFortune | None = None
    fortitudes: LillyFortitudes | None = None
    ephemeris_source_identity: dict[str, OpenJsonValue] | None = AUDIT_FACT
    rule_profile: HoraryRuleProfile | None = None
    category: str | None = None
    category_label: str | None = None
    turned_from_house: int | None = None
    turned_house: int | None = None
    significators: HorarySignificators | None = None
    chart_almuten: dict[str, OpenJsonValue] | None = None
    antiscia_contacts: list[HoraryAntisciaContact] | None = None
    perfection: HoraryPerfection | None = None
    quesited_house: int | None = None
    radicality: HoraryRadicality | None = None
    # election
    system: str | None = None
    system_label: str | None = None
    significator: str | None = None
    significator_label: str | None = None
    axes: ElectionAxes | None = None
    unresolved_factors: list[ElectionUnresolvedFactor] | None = None
    marriage_significators: ElectionMarriageSignificators | None = None
    topic_id: str | None = None
    topic_label: str | None = None
    topic_house: int | None = None
    factors: list[ElectionFactor] | None = None
    candidate_windows: list[ElectionCandidateWindow] | None = None
    candidate_windows_total_count: int | None = None
    candidate_windows_truncated: bool | None = None
    planetary_hour: dict[str, OpenJsonValue] | None = None
    planetary_hour_match: bool | None = None
    # mundane_ingress
    ingress_term: str | None = None
    ingress_datetime_local: str | None = None
    ingress_datetime_utc: str | None = None
    points: dict[str, WesternPoint] | None = None


class SkyCalendarContext(PartialOutput):
    start_date: str | None = None
    end_date: str | None = None
    timezone: str | None = None
    zodiac_type: str | None = None
    bodies: list[str] | None = None
    event_types: list[str] | None = None
    include_lunar_aspects: bool | None = None
    mundane_aspect_policy: str | None = None


class SkyCalendarCounts(PartialOutput):
    ingress: int | None = None
    station: int | None = None
    lunation: int | None = None
    eclipse: int | None = None
    mundane_aspect: int | None = None


class SkyCalendarEvent(PartialOutput):
    event_type: (
        Literal["ingress", "station", "lunation", "eclipse", "mundane_aspect"] | None
    ) = None
    at_utc: str | None = None
    at_local: str | None = None
    body: str | None = None
    from_sign: str | None = None
    to_sign: str | None = None
    sign: str | None = None
    sign_zh: str | None = None
    longitude: float | None = None
    retrograde: bool | None = None
    station_type: Literal["station_retrograde", "station_direct"] | None = None
    phase: Literal["new_moon", "first_quarter", "full_moon", "last_quarter"] | None = (
        None
    )
    phase_zh: str | None = None
    eclipse_body: Literal["solar", "lunar"] | None = None
    eclipse_kind: str | None = None
    eclipse_kind_zh: str | None = None
    obscuration: float | None = None
    body_a: str | None = None
    body_b: str | None = None
    aspect: str | None = None
    aspect_zh: str | None = None
    body_a_longitude: float | None = None
    body_a_sign: str | None = None
    body_a_retrograde: bool | None = None
    body_b_longitude: float | None = None
    body_b_sign: str | None = None
    body_b_retrograde: bool | None = None


class SkyCalendarBasis(AuditOutput):
    ephemeris_models: list[str] | None = None
    ephemeris_summary: str | None = None
    eclipse_and_lunation_engine: str | None = None
    downgraded_ephemeris: bool | None = None


class SkyCalendarOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_type: str | None = None
    analysis_context: Annotated[SkyCalendarContext | None, FULL_FACT] = None
    active_retrogrades_at_start: list[str] | None = None
    event_counts: SkyCalendarCounts | None = None
    events_total_count: int | None = None
    events_truncated: bool | None = None
    events: list[SkyCalendarEvent] | None = None
    calculation_basis: SkyCalendarBasis | None = AUDIT_FACT
