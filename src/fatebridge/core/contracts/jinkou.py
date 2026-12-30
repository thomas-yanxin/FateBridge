"""Output contracts and validators for Jin Kou Jue."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from itertools import combinations
from typing import Annotated, Literal, get_args

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationInfo,
    field_validator,
    model_validator,
)

from fatebridge.core.contracts._sanshi_validation import (
    Branch,
)
from fatebridge.core.contracts._sanshi_validation import as_mapping as _as_dict
from fatebridge.core.contracts._sanshi_validation import (
    assert_false_flags,
    coerce_bool_or_false,
    compare_trees,
    get_nested,
    valid_ganzhi,
)
from fatebridge.core.contracts.base import FULL_FACT, PRESENT_FACT, PartialOutput
from fatebridge.core.contracts.common import BranchName
from fatebridge.core.contracts.liuren import (
    RenCalendarPolicy,
    RenDiurnalEvidence,
    RenRuleset,
)
from fatebridge.core.metaphysics.jinkou.board import (
    STEM_PAIRS,
    _jinkou_pick_use_position,
    build_jinkou_qi,
    internal_strength,
    seasonal_power,
    seasonal_power_basis,
)
from fatebridge.core.metaphysics.jinkou.patterns import (
    CALENDAR_CONTEXTS,
    JINKOU_POSITION_TO_KEY,
    JINKOU_STAR_POSITION_TO_KEY,
    JUE_CONTEXTS,
)
from fatebridge.core.metaphysics.jinkou.patterns import (
    MONTH_STAR_TARGETS as MONTH_TARGETS,
)
from fatebridge.core.metaphysics.jinkou.patterns import MONTHS_ORDER as MONTHS
from fatebridge.core.metaphysics.jinkou.patterns import SI_BAI, SI_JUE, TIANSHE_TARGETS
from fatebridge.core.metaphysics.jinkou.patterns import (
    WRITTEN_BREAK_PAIRS as WRITTEN_PAIRS,
)
from fatebridge.core.metaphysics.jinkou.patterns import (
    branch_breaks,
    branch_stars,
    definition_evidence,
    natal_absolute,
    pattern_identity,
    pattern_metadata,
    patterns_from_symbols,
    structural_relations,
    use_evidence,
    wuzidun_stem,
)
from fatebridge.core.metaphysics.jinkou.year_fate import (
    confirmed_natal_branch,
    natal_course_metadata,
    ordinal_year_fate,
)
from fatebridge.core.metaphysics.liuren.stars import HEAVEN_DE, MONTH_DE
from fatebridge.utils.data import (
    BRANCH_COMBINATIONS,
    BRANCH_CONFLICTS,
    EARTHLY_BRANCHES,
    ELEMENT_CONTROLS,
    ELEMENT_GENERATES,
    HEAVENLY_STEMS,
    SEXAGENARY_INDEX,
    STEM_ELEMENTS,
    branch_element_text,
    stem_element_text,
    xun_head_for_ganzhi,
)

POSITIONS = ("人元", "贵神", "将神", "地分")
STAR_POSITIONS = ("贵神", "将神", "地分")
BREAK_CONTEXTS = (("god_general", 1, 2), ("god_ground", 1, 3), ("general_ground", 2, 3))
TEXT_FIELDS = frozenset({"basis", "scope", "note", "source_section"})
MONTH_DEPENDENTS = ("month_offset", "month_qi_label", "month_qi_status")
QI_SECTION = "卷上·四绝/四败/岁君建破"
EXPECTED_EVIDENCE_KEYS = frozenset({"internal_strength", "use_evidence", "qi_evidence"})
ROW_FIELDS = (
    "label",
    "content",
    "element",
    "polarity",
    "seasonal_power",
    "internal_power",
    "xun_kong",
    "si_da_kong",
    "month_break",
    "is_use",
)
_STEM_COMBINE_MAP = {frozenset(p): (list(p), el) for p, el in STEM_PAIRS}
_NATAL_SOURCES = (
    "explicit_natal_branch",
    "explicit_birth_year_ganzhi",
    "derived_from_birth_date",
    "missing",
)
_SHARED_OV_KEYS = ("month_general", "is_diurnal", "diurnal_basis", "diurnal_evidence")
_UNRESOLVED_IDS = ["P52", "P53", "P56", "P57", "P58", "P59"]
_P64_PATTERN = r"^P(?:0[1-9]|[1-5][0-9]|6[0-4])$"
_STARS = {
    "tianxi": ("天喜", "month_building", 118),
    "tianma": ("天马", "month_building", 119),
    "yima": ("驿马", "month_building", 119),
    "sangche": ("丧车", "month_building", 120),
    "sangmen": ("丧门", "year_branch", 120),
    "diaoke": ("吊客", "year_branch", 120),
    "tianshe": ("天赦", "season_and_day", 118),
    "youdu": ("游都", "day_stem", 120),
    "ludu": ("鲁都", "day_stem", 120),
    "jiesha": ("劫煞", "day_branch", 120),
    "zaisha": ("灾煞", "day_branch", 120),
    "tiande": ("天德", "month_building", 120),
    "yuede": ("月德", "month_building", 120),
    "huagai": ("华盖", "day_branch", 120),
    "taohua": ("桃花", "day_branch", 120),
    "wugui": ("五鬼", "month_building", 120),
    "feifu": ("飞符", "year_branch", 120),
}
JINKOU_STAR_NAMES = {k: v[0] for k, v in _STARS.items()}
JINKOU_STAR_IDS = tuple(JINKOU_STAR_NAMES)

UnadjudicatedBool = Annotated[StrictBool | None, BeforeValidator(coerce_bool_or_false)]
UnadjudicatedAnyBool = Annotated[bool | None, BeforeValidator(coerce_bool_or_false)]
Stem = Literal["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
Phase = Literal["木", "火", "土", "金", "水"]
Position = Literal["人元", "贵神", "将神", "地分"]
PositionKey = Literal["human", "god", "general", "ground"]
StarPosition = Literal["贵神", "将神", "地分"]
StarPositionKey = Literal["god", "general", "ground"]
PatternId = Literal["P52", "P53", "P56", "P57", "P58", "P59"]
NatalSource = Literal[
    "explicit_natal_branch",
    "explicit_birth_year_ganzhi",
    "derived_from_birth_date",
    "missing",
]
StarId = Literal[
    "tianxi",
    "tianma",
    "yima",
    "sangche",
    "sangmen",
    "diaoke",
    "tianshe",
    "youdu",
    "ludu",
    "jiesha",
    "zaisha",
    "tiande",
    "yuede",
    "huagai",
    "taohua",
    "wugui",
    "feifu",
]
StarCat = Literal[
    "month_building", "year_branch", "season_and_day", "day_stem", "day_branch"
]
InteractionRuleId = Literal[
    "outer_battle",
    "inner_battle",
    "heju",
    "top_down_generation",
    "bottom_up_generation",
    "top_down_control",
    "bottom_up_control",
    "lower_pair_controls_god",
    "upper_pair_controls_general",
    "zheng_bi",
    "jin_bi",
    "yuan_bi",
    "ci_bi",
    "he_bi",
]
INTERACTION_RULE_IDS = frozenset(get_args(InteractionRuleId))
StemRelation = Literal[
    "神干生将干", "将干生神干", "神干克将干", "将干克神干", "两干比和"
]
StemRuleId = Literal[
    "god_generates_general",
    "general_generates_god",
    "god_controls_general",
    "general_controls_god",
]
PatternOp = Literal[
    "control",
    "generate",
    "same",
    "equal_branch",
    "clash",
    "combine",
    "stem_combine",
    "trine",
    "trine_controls",
    "three_wonders",
    "same_branches",
    "house",
    "robbery_absent",
    "step",
    "branch_set",
    "branch",
    "phase",
    "xun_kong",
    "si_da_kong",
]
PatternStatus = Literal[
    "matched", "not_matched", "unresolved_definition", "input_unavailable"
]
DingRouteId = Literal[
    "intrinsic_god", "daily_god", "daily_general", "human_redun_at_ground"
]

_KEY_SELECTORS = {
    "rel": lambda p, e: (
        None
        if not p.endswith(".checks") or not e or not isinstance(e[0], Mapping)
        else (
            ("left_position", "right_position")
            if "left_position" in e[0]
            else (
                ("rule_id", "position")
                if "rule_id" in e[0]
                else (
                    ("position",)
                    if p.endswith(".si_bai.checks") and "position" in e[0]
                    else None
                )
            )
        )
    ),
    "pat": lambda _p, e: (
        ("id",)
        if e and all(isinstance(r, Mapping) and isinstance(r.get("id"), str) for r in e)
        else None
    ),
}


def _dump(m: BaseModel) -> dict[str, object]:
    return m.model_dump(exclude_unset=True)


def _req(cond: object, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def _eq(a: object, b: object, msg: str) -> None:
    if a is not None and b is not None and a != b:
        raise ValueError(msg)


def _elem(label: str, content: str) -> str:
    return (stem_element_text if label == "人元" else branch_element_text)(content)


def _cmp(
    a: object,
    e: object,
    msg: str,
    *,
    list_msg: str | None = None,
    miss_msg: str | None = None,
    extra_msg: str | None = None,
    complete: bool = False,
    strict: bool = True,
    reject_extra: bool = False,
    reject_suffix: tuple[str, ...] = (),
    skip: frozenset[str] = frozenset(),
    sel: str | None = None,
    key_msg: str | None = None,
    shape: bool = False,
    non_blank: bool = False,
    path: str = "",
) -> None:
    compare_trees(
        a,
        e,
        message=msg,
        list_message=list_msg,
        missing_message=miss_msg,
        extra_message=extra_msg,
        complete=complete,
        strict_types=strict,
        reject_extra_keys=reject_extra,
        reject_extra_at_suffix=reject_suffix,
        skip_keys=skip,
        keyed_list_selector=_KEY_SELECTORS.get(sel) if sel else None,
        keyed_list_message=key_msg,
        shape_only=shape,
        require_non_blank_strings=non_blank,
        path=path,
    )


def compare_present(actual: object, expected: object, path: str = "") -> None:
    """Preserve projections and free prose, reject incompatible computed facts."""
    _cmp(
        actual,
        expected,
        "金口诀旺衰、得气或用位条件与本次四位不一致",
        list_msg="金口诀旺衰或取用条件的完整队列不一致",
        extra_msg="课内旺衰不能添加不存在的位置",
        reject_suffix=("powers",),
        skip=TEXT_FIELDS,
        path=path,
    )


def compare_present_definition_facts(actual: object, expected: object) -> None:
    """Allow arbitrary projections; reject contradictory facts that are present."""
    _cmp(
        actual,
        expected,
        "课钤疑义依据与本课四位、日干或昼夜条件不一致",
        list_msg="课钤疑义依据的队列与本课不一致",
        strict=False,
    )


def compare_present_patterns(actual: object, expected: object) -> None:
    """Sparse views may omit fields; present statements must still be true."""
    _cmp(
        actual,
        expected,
        "课钤判定、条件或原典来源与本课四位及占日不一致",
        list_msg="课钤判定队列与本课四位不一致",
        sel="pat",
        key_msg="课钤判定ID与本课实际结构不一致",
    )


def _cb(a: object, e: object, *, complete: bool = False) -> None:
    _cmp(
        a,
        e,
        "破支事实与所选原文或本课本支不一致",
        miss_msg="完整破支事实缺少原文或同课依据",
        list_msg="破支事实须保留所列完整队列",
        complete=complete,
    )


def _cr(a: object, e: object, path: str = "", *, complete: bool = False) -> None:
    _cmp(
        a,
        e,
        "京本四绝、四败或岁日关系与同次原始依据不一致",
        miss_msg="完整京本结构关系缺少原始依据或判定",
        list_msg="京本结构关系须保留所选完整队列",
        sel="rel",
        key_msg="京本结构关系的角色／规则不可重复或替换",
        complete=complete,
        path=path,
    )


def _cq(a: object, e: object) -> None:
    _cmp(
        a,
        e,
        "月建日辰得气说明或事实与实际依据不一致",
        list_msg="月建日辰得气队列不一致",
    )


def _cn(a: object, b: object, *, reject_extra: bool = False) -> None:
    _cmp(
        a,
        b,
        "本命另课与本次占时、本命来源或课盘依据不一致",
        list_msg="本命另课须保留同次分析队列",
        reject_extra=reject_extra,
    )


class _Scoped(PartialOutput):
    scope: str | None = None


class _SourceScoped(_Scoped):
    source_url: str | None = None


class _SectionSource(_SourceScoped):
    ruleset_id: str | None = None
    source_section: str | None = None


class _TitleSource(_SourceScoped):
    source_title: str | None = None
    original_pdf_pages: list[int] | None = None
    complete_classical_conformance: UnadjudicatedBool = None


class _PatternIdBase(PartialOutput):
    id: str | None = Field(default=None, pattern=_P64_PATTERN)
    name: str | None = None


class _CourseMeta(_SourceScoped):
    status: Literal["missing_inputs", "calculated"] | None = None
    birth_year_ganzhi: str | None = None
    natal_branch: str | None = None
    natal_branch_source: NatalSource | None = None
    missing_inputs: list[str] | None = None
    course_ground_is_observed: Literal[False] | None = None
    birth_year_calendar_boundary_verified: Literal[False] | None = None
    source_section: str | None = None
    original_pdf_pages: list[int] | None = None
    course: JinkouCourse | None = None


class BreakPairWitness(PartialOutput):
    id: str | None = None
    title: str | None = None
    source_url: str | None = None
    source_bytes: StrictInt | None = None
    source_pdf_pages: StrictInt | None = None
    reviewed_pdf_pages: list[StrictInt] | None = None
    phrase_pdf_page: StrictInt | None = None
    literal_break_sequence: str | None = None
    extra_phrase_present: StrictBool | None = None
    reading_status: (
        Literal["literal_phrase_readable", "unresolved_dense_handwriting"] | None
    ) = None
    enumerated_pair_count: None = None
    note: str | None = None

    @model_validator(mode="after")
    def readable_phrase_is_not_an_effect_claim(self) -> BreakPairWitness:
        seq, flag = self.literal_break_sequence, self.extra_phrase_present
        if seq is not None and flag is not None:
            _req(flag is ("寅破巳" in seq), "字句旁证须符合实际转写，不增写第二个寅")
        if "literal_break_sequence" in self.model_fields_set and seq is None:
            _req(flag is None, "未读清的见证不能改成支持或否定")
        return self


class BreakPairWitnessEvidence(_Scoped):
    method_id: Literal["jinkou_break_pair_textual_witnesses_v1"] | None = None
    reader_count: StrictInt | None = None
    blinded: StrictBool | None = None
    independent_expert_review: StrictBool | None = None
    independent_transmission_established: StrictBool | None = None
    witnesses: list[BreakPairWitness] | None = None
    extra_phrase_corroborated: StrictBool | None = None
    readable_corroboration_count: StrictInt | None = None
    unresolved_witness_count: StrictInt | None = None
    author_intent: None = None
    effective_break: None = None
    effect_direction: None = None
    whole_book_conformance: StrictBool | None = None
    new_independent_real_events: StrictInt | None = None

    @model_validator(mode="after")
    def no_false_source_certification(self) -> BreakPairWitnessEvidence:
        assert_false_flags(
            self,
            (
                "blinded",
                "independent_expert_review",
                "independent_transmission_established",
                "whole_book_conformance",
            ),
            message="本次目读未建立盲验、独立专家、传承独立或全书符合",
        )
        ws = self.witnesses
        if ws is not None and all(
            "extra_phrase_present" in w.model_fields_set for w in ws
        ):
            _eq(
                self.readable_corroboration_count,
                sum(w.extra_phrase_present is True for w in ws),
                "可读旁证计数不一致",
            )
            _eq(
                self.unresolved_witness_count,
                sum(w.extra_phrase_present is None for w in ws),
                "未读清见证不能从分母删除",
            )
        return self


class JinkouBreakPair(PartialOutput):
    id: Literal["god_general", "god_ground", "general_ground"] | None = None
    left_position: str | None = None
    right_position: str | None = None
    left_branch: Branch | None = None
    right_branch: Branch | None = None
    source_pair_present: StrictBool | None = None
    source_written_pair: list[Branch] | None = None
    source_order: Literal["left_then_right", "right_then_left"] | None = None
    effective_break: None = None
    effect_direction: None = None

    @field_validator("source_written_pair")
    @classmethod
    def _pair_len(cls, v: list[Branch] | None) -> list[Branch] | None:
        _req(v is None or len(v) in (0, 2), "破支原典配对须为空列表或两支")
        return v

    @model_validator(mode="after")
    def present_facts_agree(self) -> JinkouBreakPair:
        val = _dump(self)
        if self.id is not None:
            _, i, j = next(c for c in BREAK_CONTEXTS if c[0] == self.id)
            _cb(val, {"left_position": POSITIONS[i], "right_position": POSITIONS[j]})
        if self.left_branch is not None and self.right_branch is not None:
            m = (
                f"{self.left_branch}{self.right_branch}" in WRITTEN_PAIRS
                or f"{self.right_branch}{self.left_branch}" in WRITTEN_PAIRS
            )
            _cb(
                val,
                {
                    "left_branch": self.left_branch,
                    "right_branch": self.right_branch,
                    "source_pair_present": m,
                },
            )
        elif any(k in val and val[k] is None for k in ("left_branch", "right_branch")):
            _req(self.source_pair_present is None, "明确未知的本支不能判定破支配对")
        return self


class JinkouBranchBreaks(_SourceScoped):
    ruleset_id: Literal["jinkou_jingben_printed_break_pairs_v1"] | None = None
    source_title: str | None = None
    original_pdf_page: StrictInt | None = None
    written_pairs: list[list[Branch]] | None = None
    transcription_url: str | None = None
    transcription_written_pairs: list[list[Branch]] | None = None
    scan_extra_pairs: list[list[Branch]] | None = None
    extra_pair_author_intent: None = None
    witness_evidence: BreakPairWitnessEvidence | None = None
    membership_policy: str | None = None
    rows: list[JinkouBreakPair] | None = Field(default=None, min_length=3, max_length=3)
    effect_direction: None = None
    effective_break: None = None
    complete_classical_conformance: StrictBool | None = None

    @model_validator(mode="after")
    def same_source_and_queue(self) -> JinkouBranchBreaks:
        val = _dump(self)
        _cb(val, {"ruleset_id": "jinkou_jingben_printed_break_pairs_v1"})
        if self.rows is not None:
            _cb(
                val["rows"],
                [
                    {
                        "id": c,
                        "left_position": POSITIONS[i],
                        "right_position": POSITIONS[j],
                    }
                    for c, i, j in BREAK_CONTEXTS
                ],
            )
        return self


def align_branch_breaks(value: object, *, complete: bool = False) -> None:
    board = _as_dict(value)
    rows = board.get("rows")
    by_role = (
        {r.get("label"): r.get("content") for r in rows if isinstance(r, dict)}
        if isinstance(rows, list)
        else {}
    )
    bs = [by_role.get(p) for p in STAR_POSITIONS]
    exp = (
        branch_breaks(str(bs[0]), str(bs[1]), str(bs[2]))
        if all(isinstance(b, str) for b in bs)
        else None
    )
    block = board.get("branch_breaks")
    if complete:
        _req(exp is not None and block is not None, "完整金口诀须保留三组破支事实")
        _cb(block, exp, complete=True)
    elif exp is not None and block is not None:
        _cb(block, exp)


class JinkouBranchStarCheck(PartialOutput):
    id: Annotated[StarId | None, FULL_FACT] = None
    name: Annotated[str | None, FULL_FACT] = None
    category: Annotated[StarCat | None, FULL_FACT] = None
    target_kind: Annotated[Literal["branch", "day_ganzhi"] | None, FULL_FACT] = None
    target: Annotated[str | None, FULL_FACT] = None
    matched_positions: Annotated[list[StarPosition] | None, FULL_FACT] = None
    matched_day: Annotated[StrictBool | None, PRESENT_FACT] = None
    original_pdf_page: Literal[118, 119, 120] | None = None

    @model_validator(mode="after")
    def whole_item(self) -> JinkouBranchStarCheck:
        if (
            None
            in (
                self.id,
                self.name,
                self.category,
                self.target_kind,
                self.target,
                self.matched_positions,
            )
            or "matched_day" not in self.model_fields_set
        ):
            return self
        sid, tgt, pos = str(self.id), str(self.target), self.matched_positions or []
        day = sid == "tianshe"
        _req(
            self.target_kind == ("day_ganzhi" if day else "branch")
            and (
                (not pos and type(self.matched_day) is bool)
                if day
                else self.matched_day is None
            )
            and pos == [p for p in STAR_POSITIONS if p in pos],
            "京本神煞条目的目标、匹配范围或位置重复不一致",
        )
        name, cat, page = _STARS[sid]
        _req(
            self.name == name
            and self.category == cat
            and self.original_pdf_page in (None, page),
            "京本神煞条目的名称、来源页或锚点类别不一致",
        )
        _req(
            (
                tgt in SEXAGENARY_INDEX
                if day
                else (len(tgt) == 1 and tgt in EARTHLY_BRANCHES)
            ),
            "京本神煞目标需要有效支或完整日干支",
        )
        allowed = (
            TIANSHE_TARGETS
            if day
            else (
                MONTH_TARGETS[sid]
                if sid in MONTH_TARGETS
                else (
                    {v[-1] for v in HEAVEN_DE.values()}
                    if sid == "tiande"
                    else (
                        {v[-1] for v in MONTH_DE.values()}
                        if sid == "yuede"
                        else EARTHLY_BRANCHES
                    )
                )
            )
        )
        _req(tgt in allowed, "京本所选条目不存在该目标")
        return self


class JinkouBranchStars(_Scoped):
    ruleset_id: Literal["jinkou_jingben_branch_stars_v1"] | None = None
    original_pdf_pages: list[int] | None = None
    year_branch: Branch | None = None
    month_building_branch: Branch | None = None
    day_ganzhi: str | None = None
    nominal_month: int | None = None
    season_partition: Literal["春", "夏", "秋", "冬"] | None = None
    month_profile: Literal["declared_term_month_ordinal_v1"] | None = None
    input_branches: dict[StarPositionKey, Branch] | None = None
    checks: list[JinkouBranchStarCheck] | None = None
    yima_anchor: Literal["month_building_branch"] | None = None
    comprehensive_effect: None = None
    complete_classical_conformance: UnadjudicatedBool = None

    @model_validator(mode="after")
    def compatible_facts(self) -> JinkouBranchStars:
        if self.day_ganzhi is not None:
            _req(self.day_ganzhi in SEXAGENARY_INDEX, "神煞日序须为有效六十甲子")
        if self.month_building_branch is not None:
            i = MONTHS.index(self.month_building_branch)
            _eq(self.nominal_month, i + 1, "神煞名义月序须对应实际月建")
            _eq(
                self.season_partition,
                "春夏秋冬"[i // 3],
                "本节四季按三个月序分组，不借用土旺月五态分组",
            )
        if self.checks is not None and all(c.id is not None for c in self.checks):
            _req(
                [c.id for c in self.checks] == list(JINKOU_STAR_IDS),
                "京本神煞条目须完整有序",
            )
            rev = {v: k for k, v in JINKOU_STAR_POSITION_TO_KEY.items()}
            for c in self.checks:
                if (
                    c.target_kind == "branch"
                    and c.matched_positions is not None
                    and self.input_branches
                ):
                    _req(
                        all(
                            (rev[p] in c.matched_positions) == (b == c.target)
                            for p, b in self.input_branches.items()
                        ),
                        "神煞匹配位置与实际本支不一致",
                    )
                if c.target_kind == "day_ganzhi" and self.day_ganzhi is not None:
                    _req(
                        c.matched_day == (self.day_ganzhi == c.target),
                        "天赦须与实际占日完整干支核对",
                    )
        inps = self.input_branches
        if (
            self.year_branch is not None
            and self.month_building_branch is not None
            and self.day_ganzhi is not None
            and inps is not None
            and set(inps) == set(JINKOU_STAR_POSITION_TO_KEY.values())
        ):
            compare_present(
                _dump(self),
                branch_stars(
                    year_branch=self.year_branch,
                    month_branch=self.month_building_branch,
                    day_ganzhi=self.day_ganzhi,
                    input_branches={k: v for k, v in inps.items()},
                ),
            )
        return self


def align_branch_stars(board: Mapping[str, object]) -> None:
    val, rows = board.get("branch_stars"), board.get("rows")
    if not isinstance(val, dict) or not isinstance(rows, list):
        return
    raw_inputs = val.get("input_branches")
    inputs = raw_inputs if isinstance(raw_inputs, dict) else {}
    for row in rows:
        if (
            isinstance(row, dict)
            and isinstance(row.get("label"), str)
            and "content" in row
        ):
            pk = JINKOU_STAR_POSITION_TO_KEY.get(row["label"])
            if pk in inputs:
                _req(
                    inputs[pk] == row["content"],
                    "京本神煞须使用同课贵神、将神、地分本支",
                )


def require_complete_branch_stars(board: Mapping[str, object]) -> None:
    val = board.get("branch_stars")
    _req(isinstance(val, dict), "完整金口诀须保留京本神煞定位依据")
    JinkouBranchStars.model_validate(val)
    try:
        v = val if isinstance(val, dict) else {}
        exp = branch_stars(
            year_branch=v["year_branch"],
            month_branch=v["month_building_branch"],
            day_ganzhi=v["day_ganzhi"],
            input_branches=v["input_branches"],
        )
    except KeyError as exc:
        raise ValueError("完整京本神煞定位缺少同次输入") from exc
    _req(val == exp, "完整京本神煞定位须保留全部计算事实")
    align_branch_stars(board)


class JinkouPositionPair(PartialOutput):
    upper_position: Annotated[Position | None, FULL_FACT] = None
    lower_position: Annotated[Position | None, FULL_FACT] = None
    upper_element: Annotated[Phase | None, FULL_FACT] = None
    lower_element: Annotated[Phase | None, FULL_FACT] = None
    adjacent: Annotated[StrictBool | None, FULL_FACT] = None
    relation: Annotated[
        Literal["比和", "上生下", "下生上", "上克下", "下克上"] | None, FULL_FACT
    ] = None


class JinkouInteractionCondition(PartialOutput):
    source_position: Annotated[Position | None, FULL_FACT] = None
    target_position: Annotated[Position | None, FULL_FACT] = None
    source_element: Annotated[Phase | None, FULL_FACT] = None
    target_element: Annotated[Phase | None, FULL_FACT] = None
    relation: Annotated[Literal["生", "克", "比和"] | None, FULL_FACT] = None
    matched: Annotated[StrictBool | None, FULL_FACT] = None


class JinkouInteractionRule(PartialOutput):
    id: Annotated[InteractionRuleId | None, FULL_FACT] = None
    name: Annotated[str | None, FULL_FACT] = None
    quantifier: Annotated[Literal["all", "any"] | None, FULL_FACT] = None
    matched: Annotated[StrictBool | None, FULL_FACT] = None
    condition_checks: list[JinkouInteractionCondition] | None = None
    original_pdf_pages: list[int] | None = None

    @model_validator(mode="after")
    def matches_its_conditions(self) -> JinkouInteractionRule:
        if None not in (self.condition_checks, self.quantifier, self.matched):
            vals = [c.matched for c in self.condition_checks or []]
            if all(v is not None for v in vals):
                _req(
                    self.matched
                    == (any(vals) if self.quantifier == "any" else all(vals)),
                    "四位结构判断与所列条件不一致",
                )
        return self


class JinkouPositionInteractions(_TitleSource):
    ruleset_id: Literal["jinkou_jingben_position_interactions_v1"] | None = None
    position_order: list[Position] | None = None
    pairs: list[JinkouPositionPair] | None = Field(
        default=None, min_length=6, max_length=6
    )
    source_rule_count: Literal[14] | None = None
    rule_evaluations: list[JinkouInteractionRule] | None = Field(
        default=None, min_length=14, max_length=14
    )
    matched_rule_ids: list[InteractionRuleId] | None = None
    has_any_control: StrictBool | None = None

    @field_validator("position_order")
    @classmethod
    def _order(cls, v: list[Position] | None) -> list[Position] | None:
        _req(v is None or v == list(POSITIONS), "四位上下次序不得颠倒")
        return v

    @field_validator("pairs")
    @classmethod
    def _pairs(
        cls, v: list[JinkouPositionPair] | None
    ) -> list[JinkouPositionPair] | None:
        if v is not None and all(
            None not in (p.upper_position, p.lower_position) for p in v
        ):
            _req(
                {(p.upper_position, p.lower_position) for p in v}
                == set(combinations(POSITIONS, 2)),
                "四位关系须列全六对不同位置",
            )
            order = list(POSITIONS)
            _req(
                all(
                    p.adjacent is None
                    or p.adjacent
                    == (
                        order.index(str(p.lower_position))
                        - order.index(str(p.upper_position))
                        == 1
                    )
                    for p in v
                ),
                "相邻与隔位标识须符合四位次序",
            )
        return v

    @field_validator("rule_evaluations")
    @classmethod
    def _rules(
        cls, v: list[JinkouInteractionRule] | None
    ) -> list[JinkouInteractionRule] | None:
        if v is not None and all(r.id is not None for r in v):
            _req(
                {r.id for r in v} == INTERACTION_RULE_IDS,
                "四位关系须保留十四条不同来源规则",
            )
        return v

    @model_validator(mode="after")
    def summary_matches_facts(self) -> JinkouPositionInteractions:
        if self.matched_rule_ids is not None:
            _req(
                len(self.matched_rule_ids) == len(set(self.matched_rule_ids)),
                "命中规则标识不得重复",
            )
            if self.rule_evaluations is not None:
                _req(
                    set(self.matched_rule_ids)
                    == {r.id for r in self.rule_evaluations if r.matched},
                    "命中清单与十四条逐项事实不一致",
                )
        if self.pairs is not None and self.has_any_control is not None:
            _req(
                self.has_any_control
                == any(p.relation in {"上克下", "下克上"} for p in self.pairs),
                "有克标识与六对生克事实不一致",
            )
        return self


class ChapterHeading(PartialOutput):
    occurrence_id: str | None = None
    pdf_page: int | None = Field(default=None, ge=1)
    side: Literal["R", "L"] | None = None
    raw_heading: str | None = None
    selected_definition: str | None = None
    selected_alias: str | None = None
    reading_note: str | None = None


class ChapterObservation(PartialOutput):
    id: str | None = None
    occurrences: list[str] | None = None
    observation: str | None = None


class JinkouChapterInventory(_Scoped):
    inventory_id: Literal["waseda_jinkou_chapter_v1"] | None = None
    source_pdf_pages: int | None = Field(default=None, ge=1)
    reviewed_pdf_pages: list[int] | None = None
    chapter_heading: str | None = None
    chapter_start_pdf_page: int | None = Field(default=None, ge=1)
    chapter_end_pdf_page: int | None = Field(default=None, ge=1)
    observed_heading_occurrences: int | None = Field(default=None, ge=0)
    unique_raw_headings: int | None = Field(default=None, ge=0)
    duplicate_raw_headings: list[str] | None = None
    headings: list[ChapterHeading] | None = None
    direct_observations: list[ChapterObservation] | None = None
    chapter_heading_inventory_complete: Literal[True] | None = None
    whole_volume_transcription_complete: Literal[False] | None = None
    all_definitions_transcribed: Literal[False] | None = None
    all_diagrams_transcribed: Literal[False] | None = None
    independent_transmission_established: Literal[False] | None = None
    chronological_priority_established: Literal[False] | None = None
    classical_predicates_adjudicated: Literal[0] | None = None
    full_classical_conformance: Literal[False] | None = None


class DefinitionWitness(PartialOutput):
    id: Literal["cnts_v2", "waseda_book6"] | None = None
    title: str | None = None
    catalog_id: str | None = None
    catalog_url: str | None = None
    scan_url: str | None = None
    chronology: str | None = None
    full_scan_url: str | None = None
    chapter_inventory: JinkouChapterInventory | None = None


class DefinitionReading(PartialOutput):
    witness_id: Literal["cnts_v2", "waseda_book6"] | None = None
    locator: str | None = None
    raw_heading: str | None = None
    raw_alias: str | None = None
    raw_definition: str | None = None
    literal_day_ganzhi: str | None = None
    literal_hour_branch: str | None = None
    literal_four_positions: list[str] | None = Field(
        default=None, min_length=4, max_length=4
    )


class UnresolvedDefinition(PartialOutput):
    pattern_id: PatternId | None = None
    name: str | None = None
    witness_readings: list[DefinitionReading] | None = Field(
        default=None, min_length=2, max_length=2
    )
    status: Literal["unresolved"] | None = None
    adjudicated_match: None = None
    unresolved_reason: str | None = None


class GenerationHypothesis(PartialOutput):
    pattern_id: Literal["P52", "P53"] | None = None
    hypothesis_id: Literal["outer_inner", "adjacent_pairs", "conjunction"] | None = None
    condition_checks: list[JinkouInteractionCondition] | None = None
    all_conditions_met: StrictBool | None = None
    adjudicated_predicate: None = None

    @model_validator(mode="after")
    def conjunction_matches_checks(self) -> GenerationHypothesis:
        if self.condition_checks is not None and self.all_conditions_met is not None:
            flags = [c.matched for c in self.condition_checks]
            if all(f is not None for f in flags):
                _req(
                    self.all_conditions_met == all(flags),
                    "隔生候选的合取值与所列条件不一致",
                )
        return self


class DayNightCandidate(PartialOutput):
    mode: Literal["day", "night"] | None = None
    assumed_is_diurnal: StrictBool | None = None
    selected_under_current_policy: StrictBool | None = None
    start_branch: str | None = None
    ground_branch: str | None = None
    god_name: str | None = None
    intrinsic_ganzhi: str | None = None
    ground_clockwise_steps: int | None = Field(default=None, ge=0, le=11)
    ground_counterclockwise_steps: int | None = Field(default=None, ge=0, le=11)


class DingRoute(PartialOutput):
    route_id: DingRouteId | None = None
    anchor_stem: str | None = None
    target_branch: str | None = None
    stem: str | None = None
    element: str | None = None
    is_ding: StrictBool | None = None
    controls_human: StrictBool | None = None
    controls_ground: StrictBool | None = None
    identified_by_original_clause: None = None


class JinkouDefinitionEvidence(_Scoped):
    ruleset_id: (
        Literal[
            "jinkou_definition_evidence_v2", "jinkou_unresolved_definition_evidence_v1"
        ]
        | None
    ) = None
    day_stem: str | None = None
    hour_branch: str | None = None
    selected_is_diurnal: StrictBool | None = None
    witnesses: list[DefinitionWitness] | None = None
    entries: list[UnresolvedDefinition] | None = None
    cross_generation_hypotheses: list[GenerationHypothesis] | None = None
    day_night_candidates: list[DayNightCandidate] | None = Field(
        default=None, min_length=2, max_length=2
    )
    ground_equals_day_start: StrictBool | None = None
    ground_equals_night_start: StrictBool | None = None
    ground_equals_other_start: StrictBool | None = None
    ding_routes: list[DingRoute] | None = Field(
        default=None, min_length=4, max_length=4
    )
    observed_twilight_transition: None = None
    front_back_predicate: None = None
    complete_classical_conformance: StrictBool | None = None

    @field_validator("entries")
    @classmethod
    def _inv(
        cls, v: list[UnresolvedDefinition] | None
    ) -> list[UnresolvedDefinition] | None:
        _req(
            v is None or [e.pattern_id for e in v] == _UNRESOLVED_IDS,
            "六条疑义课式不得遗漏、重排或重复",
        )
        return v


class JinkouNatalAbsolute(_Scoped):
    left_position: Literal["将神"] | None = None
    right_position: Literal["命支"] | None = None
    left_branch: Branch | None = None
    right_branch: Branch | None = None
    classification: Literal["大绝"] | None = None
    matched: bool | None = None
    element: Literal["木", "火", "金", "水"] | None = None
    status: Literal["computed", "missing_birth_branch"] | None = None
    input_source: (
        Literal[
            "explicit_natal_branch",
            "explicit_birth_year_ganzhi",
            "derived_from_birth_date",
            "not_provided",
        ]
        | None
    ) = None
    original_pdf_page: Literal[109] | None = None
    basis: str | None = None

    @model_validator(mode="after")
    def declared_natal_branch_controls_knownness(self) -> JinkouNatalAbsolute:
        if "right_branch" not in self.model_fields_set:
            return self
        provided = self.right_branch is not None
        allowed = set(_NATAL_SOURCES[:3]) if provided else {"not_provided"}
        if "input_source" in self.model_fields_set:
            _req(self.input_source in allowed, "本命年支的明确来源与已知状态不一致")
        src = self.input_source or (
            "explicit_natal_branch" if provided else "not_provided"
        )
        known: dict[str, object] = {
            "status": "computed" if provided else "missing_birth_branch",
            "input_source": src,
            **({} if provided else {"matched": None, "element": None}),
        }
        if self.left_branch is not None:
            known.update(
                natal_absolute(self.left_branch, self.right_branch, input_source=src)
            )
        actual = _dump(self)
        _req(
            all(actual[k] == v for k, v in known.items() if k in actual),
            "将命大绝与本命支、京本配对或未知状态不一致",
        )
        return self


def offset_qi_facts(offset: int) -> dict[str, object]:
    label = {0: "建旺", 1: "进气相", 2: "进气相", 6: "月破", 11: "退气"}.get(offset)
    return {
        "month_offset": offset,
        "month_qi_label": label,
        "month_qi_status": "matched_excerpt" if label else "not_classified_by_excerpt",
    }


def month_qi_facts(month: str, general: str) -> dict[str, object]:
    return {
        "month_building_branch": month,
        "jiangshen_branch": general,
        **offset_qi_facts(
            (EARTHLY_BRANCHES.index(general) - EARTHLY_BRANCHES.index(month)) % 12
        ),
    }


def day_qi_facts(day: str, general: str) -> dict[str, object]:
    de, ge = branch_element_text(day), branch_element_text(general)
    return {
        "day_branch": day,
        "day_element": de,
        "jiangshen_element": ge,
        "day_generates_general": ELEMENT_GENERATES[de] == ge,
    }


def qi_basis(month: str, general: str, day: str) -> str:
    m, d = month_qi_facts(month, general), day_qi_facts(day, general)
    return f"月建{month}、将神{general}相距{m['month_offset']}支（{m['month_qi_label'] or '平'}）；日支{day}({d['day_element']}){'生' if d['day_generates_general'] else '未生'}将神({d['jiangshen_element']})。"


def validate_qi_fields(value: Mapping[str, object]) -> None:
    _cq(value, {"ruleset_id": "jinkou_yuejian_richen_excerpt_v1"})
    month, general, day = (
        value.get("month_building_branch"),
        value.get("jiangshen_branch"),
        value.get("day_branch"),
    )
    for k, deps in (
        ("month_building_branch", MONTH_DEPENDENTS),
        (
            "jiangshen_branch",
            (*MONTH_DEPENDENTS, "jiangshen_element", "day_generates_general"),
        ),
        ("day_branch", ("day_element", "day_generates_general")),
    ):
        _req(
            not (
                k in value
                and value[k] is None
                and any(value.get(d) is not None for d in deps)
            ),
            "明确未知的得气依据不能产生已知结论",
        )
    off = value.get("month_offset")
    if isinstance(off, int) and not isinstance(off, bool):
        _cq(value, offset_qi_facts(off))
    if isinstance(month, str) and isinstance(general, str):
        _cq(value, month_qi_facts(month, general))
    for k, br in (("day_element", day), ("jiangshen_element", general)):
        if isinstance(br, str) and k in value:
            _cq(value[k], branch_element_text(br))
    if isinstance(day, str) and isinstance(general, str):
        _cq(value, day_qi_facts(day, general))
    elif isinstance(value.get("day_element"), str) and isinstance(
        value.get("jiangshen_element"), str
    ):
        _cq(
            value,
            {
                "day_generates_general": ELEMENT_GENERATES[str(value["day_element"])]
                == value["jiangshen_element"]
            },
        )
    if (
        isinstance(month, str)
        and isinstance(general, str)
        and isinstance(day, str)
        and "basis" in value
    ):
        _cq(value["basis"], qi_basis(month, general, day))


def month_building_check(position: str, branch: str, month: str) -> dict[str, object]:
    return {
        "position": position,
        "branch": branch,
        "month_building_branch": month,
        "matched": branch == month,
    }


class JinkouInternalRelation(PartialOutput):
    source_position: str | None = None
    target_position: str | None = None
    source_element: str | None = None
    target_element: str | None = None
    relation: str | None = None


class JinkouMonthBuildingCheck(PartialOutput):
    position: Literal["贵神", "将神"] | None = None
    branch: str | None = None
    month_building_branch: str | None = None
    matched: StrictBool | None = None


class JinkouQiEvidence(_SectionSource):
    month_building_branch: Branch | None = None
    month_building_checks: list[JinkouMonthBuildingCheck] | None = None
    month_building_basis: str | None = None
    month_building_scan_url: str | None = None
    month_building_pdf_page: int | None = None
    month_building_scope: str | None = None
    jiangshen_branch: Branch | None = None
    month_offset: StrictInt | None = Field(default=None, ge=0, le=11)
    month_qi_label: Literal["建旺", "进气相", "月破", "退气"] | None = None
    month_qi_status: Literal["matched_excerpt", "not_classified_by_excerpt"] | None = (
        None
    )
    day_branch: Branch | None = None
    day_element: Phase | None = None
    jiangshen_element: Phase | None = None
    day_generates_general: StrictBool | None = None
    interposition_generations: list[JinkouInternalRelation] | None = None
    basis: str | None = None

    @model_validator(mode="after")
    def building_follows_present_anchors(self) -> JinkouQiEvidence:
        validate_qi_fields(_dump(self))
        positions: list[str] = []
        for item in self.month_building_checks or []:
            if item.position is not None:
                positions.append(item.position)
            _eq(
                item.month_building_branch,
                self.month_building_branch,
                "金口诀旺衰、得气或用位条件与本次四位不一致",
            )
            month = item.month_building_branch or self.month_building_branch
            if (
                item.position is not None
                and item.branch is not None
                and month is not None
            ):
                compare_present(
                    _dump(item), month_building_check(item.position, item.branch, month)
                )
        _req(len(positions) == len(set(positions)), "神将建旺不可重复同一位置")
        return self


def validate_course_qi(board: Mapping[str, object]) -> None:
    if isinstance(board.get("qi_evidence"), dict):
        JinkouQiEvidence.model_validate(board["qi_evidence"])


def absolute_check(left: str, right: str, a: str, b: str) -> dict[str, object]:
    phase = SI_JUE.get(frozenset((a, b)))
    ctx = next(c for c in JUE_CONTEXTS if c[0] == left and c[1] == right)
    return {
        "left_position": left,
        "right_position": right,
        "left_branch": a,
        "right_branch": b,
        "classification": ctx[2],
        "matched": phase is not None,
        "element": phase,
    }


def defeat_check(position: str, phase: str, seat: str) -> dict[str, object]:
    t = SI_BAI[phase]
    return {
        "position": position,
        "element": phase,
        "seat_branch": seat,
        "bai_branch": t,
        "matched": seat == t,
    }


def calendar_target(rid: str, ref: str) -> str:
    return ref if rid.endswith("build") else BRANCH_CONFLICTS[ref]


def calendar_check(rid: str, position: str, a: str, b: str) -> dict[str, object]:
    ctx = next(c for c in CALENDAR_CONTEXTS if c[0] == rid)
    return {
        "rule_id": rid,
        "name": ctx[1],
        "position": position,
        "branch": a,
        "reference_branch": b,
        "matched": a == calendar_target(rid, b),
    }


def _same_rel(value: Mapping[str, object], key: str, expected: object) -> None:
    if key in value:
        _cr(value[key], expected)


def _branch_rel(value: Mapping[str, object], key: str) -> str | None:
    v = value.get(key)
    _req(
        v is None or (isinstance(v, str) and v in BRANCH_CONFLICTS),
        "京本结构关系须使用单个明确地支",
    )
    return v if isinstance(v, str) else None


def _no_verdict(val: Mapping[str, object], anchors: tuple[str, ...], msg: str) -> None:
    _req(
        not (
            any(k in val and val[k] is None for k in anchors)
            and val.get("matched") is not None
        ),
        msg,
    )


def validate_absolute_row(value: Mapping[str, object]) -> None:
    left, right = value.get("left_position"), value.get("right_position")
    a, b = _branch_rel(value, "left_branch"), _branch_rel(value, "right_branch")
    if right == "命支":
        for k, e in (
            ("left_position", "将神"),
            ("classification", "大绝"),
            ("original_pdf_page", 109),
        ):
            _same_rel(value, k, e)
        if b is None:
            for k in ("matched", "element"):
                _same_rel(value, k, None)
        return
    ctxs = [c for c in JUE_CONTEXTS if left in (None, c[0]) and right in (None, c[1])]
    _req(ctxs, "所选四绝不存在该角色配对")
    if len(ctxs) == 1:
        _same_rel(value, "classification", ctxs[0][2])
    if a is not None and b is not None:
        phase = SI_JUE.get(frozenset((a, b)))
        _same_rel(value, "matched", phase is not None)
        _same_rel(value, "element", phase)
        if isinstance(left, str) and isinstance(right, str):
            _cr(value, absolute_check(left, right, a, b))
    else:
        _no_verdict(
            value,
            ("left_branch", "right_branch"),
            "明确缺失的四绝输入不能判为命中或不命中",
        )


def validate_defeat_row(value: Mapping[str, object]) -> None:
    _no_verdict(
        value, ("element", "seat_branch"), "明确缺失的关系输入不能判为命中或不命中"
    )
    pos, phase = value.get("position"), value.get("element")
    _req(
        pos is None or pos in POSITIONS[:3], "所选四败仅核对人元、贵神、将神临共同地分"
    )
    _req(
        phase is None or (isinstance(phase, str) and phase in SI_BAI),
        "四败须使用明确的五行",
    )
    seat = _branch_rel(value, "seat_branch")
    _branch_rel(value, "bai_branch")
    if isinstance(phase, str):
        _same_rel(value, "bai_branch", SI_BAI[phase])
        if seat is not None:
            _same_rel(value, "matched", seat == SI_BAI[phase])
            if isinstance(pos, str):
                _cr(value, defeat_check(pos, phase, seat))


def validate_calendar_row(value: Mapping[str, object]) -> None:
    _no_verdict(
        value,
        ("rule_id", "branch", "reference_branch"),
        "明确缺失的关系输入不能判为命中或不命中",
    )
    rid, pos = value.get("rule_id"), value.get("position")
    a, b = _branch_rel(value, "branch"), _branch_rel(value, "reference_branch")
    if rid is None:
        return
    ctx = next((c for c in CALENDAR_CONTEXTS if c[0] == rid), None)
    _req(
        ctx is not None and (pos is None or pos in ctx[2]),
        "岁建仅神将、日建仅将神；不能替换适用位置",
    )
    if ctx is None:
        return
    _same_rel(value, "name", ctx[1])
    if isinstance(rid, str) and a is not None and b is not None:
        _same_rel(value, "matched", a == calendar_target(rid, b))
        if isinstance(pos, str):
            _cr(value, calendar_check(rid, pos, a, b))


def validate_queue(value: Mapping[str, object], group: str) -> None:
    checks = value.get("checks")
    if checks is None:
        return
    exp_map: dict[
        str, tuple[list[dict[str, object]], Callable[[Mapping[str, object]], None]]
    ] = {
        "si_jue": (
            [
                {"left_position": a, "right_position": b, "classification": c}
                for a, b, c in JUE_CONTEXTS
            ],
            validate_absolute_row,
        ),
        "si_bai": ([{"position": p} for p in POSITIONS[:3]], validate_defeat_row),
        "calendar": (
            [
                {"rule_id": r, "name": n, "position": p}
                for r, n, ps, _ in CALENDAR_CONTEXTS
                for p in ps
            ],
            validate_calendar_row,
        ),
    }
    expected, fn = exp_map.get(group, exp_map["calendar"])
    _cr(checks, expected, f".{group}.checks")
    for row in checks if isinstance(checks, list) else ():
        if isinstance(row, Mapping):
            fn(row)


def _bind_anchor(anchors: dict[str, object], key: str, value: object) -> None:
    if value is not None:
        if key in anchors:
            _cr(value, anchors[key])
        anchors[key] = value


def relation_anchors(value: Mapping[str, object]) -> dict[str, object]:
    anchors: dict[str, object] = {}
    raw_cal = value.get("calendar")
    cal = raw_cal if isinstance(raw_cal, dict) else {}
    for k in ("year_branch", "day_branch"):
        _bind_anchor(anchors, k, _branch_rel(cal, k))
    cal_ids = {c[0] for c in CALENDAR_CONTEXTS}
    raw_cal_checks = cal.get("checks")
    for row in raw_cal_checks if isinstance(raw_cal_checks, list) else ():
        if isinstance(row, dict):
            if isinstance(row.get("position"), str):
                _bind_anchor(anchors, row["position"], _branch_rel(row, "branch"))
            rid = row.get("rule_id")
            if isinstance(rid, str) and rid in cal_ids:
                _bind_anchor(
                    anchors,
                    "year_branch" if rid.startswith("year") else "day_branch",
                    _branch_rel(row, "reference_branch"),
                )
    for grp, key in (("si_jue", "left_position"), ("si_bai", "seat_branch")):
        sub = value.get(grp)
        for row in (sub.get("checks") if isinstance(sub, dict) else None) or []:
            if not isinstance(row, dict):
                continue
            if grp == "si_bai":
                _bind_anchor(anchors, "地分", _branch_rel(row, key))
            else:
                for role, fact in (
                    ("left_position", "left_branch"),
                    ("right_position", "right_branch"),
                ):
                    rv = row.get(role)
                    if isinstance(rv, str):
                        _bind_anchor(
                            anchors,
                            {"日支": "day_branch", "时支": "hour_branch"}.get(rv, rv),
                            _branch_rel(row, fact),
                        )
    return anchors


def validate_relations(value: Mapping[str, object]) -> None:
    _same_rel(value, "ruleset_id", "jinkou_jingben_relations_v1")
    _same_rel(value, "source_section", QI_SECTION)
    if "transcription_variants" in value:
        _cr(
            value["transcription_variants"],
            [
                {
                    "branches": ["午", "亥"],
                    "scan_element": "火",
                    "transcription_element": "水",
                    "original_pdf_page": 109,
                },
                {
                    "branches": ["子", "巳"],
                    "scan_element": "水",
                    "transcription_element": "火",
                    "original_pdf_page": 109,
                },
            ],
        )
    for g in ("si_jue", "si_bai", "calendar"):
        gv = value.get(g)
        _req(
            g not in value or gv is None or isinstance(gv, dict),
            "京本结构关系的已给出分组须为对象",
        )
        if isinstance(gv, dict):
            validate_queue(gv, g)
    relation_anchors(value)


def validate_relation_anchors(
    board: Mapping[str, object], *, complete: bool = False
) -> None:
    raw = board.get("relations")
    if complete:
        _req(isinstance(raw, dict), "完整金口诀须保留京本结构关系")
    primary = raw if isinstance(raw, dict) else None
    anchors: dict[str, object] = {}
    if primary is not None:
        validate_relations(primary)
        for k, v in relation_anchors(primary).items():
            _bind_anchor(anchors, k, v)

    _bind_anchor(
        anchors, "year_branch", get_nested(board, "branch_stars", "year_branch")
    )
    day_gz = get_nested(board, "calendar_policy", "effective_day_ganzhi")
    if isinstance(day_gz, str) and len(day_gz) == 2:
        _bind_anchor(anchors, "day_branch", day_gz[1])
    for n in ("qi_evidence", "combinations"):
        _bind_anchor(anchors, "day_branch", get_nested(board, n, "day_branch"))
    _bind_anchor(
        anchors,
        "hour_branch",
        get_nested(board, "overview", "diurnal_evidence", "hour_branch"),
    )
    _bind_anchor(
        anchors, "hour_branch", get_nested(board, "definition_evidence", "hour_branch")
    )
    rows, canonical = board.get("rows"), []
    if (
        isinstance(rows, list)
        and len(rows) == 4
        and all(isinstance(r, dict) for r in rows)
        and [r.get("label") for r in rows] == list(POSITIONS)
    ):
        for i, row in enumerate(rows):
            content = row.get("content")
            if content is None:
                break
            _req(isinstance(content, str), "京本结构关系须使用本课人元干及三支")
            try:
                phase = _elem(POSITIONS[i], str(content))
            except (KeyError, TypeError) as exc:
                raise ValueError("京本结构关系须使用本课人元干及三支") from exc
            canonical.append(dict(row, element=phase))
            if i:
                _bind_anchor(anchors, POSITIONS[i], content)
        raw_sb_checks = get_nested(primary, "si_bai", "checks")
        if len(canonical) == 4 and isinstance(raw_sb_checks, list):
            for c in raw_sb_checks:
                pos = c.get("position") if isinstance(c, dict) else None
                if (
                    isinstance(c, dict)
                    and isinstance(pos, str)
                    and pos in POSITIONS[:3]
                ):
                    _same_rel(c, "element", canonical[POSITIONS.index(pos)]["element"])
    y, d, h = (
        _branch_rel(anchors, "year_branch"),
        _branch_rel(anchors, "day_branch"),
        _branch_rel(anchors, "hour_branch"),
    )
    if len(canonical) != 4 or y is None or d is None or h is None:
        _req(not complete, "完整京本结构关系缺少本课四位或年月日时依据")
        return
    natal_node = get_nested(primary, "si_jue", "natal")
    natal_known = isinstance(natal_node, dict) and "right_branch" in natal_node
    _req(not complete or natal_known, "完整京本结构关系须保留可空本命支依据")
    natal = (
        natal_node["right_branch"]
        if isinstance(natal_node, dict) and natal_known
        else None
    )
    src = (
        natal_node.get("input_source")
        if isinstance(natal_node, dict) and natal_known
        else None
    )
    exp = structural_relations(
        canonical,
        year_branch=y,
        day_branch=d,
        hour_branch=h,
        natal_branch=natal if isinstance(natal, str) else None,
        natal_branch_source=src if isinstance(src, str) else None,
    )
    if not natal_known:
        exp["si_jue"].pop("natal")
        exp["si_jue"].pop("unavailable")
    if primary is not None:
        _cr(primary, exp, complete=complete)


def require_complete_relations(board: Mapping[str, object]) -> None:
    validate_relation_anchors(board, complete=True)


class JinkouJueCheck(PartialOutput):
    left_position: str | None = None
    right_position: str | None = None
    left_branch: str | None = None
    right_branch: str | None = None
    element: str | None = None
    classification: str | None = None
    matched: bool | None = None
    status: str | None = None
    reason: str | None = None
    original_pdf_page: int | None = None
    basis: str | None = None

    @model_validator(mode="after")
    def _v(self) -> JinkouJueCheck:
        validate_absolute_row(_dump(self))
        return self


class JinkouJue(_Scoped):
    checks: list[JinkouJueCheck] | None = None
    natal: JinkouNatalAbsolute | None = None
    unavailable: list[JinkouJueCheck] | None = None

    @model_validator(mode="after")
    def _v(self) -> JinkouJue:
        validate_queue(_dump(self), "si_jue")
        if (
            self.natal is not None
            and self.unavailable is not None
            and "right_branch" in self.natal.model_fields_set
        ):
            if self.natal.right_branch is not None:
                _req(not self.unavailable, "明确本命支的大绝不能仍列为缺失本命支")
            else:
                _req(
                    len(self.unavailable) == 1
                    and all(
                        r.matched is None and r.status == "missing_birth_branch"
                        for r in self.unavailable
                    ),
                    "本命支缺失时大绝必须保留未算状态",
                )
        return self


class JinkouBaiCheck(PartialOutput):
    position: str | None = None
    element: str | None = None
    seat_branch: str | None = None
    bai_branch: str | None = None
    matched: bool | None = None
    original_pdf_page: int | None = None
    basis: str | None = None

    @model_validator(mode="after")
    def _v(self) -> JinkouBaiCheck:
        validate_defeat_row(_dump(self))
        return self


class JinkouBai(_Scoped):
    checks: list[JinkouBaiCheck] | None = None

    @model_validator(mode="after")
    def _v(self) -> JinkouBai:
        validate_queue(_dump(self), "si_bai")
        return self


class JinkouCalendarCheck(PartialOutput):
    rule_id: str | None = None
    name: str | None = None
    position: str | None = None
    branch: str | None = None
    reference_branch: str | None = None
    matched: bool | None = None
    original_pdf_page: int | None = None
    basis: str | None = None

    @model_validator(mode="after")
    def _v(self) -> JinkouCalendarCheck:
        validate_calendar_row(_dump(self))
        return self


class JinkouCalendarRelations(_Scoped):
    year_branch: str | None = None
    day_branch: str | None = None
    checks: list[JinkouCalendarCheck] | None = None

    @model_validator(mode="after")
    def _v(self) -> JinkouCalendarRelations:
        validate_relations({"calendar": _dump(self)})
        return self


class JinkouRelationVariant(PartialOutput):
    branches: list[str] | None = None
    scan_element: str | None = None
    transcription_element: str | None = None
    original_pdf_page: int | None = None


class JinkouRelations(_SectionSource):
    transcription_url: str | None = None
    si_jue: JinkouJue | None = None
    si_bai: JinkouBai | None = None
    calendar: JinkouCalendarRelations | None = None
    transcription_variants: list[JinkouRelationVariant] | None = None
    complete_classical_conformance: UnadjudicatedAnyBool = None

    @model_validator(mode="after")
    def _v(self) -> JinkouRelations:
        validate_relations(_dump(self))
        return self


class JinkouStrengthWitness(PartialOutput):
    id: str | None = None
    title: str | None = None
    catalog_id: str | None = None
    catalog_url: str | None = None
    scan_url: str | None = None
    source_bytes: int | None = None
    source_pdf_pages: int | None = None
    original_pdf_pages: list[int] | None = None
    symbolic_example_count: int | None = None
    source_kind: Literal["manuscript_scan"] | None = None
    independent_transmission_adjudicated: StrictBool | None = None
    full_volume_collation: StrictBool | None = None


class JinkouStrengthDifference(PartialOutput):
    id: str | None = None
    changed_position: Literal["地分"] | None = None
    original_elements: list[Phase] | None = None
    primary_elements: list[Phase] | None = None
    stated_anchor: Literal["土"] | None = None
    stated_god_power: Literal["旺"] | None = None
    original_pdf_page: int | None = None
    primary_pdf_page: int | None = None
    authorial_resolution: None = None


class JinkouStrengthSource(_SourceScoped):
    selected_witness: Literal["online_transcription"] | None = None
    derivation: Literal["sufficient_condition_inferred_from_examples"] | None = None
    source_section: str | None = None
    scan_source_url: str | None = None
    scan_pdf_pages: list[int] | None = None
    scan_collation_status: Literal["unresolved_diagram_prose_difference"] | None = None
    daily_five_states_adjudicated: Literal[False] | None = None
    complete_classical_acceptance: Literal[False] | None = None
    note: str | None = None
    primary_witness: JinkouStrengthWitness | None = None
    witness_difference: JinkouStrengthDifference | None = None


class JinkouUseSource(PartialOutput):
    scan_source_url: str | None = None
    no_control_pdf_page: int | None = None
    no_control_footer_page: int | None = None
    polarity_pdf_pages: list[int] | None = None
    combined_priority_status: Literal["not_adjudicated"] | None = None


def ganzhi_pair_facts(left: str, right: str) -> dict[str, object]:
    pm = _STEM_COMBINE_MAP.get(frozenset((left[0], right[0])))
    cp, el = pm if pm is not None else ([], None)
    lx, rx = xun_head_for_ganzhi(left), xun_head_for_ganzhi(right)
    bh = BRANCH_COMBINATIONS[left[1]] == right[1]
    return {
        "left_ganzhi": left,
        "right_ganzhi": right,
        "stem_harmony_matched": el is not None,
        "canonical_stem_pair": cp,
        "candidate_element": el,
        "branch_harmony_matched": bh,
        "both_harmonies_matched": el is not None and bh,
        "left_ganzhi_xun_head": lx,
        "right_ganzhi_xun_head": rx,
        "same_ganzhi_xun": lx == rx,
    }


class JinkouDunStemNode(PartialOutput):
    position: Literal["贵神", "将神"] | None = None
    name: str | None = None
    branch: Branch | None = None
    branch_element: Phase | None = None
    dun_stem: Stem | None = None
    dun_ganzhi: str | None = None
    dun_element: Phase | None = None
    branch_xun_kong: StrictBool | None = None
    branch_si_da_kong: StrictBool | None = None

    @model_validator(mode="after")
    def compound_matches_its_parts(self) -> JinkouDunStemNode:
        if self.dun_ganzhi is not None:
            valid_ganzhi(self.dun_ganzhi, message="神将干支须属于六十甲子")
        if self.branch is not None:
            _eq(
                self.branch_element,
                branch_element_text(self.branch),
                "神将本支五行不能换成遁干五行",
            )
        if self.dun_stem is not None:
            _eq(
                self.dun_element,
                STEM_ELEMENTS[self.dun_stem][0].value,
                "遁干五行须来自所列当日遁干",
            )
        if (
            self.dun_ganzhi is not None
            and self.dun_stem is not None
            and self.branch is not None
        ):
            _req(
                self.dun_ganzhi == self.dun_stem + self.branch,
                "神将遁干支与所列干支不一致",
            )
        return self


class JinkouGanzhiPairFacts(PartialOutput):
    left_ganzhi: str | None = None
    right_ganzhi: str | None = None
    stem_harmony_matched: StrictBool | None = None
    canonical_stem_pair: list[Stem] | None = None
    candidate_element: Phase | None = None
    branch_harmony_matched: StrictBool | None = None
    both_harmonies_matched: StrictBool | None = None
    left_ganzhi_xun_head: str | None = None
    right_ganzhi_xun_head: str | None = None
    same_ganzhi_xun: StrictBool | None = None
    transformation_confirmed: None = None
    du_he: None = None

    @field_validator("canonical_stem_pair")
    @classmethod
    def _pair_len(cls, v: list[Stem] | None) -> list[Stem] | None:
        _req(v is None or len(v) in (0, 2), "天干合化配对须为空列表或两干")
        return v

    @model_validator(mode="after")
    def summaries_agree(self) -> JinkouGanzhiPairFacts:
        for val, head in (
            (self.left_ganzhi, self.left_ganzhi_xun_head),
            (self.right_ganzhi, self.right_ganzhi_xun_head),
        ):
            if val is not None:
                valid_ganzhi(val, message="神将干支须属于六十甲子")
                _eq(head, xun_head_for_ganzhi(val), "所列自身旬首须来自该遁干支")
        if self.left_ganzhi is not None and self.right_ganzhi is not None:
            exp = ganzhi_pair_facts(self.left_ganzhi, self.right_ganzhi)
            _req(
                all(
                    getattr(self, k) == exp[k]
                    for k in self.model_fields_set
                    if k in exp
                ),
                "配对事实须符合所列两组遁干支",
            )
        if self.stem_harmony_matched is True:
            _req(
                (
                    "canonical_stem_pair" not in self.model_fields_set
                    or (
                        self.canonical_stem_pair is not None
                        and len(self.canonical_stem_pair) == 2
                    )
                )
                and (
                    "candidate_element" not in self.model_fields_set
                    or self.candidate_element is not None
                ),
                "已配对的天干须保留所列候选事实",
            )
        elif self.stem_harmony_matched is False:
            _req(
                self.candidate_element is None and not self.canonical_stem_pair,
                "未成天干配对不能给出该配对候选五行",
            )
        if None not in (
            self.stem_harmony_matched,
            self.branch_harmony_matched,
            self.both_harmonies_matched,
        ):
            _req(
                self.both_harmonies_matched
                == (self.stem_harmony_matched and self.branch_harmony_matched),
                "干支俱合与两个分别条件不一致",
            )
        if None not in (
            self.left_ganzhi_xun_head,
            self.right_ganzhi_xun_head,
            self.same_ganzhi_xun,
        ):
            _req(
                self.same_ganzhi_xun
                == (self.left_ganzhi_xun_head == self.right_ganzhi_xun_head),
                "两遁干支自身同旬与所列旬首不一致",
            )
        return self


class JinkouStemRule(PartialOutput):
    id: Annotated[StemRuleId | None, FULL_FACT] = None
    relation: Annotated[
        Literal["神干生将干", "将干生神干", "神干克将干", "将干克神干"] | None,
        FULL_FACT,
    ] = None
    source_position: Literal["贵神", "将神"] | None = None
    target_position: Literal["贵神", "将神"] | None = None
    phase_relation: Literal["生", "克"] | None = None
    matched: Annotated[StrictBool | None, FULL_FACT] = None
    original_pdf_pages: list[int] | None = None


class JinkouStemRelations(_TitleSource):
    ruleset_id: Literal["jinkou_jingben_dun_stem_relations_v1"] | None = None
    day_stem: Stem | None = None
    dun_cycle_policy: Literal["single_cycle_zi_to_hai"] | None = None
    god: JinkouDunStemNode | None = None
    general: JinkouDunStemNode | None = None
    guishen_intrinsic_ganzhi: str | None = None
    relation: StemRelation | None = None
    motion_analogue: Literal["贼动同类", "财动同类"] | None = None
    rule_evaluations: list[JinkouStemRule] | None = Field(
        default=None, min_length=4, max_length=4
    )
    pair_facts: JinkouGanzhiPairFacts | None = None
    fenzu_heju_status: str | None = None
    named_wuhe_position_status: str | None = None

    @model_validator(mode="after")
    def role_and_summary_consistency(self) -> JinkouStemRelations:
        phases: dict[str, str] = {}
        for role, node in (("贵神", self.god), ("将神", self.general)):
            if node is None:
                continue
            _eq(node.position, role, "神干与将干的角色不得交换")
            if self.day_stem is not None and node.branch is not None:
                st = wuzidun_stem(self.day_stem, node.branch)
                exp = {
                    "dun_stem": st,
                    "dun_ganzhi": st + node.branch,
                    "dun_element": stem_element_text(st),
                }
                _req(
                    all(
                        getattr(node, k) == v
                        for k, v in exp.items()
                        if k in node.model_fields_set
                    ),
                    "当日遁干须符合所列日干与神将本支",
                )
            ph = (
                stem_element_text(node.dun_stem)
                if node.dun_stem is not None
                else node.dun_element
            )
            if ph is not None:
                phases[role] = ph
        if self.guishen_intrinsic_ganzhi is not None:
            valid_ganzhi(
                self.guishen_intrinsic_ganzhi, message="神将干支须属于六十甲子"
            )
            if self.god is not None and self.god.branch is not None:
                _req(
                    self.guishen_intrinsic_ganzhi[1] == self.god.branch,
                    "贵神固有干支须与本支一致",
                )
        if "贵神" in phases and "将神" in phases:
            a, b = phases["贵神"], phases["将神"]
            rels = (
                ("神干生将干", ELEMENT_GENERATES[a] == b),
                ("将干生神干", ELEMENT_GENERATES[b] == a),
                ("神干克将干", ELEMENT_CONTROLS[a] == b),
                ("将干克神干", ELEMENT_CONTROLS[b] == a),
            )
            pm = dict(rels)
            _eq(
                self.relation,
                next((r for r, m in rels if m), "两干比和"),
                "干类关系须符合实际两遁干五行",
            )
            if self.rule_evaluations is not None:
                _req(
                    all(
                        r.relation is None or r.matched == pm[r.relation]
                        for r in self.rule_evaluations
                    ),
                    "干类条目须符合实际两遁干五行",
                )
        if self.relation is not None:
            if self.rule_evaluations is not None:
                _req(
                    [r.relation for r in self.rule_evaluations if r.matched]
                    == ([] if self.relation == "两干比和" else [self.relation]),
                    "干类摘要与四条生克事实不一致",
                )
            if "motion_analogue" in self.model_fields_set:
                _req(
                    self.motion_analogue
                    == {"神干克将干": "贼动同类", "将干克神干": "财动同类"}.get(
                        self.relation
                    ),
                    "干类动象同类与实际遁干生克不一致",
                )
        if self.pair_facts is not None:
            for node, val in (
                (self.god, self.pair_facts.left_ganzhi),
                (self.general, self.pair_facts.right_ganzhi),
            ):
                if node is not None:
                    _eq(node.dun_ganzhi, val, "配对干支与神将遁干事实不一致")
        return self


def _identity(value: BaseModel, keys: tuple[str, ...]) -> dict[str, object] | None:
    pid = getattr(value, "id", None)
    if not isinstance(pid, str):
        return None
    exp = pattern_identity(pid)
    _req(
        all(getattr(value, k) == exp[k] for k in keys if k in value.model_fields_set),
        "课钤ID所指课名、页码或条件与所选定义不一致",
    )
    return dict(exp)


class JinkouPatternFact(PartialOutput):
    id: str | None = None
    operation: PatternOp | None = None
    description: str | None = None
    operands: (
        dict[str, StrictStr | StrictBool | StrictInt | list[StrictStr | None] | None]
        | None
    ) = None
    reference: list[StrictStr] | None = None
    matched: StrictBool | None = None


class JinkouPatternRequirement(PartialOutput):
    fact_id: str | None = None
    expected: StrictBool | None = None


class JinkouPatternEvaluation(_PatternIdBase):
    original_pdf_page: int | None = None
    status: PatternStatus | None = None
    matched: bool | None = None
    condition: str | None = None
    reason: str | None = None
    condition_groups: list[list[JinkouPatternRequirement]] | None = None

    @model_validator(mode="after")
    def preserve_three_states(self) -> JinkouPatternEvaluation:
        exp = _identity(self, ("name", "original_pdf_page", "condition"))
        if exp is not None:
            if exp["unresolved"]:
                _identity(self, ("reason",))
                _req(
                    self.matched is None and self.condition_groups is None,
                    "未裁定课钤不能取得布尔结论或已裁定表达式",
                )
                _req(
                    self.status in (None, "unresolved_definition"),
                    "此课钤ID的原典定义仍未裁定",
                )
            else:
                _req(
                    self.status != "unresolved_definition",
                    "已实现条件的缺项不能改称原典定义未裁定",
                )
        if self.condition_groups is not None:
            _req(
                self.condition_groups and all(self.condition_groups),
                "已实现课钤不能用空表达式伪造成立",
            )
            _req(
                all(
                    t.fact_id and t.expected is not None
                    for g in self.condition_groups
                    for t in g
                ),
                "课钤条件须保留事实ID与明确要求值",
            )
            _req(
                self.status != "unresolved_definition", "未裁定义不可以已评估表达式代替"
            )
        states: dict[str, bool | None] = {
            "matched": True,
            "not_matched": False,
            "unresolved_definition": None,
            "input_unavailable": None,
        }
        if {"status", "matched"} <= self.model_fields_set and self.status in states:
            _req(
                self.matched is states[self.status], "格局判定状态与matched三态值不一致"
            )
        return self


class JinkouPatternCounts(PartialOutput):
    matched: int | None = Field(default=None, ge=0, le=64)
    not_matched: int | None = Field(default=None, ge=0, le=64)
    unresolved: int | None = Field(default=None, ge=0, le=64)
    input_unavailable: int | None = Field(default=None, ge=0, le=64)


class JinkouPatternMatch(_PatternIdBase):
    alias: str | None = None
    original_pdf_page: int | None = None
    reading: str | None = None
    basis: str | None = None
    condition: str | None = None

    @model_validator(mode="after")
    def _v(self) -> JinkouPatternMatch:
        _identity(self, ("name", "alias", "original_pdf_page", "condition"))
        return self


class JinkouUnresolvedPattern(_PatternIdBase):
    reason: str | None = None

    @model_validator(mode="after")
    def _v(self) -> JinkouUnresolvedPattern:
        exp = _identity(self, ("name",))
        if exp is not None and exp["unresolved"]:
            _identity(self, ("reason",))
        return self


def _distinct_ids(
    items: Sequence[JinkouPatternMatch | JinkouPatternEvaluation], label: str
) -> set[str]:
    ids = [i.id for i in items]
    _req(
        all(isinstance(v, str) for v in ids) and len(set(ids)) == len(ids),
        f"六十四课钤{label}缺少ID或ID重复",
    )
    return {v for v in ids if isinstance(v, str)}


class JinkouPatterns(_SectionSource):
    catalog_count: int | None = Field(default=None, ge=64, le=64)
    evaluated_rule_count: int | None = Field(default=None, ge=0, le=64)
    condition_logic: Literal["any_of_all_v1"] | None = None
    condition_facts: list[JinkouPatternFact] | None = None
    evaluations: list[JinkouPatternEvaluation] | None = Field(
        default=None, min_length=64, max_length=64
    )
    evaluation_counts: JinkouPatternCounts | None = None
    matched: list[JinkouPatternMatch] | None = None
    unresolved: list[JinkouUnresolvedPattern] | None = None
    day_robbery_branch: str | None = None
    complete_classical_conformance: UnadjudicatedBool = None

    @model_validator(mode="after")
    def preserve_ledger_integrity(self) -> JinkouPatterns:
        _req(
            all(
                getattr(self, k) == v
                for k, v in pattern_metadata().items()
                if k in self.model_fields_set
            ),
            "课钤来源、所选规则及适用范围不一致",
        )
        mids = (
            _distinct_ids(self.matched, "命中列表")
            if self.matched is not None and all(r.id is not None for r in self.matched)
            else None
        )
        if (
            self.evaluation_counts is not None
            and mids is not None
            and self.evaluation_counts.matched is not None
        ):
            _req(
                len(mids) == self.evaluation_counts.matched,
                "六十四课钤命中列表与命中计数不一致",
            )
        if self.evaluations is not None and all(
            r.id is not None for r in self.evaluations
        ):
            _req(
                _distinct_ids(self.evaluations, "逐条判定")
                == {f"P{i:02}" for i in range(1, 65)},
                "六十四课钤逐条判定必须保留完整64个ID",
            )
            if mids is not None:
                _req(
                    mids == {r.id for r in self.evaluations if r.matched is True},
                    "六十四课钤命中列表与逐条判定不一致",
                )
        return self


def expected_patterns(board: Mapping[str, object]) -> dict[str, object] | None:
    rows, policy = board.get("rows"), board.get("calendar_policy")
    day = policy.get("effective_day_ganzhi") if isinstance(policy, dict) else None
    if (
        not isinstance(day, str)
        or not day
        or not isinstance(rows, list)
        or len(rows) != 4
        or any(not isinstance(r, dict) or r.get("content") is None for r in rows)
    ):
        return None
    raw_ov = board.get("overview")
    raw_de = board.get("definition_evidence")
    ov: dict[str, object] = raw_ov if isinstance(raw_ov, dict) else {}
    de: dict[str, object] = raw_de if isinstance(raw_de, dict) else {}
    d_ev = ov.get("diurnal_evidence")
    hour = de.get("hour_branch") or (
        d_ev.get("hour_branch") if isinstance(d_ev, dict) else None
    )
    diurnal = ov.get("is_diurnal")
    return patterns_from_symbols(
        rows,
        day_ganzhi=day,
        hour_branch=hour if isinstance(hour, str) else None,
        is_diurnal=diurnal if isinstance(diurnal, bool) else None,
    )


def validate_pattern_anchors(board: Mapping[str, object]) -> None:
    exp = expected_patterns(board)
    if exp is not None and "patterns" in board:
        compare_present_patterns(board["patterns"], exp)


def require_complete_pattern_anchors(board: Mapping[str, object]) -> None:
    exp = expected_patterns(board)
    _req(exp is not None, "完整金口诀须保留课钤的四位原始符号与占日")
    _cmp(
        board.get("patterns"),
        exp,
        "课钤判定、条件或原典来源与本课四位及占日不一致",
        complete=True,
        miss_msg="完整金口诀须保留六十四课钤全部可空事实与依据",
        list_msg="完整金口诀须保留六十四课钤完整队列",
        sel="pat",
        key_msg="完整课钤ID队列与本课四位不一致",
    )


def expected_strength_facts(board: Mapping[str, object]) -> dict[str, object]:
    """Use present raw phases as anchors; never insert an omitted view field."""
    rows = board.get("rows")
    if (
        not isinstance(rows, list)
        or len(rows) != 4
        or not all(isinstance(r, dict) for r in rows)
        or [r.get("label") for r in rows] != list(POSITIONS)
    ):
        return {}
    canonical: list[dict[str, object]] = []
    for i, row in enumerate(rows):
        phase, content = row.get("element"), row.get("content")
        if content is not None:
            _req(isinstance(content, str), "旺衰输入须为人元干及其余三位的地支")
            try:
                anchored = _elem(POSITIONS[i], str(content))
            except (KeyError, TypeError) as exc:
                raise ValueError("旺衰输入须为人元干及其余三位的地支") from exc
            _req(
                "element" not in row or phase == anchored,
                "旺衰须使用四位实际干支的五行",
            )
            phase = anchored
        if phase is None:
            return {}
        canonical.append(dict(row, element=phase))
    strength = internal_strength(canonical)
    result: dict[str, object] = {"internal_strength": strength}
    for row in canonical:
        row["internal_power"] = strength["powers"][
            JINKOU_POSITION_TO_KEY[str(row["label"])]
        ]
    needed = ("content", "seasonal_power", "xun_kong", "si_da_kong", "month_break")
    if all(all(r.get(k) is not None for k in needed) for r in canonical):
        for i, row in enumerate(canonical):
            seq = HEAVENLY_STEMS if i == 0 else EARTHLY_BRANCHES
            row["polarity"] = "阳" if seq.index(str(row["content"])) % 2 == 0 else "阴"
        pos, _, _ = _jinkou_pick_use_position(canonical)
        result["use_evidence"] = use_evidence(
            canonical, strength, polarity_position=pos
        )
    qi = board.get("qi_evidence")
    if (
        isinstance(qi, dict)
        and qi.get("month_building_branch") is not None
        and qi.get("day_branch") is not None
        and all(r.get("content") is not None for r in canonical)
    ):
        result["qi_evidence"] = build_jinkou_qi(
            canonical,
            month_branch=qi["month_building_branch"],
            day_branch=qi["day_branch"],
        )
    return result


def validate_seasonal_evidence(board: Mapping[str, object]) -> None:
    """Bind available facts without manufacturing a projected-out month."""
    months = [
        str(obj[k])
        for n, k in (
            ("qi_evidence", "month_building_branch"),
            ("combinations", "month_branch"),
        )
        if isinstance((obj := board.get(n)), dict) and isinstance(obj.get(k), str)
    ]
    if not months:
        return
    month = months[0]
    _req(all(m == month for m in months), "同课四季旺衰的月建依据不一致")
    ov = board.get("overview")
    if isinstance(ov, dict) and ov.get("power_basis") is not None:
        compare_present(ov["power_basis"], seasonal_power_basis(month))
    rows = board.get("rows")
    if not isinstance(rows, list):
        return
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        phase, content = row.get("element"), row.get("content")
        pos = row.get("label") or (POSITIONS[i] if len(rows) == 4 else None)
        if isinstance(content, str) and pos in POSITIONS:
            try:
                anchored = _elem(pos, content)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("四季旺衰须使用四位实际干支") from exc
            if phase is not None:
                compare_present(phase, anchored)
            phase = anchored
        if isinstance(phase, str) and row.get("seasonal_power") is not None:
            compare_present(row["seasonal_power"], seasonal_power(month, phase))


def validate_strength_evidence(
    board: Mapping[str, object], *, expected: Mapping[str, object] | None = None
) -> None:
    validate_course_qi(board)
    validate_seasonal_evidence(board)
    exp = expected_strength_facts(board) if expected is None else expected
    strength, rows = exp.get("internal_strength"), board.get("rows")
    if (
        isinstance(strength, dict)
        and isinstance(strength.get("powers"), dict)
        and isinstance(rows, list)
    ):
        for row in rows:
            if isinstance(row, dict) and "internal_power" in row:
                compare_present(
                    row["internal_power"],
                    strength["powers"][JINKOU_POSITION_TO_KEY[row["label"]]],
                )
    for k, v in exp.items():
        if k in board:
            compare_present(board[k], v, k)


def require_complete_strength_evidence(board: Mapping[str, object]) -> None:
    rows = board.get("rows")
    _req(
        isinstance(rows, list)
        and len(rows) == 4
        and all(
            isinstance(r, dict)
            and r.get("label") == pos
            and all(
                k in r and (k == "internal_power" or r[k] is not None)
                for k in ROW_FIELDS
            )
            for pos, r in zip(POSITIONS, rows)
        ),
        "完整金口诀须保留四位旺衰的输入依据",
    )
    exp = expected_strength_facts(board)
    qi_exp = exp.get("qi_evidence")
    _req(
        set(exp) == EXPECTED_EVIDENCE_KEYS and isinstance(qi_exp, dict),
        "完整金口诀须保留月建日辰与阴阳用位依据",
    )
    ov = board.get("overview")
    _req(
        isinstance(ov, dict)
        and isinstance(qi_exp, dict)
        and ov.get("power_basis")
        == seasonal_power_basis(qi_exp["month_building_branch"]),
        "完整金口诀须保留与实际月建一致的四季旺衰说明",
    )
    for k, v in exp.items():
        _cmp(
            board.get(k),
            v,
            "完整金口诀缺少旺衰或用位依据字段",
            miss_msg="完整金口诀缺少旺衰或用位依据字段",
            list_msg="完整金口诀缺少旺衰或用位依据条目",
            complete=True,
            shape=True,
            non_blank=True,
        )
    validate_strength_evidence(board, expected=exp)


class JinkouGuishen(BranchName):
    start_branch: str | None = None
    earth_branch: str | None = None
    intrinsic_ganzhi: str | None = None
    direction: str | None = None


class JinkouOverview(PartialOutput):
    board_style: str | None = None
    board_style_detail: str | None = None
    di_fen: str | None = None
    gender: str | None = None
    guishen: JinkouGuishen | None = None
    kongwang: str | None = None
    month_general: BranchName | None = Field(
        default=None,
        description="依民用瞬间中气确定的月将本位，未移到地分；yuejiang另记落地分后的将神。",
    )
    si_da_kong: str | None = None
    transmission_method: str | None = None
    use_position: str | None = None
    use_position_basis: str | None = None
    yuejiang: BranchName | None = Field(
        default=None,
        description="月将加时后落在地分的将神，对应将神行；与month_general月将本位分开。",
    )
    di_fen_source: str | None = None
    xun_head: str | None = None
    power_basis: str | None = None
    diurnal_basis: str | None = None
    diurnal_mode: str | None = None
    is_diurnal: bool | None = None
    diurnal_evidence: RenDiurnalEvidence | None = None


class JinkouRow(PartialOutput):
    content: str | None = None
    element: str | None = None
    label: str | None = None
    seasonal_power: str | None = Field(
        default=None, description="按月建约定的四季旺衰，与位内旺衰分开。"
    )
    internal_power: str | None = Field(
        default=None,
        description="按四位课内旺神所得旺衰；多个旺神候选未裁定时为 null。",
    )
    shenjiang: str | None = None
    polarity: str | None = None
    dun_stem: str | None = None
    intrinsic_ganzhi: str | None = None
    xun_kong: bool | None = None
    si_da_kong: bool | None = None
    month_break: bool | None = None
    is_use: bool | None = None


class JinkouMotion(PartialOutput):
    name: str | None = None
    source_position: str | None = None
    target_position: str | None = None
    relation: str | None = None
    source_section: str | None = None
    basis: str | None = None
    empty_positions: list[str] | None = None


class JinkouInternalStrength(_Scoped):
    method: str | None = None
    status: str | None = None
    anchor_element: str | None = None
    candidate_elements: list[str] | None = None
    candidate_positions: list[str] | None = None
    has_control: bool | None = None
    relations: list[JinkouInternalRelation] | None = None
    powers: dict[PositionKey, str | None] | None = None
    basis: str | None = None
    source_evidence: JinkouStrengthSource | None = None


class JinkouUseEvidence(_Scoped):
    polarity_position: str | None = None
    subject_position: str | None = None
    controlled_by: list[str] | None = None
    xun_kong: bool | None = None
    si_da_kong: bool | None = None
    month_break: bool | None = None
    seasonal_power: str | None = None
    internal_power: str | None = None
    no_control_principle_applies: bool | None = None
    internal_strength_candidates: list[str] | None = None
    comprehensive_position: None = None
    source_evidence: JinkouUseSource | None = None
    status: str | None = None
    basis: str | None = None


class LabelValue(PartialOutput):
    label: str | None = None
    value: str | None = None


class JinkouTrineMember(PartialOutput):
    position: str | None = None
    branch: str | None = None
    day_clash: bool | None = None
    month_break: bool | None = None
    xun_kong: bool | None = None
    si_da_kong: bool | None = None


class JinkouTrineStem(PartialOutput):
    position: str | None = None
    stem: str | None = None
    element: str | None = None
    trine_element: str | None = None
    explicit_fire_clause: bool | None = None


class JinkouTrine(PartialOutput):
    name: str | None = None
    partial_name: str | None = None
    element: str | None = None
    branches: list[str] | None = None
    present_branches: list[str] | None = None
    missing_branches: list[str] | None = None
    structural_status: str | None = None
    human_stem_relation: str | None = None
    member_conditions: list[JinkouTrineMember] | None = None
    controlling_dun_stems: list[JinkouTrineStem] | None = None
    source_listed_disruptors: list[str] | None = None
    disruptor_application: str | None = None
    du_he: None = None
    transformation_confirmed: None = None
    waiting_branch: str | None = None
    calendar_candidates: None = None
    original_pdf_pages: list[int] | None = None
    basis: str | None = None


class JinkouTrineVariant(PartialOutput):
    original_pdf_page: int | None = None
    scan_reading: str | None = None
    transcription_reading: str | None = None


class JinkouCombinations(_SectionSource):
    day_branch: str | None = None
    month_branch: str | None = None
    trines: list[JinkouTrine] | None = None
    textual_variants: list[JinkouTrineVariant] | None = None


class JinkouCourse(PartialOutput):
    engine: str | None = None
    overview: JinkouOverview | None = None
    rows: list[JinkouRow] | None = None
    shensha: list[LabelValue] | None = None
    motions: list[JinkouMotion] | None = None
    internal_strength: JinkouInternalStrength | None = None
    qi_evidence: JinkouQiEvidence | None = None
    position_interactions: JinkouPositionInteractions | None = None
    stem_relations: JinkouStemRelations | None = None
    definition_evidence: JinkouDefinitionEvidence | None = None
    combinations: JinkouCombinations | None = None
    patterns: JinkouPatterns | None = None
    use_evidence: JinkouUseEvidence | None = None
    relations: JinkouRelations | None = None
    branch_stars: JinkouBranchStars | None = None
    branch_breaks: JinkouBranchBreaks | None = None
    calendar_policy: RenCalendarPolicy | None = None
    ruleset: RenRuleset | None = None

    @model_validator(mode="after")
    def _validate_course(self, info: ValidationInfo) -> JinkouCourse:
        align_branch_breaks(self)
        dump = _dump(self)
        validate_relation_anchors(dump)
        validate_pattern_anchors(dump)
        align_branch_stars(dump)
        if not (info.context and info.context.get("full_result")):
            validate_strength_evidence(dump)
        by_label = {r.label: r for r in self.rows or [] if r.label is not None}
        natal = (
            self.relations.si_jue.natal
            if self.relations and self.relations.si_jue
            else None
        )
        gen_row = by_label.get("将神")
        if natal is not None and gen_row is not None and gen_row.content is not None:
            _req(
                "left_branch" not in natal.model_fields_set
                or natal.left_branch == gen_row.content,
                "将命大绝须使用同次四位的将神支",
            )
        if (
            self.definition_evidence is not None
            and self.definition_evidence.hour_branch is not None
            and self.rows is not None
            and self.overview is not None
            and self.overview.is_diurnal is not None
            and self.stem_relations is not None
            and self.stem_relations.day_stem is not None
        ):
            rows_d = [_dump(r) for r in self.rows]
            if (
                len(rows_d) == 4
                and all(
                    all(k in r for k in ("label", "content", "element")) for r in rows_d
                )
                and rows_d[1].get("intrinsic_ganzhi")
            ):
                compare_present_definition_facts(
                    _dump(self.definition_evidence),
                    definition_evidence(
                        day_stem=self.stem_relations.day_stem,
                        hour_branch=self.definition_evidence.hour_branch,
                        is_diurnal=self.overview.is_diurnal,
                        rows=rows_d,
                    ),
                )
        if self.stem_relations is not None and self.rows is not None:
            for label, node in (
                ("贵神", self.stem_relations.god),
                ("将神", self.stem_relations.general),
            ):
                row = by_label.get(label)
                if row is not None and node is not None:
                    for nf, rf in (
                        ("branch", "content"),
                        ("name", "shenjiang"),
                        ("dun_stem", "dun_stem"),
                        ("branch_element", "element"),
                        ("branch_xun_kong", "xun_kong"),
                        ("branch_si_da_kong", "si_da_kong"),
                    ):
                        _eq(
                            getattr(node, nf),
                            getattr(row, rf),
                            "遁干证据与原四位的同次事实不一致",
                        )
            if (god := by_label.get("贵神")) is not None:
                _eq(
                    god.intrinsic_ganzhi,
                    self.stem_relations.guishen_intrinsic_ganzhi,
                    "贵神固有干支与遁干证据不一致",
                )
        return self


def _align_natal_branches(
    boards: Sequence[Mapping[str, object]],
    meta: Mapping[str, object],
    *,
    strict: bool = True,
    branch_msg: str = "本命另课与本次占时、本命来源或课盘依据不一致",
    src_msg: str = "本命另课与本次占时、本命来源或课盘依据不一致",
) -> None:
    for board in boards:
        rel = board.get("relations")
        sj = rel.get("si_jue") if isinstance(rel, dict) else None
        natal = sj.get("natal") if isinstance(sj, dict) else None
        if not isinstance(natal, dict):
            continue
        if "right_branch" in natal and "natal_branch" in meta:
            _cmp(meta["natal_branch"], natal["right_branch"], branch_msg, strict=strict)
        if "input_source" in natal and "natal_branch_source" in meta:
            exp_src = (
                "not_provided"
                if meta["natal_branch_source"] == "missing"
                else meta["natal_branch_source"]
            )
            _cmp(exp_src, natal["input_source"], src_msg, strict=strict)


def _align_child_context(
    parent: Mapping[str, object],
    child: Mapping[str, object],
    *,
    strict: bool,
    cal_msg: str,
    ov_msg: str,
) -> None:
    if "calendar_policy" in parent and "calendar_policy" in child:
        _cmp(
            parent["calendar_policy"], child["calendar_policy"], cal_msg, strict=strict
        )
    main, ov = parent.get("overview"), child.get("overview")
    if isinstance(main, dict) and isinstance(ov, dict):
        if strict:
            _cmp(ov, {k: main[k] for k in _SHARED_OV_KEYS if k in main}, ov_msg)
        else:
            for k in _SHARED_OV_KEYS:
                if k in main and k in ov:
                    _cmp(main[k], ov[k], ov_msg, strict=False)


def expected_natal_metadata(value: Mapping[str, object]) -> dict[str, object] | None:
    if not {"birth_year_ganzhi", "natal_branch", "natal_branch_source"} <= value.keys():
        return None
    src = value["natal_branch_source"]
    _req(isinstance(src, str) and src in _NATAL_SOURCES, "本命另课来源无效")
    bygz, nb = value["birth_year_ganzhi"], value["natal_branch"]
    return natal_course_metadata(
        bygz if isinstance(bygz, str) else None,
        nb if src == "explicit_natal_branch" and isinstance(nb, str) else None,
        natal_branch_source=str(src),
    )


def validate_natal_course(parent: Mapping[str, object]) -> None:
    val = parent.get("natal_course")
    if val is None:
        return
    _req(isinstance(val, dict), "本命另课须为资料对象")
    if not isinstance(val, dict):
        return
    exp = expected_natal_metadata(val)
    if exp is not None:
        _cn({k: v for k, v in val.items() if k != "course"}, exp, reject_extra=True)
    child = val.get("course")
    _req(child is None or isinstance(child, dict), "本命另课课盘须为对象或未知")
    has_child = isinstance(child, dict) and bool(child)
    if "status" in val and "course" in val:
        _req(
            has_child == (val["status"] == "calculated"),
            "本命未知不能生成另课，明确已算不能丢失另课",
        )
    annual = parent.get("year_fate")
    if isinstance(annual, dict):
        _cn(
            val,
            {
                k: annual[k]
                for k in ("birth_year_ganzhi", "natal_branch", "natal_branch_source")
                if k in annual
            },
        )
    _align_natal_branches(
        [parent, child] if has_child and isinstance(child, dict) else [parent], val
    )
    if not has_child or not isinstance(child, dict):
        return
    _req(
        not any(k in child for k in ("year_fate", "natal_course")),
        "本命另课不得递归另起年命课",
    )
    ov = child.get("overview")
    if isinstance(ov, dict):
        if "di_fen" in ov and "natal_branch" in val:
            _cn(ov["di_fen"], val["natal_branch"])
        if "di_fen_source" in ov:
            _cn(ov["di_fen_source"], "natal_branch_derived_course", reject_extra=True)
    _align_child_context(
        parent,
        child,
        strict=True,
        cal_msg="本命另课与本次占时、本命来源或课盘依据不一致",
        ov_msg="本命另课与本次占时、本命来源或课盘依据不一致",
    )


def require_complete_natal_course(parent: Mapping[str, object]) -> None:
    val = parent.get("natal_course")
    _req(isinstance(val, dict), "完整金口诀须保留可空的本命另课资料")
    if not isinstance(val, dict):
        return
    exp = expected_natal_metadata(val)
    _req(
        exp is not None and set(exp) | {"course"} == set(val),
        "完整本命另课缺少输入、来源或范围说明",
    )
    validate_natal_course(parent)
    course = val["course"]
    if isinstance(course, dict) and course:
        ov = course.get("overview")
        _req(
            isinstance(ov, dict) and {"di_fen", "di_fen_source"} <= ov.keys(),
            "完整本命另课须保留派生地分",
        )


class JinkouYearFate(_CourseMeta):
    method_id: Literal["jingben_birth_xun_year_fate_v1"] | None = None
    birth_xun: str | None = None
    gender: str | None = None
    age_ordinal: int | None = Field(default=None, strict=True, ge=1, le=150)
    age_basis: (
        Literal["explicit_one_based_ordinal", "derived_from_birth_date"] | None
    ) = None
    course_basis: Literal["annual_branch_as_ground_reading"] | None = None
    start_ganzhi: str | None = None
    direction: Literal["顺", "逆"] | None = None
    ganzhi: str | None = None
    branch: str | None = None
    age_boundary_classically_verified: Literal[False] | None = None
    comprehensive_year_fate_adjudicated: Literal[False] | None = None
    relation_adjudication: Literal["unresolved_course_stem_reference"] | None = None
    relation_note: str | None = None

    @field_validator(
        "age_boundary_classically_verified",
        "birth_year_calendar_boundary_verified",
        "comprehensive_year_fate_adjudicated",
        "course_ground_is_observed",
        mode="before",
    )
    @classmethod
    def _coerce(cls, v: object) -> bool | None:
        return coerce_bool_or_false(v)

    @model_validator(mode="after")
    def ordinal_and_course_agree(self) -> JinkouYearFate:
        if {"birth_year_ganzhi", "age_ordinal", "gender"} <= self.model_fields_set:
            exp = ordinal_year_fate(
                birth_year_ganzhi=self.birth_year_ganzhi,
                age=self.age_ordinal,
                gender=self.gender,
                age_basis=self.age_basis or "explicit_one_based_ordinal",
            )
            act = _dump(self)
            _req(
                all(act[k] == exp[k] for k in act.keys() & exp.keys()),
                "京本行年事实与所给出生年干支、岁序及性别不一致",
            )
        if (
            self.birth_year_ganzhi is not None
            and "natal_branch" in self.model_fields_set
        ):
            _req(
                confirmed_natal_branch(
                    self.birth_year_ganzhi, self.natal_branch, self.age_ordinal
                )
                == self.natal_branch,
                "行年层的本命支须来自明确出生年支",
            )
        has_course = self.course is not None and bool(self.course.model_fields_set)
        if "course" in self.model_fields_set and self.status is not None:
            _req(
                has_course == (self.status == "calculated"),
                "资料缺失不能返回已算行年课，已算行年不能丢失课盘",
            )
        if has_course and self.course is not None:
            if (ov := self.course.overview) is not None:
                _eq(ov.di_fen, self.branch, "行年课的地分必须是本次行年支")
                _eq(
                    ov.di_fen_source,
                    "annual_branch_derived_course",
                    "行年另课地分来自行年支，不是已观测或直接指定方位",
                )
            _req(
                (self.course.model_extra or {}).get("year_fate") is None,
                "行年另课不递归产生另一层行年",
            )
        return self


class JinkouNatalCourse(_CourseMeta):
    method_id: Literal["jingben_natal_branch_course_v1"] | None = None
    course_basis: Literal["natal_branch_as_ground_reading"] | None = None
    comprehensive_judgement: None = None
    basis: str | None = None

    @field_validator(
        "course_ground_is_observed",
        "birth_year_calendar_boundary_verified",
        mode="before",
    )
    @classmethod
    def _coerce(cls, v: object) -> bool | None:
        return coerce_bool_or_false(v)

    @model_validator(mode="after")
    def _v(self) -> JinkouNatalCourse:
        validate_natal_course({"natal_course": _dump(self)})
        return self


class Jinkou(JinkouCourse):
    year_fate: JinkouYearFate | None = None
    natal_course: JinkouNatalCourse | None = None
    birth_year_derivation: dict[str, object] | None = None

    @model_validator(mode="after")
    def _validate_attached_courses(self) -> Jinkou:
        dump = _dump(self)
        validate_natal_course(dump)
        yf = self.year_fate
        if yf is None:
            return self
        yf_d = _dump(yf)
        child_d = _dump(yf.course) if yf.course is not None else None
        _align_natal_branches(
            [dump, child_d] if child_d else [dump],
            yf_d,
            strict=False,
            branch_msg="行年与本课大绝须使用同一明确本命支",
            src_msg="本命支来源须与明确输入事实一致",
        )
        if child_d:
            _align_child_context(
                dump,
                child_d,
                strict=False,
                cal_msg="行年另课须保留同次分析历法口径",
                ov_msg="行年另课须保留本次月将与显式昼夜选择",
            )
        return self
