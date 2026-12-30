"""Output contracts for Shaozi Canping / Jinsuo Yinchuan numerology."""

from __future__ import annotations

from fractions import Fraction
from typing import Annotated, Literal

from pydantic import Field, JsonValue, ValidationInfo, model_validator

from fatebridge.core.contracts.base import FULL_FACT, PartialOutput, ProjectedOutput
from fatebridge.core.contracts.common import (
    CivilPointEvidence,
    CivilPointLabelEvidence,
    FourPillars,
)
from fatebridge.core.contracts.numerology import (
    NumerologyEvidence,
    _check_map,
    _ClockPolicy,
    _eq,
    _JsonDict,
    _KnownFalse,
    _NumerologyAnalysisContext,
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
from fatebridge.utils.civil_time import UTCCalendar, ZonedCalendar

_RetainedPolicy = Literal["retained_nominal_civil_point_v1"]
_TextKind = Literal["male", "female", "luck"]
_PosPage = Field(default=None, gt=0)


def _utc(ts: str) -> UTCCalendar:
    return ZonedCalendar.from_isoformat(ts).utc


def _jd(ts: str) -> Fraction:
    return ZonedCalendar.from_isoformat(ts).utc.julian_day_exact()


def _agree(a: object, b: object) -> bool:
    if a is None or b is None:
        return True
    if isinstance(a, dict) and isinstance(b, dict):
        return all(_agree(a[k], b[k]) for k in a.keys() & b.keys())
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_agree(x, y) for x, y in zip(a, b))
    return bool(a == b)


class _CanpingTextBase(PartialOutput):
    element: str | None = None
    number: int | None = None
    kind: _TextKind | None = None
    reading_uncertainties: list[str] | None = None


class CanpingTextWitness(_CanpingTextBase):
    text: str | None = None
    pdf_pages: list[int] | None = None
    body_pdf_page: int | None = None
    source_occurrence_id: str | None = Field(default=None, min_length=1)
    header_pdf_page: int | None = _PosPage
    number_occurrence_count: int | None = _PosPage
    number_occurrence_ambiguous: bool | None = None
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
    source_pdf_page: int | None = _PosPage
    note: str | None = None


class CanpingNumberReadingEvidence(PartialOutput):
    element: str | None = None
    provisional_number: int | None = None
    pdf_page: int | None = _PosPage
    observed_header: str | None = None
    obstruction_kind: Literal["seal_overprint", "faded_digit"] | None = None
    note: str | None = None
    resolution_status: Literal["unresolved"] | None = None
    witness_id: str | None = None
    body_evidence_basis: (
        Literal["prior_literal_transcription_not_new_body_collation"] | None
    ) = None


class CanpingTextSelection(_CanpingTextBase):
    column: str | None = None
    corpus_key: str | None = None
    row_status: str | None = None
    cell_status: str | None = None
    corrected_number: int | None = None
    collation_id: str | None = None
    source_pdf_page: int | None = None
    reading_notes: list[str] | None = None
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
    unapplied_note: _JsonDict | None = None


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
    comparison_policy: _RetainedPolicy | None = None

    @model_validator(mode="after")
    def coherent_interval(self, info: ValidationInfo) -> "CanpingInterval":
        if (
            info.context
            and info.context.get("full_result")
            and self.comparison_policy == "retained_nominal_civil_point_v1"
            and None in (self.start_at, self.end_at, self.start_point, self.end_point)
        ):
            raise ValueError("精确配运区间缺少完整数值端点或显示标签。")
        for ev, label in (
            (self.start_point, self.start_at),
            (self.end_point, self.end_at),
        ):
            pt = ev.known_point() if ev is not None else None
            if pt is not None and label is not None:
                _eq(pt.as_calendar(), _utc(label), "配运数值端点与显示标签不一致。")
        start = self.start_point.known_day() if self.start_point else None
        end = self.end_point.known_day() if self.end_point else None
        if start is not None and end is not None and start >= end:
            raise ValueError("配运数值区间须为正长度半开区间。")
        return self


class CanpingSolarTermRecord(CivilPointLabelEvidence):
    name: Literal["立春"] | None = None
    resolution_provider: str | None = None
    ephemeris_model: str | None = None
    solar_model_details: _JsonDict | None = None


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
        civil = self.record.display_with_offset if self.record is not None else None
        if self.instant_utc is not None and civil is not None:
            _eq(_utc(self.instant_utc), _utc(civil), "民用立春与UTC边界不一致。")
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
            if self.boundary_count not in (None, self.horizon_years + 1):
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
            getattr(self, k) is not None
            for k in (
                "dayun_index",
                "dayun_branch",
                "dayun_pillar",
                "num_ni",
                "num_shun",
                "verses",
            )
        ):
            raise ValueError("未起运区间不能附活动大运或条文。")
        if self.at is not None:
            at = _jd(self.at)
            if (self.start_at is not None and at < _jd(self.start_at)) or (
                self.end_at is not None and at >= _jd(self.end_at)
            ):
                raise ValueError("查询时刻不在所选半开区间。")
        if self.year is not None:
            for boundary, offset in (
                (self.year_start_boundary, 0),
                (self.year_end_boundary, 1),
            ):
                if boundary and boundary.year not in (None, self.year + offset):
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
        if None not in (
            self.profile_id,
            self.date_mapping_statement,
            self.future_clock_policy,
            self.timezone_spec,
        ):
            p, cp, tz = self.profile_id, self.future_clock_policy, self.timezone_spec
            assert p and cp and tz
            if self.date_mapping_statement != date_mapping_statement(p, cp, tz):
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
        _check_map(
            self,
            entry,
            ("source_id", "pdf_page", "printed_page", "locator", "text", "kind"),
            "配运原句及其出处不能互换或改写。",
        )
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
    age_conversion_result: _JsonDict | None = None
    actual_start_at: str | None = None
    timezone_spec: str | None = None
    timezone_rules: _JsonDict | None = None
    future_clock_policy: _ClockPolicy | None = None
    reading_context: CanpingReadingContext | None = None
    summary: str | None = None

    @model_validator(mode="after")
    def coherent_selected_policy(self) -> "CanpingScheduleBasis":
        data = source_readings()
        _eq(self.corpus_version, data["version"], "配运来源身份与所选版本不一致。")
        _eq(self.review_status, data["review_status"], "配运来源身份与所选版本不一致。")
        if self.summary is not None:
            allowed = (
                (SUMMARIES[self.profile_id],)
                if self.profile_id is not None
                else tuple(SUMMARIES.values())
            )
            if self.summary not in allowed:
                raise ValueError("配运摘要与实际方法或已核范围不一致。")
        for source_id, source in (self.sources or {}).items():
            expected_source = data["sources"].get(source_id)
            if expected_source is None:
                raise ValueError("未登记的配运书目来源。")
            for key, expected in expected_source.items():
                if key in source.model_fields_set and getattr(source, key) != expected:
                    raise ValueError("配运书名、版本或书影身份不能互换。")
        if self.timezone_rules is not None:
            exp_pol = clock_policy_for_rules(self.timezone_rules)
            if exp_pol is not None and self.future_clock_policy not in (None, exp_pol):
                raise ValueError("未来钟面政策与本次时区规则不一致。")
        if self.reading_context is not None:
            for f in ("profile_id", "future_clock_policy", "timezone_spec"):
                a, b = getattr(self, f), getattr(self.reading_context, f)
                if a is not None and b is not None and a != b:
                    raise ValueError("阅读上下文与同次配运回执不符。")
        if self.profile_id is not None:
            if self.has_actual_date_mapping is False:
                raise ValueError("所选配运政策必须具有已核实际日期映射。")
            if self.applied_clause_ids not in (None, APPLIED[self.profile_id]):
                raise ValueError("实际采用的配运规则与所选方法不一致。")
            for c in self.clauses or []:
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
    comparison_policy: _RetainedPolicy | None = None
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
        prev: int | None = None
        for row in self.rows or []:
            if row.year is not None and prev is not None and row.year != prev + 1:
                raise ValueError("配运年序年份不连续。")
            prev = row.year
        windowed = self.window_start is not None or self.window_end is not None
        ctx = self.solar_context
        if ctx is not None:
            if self.rows is not None and ctx.horizon_years is not None:
                bad = (
                    len(self.rows) > ctx.horizon_years
                    if windowed
                    else len(self.rows) != ctx.horizon_years
                )
                if bad:
                    raise ValueError(
                        "区间过滤年序行数超出声明的范围。"
                        if windowed
                        else "实际年序行数与声明的范围不一致。"
                    )
            if ctx.origin_bazi_year not in (None, self.birth_pillar_year) and (
                self.birth_pillar_year is not None
            ):
                raise ValueError("年序起年与实际出生干支年不一致。")
        if (
            self.rows
            and self.rows[0].year is not None
            and self.birth_pillar_year is not None
        ):
            if windowed and self.rows[0].year < self.birth_pillar_year:
                raise ValueError("区间过滤年序首行早于实际出生干支年。")
            if not windowed and self.rows[0].year != self.birth_pillar_year:
                raise ValueError("年序首行不是实际出生干支年。")
        return self


class CanpingTiming(PartialOutput):
    comparison_policy: _RetainedPolicy | None = None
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
        unmapped = basis is not None and basis.has_actual_date_mapping is False
        known_start = self.start_at or (basis.actual_start_at if basis else None)
        if self.first_row is not None:
            if unmapped and any(
                getattr(self.first_row, k) is not None
                for k in (
                    "start_at",
                    "end_at",
                    "start_age",
                    "end_age",
                    "at",
                    "dayun_index",
                )
            ):
                raise ValueError("未核实际日期映射的首行不能补实际日期或查询身份。")
            if self.first_period is not None and not _agree(
                self.first_row.model_dump(exclude_unset=True),
                self.first_period.model_dump(exclude_unset=True),
            ):
                raise ValueError("首行与首运的已返回事实不一致。")
        if basis is not None:
            if basis.actual_start_at not in (None, self.start_at) and self.start_at:
                raise ValueError("配运来源回执与实际起运瞬间不一致。")
            if basis.profile_id not in (None, self.profile_id) and self.profile_id:
                raise ValueError("配运来源回执与实际方法不一致。")
            if self.calendar_offset and basis.age_conversion_result:
                off, rec = self.calendar_offset, basis.age_conversion_result
                for k in off.keys() & rec.keys():
                    if type(off[k]) is not type(rec[k]) or off[k] != rec[k]:
                        raise ValueError("配运年龄折算回执与本次实际结果不一致。")
            if basis.calendar_mapping is not None:
                cm = basis.calendar_mapping
                for k in (
                    "calendar_policy",
                    "reference_policy",
                    "boundary_policy",
                    "dst_policy",
                ):
                    actual = getattr(self, k)
                    if actual is not None and cm.get(k) not in (None, actual):
                        raise ValueError("配运日期映射回执与本次实际政策不一致。")
        if self.first_period is not None:
            if known_start is not None and self.first_period.start_at not in (
                None,
                known_start,
            ):
                raise ValueError("首运摘要与实际起运时刻不一致。")
            if unmapped:
                raise ValueError("未核实际日期映射的方案不能补成已核日期首运。")
        return self


class CanpingAnalysisContext(_NumerologyAnalysisContext):
    method: str | None = None
    dayun_method: str | None = None
    analysis_datetime: str | None = None


class CanpingOutput(ProjectedOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: CanpingAnalysisContext | None = None
    analysis_type: str | None = None
    benming: Annotated[CanpingRow | None, FULL_FACT] = None
    canping_timing: Annotated[CanpingTiming | None, FULL_FACT] = None
    day_palace_branch: str | None = None
    dayun: list[CanpingRow] | None = None
    element: str | None = None
    four_pillars: FourPillars | None = None
    liunian_series: CanpingSeries | None = None
    numerology_evidence: Annotated[NumerologyEvidence | None, FULL_FACT] = None
    part_name: str | None = None
