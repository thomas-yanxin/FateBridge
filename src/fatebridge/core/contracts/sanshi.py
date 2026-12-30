"""Output contracts and cross-chart anchor validators for Ren and Sanshi."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Literal

from pydantic import BaseModel, JsonValue, ValidationInfo, model_validator

from fatebridge.core.contracts._sanshi_validation import (
    as_mapping,
    assert_same_field,
)
from fatebridge.core.contracts._sanshi_validation import get_nested as _get
from fatebridge.core.contracts._sanshi_validation import has_field as _has
from fatebridge.core.contracts._sanshi_validation import (
    require_branch,
    require_stem,
    valid_ganzhi,
)
from fatebridge.core.contracts.base import (
    FULL_FACT,
    AuditOutput,
    PartialOutput,
    ProjectedOutput,
)
from fatebridge.core.contracts.common import (
    CalendarContext,
    FourPillars,
    SanShiAnalysisContext,
)
from fatebridge.core.contracts.jinkou import (
    Jinkou,
    JinkouOverview,
    JinkouRow,
    align_branch_breaks,
    require_complete_branch_stars,
    require_complete_natal_course,
    require_complete_pattern_anchors,
    require_complete_relations,
    require_complete_strength_evidence,
)
from fatebridge.core.contracts.liuren import (
    Liuren,
    LiurenLesson,
    LiurenTransmissions,
    Runyear,
    align_branch_relations,
    align_cross_harmony,
    align_day_placements,
    align_god_yin,
    align_progression,
    align_seasonal,
    require_complete_branch_relations,
    require_complete_course_conditions,
    require_complete_cross_harmony,
    require_complete_day_placements,
    require_complete_emptiness,
    require_complete_god_yin,
    require_complete_nominal_seasonal,
    require_complete_ordered_patterns,
    require_complete_progression,
    require_complete_published_dates,
    require_complete_seasonal,
    validate_selection,
)
from fatebridge.core.contracts.qimen import Qimen
from fatebridge.core.contracts.taiyi import Taiyi
from fatebridge.core.metaphysics.common import (
    BRANCH_ZH_TO_SLUG,
    GUI_REN_SEQUENCE,
    YUE_JIANG_NAMES,
    liuqin_against_day,
    status_against_anchor,
)
from fatebridge.core.metaphysics.jinkou.board import (
    _build_guishen_mapping,
    _jinkou_pick_use_position,
)
from fatebridge.core.metaphysics.jinkou.patterns import (
    GUISHEN_IDENTITIES,
    wuzidun_stem,
)
from fatebridge.core.metaphysics.liuren.board import _liuren_month_general_on_hour
from fatebridge.core.metaphysics.liuren.stars import (
    life_stage_cycle,
    nominal_seasonal_evidence,
)
from fatebridge.core.metaphysics.ren_calendar import xun_dun_stems
from fatebridge.core.metaphysics.ren_diurnal import resolve_diurnal
from fatebridge.core.metaphysics.ren_gods import noble_start
from fatebridge.core.receipt_models import Object, RunMetadata
from fatebridge.utils.data import (
    BRANCH_CONFLICTS,
    EARTHLY_BRANCHES,
    HEAVENLY_STEMS,
    branch_element_text,
    kongwang_for_ganzhi,
    rotate_sequence,
    stem_element_text,
    xun_head_for_ganzhi,
)

__all__ = [
    "CorrespondenceLiuren",
    "CorrespondenceLiurenCandidate",
    "CorrespondenceQimen",
    "CorrespondenceRuleset",
    "JinkouOutput",
    "LiurenChartOutput",
    "LiurenYearlyTimingOutput",
    "NobleSourceAssessment",
    "NobleSourceComparison",
    "PalaceCorrespondence",
    "PalaceCorrespondences",
    "REN_ANCHOR_TOOLS",
    "RenAnchoredOutput",
    "SanshiCombinedChartOutput",
    "SanshiFact",
    "SanshiSynthesis",
    "require_complete_ren_anchors",
]

POSITIONS = ("人元", "贵神", "将神", "地分")
REN_ANCHOR_TOOLS = frozenset({"jinkou", "liuren", "sanshi_combined_chart"})
_MSG = "六壬金口诀同次计算依据不一致"
_LR_DAY = (
    "calendar_policy.effective_day_ganzhi",
    "emptiness_evidence.day_ganzhi",
    "auxiliary_stars.day_ganzhi",
    "transmission_relations.day_ganzhi",
)
_LR_REQ = (
    *_LR_DAY,
    "month_general.branch",
    "xun_head",
    "kongwang",
    "life_stages.day_stem",
    "auxiliary_stars.month_building_branch",
    "transmission_relations.rows",
    "transmission_relations.rules",
    "transmission_relations.trines",
    "meta.guiren_profile",
    "meta.is_diurnal",
    "meta.diurnal_evidence.hour_branch",
)
_JK_REQ = (
    "calendar_policy.effective_day_ganzhi",
    "stem_relations.day_stem",
    "definition_evidence.day_stem",
    "definition_evidence.hour_branch",
    "definition_evidence.day_night_candidates",
    "definition_evidence.ding_routes",
    "overview.di_fen",
    "overview.month_general.branch",
    "overview.is_diurnal",
    "overview.diurnal_evidence.hour_branch",
    "rows",
    "relations.si_jue.natal.left_branch",
    "relations.si_jue.natal.status",
    "relations.si_jue.natal.input_source",
    "relations.si_jue.unavailable",
)
_ANNUAL_KEYS = (
    "method_id",
    "status",
    "birth_year_ganzhi",
    "birth_xun",
    "gender",
    "age_ordinal",
    "age_basis",
    "course_basis",
    "start_ganzhi",
    "direction",
    "ganzhi",
    "branch",
    "missing_inputs",
    "natal_branch",
    "natal_branch_source",
    "source_section",
    "course",
)
_LR_COMPLETE_FNS = (
    require_complete_seasonal,
    require_complete_nominal_seasonal,
    require_complete_ordered_patterns,
    require_complete_course_conditions,
    require_complete_day_placements,
    require_complete_cross_harmony,
    require_complete_progression,
    require_complete_branch_relations,
)
_JK_COMPLETE_FNS = (
    require_complete_strength_evidence,
    require_complete_pattern_anchors,
    require_complete_branch_stars,
    require_complete_relations,
)


class CorrespondenceQimen(PartialOutput):
    source_path: str | None = None
    index: int | None = None
    trigram: str | None = None
    star: str | None = None
    door: str | None = None
    god: str | None = None
    hosted_stars: list[str] | None = None


class CorrespondenceLiurenCandidate(PartialOutput):
    source_path: str | None = None
    earth_branch: str | None = None
    sky_branch: str | None = None
    god: str | None = None


class CorrespondenceLiuren(CorrespondenceLiurenCandidate):
    status: str | None = None
    reason: str | None = None
    sector_candidates: list[CorrespondenceLiurenCandidate] | None = None


class PalaceCorrespondence(PartialOutput):
    marker: str | None = None
    taiyi_source_path: str | None = None
    taiyi_number: int | None = None
    taiyi_palace: str | None = None
    trigram: str | None = None
    direction: str | None = None
    qimen: CorrespondenceQimen | None = None
    liuren: CorrespondenceLiuren | None = None


class CorrespondenceRuleset(AuditOutput):
    id: str | None = None
    version: str | None = None
    conformance: str | None = None


class PalaceCorrespondences(PartialOutput):
    ruleset: CorrespondenceRuleset | None = None
    corner_lodging: str | None = None
    entries: list[PalaceCorrespondence] | None = None


class SanshiFact(PartialOutput):
    technique: str | None = None
    field: str | None = None
    value: JsonValue | None = None


class NobleSourceComparison(PartialOutput):
    source_id: str | None = None
    source_edition: str | None = None
    source_branch: str | None = None
    matches: bool | None = None


class NobleSourceAssessment(PartialOutput):
    ruleset_id: str | None = None
    ruleset_version: str | None = None
    taiyi_mode: str | None = None
    status: str | None = None
    day_stem: str | None = None
    is_diurnal: bool | None = None
    actual_profile: str | None = None
    actual_start_branch: str | None = None
    comparisons: list[NobleSourceComparison] | None = None


class SanshiSynthesis(PartialOutput):
    method: str | None = None
    status: str | None = None
    time_scopes: dict[str, str] | None = None
    common_input: dict[str, str] | None = None
    facts: list[SanshiFact] | None = None
    palace_correspondences: PalaceCorrespondences | None = None
    noble_source_assessment: NobleSourceAssessment | None = None


def _same(obj: object, field: str, expected: object) -> None:
    assert_same_field(obj, field, expected, message=_MSG)


def _branch(value: object) -> str | None:
    return require_branch(value, message="六壬金口诀支位须为十二地支")


def _stem(value: object) -> str | None:
    return require_stem(value, message="六壬金口诀日干须为十天干")


def _day(pillars: object) -> str | None:
    a, b = _stem(_get(pillars, "day", "stem")), _branch(_get(pillars, "day", "branch"))
    if a is None or b is None:
        return None
    valid_ganzhi(a + b, message="六壬金口诀占日须为有效六十甲子")
    return a + b


def _diurnal(holder: object, hour: str | None) -> bool | None:
    ev = _get(holder, "diurnal_evidence")
    if hour is not None:
        _same(ev, "hour_branch", hour)
        if (
            _has(ev, "explicit_choice")
            and _get(ev, "diurnal_mode") != "sunrise_sunset"
            and _get(ev, "selection_source") != "sunrise_sunset_ephemeris"
        ):
            rc = _get(ev, "explicit_choice")
            if rc is not None and type(rc) is not bool:
                raise ValueError("is_diurnal 必须是布尔选择或省略")
            exp = resolve_diurnal(hour, rc)
            for k in ("is_diurnal", "selection_source"):
                _same(ev, k, exp[k])
            _same(holder, "is_diurnal", exp["is_diurnal"])
    chosen = _get(holder, "is_diurnal")
    if chosen is not None:
        _same(ev, "is_diurnal", chosen)
    else:
        chosen = _get(ev, "is_diurnal")
    if chosen is not None and not isinstance(chosen, bool):
        raise ValueError("六壬金口诀昼夜选择须为布尔值")
    return chosen


def _jinkou(board: object, pillars: object, liuren: object) -> None:
    if board is None:
        return
    day = _day(pillars)
    dstem = _stem(_get(pillars, "day", "stem"))
    dbr = _branch(_get(pillars, "day", "branch"))
    month = _branch(_get(pillars, "month", "branch"))
    year = _branch(_get(pillars, "year", "branch"))
    hour = _branch(_get(pillars, "hour", "branch"))
    ov = _get(board, "overview")
    chosen = _diurnal(ov, hour)
    for k, v in (
        ("branch_stars.year_branch", year),
        ("branch_stars.month_building_branch", month),
        ("branch_stars.day_ganzhi", day),
        ("stem_relations.day_stem", dstem),
        ("definition_evidence.day_stem", dstem),
        ("definition_evidence.hour_branch", hour),
        ("definition_evidence.selected_is_diurnal", chosen),
        ("calendar_policy.effective_day_ganzhi", day),
        ("qi_evidence.day_branch", dbr),
        ("combinations.day_branch", dbr),
        ("relations.calendar.day_branch", dbr),
        ("qi_evidence.month_building_branch", month),
        ("combinations.month_branch", month),
        ("relations.calendar.year_branch", year),
    ):
        if v is not None:
            _same(board, k, v)
    if day is not None:
        _same(ov, "xun_head", xun_head_for_ganzhi(day))
        _same(ov, "kongwang", kongwang_for_ganzhi(day))
    gen = _branch(_get(ov, "month_general", "branch"))
    att = _branch(_get(liuren, "month_general", "branch"))
    if att is not None:
        _same(ov, "month_general.branch", att)
        gen = att
    rows = _get(board, "rows")
    if rows is None:
        return
    if not isinstance(rows, list) or len(rows) != 4:
        raise ValueError("金口诀四位数组须保留四个位置")
    by_role = dict(zip(POSITIONS, rows))
    contents: dict[str, str] = {}
    empty_ph = (
        {"甲子": "水", "甲午": "水", "甲寅": "金", "甲申": "金"}.get(
            xun_head_for_ganzhi(day)
        )
        if day is not None
        else None
    )
    kw = kongwang_for_ganzhi(day)[:2] if day is not None else ()
    for label, row in by_role.items():
        _same(row, "label", label)
        val = _get(row, "content")
        if val is None:
            continue
        seq = HEAVENLY_STEMS if label == "人元" else EARTHLY_BRANCHES
        if not isinstance(val, str) or val not in seq:
            raise ValueError("金口诀人元须为干，神将地分须为支")
        contents[label] = val
        ph = stem_element_text(val) if label == "人元" else branch_element_text(val)
        _same(row, "element", ph)
        _same(row, "polarity", "阳" if seq.index(val) % 2 == 0 else "阴")
        if month is not None:
            _same(
                row,
                "seasonal_power",
                status_against_anchor(branch_element_text(month), ph),
            )
            _same(
                row, "month_break", label != "人元" and val == BRANCH_CONFLICTS[month]
            )
        if day is not None:
            _same(row, "xun_kong", label != "人元" and val in kw)
            _same(row, "si_da_kong", ph == empty_ph)
        if dstem is not None and label in ("贵神", "将神"):
            _same(row, "dun_stem", wuzidun_stem(dstem, val))
    ground = _branch(_get(ov, "di_fen"))
    if contents.get("地分") is not None:
        _same(ov, "di_fen", contents["地分"])
        ground = contents["地分"]
    if dstem is not None and ground is not None:
        _same(by_role["人元"], "content", wuzidun_stem(dstem, ground))
    if ground is not None:
        _same(ov, "guishen.earth_branch", ground)
    if None not in (dstem, ground, hour, chosen):
        assert dstem and ground and hour and chosen is not None
        start, mapping = _build_guishen_mapping(dstem, hour, chosen)
        gname = mapping[ground]
        _same(by_role["贵神"], "shenjiang", gname)
        _same(ov, "guishen.name", gname)
        _same(ov, "guishen.start_branch", start)
        _same(ov, "guishen.direction", "逆" if start in "巳午未申酉戌" else "顺")
    gv = _get(by_role["贵神"], "shenjiang")
    if gv is not None:
        if not isinstance(gv, str) or gv not in GUISHEN_IDENTITIES:
            raise ValueError("金口诀贵神须为所选本的十二贵神")
        intr = GUISHEN_IDENTITIES[gv]
        for k, v in (("content", intr[1]), ("intrinsic_ganzhi", intr)):
            _same(by_role["贵神"], k, v)
        for k, v in (
            ("guishen.name", gv),
            ("guishen.branch", intr[1]),
            ("guishen.intrinsic_ganzhi", intr),
        ):
            _same(ov, k, v)
        _same(board, "stem_relations.guishen_intrinsic_ganzhi", intr)
    if gen is not None and ground is not None and hour is not None:
        loc = EARTHLY_BRANCHES[
            (
                EARTHLY_BRANCHES.index(gen)
                + EARTHLY_BRANCHES.index(ground)
                - EARTHLY_BRANCHES.index(hour)
            )
            % 12
        ]
        _same(by_role["将神"], "content", loc)
        _same(by_role["将神"], "shenjiang", YUE_JIANG_NAMES[loc])
        _same(ov, "yuejiang.branch", loc)
        _same(ov, "yuejiang.name", YUE_JIANG_NAMES[loc])
    if len(contents) == 4:
        inputs = [
            {
                "label": k,
                "polarity": (
                    "阳"
                    if (HEAVENLY_STEMS if k == "人元" else EARTHLY_BRANCHES).index(v)
                    % 2
                    == 0
                    else "阴"
                ),
            }
            for k, v in contents.items()
        ]
        use, _, _ = _jinkou_pick_use_position(inputs)
        _same(ov, "use_position", use)
        _same(board, "use_evidence.polarity_position", use)
        for label, row in by_role.items():
            _same(row, "is_use", label == use)


def _liuren(
    board: object, pillars: object, runyear: object = None, *, complete: bool = False
) -> None:
    align_god_yin(board, pillars, runyear)
    align_seasonal(board, pillars)
    if board is None:
        return
    day = _day(pillars)
    if not complete and all(_get(board, *p.split(".")) is None for p in _LR_DAY):
        validate_selection(as_mapping(board), day)
    align_branch_relations(board, pillars)
    align_progression(board, pillars)
    align_day_placements(board, day)
    align_cross_harmony(board, day)
    stem = _stem(_get(pillars, "day", "stem"))
    month = _branch(_get(pillars, "month", "branch"))
    hour = _branch(_get(pillars, "hour", "branch"))
    if month is not None:
        trines = _get(board, "transmission_relations", "trines")
        for tr in trines if isinstance(trines, list) else ():
            ev = _get(tr, "nominal_seasonal_evidence")
            has_ev = (
                bool(ev.model_fields_set) if isinstance(ev, BaseModel) else bool(ev)
            )
            el = _get(tr, "nominal_element") or _get(ev, "nominal_element")
            if has_ev and isinstance(el, str) and el in ("木", "火", "金", "水"):
                for k, v in nominal_seasonal_evidence(month, el).items():
                    _same(ev, k, v)
    meta = _get(board, "meta")
    chosen = _diurnal(meta, hour)
    if day is not None:
        for p in _LR_DAY:
            _same(board, p, day)
        _same(board, "xun_head", xun_head_for_ganzhi(day))
        _same(board, "kongwang", kongwang_for_ganzhi(day))
        _same(runyear, "year_fate.day_ganzhi", day)
    for src, tgt in (
        ("year", "year_branch"),
        ("month", "month_building_branch"),
        ("hour", "hour_branch"),
    ):
        if (br := _branch(_get(pillars, src, "branch"))) is not None:
            _same(board, f"emptiness_evidence.{tgt}", br)
    stages = life_stage_cycle(stem) if stem is not None else None
    if stem is not None and stages is not None:
        _same(board, "life_stages.day_stem", stem)
        _same(
            board,
            "life_stages.stage_by_branch",
            {BRANCH_ZH_TO_SLUG[b]: s for b, s in stages.items()},
        )
    if month is not None:
        _same(board, "auxiliary_stars.month_building_branch", month)
        _same(
            board,
            "auxiliary_stars.nominal_month",
            (EARTHLY_BRANCHES.index(month) - 2) % 12 + 1,
        )
        _same(board, "month_building_element", branch_element_text(month))
    gen = _branch(_get(board, "month_general", "branch"))
    if gen is not None:
        _same(board, "emptiness_evidence.month_general_branch", gen)
    sky = (
        _liuren_month_general_on_hour(hour_branch=hour, month_general_branch=gen)
        if hour and gen
        else None
    )
    earth = {v: k for k, v in sky.items()} if sky is not None else None
    empty_rows = _get(board, "emptiness_evidence", "rows")
    if sky is not None and isinstance(empty_rows, list):
        for row in empty_rows:
            if (seat := _branch(_get(row, "earth_branch"))) is not None:
                _same(row, "sky_branch", sky[seat])
    gods = None
    prof = _get(meta, "guiren_profile")
    if None not in (stem, chosen, sky, prof) and earth is not None:
        assert stem and chosen is not None
        if prof not in ("liuren_common_v1", "tanyuan_xieji_v1"):
            raise ValueError("六壬贵人表配置未知")
        start = noble_start(stem, chosen, prof)
        gods = dict(
            zip(
                rotate_sequence(
                    EARTHLY_BRANCHES, start, reverse=earth[start] in "巳午未申酉戌"
                ),
                GUI_REN_SEQUENCE,
            )
        )
        _same(meta, "guiren_earth_branch", earth[start])
    twelve = _get(board, "twelve_board")
    for row in twelve if isinstance(twelve, list) else ():
        seated, br = _branch(_get(row, "earth_branch")), _branch(
            _get(row, "sky_branch")
        )
        if seated is not None and sky is not None:
            _same(row, "sky_branch", sky[seated])
        if br is not None and gods is not None:
            _same(row, "god", gods[br])
    dun = xun_dun_stems(day) if day is not None else None
    for name in ("initial", "middle", "final"):
        node = _get(board, "three_transmissions", name)
        br, seated = _branch(_get(node, "branch")), _branch(_get(node, "earth_branch"))
        if br is not None:
            if dun is not None:
                val = dun.get(br)
                _same(node, "dun_stem", val)
                _same(node, "ganzhi", val + br if val is not None else None)
                _same(node, "xun_kong", br not in dun)
            if earth is not None:
                _same(node, "earth_branch", earth[br])
            if gods is not None:
                _same(node, "god", gods[br])
            if stages is not None:
                _same(node, "day_stem_life_stage", stages[br])
            if stem is not None:
                _same(
                    node,
                    "relation",
                    liuqin_against_day(
                        stem_element_text(stem), branch_element_text(br)
                    ),
                )
        if seated is not None:
            if dun is not None:
                _same(node, "seated_kong", seated not in dun)
            if stages is not None:
                _same(node, "seated_day_stem_life_stage", stages[seated])


class RenAnchoredOutput(PartialOutput):
    @model_validator(mode="after")
    def shared_ren_calculation_anchors(self, info: ValidationInfo) -> RenAnchoredOutput:
        complete = bool(info.context and info.context.get("full_result"))
        pillars = _get(self, "four_pillars")
        board = self if isinstance(self, Liuren) else _get(self, "liuren")
        _liuren(board, pillars, _get(self, "runyear"), complete=complete)
        jk = self if isinstance(self, Jinkou) else _get(self, "jinkou")
        for target in (
            jk,
            _get(jk, "year_fate", "course"),
            _get(jk, "natal_course", "course"),
        ):
            _jinkou(target, pillars, board)
        return self


def _require_paths(obj: object, paths: tuple[str, ...]) -> None:
    for path in paths:
        if _get(obj, *path.split(".")) is None:
            raise ValueError(f"完整六壬金口诀输出缺少计算依据：{path}")


def require_complete_ren_anchors(
    key: str, result: Mapping[str, object], *, _year_course: bool = False
) -> None:
    """Only full service output: projection models deliberately stay partial."""
    if key not in REN_ANCHOR_TOOLS:
        return

    def _check_liuren(obj: object) -> None:
        if not isinstance(obj, Mapping):
            raise ValueError("完整六壬金口诀输出缺少主盘依据")
        require_complete_god_yin(obj)
        yin = _get(obj, "god_yin", "year_fate_uppers")
        natal_e: object = None
        annual_e: object = None
        if key == "liuren" and _get(result, "runyear") is not None:
            if _get(result, "runyear", "status") == "boundary_ambiguous":
                cands = _get(result, "runyear", "birth_year_candidates")
                if not isinstance(cands, list) or len(cands) < 2:
                    raise ValueError("交界未定六壬流年须保留所有候选出生年与行年")
                if yin != {"natal": None, "annual": None}:
                    raise ValueError("交界未定时类神阴神不应单择年命上神")
            else:
                if not isinstance(yin, Mapping):
                    raise ValueError("完整类神阴神须保留同次年命上神及可空年命事实")
                for role in ("natal", "annual"):
                    pl = _get(result, "runyear", "year_fate", role)
                    if not isinstance(pl, dict) or "sky_branch" not in pl:
                        raise ValueError("完整类神阴神须保留同次年命上神及可空年命事实")
                    if yin[role] != pl["sky_branch"]:
                        raise ValueError("完整类神阴神不能替换同次年命上神")
                natal_e = _get(result, "runyear", "year_fate", "natal", "earth_branch")
                annual_e = _get(
                    result, "runyear", "year_fate", "annual", "earth_branch"
                )
        elif (
            key == "liuren"
            and _get(result, "runyear") is None
            and _get(result, "birth_year_derivation") is not None
        ):
            nb = _get(result, "birth_year_derivation", "natal_branch")
            natal_e = nb if isinstance(nb, str) else None
            twelve = _get(obj, "twelve_board")
            exp_n = (
                next(
                    (
                        _get(r, "sky_branch")
                        for r in twelve
                        if _get(r, "earth_branch") == natal_e
                    ),
                    None,
                )
                if isinstance(twelve, list) and natal_e is not None
                else None
            )
            if yin != {"natal": exp_n, "annual": None}:
                raise ValueError("完整类神阴神须保留由 birth_date 推导的本命上神")
        elif yin != {"natal": None, "annual": None}:
            raise ValueError("未提供六壬年命计算的入口不能给阴神编造年命上神")
        for fn in _LR_COMPLETE_FNS:
            fn(obj)
        require_complete_published_dates(_get(obj, "calendar_policy"))
        require_complete_emptiness(
            obj,
            natal=natal_e if isinstance(natal_e, str) else None,
            annual=annual_e if isinstance(annual_e, str) else None,
        )
        _require_paths(obj, _LR_REQ)
        validate_selection(obj, complete=True)

    if not _year_course:
        _require_paths(
            _get(result, "four_pillars"),
            tuple(
                f"{r}.{k}"
                for r in ("year", "month", "day", "hour")
                for k in ("stem", "branch")
            ),
        )
        target = (
            _get(result, "liuren")
            if (key != "liuren" or _get(result, "runyear") is not None)
            else result
        )
        if key != "jinkou" or target is not None:
            _check_liuren(target)
    if (
        key == "liuren"
        and _get(result, "runyear") is not None
        and _get(result, "runyear", "status") != "boundary_ambiguous"
    ):
        _require_paths(result, ("runyear.year_fate.day_ganzhi",))
    if key != "jinkou":
        return
    align_branch_breaks(result, complete=True)
    require_complete_published_dates(
        _get(result, "calendar_context", "ren_calendar_policy")
        or result.get("calendar_policy")
    )
    for fn in _JK_COMPLETE_FNS:
        fn(result)
    _require_paths(result, _JK_REQ)
    natal = _get(result, "relations", "si_jue", "natal")
    if not isinstance(natal, dict) or any(
        k not in natal for k in ("right_branch", "matched", "element")
    ):
        raise ValueError("完整金口诀须保留大绝的本命支及可空判定")
    if _year_course:
        return
    require_complete_natal_course(result)
    annual = _get(result, "year_fate")
    if not isinstance(annual, dict) or any(k not in annual for k in _ANNUAL_KEYS):
        raise ValueError("完整金口诀须保留京本行年资料及可空另课")
    for child, is_annual in (
        (_get(result, "natal_course", "course"), False),
        (annual.get("course"), True),
    ):
        if isinstance(child, Mapping) and child:
            if is_annual:
                _require_paths(child, ("overview.di_fen_source",))
            payload: dict[str, object] = dict(child)
            if "calendar_context" in result:
                payload["calendar_context"] = result["calendar_context"]
            require_complete_ren_anchors(key, payload, _year_course=True)


class _RenOutputBase(ProjectedOutput, RenAnchoredOutput):
    run_metadata: RunMetadata | None = None
    analysis_context: SanShiAnalysisContext | None = None
    analysis_type: str | None = None
    four_pillars: FourPillars | None = None


class _RenCalendarOutputBase(_RenOutputBase):
    calendar_context: CalendarContext | None = None


class LiurenChartOutput(_RenCalendarOutputBase, Liuren):
    four_lessons: Annotated[list[LiurenLesson] | None, FULL_FACT] = None
    three_transmissions: Annotated[LiurenTransmissions | None, FULL_FACT] = None


class LiurenYearlyTimingOutput(_RenCalendarOutputBase):
    coverage: Object | None = None
    liuren: Annotated[Liuren | None, FULL_FACT] = None
    runyear: Annotated[Runyear | None, FULL_FACT] = None


class LiurenUnifiedOutput(_RenCalendarOutputBase, Liuren):
    status: Literal["complete", "partial"] | None = None
    unavailable_fields: list[str] | None = None
    analysis_context: Annotated[SanShiAnalysisContext | None, FULL_FACT] = None
    coverage: Object | None = None
    four_lessons: list[LiurenLesson] | None = None
    three_transmissions: LiurenTransmissions | None = None
    liuren: Liuren | None = None
    runyear: Runyear | None = None


class JinkouOutput(_RenCalendarOutputBase, Jinkou):
    overview: Annotated[JinkouOverview | None, FULL_FACT] = None
    rows: Annotated[list[JinkouRow] | None, FULL_FACT] = None


class SanshiCombinedChartOutput(_RenOutputBase):
    liuren: Annotated[Liuren | None, FULL_FACT] = None
    qimen: Annotated[Qimen | None, FULL_FACT] = None
    taiyi: Annotated[Taiyi | None, FULL_FACT] = None
    synthesis: Annotated[SanshiSynthesis | None, FULL_FACT] = None
