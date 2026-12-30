"""Output contracts for Jyotish (Indian astrology and Dashas)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from fatebridge.core.contracts.astro import (
    ChartPerson,
    _BodyMotion,
    _LonId,
    _ProfileEphemerisBase,
    _SignPair,
    _SolarEventModelMeta,
    _WindowRange,
)
from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.common import AnalysisContext
from fatebridge.core.contracts.midpoints import (
    NativeCoordinateContext,
    NativeExecutionContext,
    SolarPositionBody,
    _JulianDayPair,
    _MethodScope,
    _StatusScope,
)
from fatebridge.core.receipt_models import Object, RunMetadata


class _AscendantContext(PartialOutput):
    ascendant_status: str | None = None
    ascendant_resolved: bool | None = None
    angle_definition: Object | None = None


class _ShadbalaBase(_AscendantContext):
    status: str | None = None


class _PanchangaEndInfo(PartialOutput):
    end_utc: str | None = None
    end_method: PanchangaEndMethod | None = None
    end_source: str | None = None


class _PanchangaTimed(_PanchangaEndInfo):
    name: str | None = None
    label_zh: str | None = None
    fraction_elapsed: float | None = None


class _TrikonaSteps(PartialOutput):
    status: str | None = None
    trikona: list[int] | None = None
    trikona_steps: list[Object] | None = None
    coowned_steps: list[Object] | None = None


class _AshtakavargaSource(PartialOutput):
    method_id: str | None = None
    source_id: str | None = None
    source_section: str | None = None
    rule_ids: list[str] | None = None


class _AshtakavargaGrid(PartialOutput):
    input_sign_indices: dict[str, int] | None = None
    prastara: dict[str, dict[str, list[int]]] | None = None
    bhinna: dict[str, list[int]] | None = None
    samudaya: list[int] | None = None
    bhinna_totals: dict[str, int] | None = None
    samudaya_total: int | None = None
    chart_method: str | None = None
    chart_rule_ids: list[str] | None = None
    input_claims: list[Object] | None = None


class _BavOrderBase(PartialOutput):
    contributor_order: list[str] | None = None
    target_order: list[str] | None = None
    samudaya_targets: list[str] | None = None
    notation: Object | None = None
    reductions_applied: bool | None = None


class JyotishDignity(PartialOutput):
    state: str | None = None
    own_sign: bool | None = None
    rule_id: str | None = None
    scope: str | None = None


class JyotishPoint(_LonId, _SignPair, _BodyMotion):
    label_zh: str | None = None
    longitude_range: dict[str, float] | None = None
    rashi_invariant: bool | None = None
    rashi_candidates: list[str] | None = None
    nakshatra_invariant: bool | None = None
    nakshatra_candidates: list[Object] | None = None
    degree_in_sign: float | None = None
    house: int | None = None
    status: str | None = None
    ascendant_resolved: bool | None = None
    dignity: JyotishDignity | None = None
    physical_state: Object | None = None
    native_position_interpretation: SolarPositionBody | None = None
    dispositor_relationship: Object | None = None


class JyotishHouse(PartialOutput):
    house: int | None = None
    sign: str | None = None
    lord: str | None = None
    lord_house: int | None = None
    lord_dignity: JyotishDignity | None = None
    occupants: list[str] | None = None


class GrahaAspect(PartialOutput):
    from_planet: str | None = None
    from_house: int | None = None
    distance: int | None = None
    target_house: int | None = None
    target_planets: list[str] | None = None
    rule_id: str | None = None


class VargaChart(_AscendantContext):
    division: int | None = None
    method: str | None = None
    coordinate_scope: str | None = None
    ascendant: JyotishPoint | None = None
    planets: list[JyotishPoint] | None = None
    houses: list[JyotishHouse] | None = None
    graha_aspects: list[GrahaAspect] | None = None
    rule_ids: list[str] | None = None


class VargaCharts(PartialOutput):
    d1: VargaChart | None = None
    d2: VargaChart | None = None
    d3: VargaChart | None = None
    d4: VargaChart | None = None
    d7: VargaChart | None = None
    d9: VargaChart | None = None
    d10: VargaChart | None = None
    d12: VargaChart | None = None
    d16: VargaChart | None = None
    d20: VargaChart | None = None
    d24: VargaChart | None = None
    d27: VargaChart | None = None
    d30: VargaChart | None = None
    d40: VargaChart | None = None
    d45: VargaChart | None = None
    d60: VargaChart | None = None


class Nakshatra(PartialOutput):
    index: int | None = None
    name: str | None = None
    lord: str | None = None
    pada: int | None = None
    fraction_elapsed: float | None = None
    status: str | None = None
    ascendant_resolved: bool | None = None


PanchangaEndMethod = Literal["ephemeris_root", "linear_rate_estimate", "unavailable"]


class PanchangaTithi(_PanchangaTimed):
    number: int | None = None
    paksha: str | None = None
    paksha_zh: str | None = None
    lord: str | None = None
    elongation_degrees: float | None = None


class PanchangaVara(PartialOutput):
    status: str | None = None
    index: int | None = None
    name: str | None = None
    weekday: str | None = None
    label_zh: str | None = None
    lord: str | None = None
    opening_local_mean_date: str | None = None
    opening_sunrise_jd_ut1: float | None = None
    sunrise_utc: str | None = None
    sunset_utc: str | None = None
    before_local_sunrise: bool | None = None
    basis: str | None = None


class PanchangaNakshatra(Nakshatra, _PanchangaEndInfo):
    pass


class PanchangaYoga(_PanchangaTimed):
    number: int | None = None
    lunisolar_sum_degrees: float | None = None


class PanchangaKarana(_PanchangaTimed):
    half_tithi_index: int | None = None
    kind: str | None = None


class Panchanga(PartialOutput):
    method_id: str | None = None
    tithi: PanchangaTithi | None = None
    vara: PanchangaVara | None = None
    nakshatra: PanchangaNakshatra | None = None
    yoga: PanchangaYoga | None = None
    karana: PanchangaKarana | None = None


class JyotishProfile(_ProfileEphemerisBase, _JulianDayPair, _AscendantContext):
    engine: str | None = None
    native_execution_context: NativeExecutionContext | None = None
    native_coordinate_contexts: dict[str, NativeCoordinateContext] | None = None
    local_apparent_sidereal_meridian_degrees: float | None = Field(
        default=None,
        ge=0,
        lt=360,
        description="Local apparent sidereal meridian in right-ascension degrees, not the ecliptic MC longitude.",
    )
    ayanamsa: str | None = None
    ayanamsa_id: str | None = None
    position_method: str | None = None
    swisseph_version: str | None = None
    ephemeris_models: list[str] | None = None
    physical_backend_policy: str | None = None
    ephemeris_by_body: dict[str, str] | None = None
    physical_ephemeris_source: str | None = None
    native_node_return_flags: dict[str, int] | None = None
    ephemeris_quality: Object | None = None
    julian_day_utc: float | None = None
    time_scale_context: Object | None = None
    time_conversion: str | None = None
    clock: str | None = None
    clock_context: Object | None = None
    ruleset_id: str | None = None
    saptavargaja_profile: str | None = None
    drekkana_profile: str | None = None
    cheshta_model: str | None = None


class SthanaValues(PartialOutput):
    uchcha_bala: float | None = None
    saptavargaja_bala: float | None = None
    ojayugma_bala: float | None = None
    kendradi_bala: float | None = None
    drekkana_bala: float | None = None
    total_virupa: float | None = None
    total_rupa: float | None = None


class SthanaBala(_ShadbalaBase):
    profile: Object | None = None
    unit: str | None = None
    components: list[str] | None = None
    summary: dict[str, SthanaValues] | None = None
    evidence: dict[str, Object] | None = None
    profile_comparison: Object | None = None
    drekkana_profile_comparison: Object | None = None
    source_reading_conflicts: list[Object] | None = None
    comparison_scope: str | None = None
    excluded_points: list[str] | None = None
    remaining_shadbala: list[str] | None = None
    shadbala_status: str | None = None
    rule_ids: list[str] | None = None


class BalaComponent(_ShadbalaBase):
    method: str | None = None
    unit: str | None = None
    source_id: str | None = None
    source_section: str | None = None
    summary: dict[str, float | None] | None = None
    evidence: dict[str, Object] | None = None
    basis: Object | None = None
    rule_ids: list[str] | None = None


class ConditionalDrik(BalaComponent):
    conditional_targets: list[str] | None = None
    natures: dict[str, str] | None = None
    scenarios: dict[str, Object] | None = None
    matrix: dict[str, dict[str, float]] | None = None
    nature_context: Object | None = None
    calculation_scope: str | None = None
    endpoint_convention: str | None = None
    source_disagreements: list[str] | None = None
    source_witness: Object | None = None
    source_reading_conflicts: list[Object] | None = None
    alternative_source_witnesses: dict[str, Object] | None = None


class SupportingSolarEvent(_JulianDayPair):
    kind: str | None = None
    ephemeris_model: str | None = None


class SolarNoEventSearch(PartialOutput):
    search_jd_ut1: float | None = None
    kind: str | None = None


class SolarEventEnumeration(PartialOutput):
    method: str | None = None
    partition_hours: float | None = None
    scope: str | None = None


class SupportingSolarEvents(_SolarEventModelMeta):
    events: list[SupportingSolarEvent] | None = None
    ephemeris_policy: str | None = None
    no_event_searches: list[SolarNoEventSearch] | None = None
    search_start_jd_ut1: float | None = None
    search_end_jd_ut1: float | None = None
    enumeration: SolarEventEnumeration | None = None
    definition: str | None = None
    search_window_hours: float | None = None
    scope: str | None = None


class TemporalBala(BalaComponent):
    arithmetic_policy: str | None = None
    conditional_targets: list[str] | None = None
    model_context: Object | None = None
    temporal_scope: str | None = None
    components: dict[str, Object] | None = None
    scenarios: dict[str, Object] | None = None
    war_pairs: list[Object] | None = None
    missing_components: list[str] | None = None
    missing_planets: list[str] | None = None
    calendar_context: Object | None = None
    solar_context: Object | None = None
    solar_events: SupportingSolarEvents | None = None
    source_disagreements: list[str] | None = None


class ShadbalaAssessment(_ShadbalaBase, _StatusScope):
    computed: list[str] | None = None
    conditional: list[str] | None = None
    partial: list[str] | None = None
    missing: list[str] | None = None
    total_virupa: dict[str, float | None] | float | None = None
    total_rupa: dict[str, float | None] | None = None
    required_rupa: dict[str, float] | None = None
    is_strong: dict[str, bool | None] | None = None
    ishta_kashta: dict[str, Object] | None = None


class JyotishStrengths(_AscendantContext):
    sthana_bala: SthanaBala | None = None
    dig_bala: BalaComponent | None = None
    naisargika_bala: BalaComponent | None = None
    drik_bala: ConditionalDrik | None = None
    kala_bala: TemporalBala | None = None
    cheshta_bala: TemporalBala | None = None
    shadbala_assessment: ShadbalaAssessment | None = None
    bhava_bala: list[Object] | None = None


class PindaRow(_TrikonaSteps):
    sodhita: list[int | None] | None = None
    source_ambiguities: list[Object] | None = None
    rasi_multipliers: list[int] | None = None
    rasi_terms: list[int | None] | None = None
    graha_terms: list[Object] | None = None
    rasi_pinda: int | None = None
    graha_pinda: int | None = None
    sodhya_pinda: int | None = None


class AiyarReductionRow(_TrikonaSteps, _MethodScope, _StatusScope):
    source_id: str | None = None
    occupied_sign_indices: list[int] | None = None
    sodhita: list[int] | None = None
    reduced_sum: int | None = None


class AiyarReductionComparison(_AshtakavargaSource):
    input_sign_indices: dict[str, int] | None = None
    targets: dict[str, AiyarReductionRow] | None = None
    rao_default_replaced: bool | None = None
    input_scope: str | None = None


class PindaAnalysis(_AshtakavargaSource):
    status: str | None = None
    occupancy_planets: list[str] | None = None
    input_sign_indices: dict[str, int] | None = None
    input_bhinna_totals: dict[str, int] | None = None
    targets: dict[str, PindaRow] | None = None
    source_profile_comparison: dict[str, AiyarReductionComparison] | None = None
    unreduced_tables_preserved: bool | None = None
    assumptions: list[str] | None = None
    basis_bhinna_rule_id: str | None = None
    bhinna_fact_path: str | None = None


class BavSourceDifference(PartialOutput):
    default_source_id: str | None = None
    same_input_sign_indices: bool | None = None
    bhinna_different_sign_indices: dict[str, list[int]] | None = None
    samudaya_different_sign_indices: list[int] | None = None
    scope: str | None = None


class AiyarBavProfile(_AshtakavargaSource, _AshtakavargaGrid, _BavOrderBase):
    status: str | None = None
    reduction_analysis: AiyarReductionComparison | None = None
    comparison_to_default: BavSourceDifference | None = None


class AshtakavargaChart(_AshtakavargaGrid):
    profile: str | None = None
    pinda: dict[str, Object] | None = None
    reduction_analysis: PindaAnalysis | None = None
    source_profile_comparison: dict[str, AiyarBavProfile] | None = None


class Ashtakavarga(_AshtakavargaSource, _ShadbalaBase, _BavOrderBase):
    profile: str | None = None
    reference_instant: str | None = None
    sign_order: list[str] | None = None
    charts: dict[str, AshtakavargaChart] | None = None
    not_computed: list[str] | None = None


class JyotishIndia(PartialOutput):
    ayanamsa: str | None = None
    ayanamsa_degrees: float | None = None
    moon_nakshatra: str | None = None
    moon_nakshatra_invariant: bool | None = None
    moon_nakshatra_candidates: list[Object] | None = None
    rising_nakshatra: str | None = None
    rising_nakshatra_status: str | None = None
    ascendant_status: str | None = None
    angle_definition: Object | None = None
    status: str | None = None
    unavailable_fields: list[str] | None = None
    sampling_policy: str | None = None
    evaluated_instants: list[str] | None = None
    ruleset_id: str | None = None
    profile: JyotishProfile | None = None
    panchanga: Panchanga | None = None
    nakshatras: dict[str, Nakshatra] | None = None
    houses: list[JyotishHouse] | None = None
    planets: list[JyotishPoint] | None = None
    charts: VargaCharts | None = None
    bhava_chalit: Object | None = None
    strengths: JyotishStrengths | None = None
    ashtakavarga: Ashtakavarga | None = None
    yogas: Object | None = None
    chara_karakas: list[Object] | None = None
    arudha_padas: Object | None = None
    upagrahas: Object | None = None
    birth_time_sensitivity: Object | None = None
    coverage: dict[str, list[str]] | Object | None = None


class DashaPeriod(PartialOutput):
    lord: str | None = None
    major_lord: str | None = None
    start: str | None = None
    end: str | None = None
    duration_years: float | None = None


class Pratyantardasha(DashaPeriod):
    antardasha_lord: str | None = None


class Antardasha(DashaPeriod):
    pratyantardashas: list[Pratyantardasha] | None = None


class Mahadasha(DashaPeriod):
    antardashas: list[Antardasha] | None = None


class DashaLevel(DashaPeriod):
    level: int | None = None
    name: str | None = None
    abbreviation: str | None = None
    lord_chain: list[str] | None = None
    duration_years_fraction: list[int] | None = None


class DashaSiblings(PartialOutput):
    level: int | None = None
    parent_lord_chain: list[str] | None = None
    periods: list[DashaLevel] | None = None


class DashaExactFraction(PartialOutput):
    numerator: str | None = Field(default=None, pattern=r"^-?(0|[1-9][0-9]*)$")
    denominator: str | None = Field(default=None, pattern=r"^[1-9][0-9]*$")


class DashaEpochContext(PartialOutput):
    reference_epoch_utc: str | None = None
    complete_major_start_offset_microseconds_fraction: DashaExactFraction | None = None
    quantization_method_id: str | None = None
    source_id: str | None = None


class DashaSubdivisions(_MethodScope):
    depth: int | None = None
    source_id: str | None = None
    rule_ids: list[str] | None = AUDIT_FACT
    current_levels: list[DashaLevel] | None = None
    siblings_by_level: list[DashaSiblings] | None = None
    year_basis: str | None = None
    rounding_policy: str | None = None
    epoch_context: DashaEpochContext | None = None


class DashaSeed(Nakshatra):
    moon_longitude: float | None = None


class DashaBirthBalance(PartialOutput):
    lord: str | None = None
    elapsed_years: float | None = None
    remaining_years: float | None = None
    elapsed_microseconds: int | None = None
    remaining_microseconds: int | None = None
    major_start: str | None = None
    major_end: str | None = None


class Vimshottari(_WindowRange):
    method_id: str | None = None
    ephemeris_model: str | None = AUDIT_FACT
    year_basis: str | None = None
    year_days: float | None = None
    analysis_datetime: str | None = None
    seed: DashaSeed | None = None
    birth_balance: DashaBirthBalance | None = None
    current_major: DashaPeriod | None = None
    current_sub: DashaPeriod | None = None
    subdivisions: DashaSubdivisions | None = None
    timeline: list[Mahadasha] | None = None
    timeline_scope: Object | None = None
    birth_time_sensitivity: Object | None = None
    rule_ids: list[str] | None = AUDIT_FACT
    ephemeris_models: list[str] | None = AUDIT_FACT


class VedicChartOutput(JyotishIndia, ProjectedOutput):
    run_metadata: RunMetadata | None = None
    ayanamsa: Annotated[str | None, FULL_FACT] = None
    charts: Annotated[VargaCharts | None, FULL_FACT] = None
    person_info: Annotated[ChartPerson | None, FULL_FACT] = None
    birth_time_window: Object | None = None
    coverage: dict[str, list[str]] | Object | None = None


class VimshottariDashaOutput(Vimshottari, ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Literal["complete", "partial"] | None = None
    unavailable_fields: list[str] | None = None
    coverage: Object | None = None
    birth_time_window: Object | None = None
    ephemeris_model: str | None = None
    ephemeris_models: list[str] | None = None
    clock_precision_note: str | None = None
    analysis_context: AnalysisContext | None = None
    ashtottari: Object | None = None
    chara: Object | None = None
    person_info: Annotated[ChartPerson | None, FULL_FACT] = None
    timeline: Annotated[list[Mahadasha] | None, FULL_FACT] = None
    yogini: Object | None = None
