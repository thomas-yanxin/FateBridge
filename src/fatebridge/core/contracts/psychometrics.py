"""Public output contracts for psychometric assessments."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import JsonValue

from fatebridge.core.contracts.base import (
    FULL_FACT,
    AuditOutput,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.epistemic import PsychometricCoverageOutput
from fatebridge.core.psychometrics.engine import DimensionStatus, Keying, ScaleStatus
from fatebridge.core.psychometrics.enneagram import (
    EnneagramCenter,
    EnneagramTypeKey,
    HarmonicGroup,
    HornevianGroup,
    ObjectRelationsGroup,
)
from fatebridge.core.psychometrics.ipip_big_five import BigFiveDomain
from fatebridge.core.psychometrics.jungian_type import (
    ClarityBand,
    JungianAxis,
    TemperamentCode,
)
from fatebridge.core.psychometrics.romantic_competence import (
    AttachmentQuadrant,
    RomanticDimension,
)
from fatebridge.core.receipt_models import RunMetadata


class ScaleProvenanceBase(AuditOutput):
    """Shared Tier-2 scholarly/engineering provenance fields for psychometric scales."""

    method_id: str | None = None
    scale_id: str | None = None
    scale_name: str | None = None
    scale_name_zh: str | None = None
    author: str | None = None
    references: list[str] | None = None
    license: str | None = None
    scale_url: str | None = None
    scoring_url: str | None = None
    response_scale: dict[str, str] | None = None
    reverse_scoring_rule: str | None = None
    missing_item_policy: str | None = None
    total_items: int | None = None


class ResponseDiagnosticsOutput(PartialOutput):
    answered_count: int | None = None
    raw_mean: float | None = None
    raw_std: float | None = None
    min_value: int | None = None
    max_value: int | None = None
    distinct_values_used: int | None = None
    midpoint_ratio: float | None = None
    extreme_response_ratio: float | None = None
    all_answered_identical: bool | None = None
    is_straightlined: bool | None = None
    max_consecutive_identical_run: int | None = None


class IpipScaleProvenance(ScaleProvenanceBase):
    domains: dict[str, dict[str, JsonValue]] | None = None
    min_answered_per_domain: int | None = None
    items_per_domain: int | None = None


class IpipItemDefinitionOutput(PartialOutput):
    item_id: Annotated[int | None, FULL_FACT] = None
    domain: Annotated[BigFiveDomain | None, FULL_FACT] = None
    keying: Annotated[Keying | None, FULL_FACT] = None
    text: Annotated[str | None, FULL_FACT] = None
    gloss_zh: Annotated[str | None, FULL_FACT] = None


class IpipDomainScoreOutput(PartialOutput):
    domain: BigFiveDomain | None = None
    domain_label_zh: str | None = None
    factor: int | None = None
    status: DimensionStatus | None = None
    answered_count: int | None = None
    missing_count: int | None = None
    total_items: int | None = None
    missing_item_ids: list[int] | None = None
    raw_sum: int | None = None
    prorated_sum: float | None = None
    mean: float | None = None
    pomp_score: float | None = None


class IpipNeuroticismMirrorOutput(PartialOutput):
    source_domain: Literal["emotional_stability"] | None = None
    label: str | None = None
    label_zh: str | None = None
    status: DimensionStatus | None = None
    mean: float | None = None
    prorated_sum: float | None = None
    pomp_score: float | None = None


class IpipItemBreakdownOutput(PartialOutput):
    item_id: Annotated[int | None, FULL_FACT] = None
    domain: Annotated[BigFiveDomain | None, FULL_FACT] = None
    keying: Annotated[Keying | None, FULL_FACT] = None
    raw_score: int | None = None
    scored_value: int | None = None
    status: Annotated[Literal["answered", "missing"] | None, FULL_FACT] = None


class IpipBigFiveOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    mode: Annotated[Literal["score", "list_items"] | None, FULL_FACT] = None
    scale_id: Annotated[str | None, FULL_FACT] = None
    status: ScaleStatus | None = None
    domain_filter: BigFiveDomain | None = None
    response_scale: dict[str, str] | None = None
    item_count: int | None = None
    items: list[IpipItemDefinitionOutput] | None = None
    answered_count: int | None = None
    missing_count: int | None = None
    total_items: int | None = None
    norms_available: bool | None = None
    domains: dict[str, IpipDomainScoreOutput] | None = None
    neuroticism_mirror: IpipNeuroticismMirrorOutput | None = None
    response_diagnostics: ResponseDiagnosticsOutput | None = None
    coverage: PsychometricCoverageOutput | None = None
    unavailable_fields: list[str] | None = None
    item_breakdown: list[IpipItemBreakdownOutput] | None = None
    provenance: IpipScaleProvenance | None = None


class JungianScaleProvenance(ScaleProvenanceBase):
    dichotomies: dict[str, dict[str, JsonValue]] | None = None
    min_answered_per_axis: int | None = None
    items_per_axis: int | None = None
    cutpoint_policy: dict[str, JsonValue] | None = None


class JungianItemDefinitionOutput(PartialOutput):
    item_id: Annotated[int | None, FULL_FACT] = None
    axis: Annotated[JungianAxis | None, FULL_FACT] = None
    keying: Annotated[Keying | None, FULL_FACT] = None
    text: Annotated[str | None, FULL_FACT] = None
    gloss_zh: Annotated[str | None, FULL_FACT] = None
    low_anchor: str | None = None
    high_anchor: str | None = None
    low_anchor_zh: str | None = None
    high_anchor_zh: str | None = None


class JungianDichotomyOutput(PartialOutput):
    axis: JungianAxis | None = None
    label_zh: str | None = None
    low_pole: str | None = None
    high_pole: str | None = None
    status: DimensionStatus | None = None
    answered_count: int | None = None
    missing_count: int | None = None
    total_items: int | None = None
    missing_item_ids: list[int] | None = None
    raw_sum: int | None = None
    prorated_sum: float | None = None
    mean: float | None = None
    midpoint: float | None = None
    polarity_score: float | None = None
    low_pole_pct: float | None = None
    high_pole_pct: float | None = None
    dominant_pole: str | None = None
    margin_from_midpoint: float | None = None


class JungianEngineeringIndicesOutput(PartialOutput):
    clarity_bands: dict[str, ClarityBand | None] | None = None
    formulas: dict[str, str] | None = None
    cutpoints: dict[str, str] | None = None


class CognitiveFunctionOutput(PartialOutput):
    position: Annotated[int | None, FULL_FACT] = None
    role: Annotated[str | None, FULL_FACT] = None
    function: Annotated[str | None, FULL_FACT] = None
    attitude: Annotated[Literal["introverted", "extraverted"] | None, FULL_FACT] = None
    kind: Annotated[Literal["perceiving", "judging"] | None, FULL_FACT] = None


class JungianItemBreakdownOutput(PartialOutput):
    item_id: Annotated[int | None, FULL_FACT] = None
    axis: Annotated[JungianAxis | None, FULL_FACT] = None
    keying: Annotated[Keying | None, FULL_FACT] = None
    raw_score: int | None = None
    scored_value: int | None = None
    status: Annotated[Literal["answered", "missing"] | None, FULL_FACT] = None


class JungianTypeOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    mode: Annotated[Literal["score", "list_items"] | None, FULL_FACT] = None
    scale_id: Annotated[str | None, FULL_FACT] = None
    status: ScaleStatus | None = None
    axis_filter: JungianAxis | None = None
    response_scale: dict[str, str] | None = None
    item_count: int | None = None
    items: list[JungianItemDefinitionOutput] | None = None
    answered_count: int | None = None
    missing_count: int | None = None
    total_items: int | None = None
    ie_classification: Literal["I", "E", "tie"] | None = None
    type_code: str | None = None
    has_tie: bool | None = None
    candidate_type_codes: list[str] | None = None
    temperament_code: TemperamentCode | None = None
    dichotomies: dict[str, JungianDichotomyOutput] | None = None
    cognitive_function_stack: list[CognitiveFunctionOutput] | None = None
    engineering_indices: JungianEngineeringIndicesOutput | None = None
    response_diagnostics: ResponseDiagnosticsOutput | None = None
    coverage: PsychometricCoverageOutput | None = None
    unavailable_fields: list[str] | None = None
    item_breakdown: list[JungianItemBreakdownOutput] | None = None
    norms_available: bool | None = None
    provenance: JungianScaleProvenance | None = None


class RomanticScaleProvenance(ScaleProvenanceBase):
    dimensions: dict[str, dict[str, JsonValue]] | None = None
    min_answered_per_dimension: int | None = None
    items_per_dimension: int | None = None
    cutpoint_policy: dict[str, JsonValue] | None = None


class RomanticItemDefinitionOutput(PartialOutput):
    item_id: Annotated[int | None, FULL_FACT] = None
    dimension: Annotated[RomanticDimension | None, FULL_FACT] = None
    keying: Annotated[Keying | None, FULL_FACT] = None
    text: Annotated[str | None, FULL_FACT] = None
    gloss_zh: Annotated[str | None, FULL_FACT] = None


class RomanticDimensionOutput(PartialOutput):
    dimension: RomanticDimension | None = None
    label_zh: str | None = None
    status: DimensionStatus | None = None
    answered_count: int | None = None
    missing_count: int | None = None
    total_items: int | None = None
    missing_item_ids: list[int] | None = None
    raw_sum: int | None = None
    prorated_sum: float | None = None
    mean: float | None = None
    normalized_100: float | None = None
    rank: int | None = None


class AttachmentModelOutput(PartialOutput):
    anxiety_score: float | None = None
    avoidance_score: float | None = None
    midpoint: float | None = None
    quadrant: AttachmentQuadrant | None = None
    is_borderline: bool | None = None
    candidate_quadrants: list[AttachmentQuadrant] | None = None
    model_of_self: float | None = None
    model_of_other: float | None = None
    circumplex_angle_deg: float | None = None
    anxiety_margin: float | None = None
    avoidance_margin: float | None = None


class RomanticCompositeOutput(PartialOutput):
    is_complete: bool | None = None
    scored_dimension_count: int | None = None
    scored_dimensions: list[RomanticDimension] | None = None
    unscored_dimensions: list[RomanticDimension] | None = None
    dimension_spread: float | None = None
    highest_dimensions: list[RomanticDimension] | None = None
    lowest_dimensions: list[RomanticDimension] | None = None


class RomanticEngineeringIndicesOutput(PartialOutput):
    security_index_100: float | None = None
    distance_from_secure_origin: float | None = None
    overall_mean: float | None = None
    overall_index_100: float | None = None
    formulas: dict[str, str] | None = None
    cutpoints: dict[str, JsonValue] | None = None


class RomanticItemBreakdownOutput(PartialOutput):
    item_id: Annotated[int | None, FULL_FACT] = None
    dimension: Annotated[RomanticDimension | None, FULL_FACT] = None
    keying: Annotated[Keying | None, FULL_FACT] = None
    raw_score: int | None = None
    scored_value: int | None = None
    status: Annotated[Literal["answered", "missing"] | None, FULL_FACT] = None


class RomanticCompetenceOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    mode: Annotated[Literal["score", "list_items"] | None, FULL_FACT] = None
    scale_id: Annotated[str | None, FULL_FACT] = None
    status: ScaleStatus | None = None
    dimension_filter: RomanticDimension | None = None
    response_scale: dict[str, str] | None = None
    item_count: int | None = None
    items: list[RomanticItemDefinitionOutput] | None = None
    answered_count: int | None = None
    missing_count: int | None = None
    total_items: int | None = None
    dimensions: dict[str, RomanticDimensionOutput] | None = None
    attachment_model: AttachmentModelOutput | None = None
    composite: RomanticCompositeOutput | None = None
    engineering_indices: RomanticEngineeringIndicesOutput | None = None
    response_diagnostics: ResponseDiagnosticsOutput | None = None
    coverage: PsychometricCoverageOutput | None = None
    unavailable_fields: list[str] | None = None
    item_breakdown: list[RomanticItemBreakdownOutput] | None = None
    norms_available: bool | None = None
    provenance: RomanticScaleProvenance | None = None


class EnneagramScaleProvenance(ScaleProvenanceBase):
    types: dict[str, dict[str, JsonValue]] | None = None
    min_answered_per_type: int | None = None
    items_per_type: int | None = None


class EnneagramItemDefinitionOutput(PartialOutput):
    item_id: Annotated[int | None, FULL_FACT] = None
    type_key: Annotated[EnneagramTypeKey | None, FULL_FACT] = None
    keying: Annotated[Keying | None, FULL_FACT] = None
    text: Annotated[str | None, FULL_FACT] = None
    gloss_zh: Annotated[str | None, FULL_FACT] = None


class EnneagramTypeScoreOutput(PartialOutput):
    type_key: EnneagramTypeKey | None = None
    type_number: int | None = None
    type_name: str | None = None
    label_zh: str | None = None
    center: EnneagramCenter | None = None
    hornevian_group: HornevianGroup | None = None
    harmonic_group: HarmonicGroup | None = None
    object_relations_group: ObjectRelationsGroup | None = None
    status: DimensionStatus | None = None
    answered_count: int | None = None
    missing_count: int | None = None
    total_items: int | None = None
    missing_item_ids: list[int] | None = None
    raw_sum: int | None = None
    prorated_sum: float | None = None
    mean: float | None = None
    ipsative_share: float | None = None
    z_score: float | None = None
    rank: int | None = None


class EnneagramWingOutput(PartialOutput):
    left_type: int | None = None
    left_mean: float | None = None
    right_type: int | None = None
    right_mean: float | None = None
    wing_type: int | None = None
    wing_code: str | None = None
    wing_candidates: list[int] | None = None
    wing_margin: float | None = None
    is_balanced_wing: bool | None = None


class EnneagramTritypeOutput(PartialOutput):
    gut_top: int | None = None
    heart_top: int | None = None
    head_top: int | None = None
    gut_candidates: list[int] | None = None
    heart_candidates: list[int] | None = None
    head_candidates: list[int] | None = None
    center_means: dict[str, float] | None = None
    dominant_center: EnneagramCenter | None = None
    dominant_center_candidates: list[EnneagramCenter] | None = None
    ordered_types: list[int] | None = None
    tritype_code: str | None = None
    has_tritype_tie: bool | None = None
    tritype_candidates: list[str] | None = None


class EnneagramArrowsOutput(PartialOutput):
    integration_type: int | None = None
    integration_mean: float | None = None
    disintegration_type: int | None = None
    disintegration_mean: float | None = None


class EnneagramCandidateProfileOutput(PartialOutput):
    type_number: int | None = None
    wing: EnneagramWingOutput | None = None
    arrows: EnneagramArrowsOutput | None = None


class EnneagramTriadSummaryOutput(PartialOutput):
    means: dict[str, float] | None = None
    dominant: str | None = None
    dominant_candidates: list[str] | None = None


class EnneagramTriadProfilesOutput(PartialOutput):
    centers: EnneagramTriadSummaryOutput | None = None
    hornevian: EnneagramTriadSummaryOutput | None = None
    harmonic: EnneagramTriadSummaryOutput | None = None
    object_relations: EnneagramTriadSummaryOutput | None = None


class EnneagramRankEntryOutput(PartialOutput):
    rank: int | None = None
    type_key: Annotated[EnneagramTypeKey | None, FULL_FACT] = None
    type_number: Annotated[int | None, FULL_FACT] = None
    mean: float | None = None
    ipsative_share: float | None = None
    z_score: float | None = None


class EnneagramItemBreakdownOutput(PartialOutput):
    item_id: Annotated[int | None, FULL_FACT] = None
    type_key: Annotated[EnneagramTypeKey | None, FULL_FACT] = None
    keying: Annotated[Keying | None, FULL_FACT] = None
    raw_score: int | None = None
    scored_value: int | None = None
    status: Annotated[Literal["answered", "missing"] | None, FULL_FACT] = None


class EnneagramOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    mode: Annotated[Literal["score", "list_items"] | None, FULL_FACT] = None
    scale_id: Annotated[str | None, FULL_FACT] = None
    status: ScaleStatus | None = None
    type_filter: EnneagramTypeKey | None = None
    response_scale: dict[str, str] | None = None
    item_count: int | None = None
    items: list[EnneagramItemDefinitionOutput] | None = None
    answered_count: int | None = None
    missing_count: int | None = None
    total_items: int | None = None
    norms_available: bool | None = None
    z_score_basis: str | None = None
    primary_type: int | None = None
    primary_type_candidates: list[int] | None = None
    has_primary_tie: bool | None = None
    top_margin: float | None = None
    profile_differentiation: float | None = None
    types: dict[str, EnneagramTypeScoreOutput] | None = None
    wing: EnneagramWingOutput | None = None
    tritype: EnneagramTritypeOutput | None = None
    arrows: EnneagramArrowsOutput | None = None
    candidate_profiles: list[EnneagramCandidateProfileOutput] | None = None
    triad_profiles: EnneagramTriadProfilesOutput | None = None
    ranking: list[EnneagramRankEntryOutput] | None = None
    response_diagnostics: ResponseDiagnosticsOutput | None = None
    coverage: PsychometricCoverageOutput | None = None
    unavailable_fields: list[str] | None = None
    item_breakdown: list[EnneagramItemBreakdownOutput] | None = None
    provenance: EnneagramScaleProvenance | None = None
