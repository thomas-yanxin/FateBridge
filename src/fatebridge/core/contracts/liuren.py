"""Output contracts and validators for Da Liu Ren."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    Field,
    StrictBool,
    StrictInt,
    ValidationInfo,
    field_validator,
    model_validator,
)

from fatebridge.core.contracts._sanshi_validation import (
    BRANCHES,
    Branch,
)
from fatebridge.core.contracts._sanshi_validation import (
    canonical_json as _canonical_json,
)
from fatebridge.core.contracts._sanshi_validation import compare_trees
from fatebridge.core.contracts._sanshi_validation import get_dict as _get_dict
from fatebridge.core.contracts._sanshi_validation import get_nested as _get
from fatebridge.core.contracts._sanshi_validation import get_str as _get_str
from fatebridge.core.contracts._sanshi_validation import validate_twelve_rows
from fatebridge.core.contracts.base import (
    AUDIT_FACT,
    FULL_FACT,
    PRESENT_FACT,
    AuditOutput,
    OpenJsonValue,
    PartialOutput,
)
from fatebridge.core.contracts.common import BranchName
from fatebridge.core.metaphysics.common import (
    BRANCH_SLUG_TO_ZH,
    BRANCH_ZH_TO_SLUG,
    ELEMENT_SLUG_TO_ZH,
    ELEMENT_ZH_TO_SLUG,
    liuqin_against_day,
)
from fatebridge.core.metaphysics.hko_term_dates import published_date_reference
from fatebridge.core.metaphysics.liuren.board import derive_selection
from fatebridge.core.metaphysics.liuren.stars import (
    GOD_ELEMENTS,
    MONTH_PARTITION,
    POWERS,
    STEM_HOUSES,
    apply_year_fate_emptiness,
    branch_pair_facts,
    branch_relations,
    cross_harmony,
    cross_harmony_metadata,
    day_placement_patterns,
    emptiness_evidence,
    empty_condition,
    god_yin_spirits,
    life_stage_cycle,
    nominal_seasonal_evidence,
    nominal_seasonal_metadata,
    placement_metadata,
    seasonal_evidence,
    seasonal_metadata,
)
from fatebridge.core.metaphysics.liuren.transmissions import (
    RULE_NAMES,
    course_conditions,
    ordered_transmission_patterns,
    phase_relation,
    transmission_progression,
    transmission_relations,
)
from fatebridge.utils.civil_time import ZonedCalendar
from fatebridge.utils.data import (
    EARTHLY_BRANCHES,
    SEXAGENARY_INDEX,
    branch_element_text,
    kongwang_for_ganzhi,
    stem_element_text,
    xun_head_for_ganzhi,
)

BranchSlug = Literal[
    "zi", "chou", "yin", "mao", "chen", "si", "wu", "wei", "shen", "you", "xu", "hai"
]
AuthorityRole = Literal["太岁", "月建", "月将"]
Element = Literal["木", "火", "土", "金", "水"]
ElementSlug = Literal["wood", "fire", "earth", "metal", "water"]
Power = Literal["旺", "相", "休", "囚", "死"]
Phase = Literal["木", "火", "土", "金", "水"]
God = Literal[
    "贵人",
    "螣蛇",
    "朱雀",
    "六合",
    "勾陈",
    "青龙",
    "天空",
    "白虎",
    "太常",
    "玄武",
    "太阴",
    "天后",
]
LiurenLifeStage = Literal[
    "长生",
    "沐浴",
    "冠带",
    "临官",
    "帝旺",
    "衰",
    "病",
    "死",
    "墓",
    "绝",
    "胎",
    "养",
]
PhaseRelation = Literal[
    "branch_generates_stem",
    "stem_generates_branch",
    "branch_controls_stem",
    "stem_controls_branch",
    "same_element",
]
MatchedRuleId = Literal[
    "D01", "D02", "D03", "D04", "D05", "D06", "D07", "D08", "D09", "D10"
]

_ELEMENTS: dict[str, Element] = {
    "木": "木",
    "火": "火",
    "土": "土",
    "金": "金",
    "水": "水",
}
_TRANS_POS = ("initial", "middle", "final")
_GOD_YIN_INPUTS = (
    "day_ganzhi",
    "month_branch",
    "is_diurnal",
    "guiren_profile",
    "sky_by_earth",
    "god_by_sky",
    "lesson_uppers",
    "transmission_branches",
    "year_fate_uppers",
)
_TRINE_COMPONENTS = {
    "旺": "得势",
    "相": "将来",
    "休": "既往",
    "囚": "失时",
    "死": "失时",
}
_REQUIRED_AUX_STARS = frozenset(
    {
        "heaven_de",
        "month_de",
        "day_de",
        "branch_de",
        "day_lu",
        "day_horse",
        "heaven_horse",
    }
)
_COURSE_POP_KEYS = (
    "day_ganzhi",
    "branches",
    "transmission_branches",
    "initial_branch",
    "initial_god",
    "initial_earth_branch",
    "initial_stage",
    "initial_day_stem_stage",
    "day_stem_house",
    "xun_head_branch",
    "xun_tail_branch",
    "day_xun_head",
    "day_xun_tail",
    "matched_ids",
)


def _dump(m: BaseModel) -> dict[str, object]:
    return m.model_dump(exclude_unset=True)


def _req(cond: object, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def _eq(a: object, b: object, msg: str) -> None:
    if a is not None and b is not None and a != b:
        raise ValueError(msg)


def _as_dict(value: object) -> object:
    return _dump(value) if isinstance(value, BaseModel) else value


def _cmp_br(a: object, e: object) -> None:
    compare_trees(
        a,
        e,
        strict_types=False,
        list_message="六壬支位关系队列缺项或重复",
        message="六壬支位关系与同次支位或并存关系不一致",
    )


def _cmp_empty(a: object, e: object) -> None:
    compare_trees(
        a,
        e,
        strict_types=False,
        list_message="六壬空亡依据队列与本课不一致",
        message="六壬空亡依据与本课四柱、月将或天地盘不一致",
    )


def _cmp_rel(a: object, e: object) -> None:
    compare_trees(
        a,
        e,
        strict_types=False,
        list_message="三传关系的队列与本课不一致",
        message="三传关系与本课日干支、支神、天将或四课不一致",
    )


def compare_selection(actual: object, expected: object) -> None:
    """Check present facts without manufacturing projected-out keys."""
    compare_trees(
        actual,
        expected,
        strict_types=True,
        reject_extra_keys=True,
        extra_message="九宗门证据含本次推导中不存在的字段",
        list_message="九宗门证据队列与同次计算不一致",
        message="九宗门选课、三传、细名或推导轨迹与日干支天地盘不一致",
    )


# Backward-compatible aliases kept concise
compare_present_branches = _cmp_br
compare_present_empty = _cmp_empty
compare_present_relations = _cmp_rel


def _align_sky_gods(
    board: object,
    sky: Mapping[str, object],
    *,
    sky_msg: str,
    gods: Mapping[str, object] | None = None,
    god_msg: str = "",
) -> None:
    rows = _get(board, "twelve_board")
    if not isinstance(rows, list):
        return
    for row in rows:
        earth, upper = _get(row, "earth_branch"), _get(row, "sky_branch")
        eslug = BRANCH_ZH_TO_SLUG.get(earth) if isinstance(earth, str) else None
        if eslug is not None and eslug in sky:
            _eq(upper, sky[eslug], sky_msg)
        if gods:
            uslug = BRANCH_ZH_TO_SLUG.get(upper) if isinstance(upper, str) else None
            if uslug is not None and uslug in gods:
                _eq(_get(row, "god"), gods[uslug], god_msg)


def _board_sky_map(board: Mapping[str, object], msg: str) -> tuple[str, dict[str, str]]:
    rows = board.get("twelve_board")
    _req(isinstance(rows, list) and len(rows) == 12, msg)
    day = _get_str(board.get("calendar_policy"), "effective_day_ganzhi")
    _req(day is not None, msg)
    assert isinstance(rows, list) and day is not None
    return day, {str(_get(r, "earth_branch")): str(_get(r, "sky_branch")) for r in rows}


def _pillar_day(pillars: object) -> str | None:
    a, b = _get(pillars, "day", "stem"), _get(pillars, "day", "branch")
    return a + b if isinstance(a, str) and isinstance(b, str) else None


def _slug_to_zh(
    m: Mapping[BranchSlug, Branch] | Mapping[str, object],
) -> dict[str, str]:
    return {BRANCH_SLUG_TO_ZH[str(k)]: str(v) for k, v in m.items()}


class _Scoped(PartialOutput):
    scope: str | None = None


class _SourceScoped(_Scoped):
    source_url: str | None = None


class _EvidenceBase(_SourceScoped):
    source_title: str | None = None
    original_pdf_pages: list[int] | None = None
    complete_classical_conformance: StrictBool | None = None


class _JudgedEvidence(_EvidenceBase):
    comprehensive_judgement: None = None


class _StrictEvidence(_SourceScoped):
    source_title: str | None = None
    original_pdf_pages: list[StrictInt] | None = None
    complete_classical_conformance: StrictBool | None = None


class _StrictJudged(_StrictEvidence):
    comprehensive_judgement: None = None


class _YearFateFields(PartialOutput):
    status: Literal["calculated", "not_calculated"] | None = None
    earth_branch: str | None = None
    sky_branch: str | None = None
    god: str | None = None
    upper_dun_stem: str | None = None
    upper_ganzhi: str | None = None
    upper_relation: str | None = None
    upper_xun_kong: bool | None = None
    earth_xun_kong: bool | None = None
    reason: str | None = None


class RenCivilClockResolution(PartialOutput):
    method: str | None = None
    timezone: str | None = None
    input_utc_offset: str | None = None
    resolved_utc_offset: str | None = None
    wall_datetime: str | None = None
    was_ambiguous: bool | None = None
    fold: int | None = Field(default=None, ge=0, le=1)
    instant_utc: str | None = None
    timezone_rules: dict[str, str] | None = None
    timezone_source: (
        Literal["birth_timezone", "birth_place", "default_timezone"] | None
    ) = None
    timezone_resolved_place: str | None = None
    timezone_assumed: bool | None = None
    timezone_resolution_advisory: str | None = None


class RenRunyearAgeCalendar(_Scoped):
    policy: Literal["one_timezone_lunar_year_age_v1"] | None = None
    timezone: str | None = None
    analysis_civil_datetime: str | None = None
    birth_lunar_year: int | None = None
    analysis_lunar_year: int | None = None
    year_boundary: Literal["正月初一00:00", "立春"] | None = None


class RenPublishedDateReference(PartialOutput):
    reference_id: Literal["hko_published_term_dates_v1"] | None = None
    term_name: str | None = None
    hko_year: StrictInt | None = None
    comparison_clock: Literal["fixed_UTC+08:00"] | None = None
    computed_hko_moment: str | None = None
    computed_hko_date: str | None = None
    published_date: str | None = None
    dates_equal: StrictBool | None = None
    status: Literal["date_match", "date_mismatch", "outside_published_range"] | None = (
        None
    )
    source_url: str | None = None
    comparison_scope: Literal["published_day_only_not_crossing_instant"] | None = None

    @model_validator(mode="after")
    def matches_own_context(self) -> RenPublishedDateReference:
        if self.term_name is not None and self.computed_hko_moment is not None:
            _cmp_br(
                _dump(self),
                published_date_reference(
                    self.term_name,
                    ZonedCalendar.from_isoformat(self.computed_hko_moment),
                ),
            )
        return self


def align_published_date(dependency: object) -> None:
    ref = _get(dependency, "published_date_reference")
    name, moment = _get(dependency, "name"), _get(dependency, "civil_moment")
    if ref is not None and isinstance(name, str) and isinstance(moment, str):
        _cmp_br(
            _as_dict(ref),
            published_date_reference(name, ZonedCalendar.from_isoformat(moment)),
        )


def require_complete_published_dates(policy: object) -> None:
    _req(
        isinstance(policy, Mapping) and policy.get("mode") == "civil_instant_checked",
        "完整壬课输出缺少交气日期依据",
    )
    assert isinstance(policy, Mapping)
    rows = policy.get("solar_term_dependencies")
    if rows is None:
        return
    expected_roles = [
        "current_term",
        "next_term",
        "month_start",
        "next_month_start",
        "year_boundary",
    ]
    _req(
        isinstance(rows, list)
        and all(isinstance(r, Mapping) for r in rows)
        and [r.get("role") for r in rows] == expected_roles,
        "完整壬课输出缺少五项实际交气依赖",
    )
    assert isinstance(rows, list)
    for row in rows:
        name, moment = row.get("name"), row.get("civil_moment")
        _req(
            isinstance(name, str) and isinstance(moment, str),
            "完整交气日期对照缺少同次节气与瞬间",
        )
        expected = published_date_reference(
            str(name), ZonedCalendar.from_isoformat(str(moment))
        )
        ref = row.get("published_date_reference")
        if isinstance(ref, dict):
            RenPublishedDateReference.model_validate(ref)
        _req(ref == expected, "完整交气官方日期对照缺项或与本次计算不符")


class LiurenAuxiliaryStar(PartialOutput):
    id: str | None = None
    name: str | None = None
    category: str | None = None
    source_token: str | None = None
    branch: Branch | None = None
    original_pdf_pages: list[int] | None = None
    earth_branch: Branch | None = None
    god: str | None = None
    dun_stem: (
        Literal["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"] | None
    ) = None
    ganzhi: str | None = None
    xun_kong: StrictBool | None = None
    seated_kong: StrictBool | None = None
    day_stem_life_stage: str | None = None
    lesson_indices: list[Annotated[int, Field(strict=True, ge=1, le=4)]] | None = None
    transmission_positions: list[Literal["initial", "middle", "final"]] | None = None
    on_day_stem: StrictBool | None = None
    on_day_branch: StrictBool | None = None


class LiurenAuxiliaryStars(_EvidenceBase):
    ruleset_id: Literal["tanyuan_auxiliary_stars_v2"] | None = None
    day_ganzhi: str | None = None
    month_building_branch: Branch | None = None
    nominal_month: Annotated[int, Field(strict=True, ge=1, le=12)] | None = None
    month_basis: str | None = None
    stars: list[LiurenAuxiliaryStar] | None = Field(
        default=None, min_length=7, max_length=20
    )
    tai_shen: dict[str, OpenJsonValue] | None = None
    transmission_category_spirits: list[dict[str, OpenJsonValue]] | None = None

    @field_validator("stars")
    @classmethod
    def _ids(
        cls, v: list[LiurenAuxiliaryStar] | None
    ) -> list[LiurenAuxiliaryStar] | None:
        if v is not None and all(s.id is not None for s in v):
            _req(
                _REQUIRED_AUX_STARS <= {s.id for s in v},
                "德禄马需保留七项不同的规则标识",
            )
        return v

    @field_validator("complete_classical_conformance", mode="before")
    @classmethod
    def _bool(cls, v: object) -> bool | None:
        if v is not None and type(v) is not bool:
            raise ValueError("德禄马符合标识须为布尔值")
        return v


class LiurenBranchFacts(PartialOutput):
    same_branch: StrictBool | None = None
    liuhe: StrictBool | None = None
    liupo: StrictBool | None = None
    liuhai: StrictBool | None = None
    liuchong: StrictBool | None = None
    left_xing_right: StrictBool | None = None
    right_xing_left: StrictBool | None = None
    harmony_annotation: Literal["破合", "刑合"] | None = None


class LiurenBranchPair(PartialOutput):
    id: str | None = None
    left_role: str | None = None
    right_role: str | None = None
    left_branch: Branch | None = None
    right_branch: Branch | None = None
    facts: LiurenBranchFacts | None = None

    @model_validator(mode="after")
    def actual_pair_facts(self) -> LiurenBranchPair:
        if None not in (self.left_branch, self.right_branch, self.facts):
            assert self.facts is not None and self.left_branch and self.right_branch
            _cmp_br(
                _dump(self.facts),
                branch_pair_facts(self.left_branch, self.right_branch),
            )
        return self


class LiurenLessonBranches(PartialOutput):
    index: int | None = None
    lower_branch: Branch | None = None
    upper_branch: Branch | None = None


class LiurenBranchRelations(_JudgedEvidence):
    ruleset_id: Literal["tanyuan_branch_relations_v1"] | None = None
    day_ganzhi: str | None = None
    calendar_branches: dict[Literal["year", "month", "day", "hour"], Branch] | None = (
        None
    )
    month_general_branch: Branch | None = None
    sky_by_earth: dict[BranchSlug, Branch] | None = None
    lesson_branches: list[LiurenLessonBranches] | None = None
    transmission_branches: (
        dict[Literal["initial", "middle", "final"], Branch] | None
    ) = None
    rows: list[LiurenBranchPair] | None = None

    @model_validator(mode="after")
    def ledger_matches_context(self, info: ValidationInfo) -> LiurenBranchRelations:
        if info.context and info.context.get("full_result") and self.rows is not None:
            _req(len(self.rows) == 47, "六壬支位关系须保留47个比较对象")
        if self.calendar_branches is not None and self.day_ganzhi is not None:
            _req(
                self.calendar_branches.get("day", self.day_ganzhi[-1:])
                == self.day_ganzhi[-1:],
                "六壬支位关系日支与日干支不一致",
            )
        val = _dump(self)
        if _branch_context_available(val):
            _cmp_br(val, _rebuild_branch_relations(val))
        return self


def _branch_context_available(v: Mapping[str, object]) -> bool:
    cal, sky, lessons, trans = (
        v.get("calendar_branches"),
        v.get("sky_by_earth"),
        v.get("lesson_branches"),
        v.get("transmission_branches"),
    )
    return (
        isinstance(v.get("day_ganzhi"), str)
        and isinstance(cal, Mapping)
        and set(cal) == {"year", "month", "day", "hour"}
        and isinstance(v.get("month_general_branch"), str)
        and isinstance(sky, Mapping)
        and len(sky) == 12
        and isinstance(lessons, list)
        and len(lessons) == 4
        and all(
            isinstance(r, Mapping)
            and all(
                r.get(k) is not None for k in ("index", "lower_branch", "upper_branch")
            )
            for r in lessons
        )
        and isinstance(trans, Mapping)
        and set(trans) == {"initial", "middle", "final"}
    )


def _rebuild_branch_relations(v: Mapping[str, object]) -> dict[str, object]:
    cal, sky, trans = (
        _get_dict(v, "calendar_branches"),
        _get_dict(v, "sky_by_earth"),
        _get_dict(v, "transmission_branches"),
    )
    lessons = v.get("lesson_branches")
    assert isinstance(lessons, list)
    return branch_relations(
        day_ganzhi=str(v["day_ganzhi"]),
        year_branch=str(cal["year"]),
        month_branch=str(cal["month"]),
        hour_branch=str(cal["hour"]),
        month_general_branch=str(v["month_general_branch"]),
        sky_by_earth=_slug_to_zh(sky),
        lessons=[dict(r) for r in lessons if isinstance(r, Mapping)],
        transmissions=[str(trans[p]) for p in _TRANS_POS],
    )


def align_branch_relations(board: object, pillars: object = None) -> None:
    ev = _get(board, "branch_relations")
    if ev is None:
        return
    day, cal = _get(ev, "day_ganzhi"), _get_dict(ev, "calendar_branches")
    if pillars is not None:
        for role in ("year", "month", "day", "hour"):
            actual = _get(_get(pillars, role), "branch")
            if role in cal:
                _eq(actual, cal[role], "六壬支位关系年月日时支与四柱不一致")
        _eq(day, _pillar_day(pillars), "六壬支位关系占日与四柱不一致")
    _eq(
        _get(ev, "month_general_branch"),
        _get(_get(board, "month_general"), "branch"),
        "六壬支位关系月将与本课不一致",
    )
    _align_sky_gods(
        board,
        _get_dict(ev, "sky_by_earth"),
        sky_msg="六壬支位关系与同时返回的天地盘不一致",
    )
    lessons, actual_lessons = _get(ev, "lesson_branches"), _get(board, "four_lessons")
    if isinstance(lessons, list) and isinstance(actual_lessons, list):
        _req(len(lessons) == len(actual_lessons), "六壬支位关系四课队列不一致")
        for own, actual in zip(lessons, actual_lessons):
            for k in ("index", "lower_branch", "upper_branch"):
                _eq(_get(own, k), _get(actual, k), "六壬支位关系与同时返回的四课不一致")
    for pos, br in _get_dict(ev, "transmission_branches").items():
        _eq(
            br,
            _get(board, "three_transmissions", pos, "branch"),
            "六壬支位关系与同时返回的三传不一致",
        )


def require_complete_branch_relations(board: Mapping[str, object]) -> None:
    ev = board.get("branch_relations")
    _req(
        isinstance(ev, Mapping) and _branch_context_available(ev),
        "完整六壬输出缺少支位关系依据",
    )
    assert isinstance(ev, Mapping)
    _req(dict(ev) == _rebuild_branch_relations(ev), "完整六壬支位关系依据缺项或不一致")
    align_branch_relations(board)


class CourseCheck(PartialOutput):
    id: str | None = None
    matched: StrictBool | None = None


class CoursePattern(PartialOutput):
    id: str | None = None
    name: str | None = None
    required_stage: str | None = None
    required_god: str | None = None
    condition: str | None = None
    stage_matches: StrictBool | None = None
    god_matches: StrictBool | None = None
    checks: list[CourseCheck] | None = None
    matched: StrictBool | None = None
    required_stage_branch: Branch | None = None
    possible_god_branches: list[Branch] | None = None
    compatible_in_any_supported_noble_layout: StrictBool | None = None


class CourseLayoutWitness(PartialOutput):
    id: str | None = None
    source_title: str | None = None
    edition: str | None = None
    source_url: str | None = None
    original_pdf_pages: list[StrictInt] | None = None


class CourseLayoutBasis(_Scoped):
    ruleset_id: Literal["tanyuan_supported_noble_layout_necessity_v1"] | None = None
    stage_subject: Literal["day_stem"] | None = None
    noble_profiles: list[Literal["liuren_common_v1", "tanyuan_xieji_v1"]] | None = None
    diurnal_alternatives: list[StrictBool] | None = None
    direction_alternatives: list[Literal["顺", "逆"]] | None = None
    conditions_are_alternatives: StrictBool | None = None
    is_initial_transmission_guarantee: StrictBool | None = None
    unresolved_authorial_intent_ids: list[Literal["S05"]] | None = None
    authorial_intent_adjudicated: None = None
    original_conditions_rewritten: StrictBool | None = None
    witnesses: list[CourseLayoutWitness] | None = None

    @model_validator(mode="after")
    def source_basis_is_fixed(self) -> CourseLayoutBasis:
        _cmp_br(
            _dump(self), {"ruleset_id": "tanyuan_supported_noble_layout_necessity_v1"}
        )
        return self


class CourseNameReading(PartialOutput):
    id: str | None = None
    scan_reading: str | None = None
    online_transcription: str | None = None
    adjudication: Literal["selected_scan_literal"] | None = None


class LiurenCourseConditions(_StrictJudged):
    ruleset_id: Literal["tanyuan_course_conditions_v1"] | None = None
    stage_basis_pdf_pages: list[StrictInt] | None = None
    day_ganzhi: str | None = None
    branches: list[Branch] | None = Field(default=None, min_length=3, max_length=3)
    transmission_branches: list[Branch] | None = Field(
        default=None, min_length=3, max_length=3
    )
    initial_god: str | None = None
    initial_earth_branch: Branch | None = None
    initial_branch: Branch | None = None
    initial_stage: str | None = None
    initial_day_stem_stage: str | None = None
    day_stem_house: Branch | None = None
    xun_head_branch: Branch | None = None
    xun_tail_branch: Branch | None = None
    day_xun_head: Branch | None = None
    day_xun_tail: Branch | None = None
    god_pairs: list[dict[str, OpenJsonValue]] | None = None
    stage_god_pairs: list[dict[str, OpenJsonValue]] | None = None
    structural_clauses: list[dict[str, OpenJsonValue]] | None = None
    stage_god_patterns: list[CoursePattern] | None = Field(
        default=None, min_length=12, max_length=12
    )
    layout_compatibility_basis: CourseLayoutBasis | None = None
    god_patterns: list[CoursePattern] | None = Field(
        default=None, min_length=12, max_length=12
    )
    structural_patterns: list[CoursePattern] | None = Field(
        default=None, min_length=3, max_length=3
    )
    matched_ids: list[str] | None = None
    name_reading_notes: list[CourseNameReading] | None = Field(
        default=None, min_length=3, max_length=3
    )

    @model_validator(mode="after")
    def present_facts_agree(self) -> LiurenCourseConditions:
        if self.day_ganzhi is not None:
            _req(self.day_ganzhi in SEXAGENARY_INDEX, "课体条件需要有效日干支")
        brs = self.branches or self.transmission_branches
        complete = None not in (
            self.day_ganzhi,
            brs,
            self.initial_god,
            self.initial_earth_branch,
        )
        exp = course_conditions(
            self.day_ganzhi or "甲子",
            {
                p: {
                    "branch": (brs or ["子"] * 3)[i],
                    "god": self.initial_god or "贵人",
                    "earth_branch": self.initial_earth_branch or "子",
                }
                for i, p in enumerate(_TRANS_POS)
            },
        )
        if not complete:
            for k in _COURSE_POP_KEYS:
                exp.pop(k, None)
            for grp in (
                "stage_god_patterns",
                "god_patterns",
                "structural_patterns",
                "stage_god_pairs",
                "god_pairs",
                "structural_clauses",
            ):
                rows = exp.get(grp)
                for row in rows if isinstance(rows, list) else ():
                    if isinstance(row, dict):
                        for k in ("matched", "stage_matches", "god_matches", "checks"):
                            row.pop(k, None)
        if self.day_ganzhi is None:
            for grp in ("stage_god_patterns", "stage_god_pairs"):
                rows = exp.get(grp)
                for row in rows if isinstance(rows, list) else ():
                    if isinstance(row, dict):
                        for k in (
                            "required_stage_branch",
                            "possible_god_branches",
                            "compatible_in_any_supported_noble_layout",
                        ):
                            row.pop(k, None)
        _cmp_br(_dump(self), exp)
        if self.day_ganzhi is not None and self.branches is not None:
            _eq(
                self.initial_stage,
                life_stage_cycle(self.day_ganzhi[0])[self.branches[0]],
                "初传十二运与本课日干不一致",
            )
        return self


def require_complete_course_conditions(board: Mapping[str, object]) -> None:
    day = _get_str(_get(board, "calendar_policy"), "effective_day_ganzhi")
    _req(day is not None, "完整课体条件缺少有效日干支")
    assert day is not None
    trans = _get_dict(board, "three_transmissions")
    rel = _get_dict(board, "transmission_relations")
    _req(
        _canonical_json(rel.get("course_conditions"))
        == _canonical_json(course_conditions(day, dict(trans))),
        "完整课体条件缺项或与本课日干支、三传天将承座不一致",
    )
    _req(rel.get("day_ganzhi") == day, "课体条件与同次三传关系日干支不一致")
    rows = rel.get("rows")
    _req(isinstance(rows, list) and len(rows) == 3, "课体条件需要同次完整三传关系")
    assert isinstance(rows, list)
    for p, row in zip(_TRANS_POS, rows):
        _req(isinstance(row, Mapping), "课体条件需要同次完整三传关系")
        rec = _get_dict(trans, p)
        _req(
            all(row.get(f) == rec.get(f) for f in ("branch", "god", "earth_branch")),
            "课体条件不能借用另一课三传事实",
        )


class CrossHarmonyPair(PartialOutput):
    id: Literal["stem_upper_to_day_branch", "branch_upper_to_stem_house"] | None = None
    left_role: str | None = None
    right_role: str | None = None
    left_branch: Branch | None = None
    right_branch: Branch | None = None
    liuhe: StrictBool | None = None

    @model_validator(mode="after")
    def pair_agrees(self) -> CrossHarmonyPair:
        if None not in (self.left_branch, self.right_branch, self.liuhe):
            assert self.left_branch and self.right_branch
            _req(
                self.liuhe
                is branch_pair_facts(self.left_branch, self.right_branch).get(
                    "liuhe", False
                ),
                "交车六合配对事实不一致",
            )
        return self


class LiurenCrossHarmony(_SourceScoped):
    ruleset_id: Literal["daquan_siku_bifa21_cross_harmony_v1"] | None = None
    name: Literal["交车合"] | None = None
    source_title: str | None = None
    source_revision: StrictInt | None = None
    source_kind: str | None = None
    witness_source_title: str | None = None
    witness_source_url: str | None = None
    witness_pdf_pages: list[StrictInt] | None = None
    definition: str | None = None
    excluded_days: list[str] | None = None
    day_ganzhi: str | None = None
    day_stem_house: Branch | None = None
    day_branch: Branch | None = None
    stem_upper: Branch | None = None
    branch_upper: Branch | None = None
    sky_by_earth: dict[BranchSlug, Branch] | None = None
    cross_pairs: list[CrossHarmonyPair] | None = Field(
        default=None, min_length=2, max_length=2
    )
    distinct_anchors: StrictBool | None = None
    both_cross_pairs: StrictBool | None = None
    matched: StrictBool | None = None
    exclusion_reason: Literal["干支同宫（八专五日）"] | None = None
    comprehensive_judgement: None = None
    complete_classical_conformance: StrictBool | None = None

    @model_validator(mode="after")
    def present_facts_agree(self) -> LiurenCrossHarmony:
        exp = cross_harmony_metadata()
        pairs: list[dict[str, object]] = [
            {
                "id": "stem_upper_to_day_branch",
                "left_role": "干上神",
                "right_role": "日支",
            },
            {
                "id": "branch_upper_to_stem_house",
                "left_role": "支上神",
                "right_role": "日干寄宫支",
            },
        ]
        exp["cross_pairs"] = pairs
        if self.day_ganzhi is not None:
            _req(self.day_ganzhi in SEXAGENARY_INDEX, "交车合条件需要有效日干支")
            house = STEM_HOUSES[self.day_ganzhi[0]]
            distinct = house != self.day_ganzhi[1]
            exp.update(
                day_ganzhi=self.day_ganzhi,
                day_stem_house=house,
                day_branch=self.day_ganzhi[1],
                distinct_anchors=distinct,
                exclusion_reason=None if distinct else "干支同宫（八专五日）",
            )
            if not distinct:
                exp["matched"] = False
            pairs[0]["right_branch"], pairs[1]["right_branch"] = (
                self.day_ganzhi[1],
                house,
            )
            if self.sky_by_earth is not None and len(self.sky_by_earth) == 12:
                exp = cross_harmony(self.day_ganzhi, _slug_to_zh(self.sky_by_earth))
        ep = exp.get("cross_pairs")
        if isinstance(ep, list):
            for k, i in (("stem_upper", 0), ("branch_upper", 1)):
                if (val := getattr(self, k)) is not None and isinstance(ep[i], dict):
                    ep[i]["left_branch"] = val
        both = self.both_cross_pairs
        if self.cross_pairs is not None:
            vals = [p.liuhe for p in self.cross_pairs]
            both = (
                False
                if False in vals
                else True if all(v is True for v in vals) else both
            )
            if both is not None:
                exp["both_cross_pairs"] = both
        dv = exp.get("distinct_anchors", self.distinct_anchors)
        if both is False or dv is False:
            exp["matched"] = False
        elif both is True and dv is True:
            exp["matched"] = True
        _cmp_br(_dump(self), exp)
        return self


def align_cross_harmony(board: object, day_ganzhi: str | None = None) -> None:
    own = _get(board, "cross_harmony")
    if own is None:
        return
    day, actual = _get(own, "day_ganzhi"), _get_str(
        _get(board, "calendar_policy"), "effective_day_ganzhi"
    )
    if day is not None:
        _req(
            all(d is None or d == day for d in (actual, day_ganzhi)),
            "交车合条件与本课日干支不一致",
        )
    _align_sky_gods(
        board, _get_dict(own, "sky_by_earth"), sky_msg="交车合条件与本课天地盘不一致"
    )
    eff, rows = actual or day_ganzhi, _get(board, "twelve_board")
    if (
        eff is not None
        and isinstance(rows, list)
        and len(rows) == 12
        and all(
            isinstance(_get(r, "earth_branch"), str)
            and isinstance(_get(r, "sky_branch"), str)
            for r in rows
        )
    ):
        _cmp_br(
            _as_dict(own),
            cross_harmony(
                eff,
                {
                    str(_get(r, "earth_branch")): str(_get(r, "sky_branch"))
                    for r in rows
                },
            ),
        )
    lessons = _get(board, "four_lessons")
    if isinstance(lessons, list) and len(lessons) >= 3:
        for k, i in (("stem_upper", 0), ("branch_upper", 2)):
            _eq(
                _get(own, k),
                _get(lessons[i], "upper_branch"),
                "交车合条件与同时返回的干支上神不一致",
            )


def require_complete_cross_harmony(board: Mapping[str, object]) -> None:
    day, sky = _board_sky_map(board, "完整交车合条件需要十二位天地盘")
    _req(
        _canonical_json(board.get("cross_harmony"))
        == _canonical_json(cross_harmony(day, sky)),
        "完整交车合条件缺项或与本课不一致",
    )


class DayPlacementRule(PartialOutput):
    id: str | None = None
    name: str | None = None
    condition: str | None = None
    placement: Literal["stem_over_branch", "branch_over_stem"] | None = None
    relation: PhaseRelation | Literal["harmony_unadjudicated"] | None = None
    definition_adjudicated: StrictBool | None = None
    placement_matches: StrictBool | None = None
    relation_matches: StrictBool | None = None
    matched: StrictBool | None = None

    @model_validator(mode="after")
    def unresolved_harmony_requires_placement(self) -> DayPlacementRule:
        if self.definition_adjudicated is False and "matched" in self.model_fields_set:
            _req(
                self.matched is (False if self.placement_matches is False else None),
                "合式未裁时，仅在缺少加临前提时排除",
            )
        return self


class LiurenDayPlacements(_JudgedEvidence):
    ruleset_id: Literal["tanyuan_day_placements_v2"] | None = None
    day_ganzhi: str | None = None
    day_stem_house: Branch | None = None
    day_stem_element: Element | None = None
    day_branch_element: Element | None = None
    sky_by_earth: dict[BranchSlug, Branch] | None = None
    placements: (
        dict[Literal["stem_over_branch", "branch_over_stem"], StrictBool] | None
    ) = None
    element_relations: dict[PhaseRelation, StrictBool] | None = None
    evaluations: list[DayPlacementRule] | None = Field(
        default=None, min_length=12, max_length=12
    )
    evaluated_count: StrictInt | None = None
    unresolved_count: StrictInt | None = None
    matched_ids: list[MatchedRuleId] | None = None
    unresolved_ids: list[Literal["D11", "D12"]] | None = None

    @model_validator(mode="after")
    def present_facts_agree(self) -> LiurenDayPlacements:
        exp = placement_metadata()
        if self.day_ganzhi is not None:
            _req(self.day_ganzhi in SEXAGENARY_INDEX, "干支加临需要有效日干支")
            exp.update(
                day_ganzhi=self.day_ganzhi,
                day_stem_house=STEM_HOUSES[self.day_ganzhi[0]],
                day_stem_element=stem_element_text(self.day_ganzhi[0]),
                day_branch_element=branch_element_text(self.day_ganzhi[1]),
            )
            if self.sky_by_earth is not None and len(self.sky_by_earth) == 12:
                exp = day_placement_patterns(
                    self.day_ganzhi, _slug_to_zh(self.sky_by_earth)
                )
        _cmp_br(_dump(self), exp)
        return self


def align_day_placements(board: object, day_ganzhi: str | None = None) -> None:
    ev = _get(board, "day_placement_patterns")
    if ev is None:
        return
    day = _get(ev, "day_ganzhi")
    _eq(
        day,
        _get(board, "calendar_policy", "effective_day_ganzhi"),
        "干支加临与本课日干支不一致",
    )
    _eq(day, day_ganzhi, "干支加临与同时返回的四柱不一致")
    _align_sky_gods(
        board, _get_dict(ev, "sky_by_earth"), sky_msg="干支加临与同时返回的天地盘不一致"
    )


def require_complete_day_placements(board: Mapping[str, object]) -> None:
    day, sky = _board_sky_map(board, "完整干支加临条件需要十二位天地盘")
    _req(
        _canonical_json(board.get("day_placement_patterns"))
        == _canonical_json(day_placement_patterns(day, sky)),
        "完整干支加临条件缺项或与本课不一致",
    )


class LiurenEmptyRow(PartialOutput):
    earth_branch: Annotated[Branch | None, FULL_FACT] = None
    sky_branch: Annotated[Branch | None, FULL_FACT] = None
    sky_xun_kong: Annotated[StrictBool | None, FULL_FACT] = None
    earth_xun_kong: Annotated[StrictBool | None, FULL_FACT] = None
    earth_is_day_stem_house: Annotated[StrictBool | None, FULL_FACT] = None
    earth_stem_house_exception: Annotated[StrictBool | None, FULL_FACT] = None
    sky_authority_roles: Annotated[list[AuthorityRole] | None, FULL_FACT] = None
    sky_authority_xunkong_exception: Annotated[StrictBool | None, FULL_FACT] = None
    earth_year_fate_roles: list[Literal["natal", "annual"]] | None = None
    earth_year_fate_xunkong_exception: StrictBool | None = None
    earth_xunkong_after_seat_and_year_fate: StrictBool | None = None
    effective_empty: None = None

    @model_validator(mode="after")
    def seat_exception_is_local(self) -> LiurenEmptyRow:
        if None not in (
            self.earth_stem_house_exception,
            self.earth_xun_kong,
            self.earth_is_day_stem_house,
        ):
            _req(
                self.earth_stem_house_exception
                == (self.earth_xun_kong and self.earth_is_day_stem_house),
                "地盘日干寄宫空亡例外的条件不一致",
            )
        return self


class LiurenEmptyRole(PartialOutput):
    role: Annotated[AuthorityRole | None, FULL_FACT] = None
    branch: Annotated[Branch | None, FULL_FACT] = None
    branch_xun_kong: Annotated[StrictBool | None, FULL_FACT] = None
    xunkong_exception_applies: Annotated[StrictBool | None, FULL_FACT] = None


class LiurenYearFateEarthBranches(PartialOutput):
    natal: Branch | None = None
    annual: Branch | None = None


class LiurenEmptinessEvidence(_JudgedEvidence):
    ruleset_id: Literal["liuren_tanyuan_empty_scope_v3"] | None = None
    year_fate_placement_pdf_pages: list[int] | None = None
    day_ganzhi: str | None = None
    xun_head: str | None = None
    empty_branches: list[Branch] | None = None
    day_stem_house: Branch | None = None
    year_branch: Branch | None = None
    month_building_branch: Branch | None = None
    month_general_branch: Branch | None = None
    hour_branch: Branch | None = None
    hour_branch_xun_kong: StrictBool | None = None
    role_conditions: list[LiurenEmptyRole] | None = None
    rows: list[LiurenEmptyRow] | None = None
    year_fate_earth_branches: LiurenYearFateEarthBranches | None = None
    nianming_status: Literal["calculated", "partial", "inputs_not_available"] | None = (
        None
    )
    filling_clashing_status: Literal["role_exceptions_only"] | None = None

    @model_validator(mode="after")
    def empty_facts_match_context(self) -> LiurenEmptinessEvidence:
        if self.rows is not None:
            validate_twelve_rows(
                self.rows,
                message="六壬空亡依据必须保留十二地盘位，天盘须含十二个不同支位",
            )
        if self.role_conditions is not None and all(
            r.role is not None for r in self.role_conditions
        ):
            _req(
                [r.role for r in self.role_conditions] == ["太岁", "月建", "月将"],
                "六壬空亡角色条件不得删减、合并或调序",
            )
        if self.day_ganzhi is not None:
            _req(self.day_ganzhi in SEXAGENARY_INDEX, "六壬空亡依据需要有效日干支")
            empty = kongwang_for_ganzhi(self.day_ganzhi)[:2]
            house = STEM_HOUSES[self.day_ganzhi[0]]
            _eq(
                self.xun_head,
                xun_head_for_ganzhi(self.day_ganzhi),
                "六壬空亡旬首与占日不一致",
            )
            _eq(self.empty_branches, list(empty), "六壬空亡两支与占日不一致")
            _eq(self.day_stem_house, house, "六壬空亡依据的日干寄宫不一致")
            for row in self.rows or []:
                _req(
                    (
                        row.sky_branch is None
                        or row.sky_xun_kong == (row.sky_branch in empty)
                    )
                    and (
                        row.earth_branch is None
                        or row.earth_xun_kong == (row.earth_branch in empty)
                    )
                    and row.earth_is_day_stem_house == (row.earth_branch == house),
                    "天盘本空、地盘本空或日干地盘位与占日不一致",
                )
            for rc in self.role_conditions or []:
                if rc.branch is not None:
                    _req(
                        rc.branch_xun_kong == (rc.branch in empty),
                        "六壬空亡角色的本空事实与占日不一致",
                    )
            if self.hour_branch is not None and self.hour_branch_xun_kong is not None:
                _req(
                    self.hour_branch_xun_kong == (self.hour_branch in empty),
                    "六壬占时本空与占日旬空不一致",
                )
        role_br = {
            "太岁": self.year_branch,
            "月建": self.month_building_branch,
            "月将": self.month_general_branch,
        }
        for rc in self.role_conditions or []:
            if rc.role is not None:
                _eq(rc.branch, role_br[rc.role], "六壬空亡角色支位与本次依据不一致")
        if None not in (
            self.day_ganzhi,
            self.year_branch,
            self.month_building_branch,
            self.month_general_branch,
            self.hour_branch,
            self.rows,
        ):
            exp = emptiness_evidence(
                day_ganzhi=str(self.day_ganzhi),
                year_branch=str(self.year_branch),
                month_branch=str(self.month_building_branch),
                month_general_branch=str(self.month_general_branch),
                hour_branch=str(self.hour_branch),
                sky_by_earth={
                    r.earth_branch: r.sky_branch
                    for r in self.rows or []
                    if r.earth_branch and r.sky_branch
                },
            )
            pl = self.year_fate_earth_branches
            if pl is not None and {"natal", "annual"} <= pl.model_fields_set:
                apply_year_fate_emptiness(exp, natal=pl.natal, annual=pl.annual)
            else:
                for k in ("year_fate_earth_branches", "nianming_status"):
                    exp.pop(k, None)
                er = exp.get("rows")
                for row in er if isinstance(er, list) else ():
                    if isinstance(row, dict):
                        for k in (
                            "earth_year_fate_roles",
                            "earth_year_fate_xunkong_exception",
                            "earth_xunkong_after_seat_and_year_fate",
                        ):
                            row.pop(k, None)
            _cmp_empty(_dump(self), exp)
        return self


def require_complete_emptiness(
    board: Mapping[str, object], *, natal: str | None = None, annual: str | None = None
) -> None:
    ev = board.get("emptiness_evidence")
    req_keys = (
        "day_ganzhi",
        "year_branch",
        "month_building_branch",
        "month_general_branch",
        "hour_branch",
    )
    _req(
        isinstance(ev, Mapping)
        and all(isinstance(ev.get(k), str) for k in req_keys)
        and isinstance(ev.get("rows"), list),
        "完整六壬输出缺少空亡计算依据",
    )
    assert isinstance(ev, Mapping)
    rows = ev["rows"]
    assert isinstance(rows, list)
    exp = emptiness_evidence(
        day_ganzhi=str(ev["day_ganzhi"]),
        year_branch=str(ev["year_branch"]),
        month_branch=str(ev["month_building_branch"]),
        month_general_branch=str(ev["month_general_branch"]),
        hour_branch=str(ev["hour_branch"]),
        sky_by_earth={
            str(_get(r, "earth_branch")): str(_get(r, "sky_branch")) for r in rows
        },
    )
    if natal is not None or annual is not None:
        apply_year_fate_emptiness(exp, natal=natal, annual=annual)
    _req(dict(ev) == exp, "完整六壬输出的空亡依据缺项或与计算条件不一致")


class LiurenSeasonalRow(PartialOutput):
    earth_branch: Annotated[Branch | None, FULL_FACT] = None
    sky_branch: Annotated[Branch | None, FULL_FACT] = None
    sky_element: Annotated[Element | None, FULL_FACT] = None
    sky_seasonal_power: Annotated[Power | None, FULL_FACT] = None
    god: Annotated[God | None, FULL_FACT] = None
    god_element: Annotated[Element | None, FULL_FACT] = None
    god_seasonal_power: Annotated[Power | None, FULL_FACT] = None
    earth_element: Annotated[Element | None, FULL_FACT] = None
    earth_seasonal_power: Annotated[Power | None, FULL_FACT] = None
    sky_xun_kong: Annotated[StrictBool | None, FULL_FACT] = None
    sky_empty_seasonal_condition: Annotated[
        Literal["真空条件", "半空条件"] | None, PRESENT_FACT
    ] = None
    effective_empty_class: Annotated[None, PRESENT_FACT] = None

    @model_validator(mode="after")
    def inherent_and_raw_facts(self) -> LiurenSeasonalRow:
        _req(
            (
                self.sky_element is None
                or self.sky_branch is None
                or self.sky_element == branch_element_text(self.sky_branch)
            )
            and (
                self.earth_element is None
                or self.earth_branch is None
                or self.earth_element == branch_element_text(self.earth_branch)
            )
            and (
                self.god_element is None
                or self.god is None
                or self.god_element == GOD_ELEMENTS[self.god]
            ),
            "季节条件的支神、天将或地盘固有五行不符",
        )
        if (
            "sky_empty_seasonal_condition" in self.model_fields_set
            and self.sky_seasonal_power is not None
            and self.sky_xun_kong is not None
        ):
            _req(
                self.sky_empty_seasonal_condition
                == empty_condition(self.sky_seasonal_power, self.sky_xun_kong),
                "真半条件必须按本支五态及本空，不能套天将或日干",
            )
        return self


class LiurenSeasonalEvidence(_StrictEvidence):
    ruleset_id: Literal["tanyuan_seasonal_month_conditions_v1"] | None = None
    month_partition_profile: Literal["declared_seasonal_month_branches_v1"] | None = (
        None
    )
    month_partition_basis: str | None = None
    day_ganzhi: str | None = None
    month_branch: Branch | None = None
    season_partition: Literal["春", "夏", "秋", "冬", "季月"] | None = None
    phase_powers: dict[ElementSlug, Power] | None = None
    day_stem_element: Element | None = None
    day_stem_seasonal_power: Power | None = None
    empty_branches: list[Branch] | None = None
    rows: list[LiurenSeasonalRow] | None = None
    raw_true_condition_branches: list[Branch] | None = None
    raw_half_condition_branches: list[Branch] | None = None
    effective_empty_classification: None = None
    effective_true_half_adjudicated: StrictBool | None = None

    @model_validator(mode="after")
    def same_seasonal_facts(self) -> LiurenSeasonalEvidence:
        present = _dump(self)
        for k, exp in seasonal_metadata().items():
            if k in present:
                _cmp_br(present[k], exp)
        part = (
            MONTH_PARTITION[self.month_branch]
            if self.month_branch is not None
            else self.season_partition
        )
        if self.month_branch is not None:
            _eq(self.season_partition, part, "季节分组与本次月建支不符")
        kp: Mapping[str, str] | None = (
            POWERS[part]
            if part is not None
            else (
                {ELEMENT_SLUG_TO_ZH[k]: v for k, v in self.phase_powers.items()}
                if self.phase_powers is not None
                else None
            )
        )
        if self.phase_powers is not None and kp is not None:
            _cmp_br(
                self.phase_powers, {ELEMENT_ZH_TO_SLUG[k]: v for k, v in kp.items()}
            )
        day_el = self.day_stem_element
        if self.day_ganzhi is not None:
            _req(self.day_ganzhi in SEXAGENARY_INDEX, "季节条件日干支无效")
            el = stem_element_text(self.day_ganzhi[0])
            day_el = _ELEMENTS.get(el)
            _eq(self.day_stem_element, el, "季节条件日干五行不符")
            _eq(
                self.empty_branches,
                list(kongwang_for_ganzhi(self.day_ganzhi)[:2]),
                "季节条件旬空两支不符",
            )
        if day_el is not None and kp is not None and day_el in kp:
            _eq(
                self.day_stem_seasonal_power,
                kp[day_el],
                "日干季节五态与同时返回的五态表不符",
            )
        if self.empty_branches is not None:
            _req(len(self.empty_branches) == 2, "季节条件须保留两支本空")
        if self.rows is None:
            return self
        validate_twelve_rows(
            self.rows,
            check_gods=True,
            message="季节条件须保留十二地盘顺序与完整支神天将",
        )
        kw = (
            kongwang_for_ganzhi(self.day_ganzhi)[:2]
            if self.day_ganzhi is not None
            else ()
        )
        for row in self.rows:
            if kp is not None:
                for el_v, pw in (
                    (row.sky_element, row.sky_seasonal_power),
                    (row.god_element, row.god_seasonal_power),
                    (row.earth_element, row.earth_seasonal_power),
                ):
                    if el_v is not None and el_v in kp:
                        _req(pw == kp[el_v], "季节五态与同时返回的对象五行不符")
            if self.day_ganzhi is not None and row.sky_branch is not None:
                _req(
                    row.sky_xun_kong == (row.sky_branch in kw),
                    "季节条件支神本空与日干支不符",
                )
        for fn, cond in (
            ("raw_true_condition_branches", "真空条件"),
            ("raw_half_condition_branches", "半空条件"),
        ):
            if (pb := getattr(self, fn)) is not None:
                _req(
                    pb
                    == [
                        b
                        for b in EARTHLY_BRANCHES
                        if any(
                            r.sky_branch == b and r.sky_empty_seasonal_condition == cond
                            for r in self.rows
                        )
                    ],
                    "原始真半条件支清单与同时返回的十二位不符",
                )
        if self.day_ganzhi is not None and self.month_branch is not None:
            _cmp_br(
                present,
                seasonal_evidence(
                    day_ganzhi=self.day_ganzhi,
                    month_branch=self.month_branch,
                    sky_by_earth={
                        r.earth_branch: r.sky_branch
                        for r in self.rows
                        if r.earth_branch and r.sky_branch
                    },
                    god_by_sky={
                        r.sky_branch: r.god for r in self.rows if r.sky_branch and r.god
                    },
                ),
            )
        return self


def align_seasonal(board: object, pillars: object = None) -> None:
    val = _get(board, "seasonal_evidence")
    if val is None:
        return
    day, month = _get(val, "day_ganzhi"), _get(val, "month_branch")
    if pillars is not None:
        _eq(day, _pillar_day(pillars), "季节条件与同次日干支不符")
        _eq(month, _get(pillars, "month", "branch"), "季节条件必须用同次月建支")
    for name in ("emptiness_evidence", "branch_relations"):
        item = _get(board, name)
        _eq(day, _get(item, "day_ganzhi"), "季节条件日干支与本课不符")
        mb = (
            _get(item, "month_building_branch")
            if name == "emptiness_evidence"
            else _get(item, "calendar_branches", "month")
        )
        _eq(month, mb, "季节条件月建与本课不符")
    rows = _get(val, "rows")
    if not isinstance(rows, list):
        return
    by_earth = {_get(r, "earth_branch"): r for r in rows}
    by_sky = {_get(r, "sky_branch"): r for r in rows}
    twelve = _get(board, "twelve_board")
    for r in twelve if isinstance(twelve, list) else ():
        own_row = by_earth[_get(r, "earth_branch")]
        for k in ("sky_branch", "god"):
            _eq(_get(r, k), _get(own_row, k), "季节条件必须沿用同次十二盘支神天将")
    for label in _TRANS_POS:
        r = _get(board, "three_transmissions", label)
        br = _get(r, "branch")
        if br is not None:
            own_row = by_sky[br]
            _eq(_get(r, "god"), _get(own_row, "god"), "季节条件与三传乘将不符")
            _eq(
                _get(r, "xun_kong"),
                _get(own_row, "sky_xun_kong"),
                "季节条件与三传本空不符",
            )


def require_complete_seasonal(board: Mapping[str, object]) -> None:
    _req(isinstance(board, Mapping), "完整六壬输出缺少本课")
    val = board.get("seasonal_evidence")
    _req(isinstance(val, Mapping), "完整六壬输出缺少季节条件")
    assert isinstance(val, Mapping)
    LiurenSeasonalEvidence.model_validate(val)
    day, month, rows = (
        _get_str(val, "day_ganzhi"),
        _get_str(val, "month_branch"),
        val.get("rows"),
    )
    _req(
        day is not None and month is not None and isinstance(rows, list),
        "完整六壬季节条件缺少同次输入",
    )
    assert day is not None and month is not None and isinstance(rows, list)
    exp = seasonal_evidence(
        day_ganzhi=day,
        month_branch=month,
        sky_by_earth={
            str(_get(r, "earth_branch")): str(_get(r, "sky_branch")) for r in rows
        },
        god_by_sky={str(_get(r, "sky_branch")): str(_get(r, "god")) for r in rows},
    )
    _req(dict(val) == exp, "完整六壬季节条件缺项或不符")
    align_seasonal(board)


class LiurenGodYinRow(PartialOutput):
    god: God | None = None
    riding_branch: Branch | None = None
    riding_earth_branch: Branch | None = None
    yin_branch: Branch | None = None
    yin_earth_branch: Branch | None = None
    derivation: Literal["opposite_noble_start", "upper_of_riding_branch"] | None = None
    lesson_indices: list[int] | None = None
    transmission_positions: list[Literal["initial", "middle", "final"]] | None = None
    in_natal_upper: StrictBool | None = None
    in_annual_upper: StrictBool | None = None
    appears_in_roles: StrictBool | None = None
    yin_branch_xun_kong: StrictBool | None = None
    nominal_seasonal_power: Power | None = None
    nominal_wang_xiang: StrictBool | None = None
    effective_emptiness: None = None
    ri_chen_de_he_sheng_adjudicated: None = None
    comprehensive_eligibility: None = None


class LiurenGodYin(_EvidenceBase):
    ruleset_id: Literal["tanyuan_category_spirit_yin_v1"] | None = None
    day_ganzhi: str | None = None
    month_branch: Branch | None = None
    is_diurnal: StrictBool | None = None
    guiren_profile: Literal["liuren_common_v1", "tanyuan_xieji_v1"] | None = None
    sky_by_earth: dict[BranchSlug, Branch] | None = None
    god_by_sky: dict[BranchSlug, God] | None = None
    lesson_uppers: list[Branch] | None = None
    transmission_branches: list[Branch] | None = None
    year_fate_uppers: dict[Literal["natal", "annual"], Branch | None] | None = None
    seasonal_profile: Literal["declared_seasonal_month_branches_v1"] | None = None
    rows: list[LiurenGodYinRow] | None = None

    @model_validator(mode="after")
    def values_follow_this_context(self) -> LiurenGodYin:
        val = _dump(self)
        for seq, n, msg in (
            (self.rows, 12, "类神阴神须保留十二天将队列"),
            (self.lesson_uppers, 4, "类神阴神四课依据需要四个位置"),
            (self.transmission_branches, 3, "类神阴神三传依据需要三个位置"),
        ):
            if seq is not None:
                _req(len(seq) == n, msg)
        if _god_yin_context_available(val):
            _cmp_br(val, _rebuild_god_yin(val))
        return self


def _god_yin_context_available(v: Mapping[str, object]) -> bool:
    sky, gods, yf = (
        v.get("sky_by_earth"),
        v.get("god_by_sky"),
        v.get("year_fate_uppers"),
    )
    return (
        all(v.get(k) is not None for k in _GOD_YIN_INPUTS)
        and isinstance(sky, Mapping)
        and set(sky) == set(BRANCH_SLUG_TO_ZH)
        and isinstance(gods, Mapping)
        and set(gods) == set(BRANCH_SLUG_TO_ZH)
        and isinstance(yf, Mapping)
        and set(yf) == {"natal", "annual"}
    )


def _rebuild_god_yin(v: Mapping[str, object]) -> dict[str, object]:
    lessons, trans = v["lesson_uppers"], v["transmission_branches"]
    assert isinstance(lessons, list) and isinstance(trans, list)
    prof = v["guiren_profile"]
    gp: Literal["liuren_common_v1", "tanyuan_xieji_v1"]
    if prof == "liuren_common_v1":
        gp = "liuren_common_v1"
    elif prof == "tanyuan_xieji_v1":
        gp = "tanyuan_xieji_v1"
    else:
        raise ValueError("六壬贵人表配置未知")
    return god_yin_spirits(
        day_ganzhi=str(v["day_ganzhi"]),
        month_branch=str(v["month_branch"]),
        is_diurnal=bool(v["is_diurnal"]),
        guiren_profile=gp,
        sky_by_earth=_slug_to_zh(_get_dict(v, "sky_by_earth")),
        god_by_sky=_slug_to_zh(_get_dict(v, "god_by_sky")),
        lesson_uppers=[str(x) for x in lessons],
        transmission_branches=[str(x) for x in trans],
        year_fate_uppers={
            str(k): (str(x) if x is not None else None)
            for k, x in _get_dict(v, "year_fate_uppers").items()
        },
    )


def align_god_yin(
    board: object, pillars: object = None, runyear: object = None
) -> None:
    val = _get(board, "god_yin")
    if val is None:
        return
    if pillars is not None:
        _eq(_get(val, "day_ganzhi"), _pillar_day(pillars), "类神阴神与同次日干支不一致")
        _eq(
            _get(val, "month_branch"),
            _get(pillars, "month", "branch"),
            "类神阴神季节条件与同次月建不一致",
        )
    meta = _get(board, "meta")
    for k in ("guiren_profile", "is_diurnal"):
        _eq(_get(val, k), _get(meta, k), "类神阴神与所选贵人配置或昼夜不一致")
    _align_sky_gods(
        board,
        _get_dict(val, "sky_by_earth"),
        sky_msg="类神阴神与本课天地盘不一致",
        gods=_get_dict(val, "god_by_sky"),
        god_msg="类神阴神与本课天将盘不一致",
    )
    lessons, four = _get(val, "lesson_uppers"), _get(board, "four_lessons")
    if isinstance(lessons, list) and isinstance(four, list):
        for row in four:
            idx, upper = _get(row, "index"), _get(row, "upper_branch")
            if isinstance(idx, int):
                _eq(upper, lessons[idx - 1], "类神阴神与本课四课不一致")
    trans = _get(val, "transmission_branches")
    if isinstance(trans, list):
        for i, p in enumerate(_TRANS_POS):
            _eq(
                _get(board, "three_transmissions", p, "branch"),
                trans[i],
                "类神阴神与本课三传不一致",
            )
    if runyear is not None and _get(val, "year_fate_uppers") is not None:
        roles = _get_dict(val, "year_fate_uppers")
        for role in ("natal", "annual"):
            item = _get(runyear, "year_fate", role)
            if role not in roles or item is None:
                continue
            present = (
                "sky_branch" in item
                if isinstance(item, Mapping)
                else "sky_branch" in getattr(item, "model_fields_set", set())
            )
            if present:
                _req(
                    roles.get(role) == _get(item, "sky_branch"),
                    "类神阴神与同次年命上神不一致",
                )


def require_complete_god_yin(board: Mapping[str, object]) -> None:
    val = board.get("god_yin")
    _req(
        isinstance(val, Mapping) and _god_yin_context_available(val),
        "完整六壬须保留类神阴神原始依据",
    )
    assert isinstance(val, Mapping)
    _req(
        dict(val) == _rebuild_god_yin(val),
        "完整六壬类神阴神须保留全部可空条件及十二天将",
    )
    align_god_yin(board)


class LiurenLifePlacement(PartialOutput):
    name: Literal["墓乘长生", "长生乘墓"] | None = None
    sky_branch: str | None = None
    earth_branch: str | None = None
    required_earth_branch: str | None = None
    sky_stage: LiurenLifeStage | None = None
    earth_stage: LiurenLifeStage | None = None
    matched: bool | None = None


class LiurenLifeStages(_SourceScoped):
    ruleset_id: Literal["tanyuan_ten_stem_life_stages_v1"] | None = None
    source_title: str | None = None
    original_pdf_pages: list[int] | None = None
    day_stem: str | None = None
    direction: Literal["顺", "逆"] | None = None
    changsheng_branch: str | None = None
    linguan_branch: str | None = None
    tomb_branch: str | None = None
    tai_branch: str | None = None
    stage_by_branch: dict[BranchSlug, LiurenLifeStage] | None = None
    placements: list[LiurenLifePlacement] | None = None


class OrderedPatternEvaluation(PartialOutput):
    id: Literal["zhuolun", "zhuyin", "xuangai"] | None = None
    name: Literal["斫轮", "铸印", "轩盖"] | None = None
    required_branches: list[Branch] | None = Field(
        default=None, min_length=3, max_length=3
    )
    matched: StrictBool | None = None


class LiurenOrderedPatterns(_StrictEvidence):
    ruleset_id: Literal["tanyuan_ordered_transmission_patterns_v1"] | None = None
    branches: list[Branch] | None = Field(default=None, min_length=3, max_length=3)
    evaluations: list[OrderedPatternEvaluation] | None = Field(
        default=None, min_length=3, max_length=3
    )
    matched_ids: list[Literal["zhuolun", "zhuyin", "xuangai"]] | None = None

    @model_validator(mode="after")
    def literal_ledger_and_order_agree(self) -> LiurenOrderedPatterns:
        exp = ordered_transmission_patterns(list(self.branches or ["子"] * 3))
        if self.branches is None:
            exp.pop("branches", None)
            exp.pop("matched_ids", None)
            ev = exp.get("evaluations")
            for row in ev if isinstance(ev, list) else ():
                if isinstance(row, dict):
                    row.pop("matched", None)
        _cmp_br(_dump(self), exp)
        return self


def require_complete_ordered_patterns(board: Mapping[str, object]) -> None:
    trans = _get_dict(board, "three_transmissions")
    brs = [_get_str(trans.get(p), "branch") for p in _TRANS_POS]
    _req(all(b is not None for b in brs), "完整传序课体依据缺项或与本课初中末传不一致")
    exp = ordered_transmission_patterns([str(b) for b in brs])
    _req(
        _get_dict(board, "transmission_relations").get("named_structures") == exp,
        "完整传序课体依据缺项或与本课初中末传不一致",
    )


class LiurenProgression(_StrictJudged):
    ruleset_id: Literal["tanyuan_transmission_progression_v1"] | None = None
    day_ganzhi: str | None = None
    branches: list[Branch] | None = None
    steps: list[StrictInt] | None = None
    kind: Literal["连茹", "间断"] | None = None
    structure_matched: StrictBool | None = None
    sequence_direction: Literal["进", "退"] | None = None
    empty_branches: list[Branch] | None = None
    branch_xun_kong: list[StrictBool] | None = None
    raw_branch_empty_conditional_reading: (
        Literal[
            "初空进退受阻",
            "末空以退论",
            "末空以进言",
            "按支序进读",
            "按支序退读",
            "见空不拘原进退说",
            "前进多阻",
            "后退有妨",
        ]
        | None
    ) = None
    raw_branch_empty_conditional_direction: Literal["进", "退"] | None = None
    empty_assumption: str | None = None
    effective_direction: None = None

    @model_validator(mode="after")
    def consistent_progression(self) -> LiurenProgression:
        for name, size in (
            ("branches", 3),
            ("steps", 2),
            ("empty_branches", 2),
            ("branch_xun_kong", 3),
        ):
            if (val := getattr(self, name)) is not None:
                _req(len(val) == size, "三传进退依据队列长度不符")
        if self.day_ganzhi is not None and self.branches is not None:
            _cmp_br(
                _dump(self),
                transmission_progression(self.day_ganzhi, list(self.branches)),
            )
        return self


def align_progression(board: object, pillars: object = None) -> None:
    ev = _get(board, "transmission_progression")
    if ev is None:
        return
    day = _get(ev, "day_ganzhi")
    if pillars is not None:
        _eq(day, _pillar_day(pillars), "三传进退与同次四柱日干支不符")
    for name in (
        "calendar_policy",
        "emptiness_evidence",
        "branch_relations",
        "transmission_relations",
    ):
        _eq(
            day,
            _get(
                board,
                name,
                "effective_day_ganzhi" if name == "calendar_policy" else "day_ganzhi",
            ),
            "三传进退日干支与本课其他依据不符",
        )
    brs, flags = _get(ev, "branches"), _get(ev, "branch_xun_kong")
    for i, name in enumerate(_TRANS_POS):
        item = _get(board, "three_transmissions", name)
        if isinstance(brs, list):
            _eq(_get(item, "branch"), brs[i], "三传进退支序与本课三传不符")
        if isinstance(flags, list):
            _eq(_get(item, "xun_kong"), flags[i], "三传进退本空与本课三传不符")


def require_complete_progression(board: Mapping[str, object]) -> None:
    val = board.get("transmission_progression")
    day = _get_str(val, "day_ganzhi") if isinstance(val, Mapping) else None
    brs = val.get("branches") if isinstance(val, Mapping) else None
    _req(
        isinstance(val, Mapping) and day is not None and isinstance(brs, list),
        "完整六壬输出缺少三传进退依据",
    )
    assert isinstance(val, Mapping) and day is not None and isinstance(brs, list)
    _req(
        dict(val) == transmission_progression(day, [str(b) for b in brs]),
        "完整三传进退依据缺项或与同次计算不符",
    )
    align_progression(board)


def expected_selection(
    board: Mapping[str, object], day: str | None = None
) -> dict[str, object] | None:
    days = [day] if day is not None else []
    for name, key in (
        ("calendar_policy", "effective_day_ganzhi"),
        ("auxiliary_stars", "day_ganzhi"),
        ("transmission_relations", "day_ganzhi"),
        ("emptiness_evidence", "day_ganzhi"),
    ):
        val = board.get(name)
        item = val.get(key) if isinstance(val, Mapping) else None
        if isinstance(item, str):
            days.append(item)
        else:
            _req(item is None, "九宗门计算日干支依据不一致")
    if not days:
        return None
    _req(
        all(d in SEXAGENARY_INDEX for d in days) and len(set(days)) == 1,
        "九宗门计算日干支依据不一致",
    )
    rows = board.get("twelve_board")
    if not isinstance(rows, list) or len(rows) != 12:
        return None
    _req(all(isinstance(r, Mapping) for r in rows), "九宗门天地盘行必须是对象")
    if any(r.get("earth_branch") is None or r.get("sky_branch") is None for r in rows):
        return None
    _req(
        all(
            isinstance(r[k], str) for r in rows for k in ("earth_branch", "sky_branch")
        ),
        "九宗门天地盘须使用十二地支",
    )
    sky = {str(r["earth_branch"]): str(r["sky_branch"]) for r in rows}
    _req(
        set(sky) == set(BRANCHES) and set(sky.values()) == set(BRANCHES),
        "九宗门需要完整且无重复的天地盘",
    )
    _req(
        len({(BRANCHES.index(v) - BRANCHES.index(k)) % 12 for k, v in sky.items()})
        == 1,
        "九宗门天地盘须为同一次顺布旋转盘",
    )
    raw_meta = board.get("meta")
    meta: Mapping[str, object] = raw_meta if isinstance(raw_meta, Mapping) else {}
    shehai: Literal["depth_first", "meng_zhong_first"] = (
        "meng_zhong_first"
        if meta.get("shehai_method") == "meng_zhong_first"
        else "depth_first"
    )
    return derive_selection(
        days[0],
        sky,
        shehai_method=shehai,
        harm_include_terminal=bool(meta.get("harm_include_terminal", False)),
    )


def _req_shape(actual: object, expected: object) -> None:
    compare_trees(
        actual,
        expected,
        complete=True,
        shape_only=True,
        missing_message="完整九宗门输出缺少选课计算依据",
        list_message="完整九宗门输出缺少完整队列",
        message="完整九宗门输出缺少选课计算依据",
    )


def validate_selection(
    board: Mapping[str, object], day: str | None = None, *, complete: bool = False
) -> None:
    sel = expected_selection(board, day)
    if sel is None:
        _req(not complete, "完整九宗门输出缺少日干支或天地盘依据")
        return
    for key in ("four_lessons", "board_style", "board_style_detail", "classification"):
        if complete:
            _req(key in board, "完整九宗门输出缺少取传字段")
            _req_shape(board[key], sel[key])
        if key in board:
            compare_selection(board[key], sel[key])
    meta = board.get("meta")
    wanted_meta = {
        k: sel[k] for k in ("selected_lesson_index", "selected_lesson_relation")
    }
    if complete:
        _req_shape(meta, wanted_meta)
    if isinstance(meta, Mapping):
        compare_selection({k: meta[k] for k in wanted_meta if k in meta}, wanted_meta)
    trans, brs = board.get("three_transmissions"), sel["branches"]
    assert isinstance(brs, list)
    wanted_trans = {
        "method": sel["transmission_method"],
        **{lb: {"branch": b} for lb, b in zip(_TRANS_POS, brs)},
    }
    if complete:
        _req_shape(trans, wanted_trans)
    if isinstance(trans, Mapping):
        present: dict[str, object] = {k: trans[k] for k in ("method",) if k in trans}
        for lb in _TRANS_POS:
            if lb in trans:
                row = trans[lb]
                present[lb] = (
                    {"branch": row["branch"]}
                    if isinstance(row, Mapping) and "branch" in row
                    else ({} if isinstance(row, Mapping) else row)
                )
        compare_selection(present, wanted_trans)


class LiurenNominalTrineSeasonal(_SourceScoped):
    method_id: str | None = None
    original_pdf_pages: list[int] | None = None
    corroborating_source_url: str | None = None
    corroborating_pdf_pages: list[int] | None = None
    month_partition_profile: str | None = None
    month_branch: Branch | None = None
    season_partition: Literal["春", "夏", "秋", "冬", "季月"] | None = None
    nominal_element: Literal["木", "火", "金", "水"] | None = None
    nominal_power: Power | None = None
    course_component: Literal["得势", "失时", "将来", "既往"] | None = None
    full_named_course_adjudicated: bool | None = None
    transformation_confirmed: None = None

    @model_validator(mode="after")
    def keep_selected_nominal_facts(self) -> LiurenNominalTrineSeasonal:
        present = _dump(self)
        _req(
            all(
                present[k] == v
                for k, v in nominal_seasonal_metadata().items()
                if k in present
            ),
            "名义局体季态的来源或适用范围不符",
        )
        season = (
            MONTH_PARTITION[self.month_branch]
            if self.month_branch
            else self.season_partition
        )
        _eq(self.season_partition, season, "名义局体季态与所选月建季节不符")
        if season is not None and self.nominal_element is not None:
            ep = POWERS[season][self.nominal_element]
            _eq(self.nominal_power, ep, "名义局体五态与该局体五行和季节不符")
            _eq(
                self.course_component,
                _TRINE_COMPONENTS[ep],
                "名义局体课体组件与所选五态不符",
            )
        if self.nominal_power is not None:
            _eq(
                self.course_component,
                _TRINE_COMPONENTS[self.nominal_power],
                "名义局体课体组件与同时返回五态不符",
            )
        return self


def require_complete_nominal_seasonal(board: object) -> None:
    _req(isinstance(board, Mapping), "完整名义局体季态需要本课对象")
    month = _get_dict(board, "seasonal_evidence").get("month_branch")
    trans = _get_dict(board, "three_transmissions")
    brs = [_get(trans.get(p), "branch") for p in _TRANS_POS]
    trines = _get_dict(board, "transmission_relations").get("trines")
    _req(
        isinstance(month, str)
        and all(isinstance(b, str) for b in brs)
        and isinstance(trines, list)
        and len(trines) == 4,
        "完整名义局体季态需要同次月建和三传及四局清单",
    )
    assert isinstance(month, str) and isinstance(trines, list)
    bset = {str(b) for b in brs}
    for trine in trines:
        _req(
            isinstance(trine, Mapping),
            "完整三合局体须保留同次月建及三传的名义季态与可空事实",
        )
        tb, te = trine.get("branches"), trine.get("nominal_element")
        exp = (
            nominal_seasonal_evidence(month, str(te))
            if isinstance(tb, list) and set(tb) == bset
            else {}
        )
        _req(
            "nominal_seasonal_evidence" in trine
            and trine["nominal_seasonal_evidence"] == exp,
            "完整三合局体须保留同次月建及三传的名义季态与可空事实",
        )


class TransmissionRelationRow(PartialOutput):
    position: Literal["initial", "middle", "final"] | None = None
    branch: str | None = None
    element: Phase | None = None
    god: str | None = None
    god_element: Phase | None = None
    god_to_spirit: Literal["比和", "生", "受生", "克", "受克"] | None = None
    war: Literal["内战", "外战"] | None = None
    earth_branch: str | None = None
    earth_element: Phase | None = None
    spirit_to_seat: Literal["比和", "生", "受生", "克", "受克"] | None = None
    day_relation: Literal["兄弟", "父母", "子孙", "妻财", "官鬼"] | None = None
    day_stem_life_stage: str | None = None
    xun_kong: StrictBool | None = None

    @model_validator(mode="after")
    def phase_facts_agree(self) -> TransmissionRelationRow:
        for br, el in (
            (self.branch, self.element),
            (self.earth_branch, self.earth_element),
        ):
            if br is not None:
                _eq(el, branch_element_text(br), "三传支神或承座五行与本支不一致")
        if self.god is not None:
            _eq(self.god_element, GOD_ELEMENTS.get(self.god), "三传天将固有五行不一致")
        if self.god_element is not None and self.element is not None:
            exp = phase_relation(self.god_element, self.element)
            _eq(self.god_to_spirit, exp, "三传神将生克方向不一致")
            if "war" in self.model_fields_set:
                _req(
                    self.war == {"克": "外战", "受克": "内战"}.get(exp),
                    "三传内外战与神将五行方向不一致",
                )
        return self


class TransmissionRelationRule(PartialOutput):
    id: str | None = None
    name: str | None = None
    matched: StrictBool | None = None


class TransmissionTrine(PartialOutput):
    branches: list[str] | None = None
    present_branches: list[str] | None = None
    missing_branches: list[str] | None = None
    nominal_element: Phase | None = None
    branches_complete: StrictBool | None = None
    nominal_day_relation: str | None = None
    transformation_confirmed: None = None
    nominal_seasonal_evidence: LiurenNominalTrineSeasonal | None = None

    @model_validator(mode="after")
    def nominal_seasonal_subject(self) -> TransmissionTrine:
        ev = self.nominal_seasonal_evidence
        if ev is not None and ev.model_fields_set:
            _req(
                self.branches_complete is not False,
                "三合支未齐不能给出已成名义局体的季态",
            )
            _eq(
                self.nominal_element,
                ev.nominal_element,
                "三合名义季态不能替换本局体五行",
            )
        return self


class LiurenTransmissionRelations(_SourceScoped):
    ruleset_id: Literal["liuren_tanyuan_transmission_relations_v1"] | None = None
    original_pdf_pages: list[int] | None = None
    day_ganzhi: str | None = None
    day_element: Phase | None = None
    rows: list[TransmissionRelationRow] | None = Field(
        default=None, min_length=3, max_length=3
    )
    rules: list[TransmissionRelationRule] | None = Field(
        default=None, min_length=9, max_length=9
    )
    matched_rule_ids: list[str] | None = None
    origin_destinations_coincide: StrictBool | None = None
    trines: list[TransmissionTrine] | None = Field(
        default=None, min_length=4, max_length=4
    )
    named_structures: LiurenOrderedPatterns | None = None
    course_conditions: LiurenCourseConditions | None = None
    all_transmissions_in_lesson_uppers: StrictBool | None = None
    all_transmissions_in_day_branch_uppers: StrictBool | None = None
    two_branch_empty: StrictBool | None = None
    solid_transmission_has_sky_god: StrictBool | None = None
    any_transmission_has_sky_god: StrictBool | None = None
    equivalent_three_empty_adjudicated: None = None
    comprehensive_judgement: None = None
    complete_classical_conformance: StrictBool | None = None

    @model_validator(mode="after")
    def fixed_ledger_agrees(self) -> LiurenTransmissionRelations:
        if self.day_ganzhi is not None:
            _req(self.day_ganzhi in SEXAGENARY_INDEX, "三传关系需要有效日干支")
            day, stages, kw = (
                stem_element_text(self.day_ganzhi[0]),
                life_stage_cycle(self.day_ganzhi[0]),
                kongwang_for_ganzhi(self.day_ganzhi)[:2],
            )
            _eq(self.day_element, day, "三传关系日干五行不一致")
            for row in self.rows or []:
                if row.branch is not None:
                    _eq(
                        row.day_stem_life_stage,
                        stages.get(row.branch),
                        "三传生墓与本次日干十二运不一致",
                    )
                    _eq(row.xun_kong, row.branch in kw, "三传本空与占日旬空不一致")
                    if row.element is not None:
                        _eq(
                            row.day_relation,
                            liuqin_against_day(day, row.element),
                            "三传六亲没有采用支神本五行",
                        )
        if self.rows is not None and all(r.position is not None for r in self.rows):
            _req(
                [r.position for r in self.rows] == list(_TRANS_POS),
                "三传关系必须保留初中末三位",
            )
        if (
            self.rows is not None
            and self.named_structures is not None
            and all(r.branch is not None for r in self.rows)
        ):
            _cmp_rel(
                _dump(self.named_structures),
                ordered_transmission_patterns([str(r.branch) for r in self.rows]),
            )
        if (
            self.course_conditions is not None
            and self.day_ganzhi is not None
            and self.rows is not None
            and all(None not in (r.branch, r.god, r.earth_branch) for r in self.rows)
        ):
            _cmp_rel(
                _dump(self.course_conditions),
                course_conditions(
                    self.day_ganzhi,
                    {
                        str(r.position): {
                            "branch": r.branch,
                            "god": r.god,
                            "earth_branch": r.earth_branch,
                        }
                        for r in self.rows
                    },
                ),
            )
        if self.rules is not None and all(r.id is not None for r in self.rules):
            _req(
                [r.id for r in self.rules] == [i for i, _ in RULE_NAMES],
                "三传九条结构账本不能遗漏、重复或调序",
            )
            if self.matched_rule_ids is not None and all(
                r.matched is not None for r in self.rules
            ):
                _req(
                    self.matched_rule_ids == [r.id for r in self.rules if r.matched],
                    "三传结构命中摘要与逐条账本不一致",
                )
        return self


class LiurenYearFatePlacement(_YearFateFields):
    subject_ganzhi: str | None = None


class LiurenYearFate(_Scoped):
    ruleset_id: Literal["tanyuan_year_fate_v1"] | None = None
    source_title: str | None = None
    source_url: str | None = None
    original_pdf_pages: list[int] | None = None
    birth_year_basis: str | None = None
    placement_basis: str | None = None
    day_ganzhi: str | None = None
    guiren_profile: str | None = None
    natal: LiurenYearFatePlacement | None = None
    annual: LiurenYearFatePlacement | None = None


class LiurenLesson(PartialOutput):
    anchor_branch: str | None = None
    index: int | None = None
    lower_branch: str | None = None
    upper_branch: str | None = None
    upper_day_stem_life_stage: LiurenLifeStage | None = None
    relation: str | None = None
    style_basis: str | None = None
    style_hint: str | None = None
    text: str | None = None
    upper_lower_relation: str | None = None
    use_candidate: bool | None = None


class LiurenTransmission(PartialOutput):
    branch: str | None = None
    ganzhi: str | None = None
    god: str | None = None
    relation: str | None = None
    dun_stem: str | None = None
    xun_kong: bool | None = None
    earth_branch: str | None = None
    seated_kong: bool | None = None
    day_stem_life_stage: LiurenLifeStage | None = None
    seated_day_stem_life_stage: LiurenLifeStage | None = None


class LiurenTransmissions(PartialOutput):
    initial: LiurenTransmission | None = None
    middle: LiurenTransmission | None = None
    final: LiurenTransmission | None = None
    method: str | None = None


class LiurenBoardRow(PartialOutput):
    earth_branch: str | None = None
    sky_branch: str | None = None
    god: str | None = None


class LiurenPattern(PartialOutput):
    basis: str | None = None
    name: str | None = None


class RenDiurnalEvidence(AuditOutput):
    method_id: str | None = None
    diurnal_mode: str | None = None
    hour_branch: str | None = None
    explicit_choice: bool | None = None
    is_diurnal: bool | None = None
    selection_source: str | None = None
    fixed_day_branches: list[str] | None = None
    stellar_visibility_observed: None = None
    astronomical_boundary_computed: bool | None = None
    solar_altitude_threshold_degrees: float | None = None
    basis: str | None = None
    scope: str | None = None


class LiurenMeta(AuditOutput):
    guiren_profile: str | None = None
    guiren_start_branch: str | None = None
    current_term: str | None = None
    month_general_basis: str | None = None
    month_general_mode: str | None = None
    guiren_earth_branch: str | None = None
    is_diurnal: bool | None = None
    diurnal_mode: str | None = None
    harm_include_terminal: bool | None = None
    shehai_method: str | None = None
    lunar_display: str | None = None
    questioner_gender: str | None = None
    selected_lesson_index: int | None = None
    selected_lesson_relation: str | None = None
    diurnal_basis: str | None = None
    diurnal_evidence: RenDiurnalEvidence | None = None


class RenRuleset(AuditOutput):
    id: str | None = None
    version: str | None = None
    source_title: str | None = None
    source_urls: list[str] | None = None
    source_kind: str | None = None
    classical_conformance: str | None = None
    classical_acceptance_passed: bool | None = None
    unresolved: list[str] | None = None


class LiurenSourceNote(_SourceScoped):
    annotation: str | None = None
    original_pdf_page: int | None = None
    kind: str | None = None
    explanation: str | None = None


class LiurenClassification(_SourceScoped):
    ruleset_id: str | None = None
    source_section: str | None = None
    labels: list[str] | None = None
    named_patterns: list[str] | None = None
    detail: str | None = None
    transmission_method: str | None = None
    lower_thief_lessons: list[int] | None = None
    upper_killer_lessons: list[int] | None = None
    initial_self_punishment: bool | None = None
    closing_punishment: bool | None = None
    selected_lesson: int | None = None
    basis: str | None = None
    source_note: LiurenSourceNote | None = None


class RenTermDependency(PartialOutput):
    published_date_reference: RenPublishedDateReference | None = None
    role: str | None = None
    name: str | None = None
    civil_moment: str | None = None
    local_clock_status: Literal["undefined"] | None = None
    provider: str | None = None
    ephemeris_model: str | None = None
    ephemeris_retflags: list[int] | None = None
    ephemeris_library_version: str | None = None
    solar_model_details: dict[str, OpenJsonValue] | None = None
    solver_time_scale: str | None = None
    civil_time_method: str | None = None
    future_leap_seconds_assumed_unchanged: bool | None = None
    leap_table_expires_at: str | None = None

    @model_validator(mode="after")
    def published_date_matches_dependency(self) -> RenTermDependency:
        align_published_date(self)
        return self


class RenSolarLongitudeDefinition(_SourceScoped):
    origin: Literal["geocentric"] | None = None
    position: Literal["apparent"] | None = None
    plane: Literal["ecliptic_of_date"] | None = None
    equinox: Literal["true_of_date"] | None = None
    astronomical_model: (
        Literal[
            "Swiss_Ephemeris_default_IERS2010_Astronomical_Almanac",
            "fatebridge_analytic_solar_v1",
            "per_dependency_named_models",
        ]
        | None
    ) = None
    source_section: str | None = None


class RenCalendarPolicy(AuditOutput):
    mode: str | None = None
    civil_datetime: str | None = None
    civil_instant_utc: str | None = None
    civil_clock_resolution: RenCivilClockResolution | None = None
    day_hour_clock: str | None = None
    corrected_clock: str | None = None
    day_boundary: str | None = None
    effective_day_date: str | None = None
    effective_day_ganzhi: str | None = None
    year_month_clock: str | None = None
    month_general_clock: str | None = None
    month_general_override: str | None = None
    month_boundary: str | None = None
    month_general_boundary: str | None = None
    solar_term_dependencies: list[RenTermDependency] | None = None
    solar_longitude_definition: RenSolarLongitudeDefinition | None = None
    precision_status: str | None = None
    scope: str | None = None


class Liuren(PartialOutput):
    god_yin: LiurenGodYin | None = None
    seasonal_evidence: LiurenSeasonalEvidence | None = None
    transmission_progression: LiurenProgression | None = None
    branch_relations: LiurenBranchRelations | None = None
    day_placement_patterns: LiurenDayPlacements | None = None
    cross_harmony: LiurenCrossHarmony | None = None
    emptiness_evidence: LiurenEmptinessEvidence | None = None
    transmission_relations: LiurenTransmissionRelations | None = None
    engine: str | None = None
    board_order: str | None = None
    board_style: str | None = None
    board_style_detail: str | None = None
    guiren_system: str | None = None
    kongwang: str | None = None
    meta: LiurenMeta | None = AUDIT_FACT
    month_general: BranchName | None = None
    guiren_start_branch: str | None = None
    guiren_earth_branch: str | None = None
    patterns: list[LiurenPattern] | None = None
    four_lessons: list[LiurenLesson] | None = None
    three_transmissions: LiurenTransmissions | None = None
    twelve_board: list[LiurenBoardRow] | None = None
    month_building_element: str | None = None
    life_stages: LiurenLifeStages | None = None
    auxiliary_stars: LiurenAuxiliaryStars | None = None
    xun_head: str | None = None
    guiren_order: str | None = None
    ruleset: RenRuleset | None = None
    classification: LiurenClassification | None = None
    calendar_policy: RenCalendarPolicy | None = None
    birth_year_derivation: dict[str, OpenJsonValue] | None = None

    @model_validator(mode="after")
    def _validate_board(self, info: ValidationInfo) -> Liuren:
        align_god_yin(self)
        if not (info.context and info.context.get("full_result")):
            validate_selection(_dump(self))
        for fn in (
            align_seasonal,
            align_branch_relations,
            align_day_placements,
            align_cross_harmony,
            align_progression,
        ):
            fn(self)
        ev = self.emptiness_evidence
        if ev is not None and ev.rows is not None:
            by_e = {r.earth_branch: r for r in ev.rows}
            by_s = {r.sky_branch: r for r in ev.rows}
            for row in self.twelve_board or []:
                if row.earth_branch is not None and row.sky_branch is not None:
                    _req(
                        row.earth_branch in by_e
                        and by_e[row.earth_branch].sky_branch == row.sky_branch,
                        "六壬空亡依据与同时返回的天地盘不一致",
                    )
            if self.three_transmissions is not None:
                for p in _TRANS_POS:
                    item = getattr(self.three_transmissions, p)
                    if item is None or item.branch is None:
                        continue
                    _req(item.branch in by_s, "六壬空亡依据中的三传支位无效")
                    er = by_s[item.branch]
                    for k, exp in (
                        ("earth_branch", er.earth_branch),
                        ("xun_kong", er.sky_xun_kong),
                        ("seated_kong", er.earth_xun_kong),
                    ):
                        _eq(getattr(item, k), exp, "六壬空亡依据与同时返回的三传不一致")
        if (
            self.transmission_relations is not None
            and self.seasonal_evidence is not None
        ):
            month = self.seasonal_evidence.month_branch
            for tr in self.transmission_relations.trines or []:
                if (
                    month
                    and tr.nominal_element
                    and tr.nominal_seasonal_evidence
                    and tr.nominal_seasonal_evidence.model_fields_set
                ):
                    _cmp_rel(
                        _dump(tr.nominal_seasonal_evidence),
                        nominal_seasonal_evidence(month, tr.nominal_element),
                    )
        if (
            self.transmission_relations is not None
            and self.four_lessons is not None
            and self.three_transmissions is not None
        ):
            day = self.transmission_relations.day_ganzhi
            if day is not None and all(
                ls.index is not None and ls.upper_branch is not None
                for ls in self.four_lessons
            ):
                td = _dump(self.three_transmissions)
                if all(
                    isinstance((tp := td.get(p)), dict)
                    and all(k in tp for k in ("branch", "god", "earth_branch"))
                    for p in _TRANS_POS
                ):
                    _cmp_rel(
                        _dump(self.transmission_relations),
                        transmission_relations(
                            day_ganzhi=day,
                            lessons=[_dump(ls) for ls in self.four_lessons],
                            transmissions=td,
                            month_branch=(
                                self.seasonal_evidence.month_branch
                                if self.seasonal_evidence
                                else None
                            ),
                        ),
                    )
        return self


class LiurenRunyearTimelineEntry(_YearFateFields):
    lunar_year: int | None = None
    age: int | None = None
    start_date: str | None = None
    end_date: str | None = None
    ganzhi: str | None = None


class LiurenRunyearCandidate(PartialOutput):
    birth_effective_year: int | None = None
    age: int | None = None
    ganzhi: str | None = None
    year_fate: LiurenYearFate | None = None
    annual_timeline: list[LiurenRunyearTimelineEntry] | None = None


class Runyear(PartialOutput):
    age: int | None = None
    engine: str | None = None
    ganzhi: str | None = None
    gender: str | None = None
    age_basis: str | None = None
    rule_id: str | None = None
    source_url: str | None = None
    source_section: str | None = None
    birth_lunar_year: int | None = None
    birth_civil_clock: RenCivilClockResolution | None = None
    year_fate: LiurenYearFate | None = None
    annual_timeline: list[LiurenRunyearTimelineEntry] | None = None
    age_calendar: RenRunyearAgeCalendar | None = None
    birth_year_boundary_uncertain: bool | None = None
    birth_year_candidates: list[dict[str, OpenJsonValue]] | list[int] | None = None
    status: str | None = None
    reason: str | None = None
    candidates: list[LiurenRunyearCandidate] | None = None
