"""Output contracts for Shaozi Canping / Jinsuo Yinchuan numerology."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, JsonValue, ValidationInfo, model_validator

from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.common import (
    CalendarContext,
    CivilPointEvidence,
    CivilPointLabelEvidence,
    FourPillars,
)
from fatebridge.core.contracts.numerology import (
    NumerologyEvidence,
    _ClockPolicy,
    _KnownFalse,
    _Profile,
)
from fatebridge.core.numerology.timing import (
    APPLIED,
    SUMMARIES,
    clause_role,
    clock_policy_for_rules,
    date_mapping_statement,
    source_readings,
)
from fatebridge.core.receipt_models import Object, RunMetadata
from fatebridge.utils.civil_time import ZonedCalendar


class CanpingTextWitness(PartialOutput):
    element: str | None = None
    number: int | None = None
    kind: Literal["male", "female", "luck"] | None = None
    text: str | None = None
    pdf_pages: list[int] | None = None
    body_pdf_page: int | None = None
    source_occurrence_id: str | None = Field(default=None, min_length=1)
    header_pdf_page: int | None = Field(default=None, gt=0)
    number_occurrence_count: int | None = Field(default=None, gt=0)
    number_occurrence_ambiguous: bool | None = None
    reading_uncertainties: list[str] | None = None
    source_corpus_id: str | None = None
    text_status: str | None = None
    relation: (
        Literal[
            "same_text",
            "different_text",
            "selected_reading_uncertain",
            "witness_reading_uncertain",
            "both_readings_uncertain",
        ]
        | None
    ) = None
    replaces_selected_text: Literal[False] | None = None
    inherited_reading_matches: bool | None = None


class CanpingReadingRevision(PartialOutput):
    rereading_id: str | None = None
    previous_collation_version: str | None = None
    previous_text: str | None = None
    previous_cell_status: Literal["source_reading_uncertain"] | None = None
    source_pdf_page: int | None = Field(default=None, gt=0)
    note: str | None = None


class CanpingNumberReadingEvidence(PartialOutput):
    element: str | None = None
    provisional_number: int | None = None
    pdf_page: int | None = Field(default=None, gt=0)
    observed_header: str | None = None
    obstruction_kind: Literal["seal_overprint", "faded_digit"] | None = None
    note: str | None = None
    resolution_status: Literal["unresolved"] | None = None
    witness_id: str | None = None
    body_evidence_basis: (
        Literal["prior_literal_transcription_not_new_body_collation"] | None
    ) = None


class CanpingTextSelection(PartialOutput):
    element: str | None = None
    number: int | None = None
    kind: Literal["male", "female", "luck"] | None = None
    column: str | None = None
    corpus_key: str | None = None
    row_status: str | None = None
    cell_status: str | None = None
    corrected_number: int | None = None
    collation_id: str | None = None
    source_pdf_page: int | None = None
    reading_notes: list[str] | None = None
    reading_uncertainties: list[str] | None = None
    number_reading_uncertainties: list[str] | None = None
    number_attribution_status: Literal["provisional_inherited_key"] | None = None
    reading_revision: CanpingReadingRevision | None = None
    body_reading_status: (
        Literal[
            "source_body_visually_read",
            "source_body_printed_blank",
            "source_body_printed_partial_blank",
            "source_body_reading_uncertain",
        ]
        | None
    ) = None
    number_reading_evidence: CanpingNumberReadingEvidence | None = None
    editorial_unknown_marker: str | None = None
    witnesses: list[CanpingTextWitness] | None = None
    inherited_text: str | None = None
    inherited_number: int | None = None
    unapplied_note: dict[str, JsonValue] | None = None


class CanpingPairResolution(PartialOutput):
    same_number: bool | None = None
    distinct_numbers: int | None = None
    local_text_availability: str | None = None
    source_rule_pdf_page: int | None = None
    independent_evidence_count: int | None = None
    scope: str | None = None


class CanpingInterval(PartialOutput):
    """Half-open interval labels and optional point bounds."""

    start_at: str | None = None
    end_at: str | None = None
    start_point: CivilPointEvidence | None = None
    end_point: CivilPointEvidence | None = None
    comparison_policy: Literal["retained_nominal_civil_point_v1"] | None = None

    @model_validator(mode="after")
    def coherent_interval(self, info: ValidationInfo) -> "CanpingInterval":
        if (
            info.context
            and info.context.get("full_result")
            and self.comparison_policy == "retained_nominal_civil_point_v1"
            and any(
                value is None
                for value in (
                    self.start_at,
                    self.end_at,
                    self.start_point,
                    self.end_point,
                )
            )
        ):
            raise ValueError("精确配运区间缺少完整数值端点或显示标签。")
        for evidence, label in (
            (self.start_point, self.start_at),
            (self.end_point, self.end_at),
        ):
            point = evidence.known_point() if evidence is not None else None
            if point is not None and label is not None:
                if point.as_calendar() != ZonedCalendar.from_isoformat(label).utc:
                    raise ValueError("配运数值端点与显示标签不一致。")
        start = self.start_point.known_day() if self.start_point is not None else None
        end = self.end_point.known_day() if self.end_point is not None else None
        if start is not None and end is not None and start >= end:
            raise ValueError("配运数值区间须为正长度半开区间。")
        return self


class CanpingSolarTermRecord(CivilPointLabelEvidence):
    name: Literal["立春"] | None = None
    resolution_provider: str | None = None
    ephemeris_model: str | None = None
    solar_model_details: dict[str, JsonValue] | None = None


class CanpingSolarBoundary(PartialOutput):
    year: int | None = None
    record: CanpingSolarTermRecord | None = None
    instant_utc: str | None = None
    ephemeris_retflags: list[int] | None = None
    ephemeris_library_version: str | None = None
    selection: (
        Literal["ordinary_public_year_grid", "bounded_derived_lichun_event"] | None
    ) = None

    @model_validator(mode="after")
    def same_instant(self) -> "CanpingSolarBoundary":
        if self.instant_utc is not None:
            at = ZonedCalendar.from_isoformat(self.instant_utc).utc
            civil = self.record.display_with_offset if self.record is not None else None
            if civil is not None and at != ZonedCalendar.from_isoformat(civil).utc:
                raise ValueError("民用立春与UTC边界不一致。")
        return self


class CanpingSolarContext(PartialOutput):
    policy_id: str | None = None
    origin_civil_year: int | None = None
    origin_bazi_year: int | None = None
    birth_instant_utc: str | None = None
    timezone: str | None = None
    horizon_years: int | None = None
    boundary_count: int | None = None
    observed_models: list[str] | None = None
    derived_event_years: list[int] | None = None
    de440_projection_profile_used: bool | None = None
    de440_extended_projection_profile_used: bool | None = None
    registered_public_input_years: list[int] | None = None
    qualified_origin_civil_year_ranges: list[list[int]] | None = None
    public_model_years_extended: Literal[False] | None = None
    leap_table_expires_at: str | None = None
    scope: str | None = None

    @model_validator(mode="after")
    def complete_horizon(self) -> "CanpingSolarContext":
        if self.horizon_years is not None:
            if not 1 <= self.horizon_years <= 120:
                raise ValueError("年序范围须为1至120。")
            if (
                self.boundary_count is not None
                and self.boundary_count != self.horizon_years + 1
            ):
                raise ValueError("立春边界数量须为年序范围加1。")
        return self


class CanpingVerses(PartialOutput):
    status_shun: str | None = None
    status_ni: str | None = None
    num_ni: int | None = None
    num_shun: int | None = None
    text_ni: str | None = None
    text_shun: str | None = None
    selection_shun: CanpingTextSelection | None = None
    selection_ni: CanpingTextSelection | None = None
    pair_resolution: CanpingPairResolution | None = None


class CanpingRow(CanpingInterval):
    year_start_boundary: CanpingSolarBoundary | None = None
    year_end_boundary: CanpingSolarBoundary | None = None
    age: int | None = None
    age_end: int | None = None
    age_start: int | None = None
    branch: str | None = None
    index: int | None = None
    ni: int | None = None
    num_ni: int | None = None
    num_shun: int | None = None
    shun: int | None = None
    zi_round: int | None = None
    verses: CanpingVerses | None = None
    dayun_branch: str | None = None
    dayun_range: str | None = None
    ganzhi: str | None = None
    taisui_branch: str | None = None
    year: int | None = None
    at: str | None = None
    start_age: float | None = None
    end_age: float | None = None
    status: str | None = None
    pillar: str | None = None
    dayun_index: int | None = None
    dayun_pillar: str | None = None
    segments: list["CanpingRow"] | None = None

    @model_validator(mode="after")
    def coherent_dated_row(self) -> "CanpingRow":
        if self.status == "not_started" and any(
            value is not None
            for value in (
                self.dayun_index,
                self.dayun_branch,
                self.dayun_pillar,
                self.num_ni,
                self.num_shun,
                self.verses,
            )
        ):
            raise ValueError("未起运区间不能附活动大运或条文。")
        at = (
            ZonedCalendar.from_isoformat(self.at).utc.julian_day_exact()
            if self.at is not None
            else None
        )
        start = (
            ZonedCalendar.from_isoformat(self.start_at).utc.julian_day_exact()
            if self.start_at is not None
            else None
        )
        end = (
            ZonedCalendar.from_isoformat(self.end_at).utc.julian_day_exact()
            if self.end_at is not None
            else None
        )
        if at is not None and (
            (start is not None and at < start) or (end is not None and at >= end)
        ):
            raise ValueError("查询时刻不在所选半开区间。")
        for boundary, ending in (
            (self.year_start_boundary, False),
            (self.year_end_boundary, True),
        ):
            if boundary is None:
                continue
            if self.year is not None and boundary.year is not None:
                if boundary.year != self.year + int(ending):
                    raise ValueError("所选年与实际立春边界年份不一致。")
        return self


class CanpingScheduleSource(PartialOutput):
    title: str | None = None
    edition: str | None = None


class CanpingReadingContext(PartialOutput):
    profile_id: _Profile | None = None
    future_clock_policy: _ClockPolicy | None = None
    timezone_spec: str | None = None
    date_mapping_statement: str | None = None

    @model_validator(mode="after")
    def coherent_reading_context(self) -> "CanpingReadingContext":
        if self.profile_id is not None:
            if (
                self.date_mapping_statement is not None
                and self.future_clock_policy is not None
                and self.timezone_spec is not None
            ):
                expected = date_mapping_statement(
                    self.profile_id, self.future_clock_policy, self.timezone_spec
                )
                if self.date_mapping_statement != expected:
                    raise ValueError("阅读日期条件与所选方法及钟制不符。")
        return self


class CanpingScheduleClause(PartialOutput):
    id: str | None = None
    source_id: Literal["heluo_najda", "sanming_nlc"] | None = None
    pdf_page: int | None = Field(default=None, ge=1)
    printed_page: str | None = None
    locator: str | None = None
    text: str | None = None
    kind: str | None = None
    role: (
        Literal[
            "applied_rule",
            "supplementary_ziping_background",
            "source_context",
            "comparison_not_applied",
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def coherent_source_excerpt(self) -> "CanpingScheduleClause":
        if self.id is None:
            return self

        entry = next(
            (x for x in source_readings()["clauses"] if x["id"] == self.id), None
        )
        if entry is None:
            raise ValueError("未登记的配运原句。")
        for key in ("source_id", "pdf_page", "printed_page", "locator", "text", "kind"):
            value = getattr(self, key)
            if value is not None and value != entry[key]:
                raise ValueError("配运原句及其出处不能互换或改写。")
        return self


class CanpingScheduleBasis(PartialOutput):
    policy_id: Literal["canping_schedule_source_mapping_v1"] | None = None
    profile_id: _Profile | None = None
    corpus_id: Literal["canping_schedule_clauses_v1"] | None = None
    corpus_version: str | None = None
    review_status: str | None = None
    sources: dict[str, CanpingScheduleSource] | None = None
    clauses: list[CanpingScheduleClause] | None = None
    applied_clause_ids: list[str] | None = None
    bridge_step_years: Literal[10] | None = None
    target_excerpt_ten_year_step_explicitly_collated: _KnownFalse | None = None
    has_actual_date_mapping: bool | None = None
    datetime_mapping_is_original_source_formula: _KnownFalse | None = None
    calendar_mapping: dict[str, str] | None = None
    age_conversion_result: dict[str, JsonValue] | None = None
    actual_start_at: str | None = None
    timezone_spec: str | None = None
    timezone_rules: dict[str, JsonValue] | None = None
    future_clock_policy: (
        Literal[
            "explicit_fixed_offset_assumption; no_regional_future_rules",
            "pinned_regional_rules; subject_to_future_legislation",
        ]
        | None
    ) = None
    reading_context: CanpingReadingContext | None = None
    summary: str | None = None

    @model_validator(mode="after")
    def coherent_selected_policy(self) -> "CanpingScheduleBasis":
        data = source_readings()
        for field, expected in (
            ("corpus_version", data["version"]),
            ("review_status", data["review_status"]),
        ):
            value = getattr(self, field)
            if value is not None and value != expected:
                raise ValueError("配运来源身份与所选版本不一致。")
        if self.summary is not None:
            possible = (
                [SUMMARIES[self.profile_id]]
                if self.profile_id is not None
                else list(SUMMARIES.values())
            )
            if self.summary not in possible:
                raise ValueError("配运摘要与实际方法或已核范围不一致。")
        if self.sources is not None:
            for source_id, source in self.sources.items():
                expected_source = data["sources"].get(source_id)
                if expected_source is None:
                    raise ValueError("未登记的配运书目来源。")
                for key, expected in expected_source.items():
                    if (
                        key in source.model_fields_set
                        and getattr(source, key) != expected
                    ):
                        raise ValueError("配运书名、版本或书影身份不能互换。")
        if self.timezone_rules is not None:
            expected_policy = clock_policy_for_rules(self.timezone_rules)
            if (
                self.future_clock_policy is not None
                and expected_policy is not None
                and self.future_clock_policy != expected_policy
            ):
                raise ValueError("未来钟面政策与本次时区规则不一致。")
        if self.reading_context is not None:
            for field in ("profile_id", "future_clock_policy", "timezone_spec"):
                outer = getattr(self, field)
                inner = getattr(self.reading_context, field)
                if outer is not None and inner is not None and outer != inner:
                    raise ValueError("阅读上下文与同次配运回执不符。")

        if self.profile_id is not None:
            if self.has_actual_date_mapping is False:
                raise ValueError("所选配运政策必须具有已核实际日期映射。")
            if (
                self.applied_clause_ids is not None
                and self.applied_clause_ids != APPLIED[self.profile_id]
            ):
                raise ValueError("实际采用的配运规则与所选方法不一致。")
            if self.clauses is not None:
                for c in self.clauses:
                    if c.id is not None and c.role is not None:
                        entry = next(x for x in data["clauses"] if x["id"] == c.id)
                        if c.role != clause_role(self.profile_id, entry):
                            raise ValueError("配运原句的本次角色与实际方法不一致。")
        if self.clauses is not None:
            ids = [c.id for c in self.clauses if c.id is not None]
            if len(ids) != len(set(ids)):
                raise ValueError("配运原句不能重复计数。")
        return self


class CanpingSeries(PartialOutput):
    comparison_policy: Literal["retained_nominal_civil_point_v1"] | None = None
    year_boundaries: list[CanpingSolarBoundary] | None = None
    solar_context: CanpingSolarContext | None = None
    dayun: list[CanpingRow] | None = None
    element: str | None = None
    part_name: str | None = None
    qiyun_age: int | None = None
    rows: list[CanpingRow] | None = None
    year_boundary: str | None = None
    birth_pillar_year: int | None = None
    age_policy: str | None = None
    window_start: str | None = None
    window_end: str | None = None

    @model_validator(mode="after")
    def coherent_annual_points(self) -> "CanpingSeries":
        previous_year = None
        for row in self.rows or []:
            if row.year is not None and previous_year is not None:
                if row.year != previous_year + 1:
                    raise ValueError("配运年序年份不连续。")
            previous_year = row.year
        is_windowed = self.window_start is not None or self.window_end is not None
        context = self.solar_context
        if context is not None:
            if self.rows is not None and context.horizon_years is not None:
                if is_windowed:
                    if len(self.rows) > context.horizon_years:
                        raise ValueError("区间过滤年序行数超出声明的范围。")
                elif len(self.rows) != context.horizon_years:
                    raise ValueError("实际年序行数与声明的范围不一致。")
            if (
                self.birth_pillar_year is not None
                and context.origin_bazi_year is not None
            ):
                if self.birth_pillar_year != context.origin_bazi_year:
                    raise ValueError("年序起年与实际出生干支年不一致。")
        if (
            self.rows
            and self.rows[0].year is not None
            and self.birth_pillar_year is not None
        ):
            if is_windowed:
                if self.rows[0].year < self.birth_pillar_year:
                    raise ValueError("区间过滤年序首行早于实际出生干支年。")
            elif self.rows[0].year != self.birth_pillar_year:
                raise ValueError("年序首行不是实际出生干支年。")
        return self


class CanpingTiming(PartialOutput):
    comparison_policy: Literal["retained_nominal_civil_point_v1"] | None = None
    solar_year_context: CanpingSolarContext | None = None
    profile_id: _Profile | None = None
    method_id: str | None = None
    birth_at: str | None = None
    timezone: str | None = None
    start_at: str | None = None
    start_details: Object | None = None
    calendar_offset: Object | None = None
    calendar_policy: str | None = None
    reference_policy: str | None = None
    boundary_policy: str | None = None
    dst_policy: str | None = None
    ruleset_id: str | None = None
    ruleset_version: str | None = None
    source_title: str | None = None
    source_url: str | None = None
    source_pdf_pages: list[int] | None = None
    source_status: str | None = None
    calendar_scope: str | None = None
    heluo_period_distinction: str | None = None
    selected: CanpingRow | None = None
    schedule_basis: CanpingScheduleBasis | None = None
    first_row: CanpingRow | None = None
    first_period: CanpingRow | None = None

    @model_validator(mode="after")
    def coherent_schedule_source_map(self) -> "CanpingTiming":
        basis = self.schedule_basis
        known_start = self.start_at or (basis.actual_start_at if basis else None)
        if self.first_row is not None:
            if basis is not None and basis.has_actual_date_mapping is False:
                for key in (
                    "start_at",
                    "end_at",
                    "start_age",
                    "end_age",
                    "at",
                    "dayun_index",
                ):
                    if getattr(self.first_row, key) is not None:
                        raise ValueError(
                            "未核实际日期映射的首行不能补实际日期或查询身份。"
                        )
            if self.first_period is not None:

                def agree(a: object, b: object) -> bool:
                    if a is None or b is None:
                        return True
                    if isinstance(a, dict) and isinstance(b, dict):
                        return all(agree(a[k], b[k]) for k in a.keys() & b.keys())
                    if isinstance(a, list) and isinstance(b, list):
                        return len(a) == len(b) and all(
                            agree(x, y) for x, y in zip(a, b)
                        )
                    return bool(a == b)

                if not agree(
                    self.first_row.model_dump(exclude_unset=True),
                    self.first_period.model_dump(exclude_unset=True),
                ):
                    raise ValueError("首行与首运的已返回事实不一致。")
        if basis is not None:
            if (
                self.start_at is not None
                and basis.actual_start_at is not None
                and self.start_at != basis.actual_start_at
            ):
                raise ValueError("配运来源回执与实际起运瞬间不一致。")
            if (
                self.profile_id is not None
                and basis.profile_id is not None
                and self.profile_id != basis.profile_id
            ):
                raise ValueError("配运来源回执与实际方法不一致。")
            if (
                self.calendar_offset is not None
                and basis.age_conversion_result is not None
            ):
                for key in (
                    self.calendar_offset.keys() & basis.age_conversion_result.keys()
                ):
                    actual = self.calendar_offset[key]
                    recorded = basis.age_conversion_result[key]
                    if type(actual) is not type(recorded) or actual != recorded:
                        raise ValueError("配运年龄折算回执与本次实际结果不一致。")
            if basis.calendar_mapping is not None:
                for key in (
                    "calendar_policy",
                    "reference_policy",
                    "boundary_policy",
                    "dst_policy",
                ):
                    actual = getattr(self, key)
                    recorded = basis.calendar_mapping.get(key)
                    if (
                        actual is not None
                        and recorded is not None
                        and actual != recorded
                    ):
                        raise ValueError("配运日期映射回执与本次实际政策不一致。")
        if (
            self.first_period is not None
            and self.first_period.start_at is not None
            and known_start is not None
            and self.first_period.start_at != known_start
        ):
            raise ValueError("首运摘要与实际起运时刻不一致。")
        if (
            self.first_period is not None
            and basis is not None
            and basis.has_actual_date_mapping is False
        ):
            raise ValueError("未核实际日期映射的方案不能补成已核日期首运。")
        return self


class CanpingAnalysisContext(PartialOutput):
    date: str | None = None
    time: str | None = None
    timezone: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    gender: str | None = None
    method: str | None = None
    dayun_method: str | None = None
    use_true_solar_time: bool | None = None
    applied_true_solar: bool | None = None
    input_datetime: str | None = None
    corrected_datetime: str | None = None
    analysis_datetime: str | None = None
    time_algorithm: str | None = None
    total_correction_minutes: float | None = None
    current_jieqi: str | None = None
    next_jieqi: str | None = None
    lunar_display: str | None = None


class CanpingOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: CanpingAnalysisContext | None = None
    analysis_type: str | None = None
    benming: Annotated[CanpingRow | None, FULL_FACT] = None
    calendar_context: CalendarContext | None = None
    canping_timing: Annotated[CanpingTiming | None, FULL_FACT] = None
    day_palace_branch: str | None = None
    dayun: list[CanpingRow] | None = None
    element: str | None = None
    four_pillars: FourPillars | None = None
    liunian_series: CanpingSeries | None = None
    numerology_evidence: Annotated[NumerologyEvidence | None, FULL_FACT] = None
    part_name: str | None = None
