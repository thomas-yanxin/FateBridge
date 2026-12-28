"""Output contracts for lunar conversion and almanac/Zeji window scanning."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    AuditOutput,
    OpenJsonValue,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.common import LunarSupport, SolarTerm
from fatebridge.core.receipt_models import RunMetadata


class LunarToSolarCandidate(PartialOutput):
    solar_date: str | None = None
    solar_year: int | None = None
    solar_month: int | None = None
    solar_day: int | None = None
    lunar_year: int | None = None
    lunar_month: int | None = None
    lunar_day: int | None = None
    is_leap_month: bool | None = None
    month_length_days: int | None = None
    lunar_year_cn: str | None = None
    lunar_month_cn: str | None = None
    lunar_day_cn: str | None = None
    lunar_display: str | None = None
    day_ganzhi: str | None = None
    lunar_year_ganzhi: str | None = None
    conversion_source: dict[str, str] | None = AUDIT_FACT
    timezone_advisory: dict[str, OpenJsonValue] | None = None


class LunarConverterProvenance(AuditOutput):
    method_id: str | None = None
    supported_range: dict[str, str] | None = None
    corrected_lunar_years: list[int] | None = None


class LunarToSolarOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_type: str | None = None
    status: Annotated[Literal["complete", "partial"] | None, FULL_FACT] = None
    leap_month_ambiguous: Annotated[bool | None, FULL_FACT] = None
    lunar_year: int | None = None
    lunar_month: int | None = None
    lunar_day: int | None = None
    is_leap_month_input: bool | None = None
    timezone: str | None = None
    solar_date: str | None = None
    solar_year: int | None = None
    solar_month: int | None = None
    solar_day: int | None = None
    candidates: Annotated[list[LunarToSolarCandidate] | None, FULL_FACT] = None
    lunar_calendar_support: LunarSupport | None = None
    provenance: LunarConverterProvenance | None = AUDIT_FACT


class AlmanacPillar(PartialOutput):
    stem: str | None = None
    branch: str | None = None
    ganzhi: str | None = None
    nayin: str | None = None
    xunkong: list[str] | None = None


class AlmanacLunarDate(PartialOutput):
    year: int | None = None
    month: int | None = None
    day: int | None = None
    is_leap_month: bool | None = None
    year_cn: str | None = None
    month_cn: str | None = None
    day_cn: str | None = None
    display: str | None = None


class AlmanacJianchu(PartialOutput):
    slug: str | None = None
    name_zh: str | None = None
    index: int | None = Field(default=None, ge=0, le=11)
    month_branch: str | None = None
    day_branch: str | None = None


class AlmanacHuangdao(PartialOutput):
    slug: str | None = None
    name_zh: str | None = None
    category: Literal["yellow", "black"] | None = None
    is_huangdao: bool | None = None
    index: int | None = Field(default=None, ge=0, le=11)
    month_branch: str | None = None
    day_branch: str | None = None


class AlmanacLunarMansion(PartialOutput):
    index: int | None = Field(default=None, ge=0, le=27)
    mansion: str | None = None
    full_name: str | None = None
    luminary: str | None = None
    luminary_zh: str | None = None
    animal: str | None = None
    quadrant: str | None = None
    quadrant_zh: str | None = None


class AlmanacPalaceStars(PartialOutput):
    c: int | None = Field(default=None, ge=1, le=9)
    north: int | None = Field(default=None, ge=1, le=9)
    northeast: int | None = Field(default=None, ge=1, le=9)
    east: int | None = Field(default=None, ge=1, le=9)
    southeast: int | None = Field(default=None, ge=1, le=9)
    south: int | None = Field(default=None, ge=1, le=9)
    southwest: int | None = Field(default=None, ge=1, le=9)
    west: int | None = Field(default=None, ge=1, le=9)
    northwest: int | None = Field(default=None, ge=1, le=9)


class AlmanacDailyFlyingStar(PartialOutput):
    center_star_number: int | None = Field(default=None, ge=1, le=9)
    center_star_name: str | None = None
    center_star_element: str | None = None
    dun_half: str | None = None
    anchor_term: str | None = None
    within_palace_flight: Literal["forward", "reverse"] | None = None
    palace_stars: AlmanacPalaceStars | None = None


class AlmanacBranchRelationDetail(PartialOutput):
    target_role: Literal["subject_year", "subject_day"] | None = None
    target_branch: str | None = None
    day_branch: str | None = None
    clash: bool | None = None
    combine: bool | None = None
    trine: str | None = None
    trine_membership: Literal["peak_pair", "arch_pair"] | None = None
    harm: bool | None = None
    punishment: Literal["pair_punishment", "self_punishment"] | None = None
    destruction: bool | None = None
    active_relations: list[str] | None = None


class AlmanacDayBranchRelations(PartialOutput):
    subject_year: AlmanacBranchRelationDetail | None = None
    subject_day: AlmanacBranchRelationDetail | None = None
    combined_trine: str | None = None
    combined_three_punishment: list[str] | None = None
    summary_tags: list[str] | None = None


class AlmanacJieTransition(PartialOutput):
    jie_name: str | None = None
    moment: str | None = None
    primary_reference_clock: str | None = None
    before_month_pillar: AlmanacPillar | None = None
    after_month_pillar: AlmanacPillar | None = None
    before_jianchu_12: AlmanacJianchu | None = None
    after_jianchu_12: AlmanacJianchu | None = None
    before_huangdao_12: AlmanacHuangdao | None = None
    after_huangdao_12: AlmanacHuangdao | None = None


class AlmanacSolarTermEvent(SolarTerm):
    kind: Literal["jie", "qi"] | None = None


class AlmanacDayEntry(PartialOutput):
    date: str | None = None
    weekday_iso: int | None = Field(default=None, ge=1, le=7)
    lunar_date: AlmanacLunarDate | None = None
    day_pillar: AlmanacPillar | None = None
    month_pillar: AlmanacPillar | None = None
    year_pillar: AlmanacPillar | None = None
    clash_branch: str | None = None
    solar_term_event: AlmanacSolarTermEvent | None = None
    intra_day_jie_transition: AlmanacJieTransition | None = None
    jianchu_12: AlmanacJianchu | None = None
    huangdao_12: AlmanacHuangdao | None = None
    lunar_mansion_28: AlmanacLunarMansion | None = None
    daily_flying_star: AlmanacDailyFlyingStar | None = None
    branch_relations: AlmanacDayBranchRelations | None = None


class AlmanacFiltersApplied(PartialOutput):
    subject_year_branch: str | None = None
    subject_day_branch: str | None = None
    jianchu_in: list[str] | None = None
    exclude_jianchu: list[str] | None = None
    exclude_clash_branches: list[str] | None = None
    only_solar_term_days: bool | None = None
    huangdao_only: bool | None = None
    day_pillar_in: list[str] | None = None
    day_stem_in: list[str] | None = None
    day_branch_in: list[str] | None = None
    month_branch_in: list[str] | None = None
    mansion_28_in: list[str] | None = None
    lunar_month: int | None = None
    lunar_day: int | None = None
    max_days: int | None = None


class AlmanacAuditProvenance(AuditOutput):
    method_id: str | None = None
    primary_reference_clock: str | None = None
    jianchu_rule: str | None = None
    huangdao_12_rule: str | None = None
    mansion_28_rule: str | None = None
    mansion_28_epoch: str | None = None
    mansion_28_source: str | None = None
    daily_flying_star_rule: str | None = None


class AlmanacWindowOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_type: str | None = None
    status: Annotated[Literal["complete"] | None, FULL_FACT] = None
    start_date: Annotated[str | None, FULL_FACT] = None
    end_date: Annotated[str | None, FULL_FACT] = None
    timezone: Annotated[str | None, FULL_FACT] = None
    scanned_days_count: Annotated[int | None, FULL_FACT] = None
    skipped_civil_dates: list[str] | None = None
    total_matched_count: Annotated[int | None, FULL_FACT] = None
    returned_count: Annotated[int | None, FULL_FACT] = None
    truncated: Annotated[bool | None, FULL_FACT] = None
    days: Annotated[list[AlmanacDayEntry] | None, FULL_FACT] = None
    filters_applied: AlmanacFiltersApplied | None = None
    provenance: AlmanacAuditProvenance | None = AUDIT_FACT


class DateWindowMatch(PartialOutput):
    date: str | None = None
    datetime_local: str | None = None
    shichen: str | None = None
    almanac: dict[str, OpenJsonValue] | None = None
    western: dict[str, OpenJsonValue] | None = None
    vedic: dict[str, OpenJsonValue] | None = None


class DateWindowSearchOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_type: str | None = None
    status: Annotated[Literal["complete"] | None, FULL_FACT] = None
    start_date: Annotated[str | None, FULL_FACT] = None
    end_date: Annotated[str | None, FULL_FACT] = None
    timezone: Annotated[str | None, FULL_FACT] = None
    granularity: Annotated[str | None, FULL_FACT] = None
    scanned_count: Annotated[int | None, FULL_FACT] = None
    total_matched_count: Annotated[int | None, FULL_FACT] = None
    returned_count: Annotated[int | None, FULL_FACT] = None
    truncated: Annotated[bool | None, FULL_FACT] = None
    matches: Annotated[list[DateWindowMatch] | None, FULL_FACT] = None
    filters_applied: dict[str, OpenJsonValue] | None = None
    provenance: dict[str, OpenJsonValue] | None = AUDIT_FACT
