"""Output contracts and full-anchor validators for BaZi, compatibility, and timing."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Literal

from pydantic import Field, JsonValue, ValidationInfo, model_validator

from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    OpenJsonValue,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.common import (
    CalendarContext,
    CivilPointEvidence,
    FourPillars,
    LunarCalendar,
    PersonInfo,
    SolarTerm,
)
from fatebridge.core.contracts.epistemic import (
    EpistemicConflict,
    SourceComparisonCoverageOutput,
)
from fatebridge.core.receipt_models import Object, RunMetadata
from fatebridge.utils.civil_time import ZonedCalendar, nominal_calendar_bracket

BAZI_ANCHOR_TOOLS = frozenset(("bazi_birth_chart",))
POSITIONS = ("year", "month", "day", "hour")
Grade = Literal["strong", "balanced", "weak"]
Role = Literal["person1", "person2"]
GroupKind = Literal[
    "three_harmony",
    "half_harmony",
    "arch_harmony",
    "seasonal_meeting",
    "arch_meeting",
    "three_punishment",
]


class RelationEvidence(PartialOutput):
    kind: str | None = None
    level: Literal["stem", "branch", "pillar"] | None = None
    positions: list[str] | None = None
    characters: list[str] | None = None
    distance: int | None = Field(default=None, ge=1, le=3)
    effect_status: Literal["relation_only"] | None = None
    candidate_element: str | None = None
    detail: str | None = None
    group: str | None = None
    complete: bool | None = None
    traditional_label: str | None = None
    tombs: list[str] | None = None
    tomb_branch: str | None = None


class DominantStructure(PartialOutput):
    key: str | None = None
    label: str | None = None
    category: str | None = None
    selection_rule: str | None = None
    month_stem: str | None = None
    month_ten_god: str | None = None
    transparent_stems: list[str] | None = None
    formation_status: str | None = None
    obstructions: list[str] | None = None
    rescues: list[str] | None = None
    useful_elements: list[str] | None = None
    avoid_elements: list[str] | None = None
    scope: str | None = None


class MonthPattern(PartialOutput):
    key: str | None = None
    label: str | None = None
    category: str | None = None
    selection_rule: str | None = None
    month_stem: str | None = None
    month_ten_god: str | None = None
    transparent_stems: list[str] | None = None
    formation_status: str | None = None
    obstructions: list[str] | None = None
    rescues: list[str] | None = None
    scope: str | None = None


class SeasonalClimateInfo(PartialOutput):
    available: bool | None = None
    primary: str | None = None
    secondary: list[str] | None = None
    elements: list[str] | None = None
    primary_present: bool | None = None
    observations: list[dict[str, OpenJsonValue]] | None = None


class EvidenceStructureProfile(PartialOutput):
    assessment_status: (
        Literal[
            "adjudicated",
            "conditional",
            "partial",
            "not_adjudicated",
            "incomplete_missing_hour",
            "boundary_ambiguous",
        ]
        | None
    ) = None
    month_pattern: MonthPattern | None = None
    dominant_structure: DominantStructure | None = None
    recognized_structures: list[dict[str, OpenJsonValue]] | None = None
    useful_elements: list[str] | None = None
    avoid_elements: list[str] | None = None
    neutral_elements: list[str] | None = None
    fuyi_elements: list[str] | None = None
    tiaohou_elements: list[str] | None = None
    tongguan_elements: list[str] | None = None
    useful_ten_gods: list[str] | None = None
    seasonal_climate: SeasonalClimateInfo | None = None
    harmony_patterns: dict[str, OpenJsonValue] | None = None
    clash_patterns: dict[str, OpenJsonValue] | None = None
    candidates: list[dict[str, OpenJsonValue]] | None = None


class StrengthModelOutput(PartialOutput):
    model: str | None = None
    method_id: str | None = None
    basis: str | None = None
    status: str | None = None
    policy: dict[str, OpenJsonValue] | None = None
    ordinary_fuyi_applicable: bool | None = None
    strength_level: Grade | None = None
    numerical_strength_level: Grade | None = None
    decision_rule: str | None = None
    support_share: float | None = None
    support_strength: float | None = None
    weaken_strength: float | None = None
    effective_elements: dict[str, float] | None = None
    special_structure: DominantStructure | None = None
    dominant_structure: DominantStructure | None = None
    fuyi_elements: list[str] | None = None
    fuyi_avoid_elements: list[str] | None = None
    tongguan_elements: list[str] | None = None
    tiaohou_elements: list[str] | None = None
    useful_elements: list[str] | None = None
    avoid_elements: list[str] | None = None
    neutral_elements: list[str] | None = None
    favorable_elements: list[str] | None = None
    favorable_elements_status: str | None = None
    candidates: list[dict[str, OpenJsonValue]] | None = None


class DayMaster(PartialOutput):
    stem: str | None = None
    element: str | None = None
    polarity: str | None = None
    month_phase: str | None = None
    in_season: bool | None = None
    vigorous_roots: list[str] | None = None
    strength: str | None = None
    support_share: float | None = None
    life_stages: dict[str, str] | None = None
    changsheng_school: str | None = None
    engineering_index: dict[str, OpenJsonValue] | None = None
    candidates: list[dict[str, OpenJsonValue]] | None = None


class PairDayMaster(PartialOutput):
    stem: str | None = None
    element: str | None = None
    polarity: str | None = None
    month_phase: str | None = None
    in_season: bool | None = None
    vigorous_roots: list[str] | None = None
    strength: str | None = None
    support_share: float | None = None
    life_stages: dict[str, str] | None = None
    changsheng_school: str | None = None
    engineering_index: dict[str, OpenJsonValue] | None = None
    candidates: list[dict[str, OpenJsonValue]] | None = None


class PairPreference(PartialOutput):
    assessment_status: str | None = None
    dominant_structure: str | None = None
    useful_elements: list[str] | None = None
    avoid_elements: list[str] | None = None
    neutral_elements: list[str] | None = None


class PairNatalContext(PartialOutput):
    four_pillars: FourPillars | None = None
    calendar_context: CalendarContext | None = None
    element_distribution: dict[str, float] | None = None
    day_master: PairDayMaster | None = None
    preference_assessment: PairPreference | None = None


class CrossChartGroup(PartialOutput):
    kind: GroupKind | None = None
    positions: list[str] | None = None
    branches: list[str] | None = None
    bureau: str | None = None
    arched: str | None = None
    effect_status: Literal["relation_only"] | None = None
    source_scope: Literal["cross_person", "person1", "person2"] | None = None
    natal_matches: list[Role] | None = None


class CrossChartPunishment(PartialOutput):
    source: str | None = None
    target: str | None = None
    branches: list[str] | None = None


class CrossChartRelations(PartialOutput):
    pairs: list[RelationEvidence] | None = None
    groups: list[CrossChartGroup] | None = None
    directional_punishments: list[CrossChartPunishment] | None = None
    status: str | None = None
    person1_candidates: list[dict[str, OpenJsonValue]] | None = None
    person2_candidates: list[dict[str, OpenJsonValue]] | None = None
    candidates: list[dict[str, OpenJsonValue]] | None = None


class CrossChartStar(PartialOutput):
    pillar: str | None = None
    stem: str | None = None
    location: Literal["heavenly_stem", "hidden_stem"] | None = None
    ten_god: str | None = None


class DirectionalTenGods(PartialOutput):
    source: Role | None = None
    target: Role | None = None
    target_day_stem: str | None = None
    stars: list[CrossChartStar] | None = None
    status: str | None = None
    candidates: list[dict[str, OpenJsonValue]] | None = None


class SourceAnnotationComparison(PartialOutput):
    status: str | None = None
    computed_strength: Grade | None = None
    strength_model: str | None = None
    strength_model_basis: str | None = None
    literal_match_count: int | None = None
    known_annotation_count: int | None = None
    unknown_or_unannotated_count: int | None = None
    agreeing_known_count: int | None = None
    differing_known_count: int | None = None
    retained_expected_strengths: list[Grade] | None = None
    records: list[dict[str, OpenJsonValue]] | None = None
    reference_index: dict[str, OpenJsonValue] | None = None
    calculation_overridden: Literal[False] | None = None


class SourceCurrentCalculation(PartialOutput):
    strength_level: Grade | None = None
    strength_model_basis: str | None = None
    strength_model: StrengthModelOutput | None = None
    day_master: dict[str, OpenJsonValue] | None = None
    favorable_elements: list[str] | None = None
    dominant_structure: dict[str, OpenJsonValue] | None = None


class LiteralPillarConsistency(PartialOutput):
    rule: Literal["五虎遁", "五鼠遁"] | None = None
    expected_pillars: list[str] | None = Field(
        default=None,
        description=(
            "按原样年干或日干推算的候选干支。子时依次列出按原日干及按次日干"
            "所起的时柱，不据此判定出生时段。"
        ),
    )
    matches: bool | None = None


class LiteralSourceInputContext(PartialOutput):
    pillars: list[str] | None = None
    valid_sexagenary_characters: bool | None = None
    month_pillar_consistency: LiteralPillarConsistency | None = None
    hour_pillar_consistency: LiteralPillarConsistency | None = None
    input_kind: Literal["literal_four_pillars"] | None = None
    birth_datetime_reconstructed: Literal[False] | None = None


class AnalysisReference(PartialOutput):
    method_id: Literal["bazi_analysis_instant_v1"] | None = AUDIT_FACT
    basis: (
        Literal[
            "implicit_execution_clock",
            "explicit_components",
            "declared_partial_components",
            "explicit_age_reference",
        ]
        | None
    ) = AUDIT_FACT
    analysis_datetime: str | None = None
    utc_datetime: str | None = None
    timezone: str | None = None
    fold: int | None = Field(default=None, ge=0, le=1)
    precision: Literal["execution_clock", "minute"] | None = None
    provided_fields: list[str] | None = AUDIT_FACT
    defaulted_from_clock: list[str] | None = AUDIT_FACT
    fixed_defaults: dict[str, int] | None = AUDIT_FACT
    scope: str | None = AUDIT_FACT


class TimingNode(PartialOutput):
    id: str | None = None
    scope: str | None = None
    layer: str | None = None
    stem: str | None = None
    branch: str | None = None
    pillar: str | None = None


class TimingRelation(PartialOutput):
    id: str | None = None
    rule_id: str | None = None
    participants: list[str] | None = None
    scope: str | None = None
    source: str | None = None
    target: str | None = None
    group: str | None = None
    bureau: str | None = None
    detail: str | None = None
    complete: bool | None = None
    traditional_label: str | None = None
    tombs: list[str] | None = None
    tomb_branch: str | None = None


class TimingInteractions(PartialOutput):
    nodes: list[TimingNode] | None = None
    ten_god_context: list[dict[str, OpenJsonValue]] | None = None
    relations: list[TimingRelation] | None = None


class PillarsCandidate(PartialOutput):
    pillars: dict[str, str] | None = None
    first_sample_at: str | None = None
    last_sample_at: str | None = None
    sample_count: int | None = None
    event_probe_count: int | None = None
    first_event_probe_at: str | None = None
    last_event_probe_at: str | None = None
    evidence_sources: (
        list[Literal["minute_grid", "event_probe", "dayun_event_probe"]] | None
    ) = None


class BirthTimeEvent(PartialOutput):
    kind: (
        Literal[
            "jie",
            "civil_clock",
            "solar_clock",
            "dayun_nominal_month_carry",
            "dayun_civil_clock",
            "dayun_future_civil_gap_end",
            "dayun_future_civil_fold_end",
            "dayun_analysis_moment",
            "dayun_decade_leap_clip",
        ]
        | None
    ) = None
    name: str | None = None
    lower_utc: str | None = None
    upper_utc: str | None = None
    at_utc: str | None = None
    bracket_width_seconds: float | None = None
    civil_point: CivilPointEvidence | None = None
    reference_point: CivilPointEvidence | None = None
    bracket_basis: Literal["nominal_gregorian_microsecond_enclosure_v1"] | None = None
    source: dict[str, str] | None = None

    @model_validator(mode="after")
    def preserve_nominal_point_bracket(self, info: ValidationInfo) -> "BirthTimeEvent":
        if self.bracket_basis != "nominal_gregorian_microsecond_enclosure_v1":
            return self
        if info.context and info.context.get("full_result"):
            if (
                self.civil_point is None
                or self.lower_utc is None
                or self.upper_utc is None
            ):
                raise ValueError("完整名义事件括区间须保留主点及两端标签")
            if (
                self.kind == "dayun_nominal_month_carry"
                and self.reference_point is None
            ):
                raise ValueError("完整名义月进位须保留同次实际参考节令主点")
        day = self.civil_point.known_day() if self.civil_point is not None else None
        if day is None:
            return self
        expected_lower, expected_upper = nominal_calendar_bracket(day)
        if self.lower_utc is not None:
            lower = ZonedCalendar.from_isoformat(self.lower_utc).utc
            if lower != expected_lower:
                raise ValueError("名义事件下端须为保留坐标的微秒格点下包")
        if self.upper_utc is not None:
            upper = ZonedCalendar.from_isoformat(self.upper_utc).utc
            if upper != expected_upper:
                raise ValueError("名义事件上端须为保留坐标的微秒格点上包")
        if self.at_utc is not None:
            if ZonedCalendar.from_isoformat(self.at_utc).utc != expected_upper:
                raise ValueError("名义事件代表标签须为括区间上端，不冒充未舍入主点")
        if self.bracket_width_seconds is not None:
            width = float(
                (expected_upper.julian_day_exact() - expected_lower.julian_day_exact())
                * 86400
            )
            if self.bracket_width_seconds != width:
                raise ValueError("名义事件括区间宽度须与所声明坐标外包一致")
        return self


class BirthTimeSensitivity(PartialOutput):
    method_id: str | None = None
    status: str | None = None
    status_scope: str | None = None
    dayun_assessment_status: str | None = None
    unavailable_fields: list[str] | None = None
    boundary_ranges_vary: bool | None = None
    uncertainty_minutes: int | None = None
    sample_count: int | None = None
    event_probe_count: int | None = None
    natal_event_probe_count: int | None = None
    dayun_event_probe_count: int | None = None
    additional_event_probe_count: int | None = None
    total_assessed_instants: int | None = None
    birth_at_range: dict[str, str] | None = None
    sampling_policy: str | None = None
    boundary_range_scope: str | None = None
    event_analysis: dict[str, OpenJsonValue] | None = None
    dayun_event_analysis: dict[str, OpenJsonValue] | None = None
    pillars_candidates: list[PillarsCandidate] | None = None
    current_dayun_candidates: list[dict[str, OpenJsonValue]] | None = None
    dayun_boundary_ranges: list[dict[str, OpenJsonValue]] | None = None
    affected_fields: list[str] | None = None
    interpretation_scope: str | None = None


def _object(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError("完整八字结果缺少计算依据对象")
    return value


def _keys(
    value: object, names: str, *, nullable: set[str] | None = None
) -> Mapping[str, object]:
    obj = _object(value)
    for key in names.split():
        if key not in obj or (obj[key] is None and key not in (nullable or set())):
            raise ValueError("完整八字结果缺少计算依据字段：" + key)
        entry = obj[key]
        if isinstance(entry, str) and not entry.strip():
            raise ValueError("完整八字计算依据不能为空字符串：" + key)
    return obj


def _calendar(value: object) -> None:
    c = _keys(
        value,
        "timezone solar_datetime current_solar_term next_solar_term solar_term_delta bazi_month_boundary lunar_calendar lunar_calendar_support",
        nullable={"lunar_calendar"},
    )
    support = _keys(c["lunar_calendar_support"], "supported supported_range")
    _keys(support["supported_range"], "start end")
    if support["supported"] is True:
        _keys(c["lunar_calendar"], "year month day is_leap_month day_ganzhi")
    elif support["supported"] is False:
        _keys(support, "reason")
        if c["lunar_calendar"] is not None:
            raise ValueError("表外农历不能以完整计算结果交付")
    else:
        raise ValueError("完整八字结果须明示农历支持状态")
    month = _keys(
        c["bazi_month_boundary"],
        "branch month_index comparison_datetime elapsed_basis elapsed_seconds_since_start elapsed_seconds_until_next days_since_start days_until_next start_term next_term",
    )
    for term in (
        c["current_solar_term"],
        c["next_solar_term"],
        month["start_term"],
        month["next_term"],
    ):
        evidence = _keys(term, "name timezone resolution_provider ephemeris_model")
        if evidence.get("datetime_utc") is not None:
            _keys(evidence, "datetime_utc civil_point comparison_policy")
        else:
            _keys(evidence, "datetime_with_offset utc_offset_seconds fold")
    _keys(c["solar_term_delta"], "days_since_current days_until_next description")


def require_complete_bazi_anchors(key: str, result: Mapping[str, object]) -> None:
    """Validate required anchors on full successful BaZi results."""
    if key not in BAZI_ANCHOR_TOOLS:
        return
    coverage = result.get("coverage") if isinstance(result, Mapping) else None
    cov_mode = coverage.get("mode") if isinstance(coverage, Mapping) else None
    shichen_count = (
        coverage.get("shichen_count") if isinstance(coverage, Mapping) else None
    )
    three_pillar = cov_mode == "three_pillars_hour_unknown" or (
        cov_mode == "birth_time_window"
        and result.get("status") == "partial"
        and shichen_count != 1
    )
    sensitive: set[str] = set()
    if isinstance(coverage, Mapping):
        raw_sens = coverage.get("boundary_sensitive_pillars")
        if isinstance(raw_sens, (list, tuple, set)):
            sensitive = {str(p) for p in raw_sens}

    r = _keys(
        result,
        "person_info four_pillars day_master element_distribution favorable_elements favorable_elements_status ten_gods patterns calendar_context structure_profile intra_month_duty strength_model",
        nullable=(
            (
                {"favorable_elements", "element_distribution"}
                if sensitive
                else {"favorable_elements"}
            )
            if three_pillar
            else None
        ),
    )
    _keys(
        r["person_info"],
        "name gender birth_datetime birth_timezone zi_hour_policy",
    )
    expected_positions = ("year", "month", "day") if three_pillar else POSITIONS
    pillars = _keys(
        r["four_pillars"],
        "year month day hour",
        nullable=({"hour"} | sensitive) if three_pillar else None,
    )
    for name in expected_positions:
        if three_pillar and name in sensitive:
            if pillars.get(name) is not None:
                raise ValueError(f"边界敏感日未知时辰不得将 {name} 柱输出为确定单柱")
        else:
            _keys(pillars[name], "stem branch")
    if three_pillar and pillars.get("hour") is not None:
        raise ValueError("时辰未知三柱模式不得伪造时柱")
    if three_pillar and sensitive and r.get("element_distribution") is not None:
        raise ValueError("边界敏感日未知时辰不得将单一午正锚点五行分布输出为确定事实")

    if three_pillar:
        dm_nullable = (
            {
                "stem",
                "element",
                "polarity",
                "month_phase",
                "in_season",
                "vigorous_roots",
            }
            if sensitive
            else None
        )
        dm = _keys(
            r["day_master"],
            "stem element polarity month_phase in_season vigorous_roots",
            nullable=dm_nullable,
        )
        if dm.get("strength") is not None or dm.get("support_share") is not None:
            raise ValueError("时辰未知三柱模式不得将工程强弱裁定为确定事实")
    else:
        dm = _keys(
            r["day_master"],
            "stem element polarity month_phase in_season vigorous_roots strength",
        )
    if "classical_adjudication" in dm:
        raise ValueError("禁止在 day_master 中保留 classical_adjudication 误导性标签")

    _keys(
        r["ten_gods"],
        " ".join(expected_positions),
        nullable=set(expected_positions) if three_pillar and sensitive else None,
    )
    if three_pillar:
        profile = _keys(
            r["structure_profile"],
            "assessment_status month_pattern seasonal_climate",
            nullable=(
                {"month_pattern", "seasonal_climate"}
                if sensitive & {"month", "day"}
                else None
            ),
        )
        if profile["assessment_status"] not in {
            "incomplete_missing_hour",
            "boundary_ambiguous",
        }:
            raise ValueError("时辰未知三柱模式 assessment_status 须如实标注未定状态")
        if (
            r["favorable_elements"] is not None
            or profile.get("useful_elements") is not None
            or profile.get("avoid_elements") is not None
            or profile.get("dominant_structure") is not None
        ):
            raise ValueError("时辰未知三柱模式不得输出已定喜用神或全局主格裁定")
    else:
        profile = _keys(
            r["structure_profile"],
            "assessment_status month_pattern dominant_structure useful_elements avoid_elements seasonal_climate",
        )
        if profile["assessment_status"] != "adjudicated":
            raise ValueError("完整四柱结果须为 adjudicated 状态")
    if "classical_adjudication" in profile:
        raise ValueError(
            "禁止在 structure_profile 中保留 classical_adjudication 误导性标签"
        )

    sm = _keys(r["strength_model"], "model method_id basis status")
    if sm["basis"] != "engineering_weights_not_unique_classical_rule":
        raise ValueError("strength_model 须明示工程加权依据标签")
    if three_pillar:
        if (
            sm.get("strength_level") is not None
            or sm.get("favorable_elements") is not None
        ):
            raise ValueError("时辰未知时 strength_model 不得给出确定全局身强或喜用结论")
    else:
        _keys(sm, "strength_level support_share policy")

    if key == "bazi_birth_chart":
        _keys(
            r,
            "three_origins taixi kongwang shensha three_origins_shensha timing_overview",
        )
    _calendar(r["calendar_context"])


# --- Public Tool Output Models (13 BaZi, Compatibility & Timing tools) ---


class CompareBaziSourcesOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Annotated[Literal["complete", "partial"] | None, FULL_FACT] = None
    analysis_context: Annotated[LiteralSourceInputContext | None, FULL_FACT] = None
    analysis_type: str | None = None
    current_calculation: Annotated[SourceCurrentCalculation | None, FULL_FACT] = None
    four_pillars: Annotated[FourPillars | None, FULL_FACT] = None
    source_comparison: Annotated[SourceAnnotationComparison | None, FULL_FACT] = None
    coverage: SourceComparisonCoverageOutput | None = None
    conflicts: list[EpistemicConflict] | None = None


class _BaziUnifiedNatalBase(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_type: str | None = None
    avoid_elements: list[str] | None = None
    calendar_context: CalendarContext | None = None
    coverage: Object | None = None
    day_master: Annotated[DayMaster | None, FULL_FACT] = None
    element_distribution: Object | None = None
    element_seasonal_phase: Object | None = None
    favorable_elements: list[str] | None = None
    favorable_elements_status: str | None = None
    four_pillars: Annotated[FourPillars | None, FULL_FACT] = None
    intra_month_duty: Object | None = None
    patterns: Object | list[JsonValue] | None = None
    person_info: PersonInfo | None = None
    strength_model: StrengthModelOutput | None = None
    structure_profile: EvidenceStructureProfile | None = None
    ten_gods: Object | None = None


class BaziBirthChartOutput(_BaziUnifiedNatalBase):
    status: str | None = None
    engine: str | None = None
    time_algorithm: str | None = None
    analysis_date: str | None = None
    birth_time_window: dict[str, OpenJsonValue] | None = None
    birth_time_window_candidates: list[dict[str, OpenJsonValue]] | None = None
    unavailable_fields: list[str] | None = None
    three_origins: Annotated[dict[str, OpenJsonValue] | None, FULL_FACT] = None
    taixi: dict[str, OpenJsonValue] | None = None
    kongwang: dict[str, OpenJsonValue] | None = None
    shensha: list[dict[str, OpenJsonValue]] | None = None
    shensha_triggered: list[dict[str, OpenJsonValue]] | None = None
    three_origins_shensha: list[dict[str, OpenJsonValue]] | None = None
    analysis_calendar: CalendarContext | None = None
    timing_overview: Annotated[dict[str, OpenJsonValue] | None, FULL_FACT] = None


class BaziCompatibilityOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: Literal["complete", "partial"] | None = None
    birth_time_window: Object | None = None
    birth_time_window_candidates: Object | None = None
    unavailable_fields: list[str] | None = None
    coverage: Object | None = None
    relationship_type: (
        Literal["general", "marriage", "friendship", "business", "family"] | None
    ) = None
    person_info: dict[Role, PersonInfo] | None = None
    natal_contexts: Annotated[dict[Role, PairNatalContext] | None, FULL_FACT] = None
    element_relationship: Object | None = None
    nayin_comparison: dict[str, OpenJsonValue] | None = None
    day_pillar_synergy: dict[str, OpenJsonValue] | None = None
    element_complementarity: dict[str, OpenJsonValue] | None = None
    cross_shensha: dict[str, OpenJsonValue] | None = None
    cross_chart_relations: Annotated[CrossChartRelations | None, FULL_FACT] = None
    directional_ten_gods: Annotated[
        dict[Literal["person1_to_person2", "person2_to_person1"], DirectionalTenGods]
        | None,
        FULL_FACT,
    ] = None


class BaziTimingOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: str | None = None
    birth_time_window: Object | None = None
    birth_time_window_candidates: list[dict[str, OpenJsonValue]] | None = None
    unavailable_fields: list[str] | None = None
    analysis_calendar: Object | None = None
    analysis_context: AnalysisReference | None = None
    analysis_type: str | None = None
    birth_time_sensitivity: BirthTimeSensitivity | None = None
    calendar_context: CalendarContext | None = None
    combined_effects: Object | None = None
    coverage: Object | None = None
    dayun: Annotated[Object | list[JsonValue] | None, FULL_FACT] = None
    element_distribution: Object | None = None
    four_pillars: Annotated[FourPillars | None, FULL_FACT] = None
    interaction_analysis: Annotated[TimingInteractions | None, FULL_FACT] = None
    liunian: Annotated[Object | None, FULL_FACT] = None
    liuri: Object | None = None
    liushi: Object | None = None
    liuyue: Object | None = None
    person_info: PersonInfo | None = None


class DayunAgeRange(PartialOutput):
    start: float | None = None
    end: float | None = None


class DayunTimelineItem(PartialOutput):
    period: int | None = None
    pillar: str | None = None
    stem: str | None = None
    branch: str | None = None
    stem_ten_god: str | None = None
    nayin: str | None = None
    age_range: DayunAgeRange | None = None
    start: str | None = None
    end: str | None = None


class BaziTimelineItemBase(PartialOutput):
    """Canonical core envelope shared across yearly, monthly, daily, and hourly BaZi timelines."""

    order: int | None = None
    start: str | None = None
    end: str | None = None
    pillar: str | None = None
    stem: str | None = None
    branch: str | None = None
    element: str | None = None
    nayin: str | None = None
    stem_ten_god: str | None = None
    overall_effect: str | None = None
    element_effects: dict[str, OpenJsonValue] | None = None
    natal_relations: list[dict[str, OpenJsonValue]] | None = None
    shensha: list[dict[str, OpenJsonValue]] | None = None


class BaziYearlyTimelineItem(BaziTimelineItemBase):
    year: int | None = None
    year_boundary_policy: str | None = None
    year_boundary_basis: str | None = None
    solar_year_window: dict[str, str] | None = None
    hidden_stems: list[dict[str, OpenJsonValue]] | None = None


class BaziMonthlyTimelineItem(BaziTimelineItemBase):
    analysis_datetime: str | None = None
    liunian_pillar: str | None = None
    start_term: str | None = None
    end_term: str | None = None
    solar_term_window: dict[str, OpenJsonValue] | None = None
    interactions: dict[str, OpenJsonValue] | None = None
    intra_month_transitions: list[dict[str, OpenJsonValue]] | None = None


class BaziDailyTimelineItem(BaziTimelineItemBase):
    date: str | None = None
    weekday: str | None = None
    late_zi_rollover_applied: bool | None = None


class BaziHourlyTimelineItem(BaziTimelineItemBase):
    analysis_datetime: str | None = None
    hour: int | None = None
    shichen: str | None = None
    hidden_stems: list[dict[str, OpenJsonValue]] | None = None


class BaziLuckCyclesOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: str | None = None
    birth_time_window: Object | None = None
    birth_time_window_candidates: list[dict[str, OpenJsonValue]] | None = None
    coverage: Object | None = None
    unavailable_fields: list[str] | None = None
    dayun_boundary_ranges: list[Object] | None = None
    analysis_context: AnalysisReference | None = None
    analysis_type: str | None = None
    birth_time_sensitivity: BirthTimeSensitivity | None = None
    calendar_context: CalendarContext | None = None
    dayun: Annotated[Object | list[JsonValue] | None, FULL_FACT] = None
    dayun_timeline: list[DayunTimelineItem] | None = None
    element_distribution: Object | None = None
    element_effects: Object | None = None
    person_info: PersonInfo | None = None
    timing_context: Object | None = None


class BaziYearlyTimingOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: str | None = None
    birth_time_window: Object | None = None
    birth_time_window_candidates: list[dict[str, OpenJsonValue]] | None = None
    coverage: Object | None = None
    unavailable_fields: list[str] | None = None
    analysis_context: AnalysisReference | None = None
    analysis_type: str | None = None
    calendar_context: CalendarContext | None = None
    element_distribution: Object | None = None
    element_effects: Object | None = None
    liunian: Annotated[Object | None, FULL_FACT] = None
    person_info: PersonInfo | None = None
    yearly_timeline: list[BaziYearlyTimelineItem] | None = None


class BaziMonthlyTimingOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: str | None = None
    birth_time_window: Object | None = None
    birth_time_window_candidates: list[dict[str, OpenJsonValue]] | None = None
    unavailable_fields: list[str] | None = None
    analysis_calendar: Object | None = None
    analysis_context: AnalysisReference | None = None
    analysis_type: str | None = None
    calendar_context: CalendarContext | None = None
    combined_effects: Object | None = None
    coverage: Object | None = None
    element_distribution: Object | None = None
    element_effects: Object | None = None
    liunian: Object | None = None
    liuyue: Annotated[Object | None, FULL_FACT] = None
    monthly_timeline: list[BaziMonthlyTimelineItem] | None = None
    person_info: PersonInfo | None = None
    timeline_sampling: Object | None = None


class BaziDailyTimingOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: str | None = None
    birth_time_window: Object | None = None
    birth_time_window_candidates: list[dict[str, OpenJsonValue]] | None = None
    coverage: Object | None = None
    unavailable_fields: list[str] | None = None
    analysis_calendar: Object | None = None
    analysis_context: AnalysisReference | None = None
    analysis_type: str | None = None
    calendar_context: CalendarContext | None = None
    daily_timeline: list[BaziDailyTimelineItem] | None = None
    element_distribution: Object | None = None
    element_effects: Object | None = None
    liuri: Annotated[Object | None, FULL_FACT] = None
    person_info: PersonInfo | None = None


class BaziHourlyTimingOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    status: str | None = None
    birth_time_window: Object | None = None
    birth_time_window_candidates: list[dict[str, OpenJsonValue]] | None = None
    coverage: Object | None = None
    unavailable_fields: list[str] | None = None
    analysis_calendar: Object | None = None
    analysis_context: AnalysisReference | None = None
    analysis_type: str | None = None
    calendar_context: CalendarContext | None = None
    element_distribution: Object | None = None
    element_effects: Object | None = None
    hourly_timeline: list[BaziHourlyTimelineItem] | None = None
    liushi: Annotated[Object | None, FULL_FACT] = None
    person_info: PersonInfo | None = None


class BaziTimingUnifiedOutput(ProjectedOutput):
    """Superset envelope across all bazi_timing scopes."""

    run_metadata: RunMetadata | None = None
    status: str | None = None
    birth_time_window: Object | None = None
    birth_time_window_candidates: list[dict[str, OpenJsonValue]] | None = None
    dayun_boundary_ranges: list[Object] | None = None
    analysis_calendar: Object | None = None
    analysis_context: Annotated[AnalysisReference | None, FULL_FACT] = None
    analysis_type: str | None = None
    birth_time_sensitivity: BirthTimeSensitivity | None = None
    calendar_context: CalendarContext | None = None
    combined_effects: Object | None = None
    coverage: Object | None = None
    unavailable_fields: list[str] | None = None
    dayun: Object | list[JsonValue] | None = None
    dayun_timeline: list[DayunTimelineItem] | None = None
    timing_context: Object | None = None
    element_distribution: Object | None = None
    element_effects: Object | None = None
    four_pillars: FourPillars | None = None
    interaction_analysis: TimingInteractions | None = None
    liunian: Object | None = None
    yearly_timeline: list[BaziYearlyTimelineItem] | None = None
    liuyue: Object | None = None
    monthly_timeline: list[BaziMonthlyTimelineItem] | None = None
    timeline_sampling: Object | None = None
    liuri: Object | None = None
    daily_timeline: list[BaziDailyTimelineItem] | None = None
    liushi: Object | None = None
    hourly_timeline: list[BaziHourlyTimelineItem] | None = None
    person_info: PersonInfo | None = None


BAZI_TIMING_SCOPE_OUTPUT_MODELS: dict[str, type[ProjectedOutput]] = {
    "comprehensive": BaziTimingOutput,
    "luck_cycles": BaziLuckCyclesOutput,
    "yearly": BaziYearlyTimingOutput,
    "monthly": BaziMonthlyTimingOutput,
    "daily": BaziDailyTimingOutput,
    "hourly": BaziHourlyTimingOutput,
}


class SolarTermTimelineOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: AnalysisReference | None = None
    analysis_type: str | None = None
    calendar_context: CalendarContext | None = None
    jieqi_timeline: Annotated[list[JsonValue] | None, FULL_FACT] = None
    person_info: PersonInfo | None = None
    solar_terms: list[SolarTerm] | None = None


class SolarTermsAnalysisContext(PartialOutput):
    analysis_year: int | None = None
    year: int | str | None = None
    timezone: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    requested_jieqis: list[str] | None = None


class SolarTermsForYearOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: Annotated[SolarTermsAnalysisContext | None, FULL_FACT] = None
    analysis_type: str | None = None
    solar_terms: list[SolarTerm] | None = None
    year: int | str | None = None
    warnings: list[str] | None = None


class LunarCalendarAnalysisContext(PartialOutput):
    analysis_year: int | None = None
    analysis_month: int | None = None
    analysis_day: int | None = None
    analysis_hour: int | None = None
    analysis_minute: int | None = None
    date: str | None = None
    time: str | None = None
    input_datetime: str | None = None
    corrected_datetime: str | None = None
    timezone: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    use_true_solar_time: bool | None = None
    time_algorithm: str | None = None
    total_correction_minutes: float | None = None


class LunarCalendarTimeOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: LunarCalendarAnalysisContext | None = None
    analysis_type: str | None = None
    calendar_context: CalendarContext | None = None
    day: str | None = None
    day_ganzhi: str | None = None
    day_int: int | None = None
    four_pillars: Annotated[FourPillars | None, FULL_FACT] = None
    jiedelta: str | None = None
    jieqi: str | None = None
    leap: bool | None = None
    lunar_calendar: LunarCalendar | None = None
    lunar_date_basis: str | None = None
    month: str | None = None
    month_ganzhi: str | None = None
    month_int: int | None = None
    nongli: Object | str | None = None
    time_ganzhi: str | None = None
    year_ganzhi: str | None = None
    warnings: list[str] | None = None


class ZodiacProfile(PartialOutput):
    year: int | None = None
    year_ganzhi: str | None = None
    stem: str | None = None
    branch: str | None = None
    zodiac_zh: str | None = None
    zodiac_en: str | None = None
    index: int | None = Field(default=None, ge=1, le=12)
    element: str | None = None
    yin_yang: Literal["yang", "yin"] | None = None
    trine_group: list[str] | None = None
    trine_zodiacs: list[str] | None = None
    trine_element: str | None = None
    six_harmony_branch: str | None = None
    six_harmony_zodiac: str | None = None
    six_clash_branch: str | None = None
    six_clash_zodiac: str | None = None
    six_harm_branch: str | None = None
    six_harm_zodiac: str | None = None
    six_destruction_branch: str | None = None
    six_destruction_zodiac: str | None = None
    punishment_branches: list[str] | None = None


class ZodiacRelationDetail(PartialOutput):
    branch_a: str | None = None
    zodiac_a: str | None = None
    branch_b: str | None = None
    zodiac_b: str | None = None
    same_branch: bool | None = None
    six_harmony: bool | None = None
    three_harmony: bool | None = None
    trine_element: str | None = None
    six_clash: bool | None = None
    six_harm: bool | None = None
    six_destruction: bool | None = None
    punishment: Literal["self_punishment", "group_punishment"] | None = None
    active_relations: list[str] | None = None


class ZodiacTaiSuiEntry(PartialOutput):
    subject_branch: str | None = None
    subject_zodiac: str | None = None
    target_branch: str | None = None
    target_zodiac: str | None = None
    tai_sui_tags: list[str] | None = None
    has_conflict_with_tai_sui: bool | None = None
    relations: ZodiacRelationDetail | None = None


class ZodiacTaiSuiByConvention(PartialOutput):
    lichun: ZodiacTaiSuiEntry | None = None
    lunar_new_year: ZodiacTaiSuiEntry | None = None


class ZodiacTaiSuiContext(PartialOutput):
    analysis_year: int | None = None
    target_year_ganzhi: str | None = None
    target_branch: str | None = None
    target_zodiac: str | None = None
    by_convention: ZodiacTaiSuiByConvention | None = None


class ZodiacRelationsByConvention(PartialOutput):
    lichun: ZodiacRelationDetail | None = None
    lunar_new_year: ZodiacRelationDetail | None = None


class ZodiacCompatibilityContext(PartialOutput):
    person2_birth_date: str | None = None
    person2_lichun: ZodiacProfile | None = None
    person2_lunar_new_year: ZodiacProfile | None = None
    person2_lichun_candidates: list[ZodiacProfile] | None = None
    person2_boundary_conflict: bool | None = None
    relations_by_convention: ZodiacRelationsByConvention | None = None


class ZodiacConflict(PartialOutput):
    kind: str | None = None
    lichun_zodiac: str | None = None
    lichun_branch: str | None = None
    lunar_new_year_zodiac: str | None = None
    lunar_new_year_branch: str | None = None
    lichun_datetime: str | None = None
    lunar_display: str | None = None
    candidate_branches: list[str] | None = None


class ZodiacCoverage(PartialOutput):
    birth_time_unknown: bool | None = None
    lichun_resolved: bool | None = None
    lunar_new_year_resolved: bool | None = None
    lichun_boundary_time_sensitive: bool | None = None
    person2_lichun_resolved: bool | None = None
    person2_lunar_new_year_resolved: bool | None = None
    person2_lichun_boundary_time_sensitive: bool | None = None


class ChineseZodiacOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_type: str | None = None
    status: Annotated[Literal["complete", "partial"] | None, FULL_FACT] = None
    birth_date: str | None = None
    birth_timezone: str | None = None
    lichun_datetime: str | None = None
    lunar_display: str | None = None
    lichun: ZodiacProfile | None = None
    lunar_new_year: ZodiacProfile | None = None
    lichun_candidates: list[ZodiacProfile] | None = None
    boundary_conflict: bool | None = None
    conflicts: list[ZodiacConflict] | None = None
    coverage: ZodiacCoverage | None = None
    annual_tai_sui: ZodiacTaiSuiContext | None = None
    compatibility: ZodiacCompatibilityContext | None = None
