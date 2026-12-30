"""Jin Kou 64 structural patterns, interactions, relations, combinations, breaks and stars."""

from __future__ import annotations

from itertools import combinations
from typing import Any, cast

from fatebridge.core.metaphysics.common import (
    GUI_REN_SEQUENCE,
    LIUREN_GUIREN_DAY,
    LIUREN_GUIREN_NIGHT,
)
from fatebridge.core.metaphysics.liuren.stars import (
    HEAVEN_DE,
    HUAGAI_BY_BRANCH,
    JIESHA_BY_BRANCH,
    MONTH_DE,
    TAOHUA_BY_BRANCH,
)
from fatebridge.utils.data import (
    BRANCH_CONFLICTS,
    EARTHLY_BRANCHES,
    ELEMENT_CONTROLS,
    ELEMENT_GENERATES,
    HEAVENLY_STEMS,
    SEXAGENARY_INDEX,
    branch_element_text,
    kongwang_for_ganzhi,
    load_package_json,
    rotate_sequence,
    stem_element_text,
    xun_head_for_ganzhi,
)

TRINES = {
    frozenset(s): e
    for s, e in (("寅午戌", "火"), ("申子辰", "水"), ("亥卯未", "木"), ("巳酉丑", "金"))
}
BRANCH_COMBINES = dict(zip("子丑寅亥卯戌辰酉巳申午未", "丑子亥寅戌卯酉辰申巳未午"))
STEM_COMBINES = dict(zip("甲己乙庚丙辛丁壬戊癸", "己甲庚乙辛丙壬丁癸戊"))
HOUSE_BRANCH = dict(
    zip(
        "甲乙丙丁戊己庚辛壬癸",
        ("寅", "卯", "午", "巳", "辰戌", "丑未", "申", "酉", "子", "亥"),
    )
)
WUZI_DUN_START = dict(zip("甲乙丙丁戊己庚辛壬癸", "甲丙戊庚壬甲丙戊庚壬"))

JINKOU_POSITION_TO_KEY: dict[str, str] = {
    "人元": "human",
    "贵神": "god",
    "将神": "general",
    "地分": "ground",
}
JINKOU_STAR_POSITION_TO_KEY: dict[str, str] = {
    "贵神": "god",
    "将神": "general",
    "地分": "ground",
}

GUISHEN_IDENTITIES = dict(
    zip(
        GUI_REN_SEQUENCE,
        (
            "己丑",
            "丁巳",
            "丙午",
            "乙卯",
            "戊辰",
            "甲寅",
            "戊戌",
            "庚申",
            "己未",
            "壬子",
            "辛酉",
            "癸亥",
        ),
    )
)

_JINKOU_PATTERNS_TABLE: dict[str, Any] = cast(
    dict[str, Any],
    load_package_json("reference", "jinkou_patterns_table.json"),
)
CATALOG: tuple[tuple[str, str, int], ...] = tuple(
    (row[0], row[1], row[2]) for row in _JINKOU_PATTERNS_TABLE["catalog"]
)

CONDITIONS: dict[int, str] = {
    int(k): v for k, v in _JINKOU_PATTERNS_TABLE["conditions"].items()
}

EXPRESSIONS: dict[int, str] = {
    int(k): v for k, v in _JINKOU_PATTERNS_TABLE["expressions"].items()
}

ROLES = dict(zip("HGJD", ("人元", "贵神", "将神", "地分")))


def wuzidun_stem(day_stem: str, branch: str) -> str:
    if day_stem not in WUZI_DUN_START or branch not in EARTHLY_BRANCHES:
        raise ValueError("五子元遁需要有效日干与地支")
    return HEAVENLY_STEMS[
        (
            HEAVENLY_STEMS.index(WUZI_DUN_START[day_stem])
            + EARTHLY_BRANCHES.index(branch)
        )
        % 10
    ]


def guishen_mapping(day_stem: str, is_diurnal: bool) -> tuple[str, dict[str, str]]:
    start = (LIUREN_GUIREN_DAY if is_diurnal else LIUREN_GUIREN_NIGHT)[day_stem]
    branches = rotate_sequence(EARTHLY_BRANCHES, start, reverse=start in "巳午未申酉戌")
    return start, dict(zip(branches, GUI_REN_SEQUENCE))


def pattern_metadata() -> dict[str, Any]:
    return {
        "ruleset_id": "jinkou_64_structures_v2",
        "source_section": "卷中·六十四课钤",
        "catalog_count": len(CATALOG),
        "condition_logic": "any_of_all_v1",
        "complete_classical_conformance": True,
    }


def pattern_identity(pattern_id: str) -> dict[str, Any]:
    index = int(pattern_id[1:])
    name, alias, page = CATALOG[index - 1]
    return {
        "name": name,
        "alias": alias,
        "original_pdf_page": page,
        "condition": CONDITIONS[index],
        "reason": None,
        "unresolved": False,
    }


def _eval_noble_atom(
    op: str,
    ground: str,
    general: str,
    day_stem: str,
    hour_branch: str | None,
    is_diurnal: bool | None,
) -> bool:
    if op == "twilight_god_exchange":
        day_start, day_map = guishen_mapping(day_stem, True)
        night_start, night_map = guishen_mapping(day_stem, False)
        twilight = (
            True if hour_branch is None else hour_branch in ("寅", "卯", "申", "酉")
        )
        return (
            twilight
            and day_map[ground] != night_map[ground]
            and day_start != night_start
        )
    if op == "ground_other_noble_start":
        if is_diurnal is None:
            return ground in (
                LIUREN_GUIREN_DAY[day_stem],
                LIUREN_GUIREN_NIGHT[day_stem],
            )
        other = (
            LIUREN_GUIREN_NIGHT[day_stem] if is_diurnal else LIUREN_GUIREN_DAY[day_stem]
        )
        return bool(ground == other)
    diurnal = True if is_diurnal is None else is_diurnal
    start = (LIUREN_GUIREN_DAY if diurnal else LIUREN_GUIREN_NIGHT)[day_stem]
    s_idx = EARTHLY_BRANCHES.index(start)
    behind = (s_idx - EARTHLY_BRANCHES.index(ground)) % 12
    ahead = (EARTHLY_BRANCHES.index(general) - s_idx) % 12
    return behind in (1, 2, 3) and ahead in (1, 2, 3)


def _eval_atom(
    token: str,
    by_role: dict[str, dict[str, Any]],
    *,
    day_stem: str,
    day_branch: str,
    hour_branch: str | None,
    is_diurnal: bool | None,
) -> bool | None:
    op, *parts = token.split(":")
    ground, general, human_stem = (
        by_role["D"]["content"],
        by_role["J"]["content"],
        by_role["H"]["content"],
    )
    if op in {"control", "generate", "same"}:
        a, b = by_role[parts[0]]["element"], by_role[parts[1]]["element"]
        if op == "control":
            return bool(ELEMENT_CONTROLS[a] == b)
        return bool(ELEMENT_GENERATES[a] == b) if op == "generate" else bool(a == b)
    if op in {"equal_branch", "clash", "combine"}:
        a, b = by_role[parts[0]]["content"], by_role[parts[1]]["content"]
        if op == "equal_branch":
            return bool(a == b)
        return (
            bool(BRANCH_CONFLICTS[a] == b)
            if op == "clash"
            else bool(BRANCH_COMBINES[a] == b)
        )
    if op == "stem_combine":
        b = by_role[parts[1]].get("dun_stem")
        return None if b is None else STEM_COMBINES[by_role[parts[0]]["content"]] == b
    if op == "trine":
        return TRINES.get(frozenset(by_role[v]["content"] for v in "GJD")) is not None
    if op == "trine_controls":
        phase = TRINES.get(frozenset(by_role[v]["content"] for v in "GJD"))
        return bool(phase and ELEMENT_CONTROLS[phase] == by_role[parts[0]]["element"])
    if op == "three_wonders":
        stems = [human_stem, by_role["G"].get("dun_stem"), by_role["J"].get("dun_stem")]
        if None in stems:
            return None
        return set(stems) in (
            {"甲", "戊", "庚"},
            {"乙", "丙", "丁"},
            {"壬", "癸", "辛"},
        )
    if op == "same_branches":
        return len({by_role[v]["content"] for v in "GJD"}) == 1
    if op == "house":
        return ground in HOUSE_BRANCH[human_stem]
    if op == "robbery_absent":
        target = next(
            v
            for grp, v in (
                ("申子辰", "巳"),
                ("亥卯未", "申"),
                ("寅午戌", "亥"),
                ("巳酉丑", "寅"),
            )
            if day_branch in grp
        )
        return target not in [by_role[v]["content"] for v in "GJD"]
    if op == "step":
        return (
            EARTHLY_BRANCHES.index(by_role[parts[1]]["content"])
            - EARTHLY_BRANCHES.index(by_role[parts[0]]["content"])
        ) % 12 == int(parts[2])
    if op == "branch_set":
        return {by_role[parts[0]]["content"], by_role[parts[1]]["content"]} == set(
            parts[2]
        )
    if op == "branch":
        return bool(by_role[parts[0]]["content"] == parts[1])
    if op == "phase":
        return bool(by_role[parts[0]]["element"] == parts[1])
    if op in {"xun_kong", "si_da_kong"}:
        return by_role[parts[0]].get(op)
    if op in {
        "twilight_god_exchange",
        "ground_other_noble_start",
        "straddles_noble_start",
    }:
        return _eval_noble_atom(op, ground, general, day_stem, hour_branch, is_diurnal)
    if op == "ding_controls_in_course":
        ding_stems = {
            human_stem,
            by_role["G"].get("dun_stem"),
            by_role["J"].get("dun_stem"),
        }
        return "丁" in ding_stems and ELEMENT_CONTROLS["火"] in (
            by_role["H"]["element"],
            by_role["D"]["element"],
        )
    raise ValueError(f"未知课钤原子条件: {token}")


def _evaluate_patterns(
    rows: list[dict[str, Any]],
    *,
    day_ganzhi: str,
    hour_branch: str | None = None,
    is_diurnal: bool | None = None,
) -> tuple[dict[int, bool | None], dict[str, Any]]:
    by_role = dict(zip("HGJD", rows, strict=True))
    day_stem, day_branch = day_ganzhi[0], day_ganzhi[1]
    outcomes: dict[int, bool | None] = {}
    for index, alternatives in EXPRESSIONS.items():
        alt_vals: list[bool | None] = []
        for alt in alternatives:
            terms: list[bool | None] = []
            for term in alt.split():
                expected = not term.startswith("!")
                val = _eval_atom(
                    term.lstrip("!"),
                    by_role,
                    day_stem=day_stem,
                    day_branch=day_branch,
                    hour_branch=hour_branch,
                    is_diurnal=is_diurnal,
                )
                terms.append(None if val is None else (val is expected))
            alt_vals.append(
                False if False in terms else None if None in terms else True
            )
        outcomes[index] = (
            True if True in alt_vals else None if None in alt_vals else False
        )
    return outcomes, {
        "day_start": LIUREN_GUIREN_DAY[day_stem],
        "night_start": LIUREN_GUIREN_NIGHT[day_stem],
    }


def structural_patterns(
    rows: list[dict[str, Any]],
    *,
    day_ganzhi: str,
    hour_branch: str | None = None,
    is_diurnal: bool | None = None,
) -> dict[str, Any]:
    if len(rows) != 4 or [r["label"] for r in rows] != ["人元", "贵神", "将神", "地分"]:
        raise ValueError("格局需要按人元、贵神、将神、地分排列的四位")
    values, _ = _evaluate_patterns(
        rows, day_ganzhi=day_ganzhi, hour_branch=hour_branch, is_diurnal=is_diurnal
    )
    indices = [EARTHLY_BRANCHES.index(r["content"]) for r in rows[1:]]
    forward = all((b - a) % 12 == 1 for a, b in zip(indices, indices[1:]))
    facts = "、".join(f"{r['label']}{r['content']}({r['element']})" for r in rows)
    matches = []
    evaluations = []
    for index, (name, alias, page) in enumerate(CATALOG, 1):
        result = values.get(index)
        evaluations.append(
            {
                "id": f"P{index:02}",
                "matched": result,
            }
        )
        if result is True:
            reading = (
                "本条天魁为第三位将神戌"
                if index == 64
                else "按本节上下主客释义" if index in (7, 23, 24) else "按结构定义"
            )
            matches.append(
                {
                    "id": f"P{index:02}",
                    "name": name,
                    "alias": alias,
                    "original_pdf_page": page,
                    "reading": reading,
                    "condition": CONDITIONS[index],
                    "basis": facts
                    + (f"；{'逆' if forward else '顺'}连茹" if index == 33 else ""),
                }
            )
    meta = pattern_metadata()
    return {
        "ruleset_id": meta["ruleset_id"],
        "source_section": meta["source_section"],
        "catalog_count": meta["catalog_count"],
        "evaluated_rule_count": sum(v is not None for v in values.values()),
        "condition_logic": meta["condition_logic"],
        "evaluations": evaluations,
        "evaluation_counts": {
            "matched": sum(e["matched"] is True for e in evaluations),
            "not_matched": sum(e["matched"] is False for e in evaluations),
            "input_unavailable": sum(e["matched"] is None for e in evaluations),
            "unresolved": 0,
        },
        "matched": matches,
        "unresolved": [],
        "complete_classical_conformance": True,
    }


def patterns_from_symbols(
    rows: list[dict[str, Any]],
    *,
    day_ganzhi: str,
    hour_branch: str | None = None,
    is_diurnal: bool | None = None,
) -> dict[str, Any]:
    positions = ("人元", "贵神", "将神", "地分")
    if len(rows) != 4 or [r.get("label") for r in rows] != list(positions):
        raise ValueError("课钤核对需要按次序排列的四位原始符号")
    empty = kongwang_for_ganzhi(day_ganzhi)
    empty_phase = {"甲子": "水", "甲午": "水", "甲寅": "金", "甲申": "金"}.get(
        xun_head_for_ganzhi(day_ganzhi)
    )
    inputs = []
    for i, row in enumerate(rows):
        content = row["content"]
        symbols = HEAVENLY_STEMS if i == 0 else EARTHLY_BRANCHES
        if not isinstance(content, str) or content not in symbols:
            raise ValueError("课钤四位需要合法的人元天干及神将地分地支")
        phase = (stem_element_text if i == 0 else branch_element_text)(content)
        inputs.append(
            dict(
                label=positions[i],
                content=content,
                element=phase,
                dun_stem=wuzidun_stem(day_ganzhi[0], content) if i in (1, 2) else None,
                xun_kong=i > 0 and content in empty[:2],
                si_da_kong=phase == empty_phase,
            )
        )
    return structural_patterns(
        inputs, day_ganzhi=day_ganzhi, hour_branch=hour_branch, is_diurnal=is_diurnal
    )


def use_evidence(
    rows: list[dict[str, Any]], strength: dict[str, Any], *, polarity_position: str
) -> dict[str, Any]:
    by_label = {r["label"]: r for r in rows}
    polarity = by_label[polarity_position]
    controllers = [
        r["label"]
        for r in rows
        if r is not polarity and ELEMENT_CONTROLS[r["element"]] == polarity["element"]
    ]
    anchor = strength["anchor_element"]
    return {
        "polarity_position": polarity_position,
        "subject_position": polarity_position,
        "controlled_by": controllers,
        "xun_kong": polarity["xun_kong"],
        "si_da_kong": polarity["si_da_kong"],
        "month_break": polarity["month_break"],
        "seasonal_power": polarity["seasonal_power"],
        "internal_power": strength["powers"][JINKOU_POSITION_TO_KEY[polarity_position]],
        "no_control_principle_applies": anchor is not None,
        "internal_strength_candidates": strength["candidate_positions"],
        "comprehensive_position": None,
        "status": "determined_polarity_with_strength",
        "basis": f"阴阳次第五用取{polarity_position}；课内旺神候选{'、'.join(strength['candidate_positions'])}。",
    }


def definition_evidence(
    *, day_stem: str, hour_branch: str, is_diurnal: bool, rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """Compact diurnal/ding-route reference for the 4 positions (no static chapter dump)."""
    if [r.get("label") for r in rows] != ["人元", "贵神", "将神", "地分"]:
        raise ValueError("课钤证据需要按次序排列的四位")
    ground, human = rows[3]["content"], rows[0]["content"]
    alternatives = []
    for mode, flag in (("day", True), ("night", False)):
        start, mapping = guishen_mapping(day_stem, flag)
        name = mapping[ground]
        steps = (EARTHLY_BRANCHES.index(ground) - EARTHLY_BRANCHES.index(start)) % 12
        alternatives.append(
            {
                "mode": mode,
                "assumed_is_diurnal": flag,
                "selected_under_current_policy": flag == is_diurnal,
                "start_branch": start,
                "ground_branch": ground,
                "god_name": name,
                "intrinsic_ganzhi": GUISHEN_IDENTITIES[name],
                "ground_clockwise_steps": steps,
                "ground_counterclockwise_steps": (-steps) % 12,
            }
        )
    intrinsic = rows[1]["intrinsic_ganzhi"]
    routes = []
    for rid, stem, anchor, branch in (
        ("intrinsic_god", intrinsic[0], None, rows[1]["content"]),
        (
            "daily_god",
            wuzidun_stem(day_stem, rows[1]["content"]),
            day_stem,
            rows[1]["content"],
        ),
        (
            "daily_general",
            wuzidun_stem(day_stem, rows[2]["content"]),
            day_stem,
            rows[2]["content"],
        ),
        ("human_redun_at_ground", wuzidun_stem(human, ground), human, ground),
    ):
        element = stem_element_text(stem)
        routes.append(
            {
                "route_id": rid,
                "anchor_stem": anchor,
                "target_branch": branch,
                "stem": stem,
                "element": element,
                "is_ding": stem == "丁",
                "controls_human": ELEMENT_CONTROLS[element] == rows[0]["element"],
                "controls_ground": ELEMENT_CONTROLS[element] == rows[3]["element"],
            }
        )
    return {
        "ruleset_id": "jinkou_definition_evidence_v2",
        "day_stem": day_stem,
        "hour_branch": hour_branch,
        "selected_is_diurnal": is_diurnal,
        "day_night_candidates": alternatives,
        "ground_equals_day_start": ground == alternatives[0]["start_branch"],
        "ground_equals_night_start": ground == alternatives[1]["start_branch"],
        "ground_equals_other_start": ground
        == alternatives[0 if not is_diurnal else 1]["start_branch"],
        "ding_routes": routes,
        "complete_classical_conformance": True,
    }


INTERACTION_POSITIONS = ("人元", "贵神", "将神", "地分")
INTERACTION_RULES = (
    ("outer_battle", "外战", "any", ((0, 1, "克"), (1, 0, "克"))),
    ("inner_battle", "内战", "any", ((2, 3, "克"), (3, 2, "克"))),
    ("heju", "合局", "all", ((0, 1, "生"), (3, 2, "生"))),
    (
        "top_down_generation",
        "自上次第生下",
        "all",
        ((0, 1, "生"), (1, 2, "生"), (2, 3, "生")),
    ),
    (
        "bottom_up_generation",
        "自下重重生上",
        "all",
        ((3, 2, "生"), (2, 1, "生"), (1, 0, "生")),
    ),
    (
        "top_down_control",
        "自上次第克下",
        "all",
        ((0, 1, "克"), (1, 2, "克"), (2, 3, "克")),
    ),
    (
        "bottom_up_control",
        "自下次第克上",
        "all",
        ((3, 2, "克"), (2, 1, "克"), (1, 0, "克")),
    ),
    ("lower_pair_controls_god", "将方同克神", "all", ((2, 1, "克"), (3, 1, "克"))),
    ("upper_pair_controls_general", "干神同克将", "all", ((0, 2, "克"), (1, 2, "克"))),
    ("zheng_bi", "正比", "all", ((0, 3, "比和"),)),
    ("jin_bi", "近比", "all", ((0, 1, "比和"),)),
    ("yuan_bi", "远比", "all", ((3, 2, "比和"),)),
    ("ci_bi", "次比", "all", ((1, 2, "比和"),)),
    ("he_bi", "合比", "all", ((0, 1, "比和"), (1, 2, "比和"), (2, 3, "比和"))),
)


def position_interactions(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if [r.get("label") for r in rows] != list(INTERACTION_POSITIONS):
        raise ValueError("四位生克须按人元、贵神、将神、地分排列")
    if any(r.get("element") not in ELEMENT_CONTROLS for r in rows):
        raise ValueError("四位生克需要有效五行")
    pairs = []
    for i, j in combinations(range(4), 2):
        upper, lower = rows[i], rows[j]
        a, b = upper["element"], lower["element"]
        rel = (
            "比和"
            if a == b
            else (
                "上生下"
                if ELEMENT_GENERATES[a] == b
                else (
                    "下生上"
                    if ELEMENT_GENERATES[b] == a
                    else "上克下" if ELEMENT_CONTROLS[a] == b else "下克上"
                )
            )
        )
        pairs.append(
            {
                "upper_position": upper["label"],
                "lower_position": lower["label"],
                "upper_element": a,
                "lower_element": b,
                "adjacent": j - i == 1,
                "relation": rel,
            }
        )
    evaluations = []
    for rule_id, name, quantifier, edges in INTERACTION_RULES:
        flags = []
        for s, t, r in edges:
            a, b = rows[s]["element"], rows[t]["element"]
            flags.append(
                a == b
                if r == "比和"
                else (
                    ELEMENT_GENERATES[a] == b if r == "生" else ELEMENT_CONTROLS[a] == b
                )
            )
        evaluations.append(
            {
                "id": rule_id,
                "name": name,
                "quantifier": quantifier,
                "matched": any(flags) if quantifier == "any" else all(flags),
            }
        )
    return {
        "ruleset_id": "jinkou_jingben_position_interactions_v1",
        "source_title": "校正京本金口诀·五比四位生克",
        "position_order": list(INTERACTION_POSITIONS),
        "pairs": pairs,
        "source_rule_count": len(INTERACTION_RULES),
        "rule_evaluations": evaluations,
        "matched_rule_ids": [r["id"] for r in evaluations if r["matched"]],
        "has_any_control": any(p["relation"] in {"上克下", "下克上"} for p in pairs),
        "complete_classical_conformance": True,
    }


SI_JUE = {
    frozenset(pair): phase
    for pair, phase in (("寅酉", "金"), ("卯申", "木"), ("午亥", "火"), ("子巳", "水"))
}
SI_BAI = {"水": "酉", "土": "酉", "火": "卯", "木": "子", "金": "午"}
JUE_CONTEXTS = (
    ("将神", "贵神", "正绝"),
    ("将神", "日支", "遥绝"),
    ("将神", "时支", "次绝"),
    ("将神", "地分", "正绝"),
    ("地分", "贵神", "正绝"),
)
CALENDAR_CONTEXTS = (
    ("year_build", "岁建", ("贵神", "将神"), "year"),
    ("year_break", "岁破", ("贵神", "将神", "地分"), "year"),
    ("day_build", "日建", ("将神",), "day"),
    ("day_clash", "日冲", ("贵神", "将神", "地分"), "day"),
)


def natal_absolute(
    general_branch: str, natal_branch: str | None, *, input_source: str | None = None
) -> dict[str, Any]:
    if general_branch not in BRANCH_CONFLICTS or (
        natal_branch is not None and natal_branch not in BRANCH_CONFLICTS
    ):
        raise ValueError("大绝需要有效将神支及明确的本命十二地支")
    source = input_source or (
        "explicit_natal_branch" if natal_branch is not None else "not_provided"
    )
    element = (
        SI_JUE.get(frozenset((general_branch, natal_branch)))
        if natal_branch is not None
        else None
    )
    return {
        "left_position": "将神",
        "right_position": "命支",
        "left_branch": general_branch,
        "right_branch": natal_branch,
        "classification": "大绝",
        "matched": element is not None if natal_branch is not None else None,
        "element": element,
        "status": "computed" if natal_branch is not None else "missing_birth_branch",
        "input_source": source,
    }


def structural_relations(
    rows: list[dict[str, Any]],
    *,
    year_branch: str,
    day_branch: str,
    hour_branch: str,
    natal_branch: str | None = None,
    natal_branch_source: str | None = None,
) -> dict[str, Any]:
    if [row["label"] for row in rows] != ["人元", "贵神", "将神", "地分"]:
        raise ValueError("金口诀结构关系需要按次序排列的四位")
    branches = {row["label"]: row["content"] for row in rows[1:]}
    branches.update(日支=day_branch, 时支=hour_branch)
    natal = natal_absolute(
        branches["将神"], natal_branch, input_source=natal_branch_source
    )
    jue = [
        {
            "left_position": left,
            "right_position": right,
            "left_branch": branches[left],
            "right_branch": branches[right],
            "matched": SI_JUE.get(frozenset((branches[left], branches[right])))
            is not None,
            "element": SI_JUE.get(frozenset((branches[left], branches[right]))),
            "classification": cls,
        }
        for left, right, cls in JUE_CONTEXTS
    ]
    ground = branches["地分"]
    bai = [
        {
            "position": row["label"],
            "element": row["element"],
            "seat_branch": ground,
            "bai_branch": SI_BAI[row["element"]],
            "matched": ground == SI_BAI[row["element"]],
        }
        for row in rows[:3]
    ]
    calendar = [
        {
            "rule_id": rule_id,
            "name": name,
            "position": position,
            "branch": branches[position],
            "reference_branch": (year_branch if anchor == "year" else day_branch),
            "matched": branches[position]
            == (
                (year_branch if anchor == "year" else day_branch)
                if rule_id.endswith("build")
                else BRANCH_CONFLICTS[year_branch if anchor == "year" else day_branch]
            ),
        }
        for rule_id, name, positions, anchor in CALENDAR_CONTEXTS
        for position in positions
    ]
    return {
        "ruleset_id": "jinkou_jingben_relations_v1",
        "source_section": "卷上·四绝/四败/岁君建破",
        "si_jue": {
            "checks": jue,
            "natal": natal,
            "unavailable": (
                []
                if natal_branch is not None
                else [
                    {
                        "left_position": "将神",
                        "right_position": "命支",
                        "classification": "大绝",
                        "status": "missing_birth_branch",
                        "matched": None,
                    }
                ]
            ),
        },
        "si_bai": {"checks": bai},
        "calendar": {
            "year_branch": year_branch,
            "day_branch": day_branch,
            "checks": calendar,
        },
        "complete_classical_conformance": True,
    }


TRINE_DEFINITIONS = (
    ("寅午戌", "炎上课", "炎上破体课", "火"),
    ("亥卯未", "曲直课", "曲直破体课", "木"),
    ("申子辰", "润下课", "润下破体课", "水"),
    ("巳酉丑", "从革课", "从革破体课", "金"),
)


def trine_evidence(
    rows: list[dict[str, Any]], *, day_branch: str, month_branch: str
) -> dict[str, Any]:
    human = stem_element_text(rows[0]["content"])
    observed = {r["content"] for r in rows[1:]}
    trines = []
    for branches, name, partial_name, element in TRINE_DEFINITIONS:
        present = [b for b in branches if b in observed]
        missing = [b for b in branches if b not in observed]
        status = (
            "branches_complete"
            if len(present) == 3
            else "missing_one" if len(present) == 2 else "insufficient_members"
        )
        rel = (
            "同局五行"
            if human == element
            else (
                "局克人元"
                if ELEMENT_CONTROLS[element] == human
                else (
                    "人元生局"
                    if ELEMENT_GENERATES[human] == element
                    else (
                        "人元克局" if ELEMENT_CONTROLS[human] == element else "局生人元"
                    )
                )
            )
        )
        trines.append(
            {
                "name": name,
                "partial_name": partial_name,
                "element": element,
                "branches": list(branches),
                "present_branches": present,
                "missing_branches": missing,
                "structural_status": status,
                "human_stem_relation": rel if len(present) >= 2 else None,
                "waiting_branch": missing[0] if len(present) == 2 else None,
            }
        )
    return {
        "ruleset_id": "jinkou_jingben_trine_conditions_v1",
        "source_section": "卷上·三合全身 / 虚一待用",
        "day_branch": day_branch,
        "month_branch": month_branch,
        "trines": trines,
    }


WRITTEN_BREAK_PAIRS = ("申巳", "戌未", "亥寅", "寅巳", "丑辰", "午卯", "酉子")


def branch_breaks(god: str, general: str, ground: str) -> dict[str, Any]:
    branches = (god, general, ground)
    positions = ("贵神", "将神", "地分")
    rows = []
    for identifier, i, j in (
        ("god_general", 0, 1),
        ("god_ground", 0, 2),
        ("general_ground", 1, 2),
    ):
        left, right = branches[i], branches[j]
        written = next(
            (p for p in WRITTEN_BREAK_PAIRS if set(left + right) == set(p)), None
        )
        rows.append(
            {
                "id": identifier,
                "left_position": positions[i],
                "right_position": positions[j],
                "left_branch": left,
                "right_branch": right,
                "source_pair_present": written is not None,
                "source_written_pair": list(written) if written else [],
            }
        )
    return {
        "ruleset_id": "jinkou_jingben_printed_break_pairs_v1",
        "source_title": "校正京本金口诀·破支",
        "rows": rows,
        "complete_classical_conformance": True,
    }


MONTHS_ORDER = "寅卯辰巳午未申酉戌亥子丑"
MONTH_STAR_TARGETS = {
    "tianxi": "戌亥子丑寅卯辰巳午未申酉",
    "tianma": "午申戌子寅辰午申戌子寅辰",
    "yima": "申巳寅亥申巳寅亥申巳寅亥",
    "sangche": "酉酉酉子子子卯卯卯午午午",
    "wugui": "午寅辰酉卯申丑巳子亥未戌",
}
TIANSHE_TARGETS = ("戊寅", "甲午", "戊申", "甲子")
YOUDU_BY_STEM = dict(zip(HEAVENLY_STEMS, "丑子寅巳申丑子寅巳申"))
LUDU_BY_STEM = dict(zip(HEAVENLY_STEMS, "未午申亥寅未午申亥寅"))
ZAISHA_BY_BRANCH = dict(zip(EARTHLY_BRANCHES, "午卯子酉午卯子酉午卯子酉"))


def branch_stars(
    *,
    year_branch: str,
    month_branch: str,
    day_ganzhi: str,
    input_branches: dict[str, str],
) -> dict[str, Any]:
    if month_branch not in MONTHS_ORDER or day_ganzhi not in SEXAGENARY_INDEX:
        raise ValueError("京本神煞需要有效月建与日干支")
    m_idx = MONTHS_ORDER.index(month_branch)
    y_idx = EARTHLY_BRANCHES.index(year_branch)
    day_stem, day_branch = day_ganzhi[0], day_ganzhi[1]
    specs = (
        ("tianxi", "天喜", "month_building", MONTH_STAR_TARGETS["tianxi"][m_idx]),
        ("tianma", "天马", "month_building", MONTH_STAR_TARGETS["tianma"][m_idx]),
        ("yima", "驿马", "month_building", MONTH_STAR_TARGETS["yima"][m_idx]),
        ("sangche", "丧车", "month_building", MONTH_STAR_TARGETS["sangche"][m_idx]),
        ("sangmen", "丧门", "year_branch", EARTHLY_BRANCHES[(y_idx + 2) % 12]),
        ("diaoke", "吊客", "year_branch", EARTHLY_BRANCHES[(y_idx - 2) % 12]),
        ("tianshe", "天赦", "season_and_day", TIANSHE_TARGETS[m_idx // 3]),
        ("youdu", "游都", "day_stem", YOUDU_BY_STEM[day_stem]),
        ("ludu", "鲁都", "day_stem", LUDU_BY_STEM[day_stem]),
        ("jiesha", "劫煞", "day_branch", JIESHA_BY_BRANCH[day_branch]),
        ("zaisha", "灾煞", "day_branch", ZAISHA_BY_BRANCH[day_branch]),
        ("tiande", "天德", "month_building", HEAVEN_DE[month_branch][-1]),
        ("yuede", "月德", "month_building", MONTH_DE[month_branch][-1]),
        ("huagai", "华盖", "day_branch", HUAGAI_BY_BRANCH[day_branch]),
        ("taohua", "桃花", "day_branch", TAOHUA_BY_BRANCH[day_branch]),
        ("wugui", "五鬼", "month_building", MONTH_STAR_TARGETS["wugui"][m_idx]),
        ("feifu", "飞符", "year_branch", EARTHLY_BRANCHES[(y_idx + 4) % 12]),
    )
    positions = ("贵神", "将神", "地分")
    checks = [
        {
            "id": star_id,
            "name": name,
            "category": category,
            "target_kind": "day_ganzhi" if star_id == "tianshe" else "branch",
            "target": target,
            "matched_positions": (
                []
                if star_id == "tianshe"
                else [
                    p
                    for p in positions
                    if input_branches[JINKOU_STAR_POSITION_TO_KEY[p]] == target
                ]
            ),
            "matched_day": day_ganzhi == target if star_id == "tianshe" else None,
        }
        for star_id, name, category, target in specs
    ]
    return {
        "ruleset_id": "jinkou_jingben_branch_stars_v1",
        "year_branch": year_branch,
        "month_building_branch": month_branch,
        "nominal_month": m_idx + 1,
        "season_partition": "春夏秋冬"[m_idx // 3],
        "day_ganzhi": day_ganzhi,
        "input_branches": dict(input_branches),
        "checks": checks,
        "complete_classical_conformance": True,
    }
