"""Extended compatibility and pair-comparison output contracts (Vedic, Ziwei, Psychometrics)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, JsonValue

from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    AuditOutput,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.epistemic import PsychometricCoverageOutput
from fatebridge.core.contracts.psychometrics import ResponseDiagnosticsOutput
from fatebridge.core.receipt_models import RunMetadata


class VedicLunarPlacement(PartialOutput):
    rashi_index: int | None = None
    rashi: str | None = None
    rashi_lord: str | None = None
    nakshatra_index: int | None = None
    nakshatra: str | None = None
    pada: int | None = None
    candidate_padas: list[int] | None = None
    vashya: str | None = None


class VedicPersonInfo(PartialOutput):
    name: str | None = None
    gender: str | None = None
    birth_datetime: str | None = None
    utc_datetime: str | None = None
    birth_timezone: str | None = None
    birth_longitude: float | None = None
    birth_latitude: float | None = None
    birth_place: str | None = None
    location_source: str | None = None
    birth_time_unknown: bool | None = None


class VarnaKoota(PartialOutput):
    points: float | None = None
    max_points: float | None = None
    person1_varna: str | None = None
    person2_varna: str | None = None
    directional_basis: str | None = None


class VashyaKoota(PartialOutput):
    points: float | None = None
    max_points: float | None = None
    person1_vashya: str | None = None
    person2_vashya: str | None = None


class TaraKoota(PartialOutput):
    points: float | None = None
    max_points: float | None = None
    person1_to_person2_tara: str | None = None
    person2_to_person1_tara: str | None = None


class YoniKoota(PartialOutput):
    points: float | None = None
    max_points: float | None = None
    person1_yoni: str | None = None
    person2_yoni: str | None = None


class GrahaMaitriKoota(PartialOutput):
    points: float | None = None
    max_points: float | None = None
    person1_rashi_lord: str | None = None
    person2_rashi_lord: str | None = None
    person1_to_person2_relation: str | None = None
    person2_to_person1_relation: str | None = None


class GanaKoota(PartialOutput):
    points: float | None = None
    max_points: float | None = None
    person1_gana: str | None = None
    person2_gana: str | None = None
    directional_basis: str | None = None


class BhakootKoota(PartialOutput):
    points: float | None = None
    max_points: float | None = None
    rashi_pair: str | None = None


class NadiKoota(PartialOutput):
    points: float | None = None
    max_points: float | None = None
    person1_nadi: str | None = None
    person2_nadi: str | None = None


class AshtakootaBreakdown(PartialOutput):
    varna: VarnaKoota | None = None
    vashya: VashyaKoota | None = None
    tara: TaraKoota | None = None
    yoni: YoniKoota | None = None
    graha_maitri: GrahaMaitriKoota | None = None
    gana: GanaKoota | None = None
    bhakoot: BhakootKoota | None = None
    nadi: NadiKoota | None = None


class ManglikDoshaDetails(PartialOutput):
    status: Literal["absent", "present_one_sided", "present_both_cancelled"] | None = (
        None
    )
    person1_manglik: bool | None = None
    person2_manglik: bool | None = None
    person1_mars_house: int | None = None
    person2_mars_house: int | None = None
    mutual_cancellation: bool | None = None
    checked_houses: list[int] | None = None
    reference_lagna: str | None = None


class VedicDoshas(PartialOutput):
    nadi_dosha: bool | None = None
    bhakoot_dosha: bool | None = None
    manglik_dosha: (
        ManglikDoshaDetails
        | Literal[
            "unavailable_unknown_birth_time",
            "unavailable_birth_time_window",
            "unavailable_missing_coordinates",
            "unavailable_unresolved_ascendant",
        ]
        | None
    ) = None


class AshtakootaCandidate(PartialOutput):
    person1_lunar: VedicLunarPlacement | None = None
    person2_lunar: VedicLunarPlacement | None = None
    kootas: AshtakootaBreakdown | None = None
    koota_points_total: float | None = None
    doshas: VedicDoshas | None = None
    parihara_cancellations: list[str] | None = None


class KootaPointsRange(PartialOutput):
    min: float | None = None
    max: float | None = None


class VedicCompatibilityCoverage(PartialOutput):
    mode: (
        Literal[
            "timed",
            "birth_time_window",
            "untimed_lunar_invariant",
            "untimed_lunar_boundary_crossing",
        ]
        | None
    ) = None
    unknown_birth_time_persons: list[Literal["person1", "person2"]] | None = None
    windowed_persons: list[Literal["person1", "person2"]] | None = None
    missing_coordinates_persons: list[Literal["person1", "person2"]] | None = None
    boundary_crossing_persons: list[Literal["person1", "person2"]] | None = None
    person1_lunar_candidates: list[VedicLunarPlacement] | None = None
    person2_lunar_candidates: list[VedicLunarPlacement] | None = None


class VedicCompatibilityProvenance(AuditOutput):
    ruleset_id: str | None = None
    ayanamsa: str | None = None
    node_mode: str | None = None
    ephemeris_policy: str | None = None
    ephemeris_models: list[str] | None = None


class VedicCompatibilityOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Annotated[Literal["complete", "partial"] | None, FULL_FACT] = None
    person_info: dict[str, VedicPersonInfo] | None = None
    person1_lunar: VedicLunarPlacement | None = None
    person2_lunar: VedicLunarPlacement | None = None
    kootas: AshtakootaBreakdown | None = None
    koota_points_total: float | None = Field(default=None, ge=0.0, le=36.0)
    koota_points_range: KootaPointsRange | None = None
    max_points: float | None = None
    doshas: VedicDoshas | None = None
    parihara_cancellations: list[str] | None = None
    candidates: list[AshtakootaCandidate] | None = None
    birth_time_window: dict[str, JsonValue] | None = None
    unavailable_fields: list[str] | None = None
    coverage: VedicCompatibilityCoverage | None = None
    provenance: VedicCompatibilityProvenance | None = AUDIT_FACT


class ZiweiCompatibilityPersonInfo(PartialOutput):
    name: str | None = None
    gender: str | None = None
    birth_datetime: str | None = None
    normalized_birth_datetime: str | None = None
    birth_time_unknown: bool | None = None
    birth_place: str | None = None
    birth_timezone: str | None = None
    birth_longitude: float | None = None
    time_algorithm: str | None = None
    ming_gong: dict[str, JsonValue] | None = None
    shen_gong: dict[str, JsonValue] | None = None
    wuxing_ju: dict[str, JsonValue] | None = None
    year_stem: str | None = None
    lunar_date: dict[str, JsonValue] | None = None


class ZiweiFlyingTransformEntry(PartialOutput):
    transformation: Literal["lu", "quan", "ke", "ji"] | None = None
    transformation_zh: str | None = None
    star: str | None = None
    target_palace: str | None = None
    target_branch: str | None = None
    target_palace_ganzhi: str | None = None
    target_star_brightness: str | None = None
    opposite_palace: str | None = None
    opposite_branch: str | None = None
    hits_partner_ming: bool | None = None
    hits_partner_fuqi: bool | None = None
    clashes_partner_ming: bool | None = None
    clashes_partner_fuqi: bool | None = None


class ZiweiFlyingSourcePalace(PartialOutput):
    source_palace: str | None = None
    source_branch: str | None = None
    source_stem: str | None = None
    source_palace_ganzhi: str | None = None
    transforms: list[ZiweiFlyingTransformEntry] | None = None
    hits_partner_ming: list[str] | None = None
    hits_partner_fuqi: list[str] | None = None
    ji_clash_target_palace: str | None = None


class ZiweiDirectionalFlyingSihua(PartialOutput):
    ming_palace: ZiweiFlyingSourcePalace | None = None
    fuqi_palace: ZiweiFlyingSourcePalace | None = None


class ZiweiBranchOverlayEntry(PartialOutput):
    branch: str | None = None
    person1_palace: str | None = None
    person1_ganzhi: str | None = None
    person1_major_stars: list[str] | None = None
    person2_palace: str | None = None
    person2_ganzhi: str | None = None
    person2_major_stars: list[str] | None = None
    shared_major_stars: list[str] | None = None


class ZiweiPalaceOverlay(PartialOutput):
    ming_to_ming: dict[str, JsonValue] | None = None
    person1_ming_to_person2_fuqi: dict[str, JsonValue] | None = None
    person2_ming_to_person1_fuqi: dict[str, JsonValue] | None = None
    branch_palace_overlay: list[ZiweiBranchOverlayEntry] | None = None


class ZiweiCompatibilityProvenance(AuditOutput):
    school: str | None = None
    astro_type: str | None = None
    rule_profile: str | None = None
    sihua_source: str | None = None
    sihua_rule: str | None = None
    day_divide: str | None = None
    year_divide: str | None = None
    ruleset: dict[str, JsonValue] | None = None


class ZiweiCompatibilityOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Annotated[Literal["complete", "partial"] | None, FULL_FACT] = None
    school: str | None = None
    astro_type: str | None = None
    person_info: dict[str, ZiweiCompatibilityPersonInfo] | None = None
    person1_to_person2_flying_sihua: ZiweiDirectionalFlyingSihua | None = None
    person2_to_person1_flying_sihua: ZiweiDirectionalFlyingSihua | None = None
    palace_overlay: ZiweiPalaceOverlay | None = None
    coverage: dict[str, JsonValue] | None = None
    birth_time_window: dict[str, JsonValue] | None = None
    unavailable_fields: list[str] | None = None
    person1_candidates: list[dict[str, JsonValue]] | None = None
    person2_candidates: list[dict[str, JsonValue]] | None = None
    provenance: ZiweiCompatibilityProvenance | None = AUDIT_FACT


class PsychometricPersonSummary(PartialOutput):
    status: str | None = None
    answered_count: int | None = None
    missing_count: int | None = None
    response_diagnostics: ResponseDiagnosticsOutput | None = None


class PsychometricDimensionDelta(PartialOutput):
    dimension: str | None = None
    person1: float | None = None
    person2: float | None = None
    delta: float | None = None
    abs_delta: float | None = None
    person1_status: str | None = None
    person2_status: str | None = None


class PsychometricsCompareOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Annotated[
        Literal["complete", "partial", "insufficient_items"] | None, FULL_FACT
    ] = None
    scale: Annotated[
        Literal["ipip_big_five", "jungian_type", "romantic_competence", "enneagram"]
        | None,
        FULL_FACT,
    ] = None
    scale_id: str | None = None
    total_items: int | None = None
    person1_summary: PsychometricPersonSummary | None = None
    person2_summary: PsychometricPersonSummary | None = None
    dimensions: dict[str, PsychometricDimensionDelta] | None = None
    structural_pairing: dict[str, JsonValue] | None = None
    coverage: PsychometricCoverageOutput | None = None
    unavailable_fields: list[str] | None = None
    provenance: dict[str, JsonValue] | None = AUDIT_FACT
