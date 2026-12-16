"""Deterministic scoring and item specification for the 45-item Enneagram scale."""

from __future__ import annotations

import math
from collections.abc import Mapping
from itertools import permutations, product
from typing import Literal, TypeVar, cast

from pydantic import JsonValue

from fatebridge.core.psychometrics.engine import (
    RESPONSE_ANCHORS_AGREEMENT,
    DimensionSpec,
    ScaleItem,
    ScaleSpec,
    build_scale_provenance,
    competition_ranks,
    compute_response_diagnostics,
    list_scale_items,
    score_likert_scale,
)

EnneagramTypeKey = Literal[
    "type_1",
    "type_2",
    "type_3",
    "type_4",
    "type_5",
    "type_6",
    "type_7",
    "type_8",
    "type_9",
]
EnneagramCenter = Literal["gut", "heart", "head"]
HornevianGroup = Literal["assertive", "compliant", "withdrawn"]
HarmonicGroup = Literal["positive_outlook", "competency", "reactive"]
ObjectRelationsGroup = Literal["attachment", "frustration", "rejection"]

SCALE_ID = "enneagram_45"
METHOD_ID = "fatebridge.enneagram_45.contract_v1"
ITEMS_PER_TYPE = 5
MIN_ANSWERED_PER_TYPE = 4
TOTAL_ITEMS = 45

TYPE_ORDER: tuple[EnneagramTypeKey, ...] = (
    "type_1",
    "type_2",
    "type_3",
    "type_4",
    "type_5",
    "type_6",
    "type_7",
    "type_8",
    "type_9",
)

TYPE_METADATA: dict[
    EnneagramTypeKey,
    tuple[
        int,
        str,
        str,
        EnneagramCenter,
        HornevianGroup,
        HarmonicGroup,
        ObjectRelationsGroup,
    ],
] = {
    "type_1": (
        1,
        "Reformer",
        "完美型 / 改革者",
        "gut",
        "compliant",
        "competency",
        "frustration",
    ),
    "type_2": (
        2,
        "Helper",
        "助人型 / 给予者",
        "heart",
        "compliant",
        "positive_outlook",
        "rejection",
    ),
    "type_3": (
        3,
        "Achiever",
        "成就型 / 实干者",
        "heart",
        "assertive",
        "competency",
        "attachment",
    ),
    "type_4": (
        4,
        "Individualist",
        "自我型 / 浪漫者",
        "heart",
        "withdrawn",
        "reactive",
        "frustration",
    ),
    "type_5": (
        5,
        "Investigator",
        "理智型 / 观察者",
        "head",
        "withdrawn",
        "competency",
        "rejection",
    ),
    "type_6": (
        6,
        "Loyalist",
        "忠诚型 / 怀疑者",
        "head",
        "compliant",
        "reactive",
        "attachment",
    ),
    "type_7": (
        7,
        "Enthusiast",
        "活跃型 / 享乐者",
        "head",
        "assertive",
        "positive_outlook",
        "frustration",
    ),
    "type_8": (
        8,
        "Challenger",
        "领袖型 / 挑战者",
        "gut",
        "assertive",
        "reactive",
        "rejection",
    ),
    "type_9": (
        9,
        "Peacemaker",
        "和平型 / 调停者",
        "gut",
        "withdrawn",
        "positive_outlook",
        "attachment",
    ),
}

CENTER_TYPES: dict[EnneagramCenter, tuple[int, ...]] = {
    "gut": (8, 9, 1),
    "heart": (2, 3, 4),
    "head": (5, 6, 7),
}
HORNEVIAN_TYPES: dict[HornevianGroup, tuple[int, ...]] = {
    "assertive": (3, 7, 8),
    "compliant": (1, 2, 6),
    "withdrawn": (4, 5, 9),
}
HARMONIC_TYPES: dict[HarmonicGroup, tuple[int, ...]] = {
    "positive_outlook": (2, 7, 9),
    "competency": (1, 3, 5),
    "reactive": (4, 6, 8),
}
OBJECT_RELATIONS_TYPES: dict[ObjectRelationsGroup, tuple[int, ...]] = {
    "attachment": (3, 6, 9),
    "frustration": (1, 4, 7),
    "rejection": (2, 5, 8),
}

# Classic Riso-Hudson / Ichazo integration (growth) and disintegration (stress) lines.
INTEGRATION_ARROW: dict[int, int] = {
    1: 7,
    2: 4,
    3: 6,
    4: 1,
    5: 8,
    6: 9,
    7: 5,
    8: 2,
    9: 3,
}
DISINTEGRATION_ARROW: dict[int, int] = {
    1: 4,
    2: 8,
    3: 9,
    4: 2,
    5: 7,
    6: 3,
    7: 1,
    8: 5,
    9: 6,
}

RESPONSE_ANCHORS: dict[str, str] = dict(RESPONSE_ANCHORS_AGREEMENT)


def _item(
    item_id: int,
    type_key: EnneagramTypeKey,
    text: str,
    gloss_zh: str,
) -> ScaleItem:
    return ScaleItem(
        item_id=item_id,
        dimension=type_key,
        keying=1,
        text=text,
        gloss_zh=gloss_zh,
    )


# 45-item open 1..5 Likert scale: 9 types x 5 items each (+1 keying), interleaved across 5 rounds.
ENNEAGRAM_ITEMS: tuple[ScaleItem, ...] = (
    # Round 1
    _item(
        1,
        "type_1",
        "I hold myself to strict ethical standards and feel uneasy when things are done carelessly.",
        "我对自己有严格的道德与行为标准，事情做得敷衍时会感到不安。",
    ),
    _item(
        2,
        "type_2",
        "I naturally notice what others need and feel fulfilled when I can help them directly.",
        "我很容易察觉他人的需要，并在直接帮到对方时感到满足。",
    ),
    _item(
        3,
        "type_3",
        "I am strongly driven to set measurable goals and demonstrate visible competence.",
        "我有很强的动力去设定可衡量的目标，并展现清晰可见的成果与能力。",
    ),
    _item(
        4,
        "type_4",
        "I am deeply attuned to nuanced inner emotions and value authentic personal uniqueness.",
        "我对内心细腻的情感变化极为敏锐，非常看重真实与独特性。",
    ),
    _item(
        5,
        "type_5",
        "I prefer to observe thoroughly and gather knowledge before stepping into action.",
        "在投入行动之前，我更喜欢充分观察并积累足够的信息与理解。",
    ),
    _item(
        6,
        "type_6",
        "I scan ahead for potential risks and value trustworthy commitments and clear contingency plans.",
        "我会提前留意潜在风险，看重可靠的承诺与周全的备选方案。",
    ),
    _item(
        7,
        "type_7",
        "I feel energized by new ideas, variety, and keeping exciting future options open.",
        "新点子、新鲜体验以及保留充满可能性的未来选择会让我充满活力。",
    ),
    _item(
        8,
        "type_8",
        "I step up decisively in tense situations and dislike feeling controlled by others.",
        "在紧张局势中我会果断挺身而出，不喜欢受制于人。",
    ),
    _item(
        9,
        "type_9",
        "I strive to keep peace around me and can easily see validity in multiple opposing views.",
        "我习惯维护周围的和谐气氛，很容易理解不同立场各自合理的地方。",
    ),
    # Round 2
    _item(
        10,
        "type_1",
        "An inner critic quickly points out flaws or errors in my own work.",
        "我内心常有一个严格的声音，很快指出自己工作中的瑕疵或失误。",
    ),
    _item(
        11,
        "type_2",
        "I often put close people's comfort ahead of expressing my own personal requests.",
        "我常常把亲近之人的舒适放在前面，而忽略表达自己的需求。",
    ),
    _item(
        12,
        "type_3",
        "I adapt my presentation smoothly to match what leads to success in a given setting.",
        "我能敏锐调整自己的表现方式，以契合不同场合下的成功标准。",
    ),
    _item(
        13,
        "type_4",
        "I often feel different from ordinary crowds and long for deep emotional resonance.",
        "我常觉得自己与普通人群不太一样，渴望深刻的情感共鸣。",
    ),
    _item(
        14,
        "type_5",
        "I guard my time, energy, and privacy carefully to avoid feeling depleted by demands.",
        "我会谨慎保护自己的时间、精力与隐私，避免被外界要求消耗殆尽。",
    ),
    _item(
        15,
        "type_6",
        "When facing uncertainty, I question hidden motives or test whether a plan will really hold.",
        "面对不确定性时，我会反复审视背后动机并检验方案是否真的靠得住。",
    ),
    _item(
        16,
        "type_7",
        "When boredom or discomfort sets in, I instinctively look for a more stimulating angle.",
        "当感到无聊或不适时，我会本能地寻找更有趣、更有活力的方向。",
    ),
    _item(
        17,
        "type_8",
        "I speak directly without sugarcoating and respect people who stand their ground.",
        "我说话直截了当、不拐弯抹角，也欣赏立场坚定的人。",
    ),
    _item(
        18,
        "type_9",
        "Confrontation drains me, so I often delay difficult disagreements to preserve calm.",
        "正面冲突让我很疲惫，因此我常把棘手的分歧往后放以维持平静。",
    ),
    # Round 3
    _item(
        19,
        "type_1",
        "I feel a strong duty to improve imperfect systems and uphold fairness.",
        "我有很强的责任感去修正不完善的制度或做法，维护公正秩序。",
    ),
    _item(
        20,
        "type_2",
        "It hurts when people close to me seem ungrateful for the warmth and effort I gave.",
        "当亲近的人对我付出的关怀与努力显得习以为常时，我会感到受伤。",
    ),
    _item(
        21,
        "type_3",
        "Falling short or looking ineffective feels much more uncomfortable than working overtime.",
        "相比加班忙碌，表现平庸或显得不够出色更让我感到不自在。",
    ),
    _item(
        22,
        "type_4",
        "Melancholy or longing can feel strangely meaningful and creative to me.",
        "淡淡的忧郁或怀想对我而言往往带有某种意义与创作灵感。",
    ),
    _item(
        23,
        "type_5",
        "I feel safest when I am intellectually self-sufficient and do not have to rely on others.",
        "当我在知识与思考上能够自给自足、不必依赖他人时，我最有安全感。",
    ),
    _item(
        24,
        "type_6",
        "Loyalty to my trusted circle matters deeply, even when I still feel cautious inside.",
        "即使内心仍保持审慎，我对信任圈子的忠诚依然非常重要。",
    ),
    _item(
        25,
        "type_7",
        "I juggle multiple interests at once and dislike feeling trapped in rigid routine.",
        "我喜欢同时推进多项兴趣，不喜欢被死板的日常束缚住。",
    ),
    _item(
        26,
        "type_8",
        "I instinctively protect vulnerable people in my circle against unfair treatment.",
        "当身边弱势者遭遇不公时，我会本能地站出来保护他们。",
    ),
    _item(
        27,
        "type_9",
        "When overwhelmed by expectations, I tend to tune out into comfortable routines.",
        "面对过多期待与压力时，我容易抽离出来，沉浸在熟悉的日常习惯里。",
    ),
    # Round 4
    _item(
        28,
        "type_1",
        "Suppressing frustration behind polite composure takes considerable effort when rules are broken.",
        "当原则或规则被破坏时，我需要花很大力气克制不满以保持冷静得体。",
    ),
    _item(
        29,
        "type_2",
        "I build closeness quickly by remembering personal details and offering timely encouragement.",
        "我会记住别人的细节并及时给予鼓励，从而很快拉近彼此距离。",
    ),
    _item(
        30,
        "type_3",
        "I stay focused on efficiency and momentum, sometimes postponing slower emotional reflection.",
        "我高度关注效率与推进节奏，有时会先搁置缓慢的情绪体察。",
    ),
    _item(
        31,
        "type_4",
        "I compare myself with others and notice what seems missing in my own life.",
        "我容易拿自己和他人对比，敏锐察觉自己生命中似乎缺失的部分。",
    ),
    _item(
        32,
        "type_5",
        "In emotional moments, I often detach mentally to analyze what is happening objectively.",
        "在情绪浓烈的时刻，我常抽离到旁观视角去客观分析发生了什么。",
    ),
    _item(
        33,
        "type_6",
        "Before making major commitments, I look for reliable guidance or clear verification.",
        "在做重大决定之前，我会寻找可靠依据或反复核实以求安心。",
    ),
    _item(
        34,
        "type_7",
        "I tend to reframe setbacks into silver linings quickly rather than dwelling on pain.",
        "面对挫折时，我倾向迅速找出积极面，而不是一直停留在痛苦里。",
    ),
    _item(
        35,
        "type_8",
        "I would rather confront an issue head-on today than let passive tension linger.",
        "我宁愿今天正面摊开解决矛盾，也不愿让暗流和僵持拖延下去。",
    ),
    _item(
        36,
        "type_9",
        "I sometimes lose track of my own priority while going along with what others want.",
        "顺应他人意愿的过程中，我有时会忽略自己真正最想要什么。",
    ),
    # Round 5
    _item(
        37,
        "type_1",
        "Even small details matter to me because doing things the right way reflects integrity.",
        "哪怕很小的细节我也会在意，因为把事做对体现了原则与品格。",
    ),
    _item(
        38,
        "type_2",
        "I feel most valued when people seek me out as a warm, indispensable supporter.",
        "当别人把我当作温暖且不可或缺的支持者时，我最有价值感。",
    ),
    _item(
        39,
        "type_3",
        "Recognition for tangible achievement energizes me to aim for the next milestone.",
        "实质成就带来的认可会激励我继续瞄准下一个里程碑。",
    ),
    _item(
        40,
        "type_4",
        "Superficial small talk feels draining compared with honest, soul-level expression.",
        "相比泛泛而谈的寒暄，我更渴望坦诚且触及内心的深度表达。",
    ),
    _item(
        41,
        "type_5",
        "I enjoy diving deeply into specialized subjects until I grasp their underlying structure.",
        "我喜欢深入钻研特定领域，直到彻底看清它的底层结构。",
    ),
    _item(
        42,
        "type_6",
        "I notice worst-case scenarios automatically so I will not be caught off guard.",
        "我会自动推演最坏情况，以免到时候措手不及。",
    ),
    _item(
        43,
        "type_7",
        "Having a full calendar of appealing plans gives me a sense of freedom and optimism.",
        "日程里排满令人期待的计划会让我感到自由和乐观。",
    ),
    _item(
        44,
        "type_8",
        "Showing vulnerability feels risky unless I deeply trust the other person's strength.",
        "除非我极度信任对方的力量与可靠度，否则轻易流露脆弱会让我感到冒险。",
    ),
    _item(
        45,
        "type_9",
        "A steady, unhurried environment helps me stay grounded and accepting of everyone.",
        "稳定、不紧迫的环境能让我保持踏实，并对每个人都怀有包容。",
    ),
)

ITEMS_BY_ID: dict[int, ScaleItem] = {item.item_id: item for item in ENNEAGRAM_ITEMS}
ITEMS_BY_TYPE: dict[EnneagramTypeKey, tuple[ScaleItem, ...]] = {
    type_key: tuple(item for item in ENNEAGRAM_ITEMS if item.dimension == type_key)
    for type_key in TYPE_ORDER
}

ENNEAGRAM_SCALE_SPEC = ScaleSpec(
    scale_id=SCALE_ID,
    method_id=METHOD_ID,
    scale_name="Enneagram 9-Type Inventory (45-item)",
    scale_name_zh="九型人格45题自编评估量表（含侧翼、三元组与动态箭头）",
    author="FateBridge Open Psychometrics (Riso-Hudson / Ichazo 9-type Enneagram taxonomy)",
    license="Apache-2.0",
    dimensions=tuple(
        DimensionSpec(
            key=type_key,
            name=TYPE_METADATA[type_key][1],
            label_zh=TYPE_METADATA[type_key][2],
            total_items=ITEMS_PER_TYPE,
            min_answered=MIN_ANSWERED_PER_TYPE,
            metadata={
                "type_number": TYPE_METADATA[type_key][0],
                "center": TYPE_METADATA[type_key][3],
                "hornevian_group": TYPE_METADATA[type_key][4],
                "harmonic_group": TYPE_METADATA[type_key][5],
                "object_relations_group": TYPE_METADATA[type_key][6],
            },
        )
        for type_key in TYPE_ORDER
    ),
    items=ENNEAGRAM_ITEMS,
    response_scale=RESPONSE_ANCHORS,
    reverse_scoring_rule="all_items_forward_keyed (+1)",
    missing_item_policy="prorate_type_mean_if_answered_ge_4_else_insufficient_items",
    items_per_dimension=ITEMS_PER_TYPE,
    min_answered_per_dimension=MIN_ANSWERED_PER_TYPE,
    provenance_dimensions_key="types",
    provenance_items_per_dim_key="items_per_type",
    provenance_min_answered_key="min_answered_per_type",
)


def scale_provenance() -> dict[str, JsonValue]:
    """Return structured Tier-2 provenance for the 45-item Enneagram scale."""
    return build_scale_provenance(ENNEAGRAM_SCALE_SPEC)


def list_enneagram_items(
    type_key: EnneagramTypeKey | None = None,
) -> dict[str, JsonValue]:
    """Return the 45-item Enneagram questionnaire (or one type subset)."""
    return list_scale_items(
        ENNEAGRAM_SCALE_SPEC,
        dimension=type_key,
        dimension_filter_key="type_filter",
        item_dimension_key="type_key",
    )


def _build_wing(
    primary_type: int,
    means_by_num: Mapping[int, float],
) -> dict[str, JsonValue]:
    left_type = 9 if primary_type == 1 else primary_type - 1
    right_type = 1 if primary_type == 9 else primary_type + 1
    left_mean = means_by_num[left_type]
    right_mean = means_by_num[right_type]
    wing_margin = float(round(abs(left_mean - right_mean), 4))
    is_balanced_wing = wing_margin == 0.0
    if is_balanced_wing:
        wing_type: int | None = None
        wing_code: str | None = None
        wing_cands: list[int] = sorted([left_type, right_type])
    elif left_mean > right_mean:
        wing_type = left_type
        wing_code = f"{primary_type}w{left_type}"
        wing_cands = [left_type]
    else:
        wing_type = right_type
        wing_code = f"{primary_type}w{right_type}"
        wing_cands = [right_type]
    wing_candidates: list[JsonValue] = list(wing_cands)
    return {
        "left_type": left_type,
        "left_mean": left_mean,
        "right_type": right_type,
        "right_mean": right_mean,
        "wing_type": wing_type,
        "wing_code": wing_code,
        "wing_candidates": wing_candidates,
        "wing_margin": wing_margin,
        "is_balanced_wing": is_balanced_wing,
    }


def _build_arrows(
    primary_type: int,
    means_by_num: Mapping[int, float],
) -> dict[str, JsonValue]:
    int_type = INTEGRATION_ARROW[primary_type]
    dis_type = DISINTEGRATION_ARROW[primary_type]
    return {
        "integration_type": int_type,
        "integration_mean": means_by_num[int_type],
        "disintegration_type": dis_type,
        "disintegration_mean": means_by_num[dis_type],
    }


_TGroup = TypeVar("_TGroup", bound=str)


def _aggregate_triad(
    groups: Mapping[_TGroup, tuple[int, ...]],
    means_by_num: Mapping[int, float],
) -> dict[str, JsonValue]:
    group_means: dict[str, JsonValue] = {}
    numeric_means: dict[str, float] = {}
    for group_name, members in groups.items():
        val = float(round(sum(means_by_num[t] for t in members) / len(members), 4))
        group_means[group_name] = val
        numeric_means[group_name] = val
    max_val = max(numeric_means.values())
    dominant_candidates: list[JsonValue] = [
        group_name for group_name in groups if numeric_means[group_name] == max_val
    ]
    dominant: str | None = (
        cast(str, dominant_candidates[0]) if len(dominant_candidates) == 1 else None
    )
    return {
        "means": group_means,
        "dominant": dominant,
        "dominant_candidates": dominant_candidates,
    }


def _build_triad_profiles(means_by_num: Mapping[int, float]) -> dict[str, JsonValue]:
    return {
        "centers": _aggregate_triad(CENTER_TYPES, means_by_num),
        "hornevian": _aggregate_triad(HORNEVIAN_TYPES, means_by_num),
        "harmonic": _aggregate_triad(HARMONIC_TYPES, means_by_num),
        "object_relations": _aggregate_triad(OBJECT_RELATIONS_TYPES, means_by_num),
    }


def _ordered_tie_permutations(
    members: tuple[int, int, int],
    means_by_num: Mapping[int, float],
) -> list[str]:
    by_score: dict[float, list[int]] = {}
    for t in members:
        by_score.setdefault(means_by_num[t], []).append(t)
    sorted_groups = [
        sorted(by_score[score]) for score in sorted(by_score.keys(), reverse=True)
    ]
    results: list[str] = []
    for group_perms in product(*(permutations(grp) for grp in sorted_groups)):
        flat = [t for grp in group_perms for t in grp]
        results.append("".join(str(t) for t in flat))
    return results


def _build_tritype(means_by_num: Mapping[int, float]) -> dict[str, JsonValue]:
    center_candidates: dict[EnneagramCenter, list[int]] = {}
    center_means: dict[str, JsonValue] = {}
    for center, members in CENTER_TYPES.items():
        member_means = [means_by_num[t] for t in members]
        max_member_mean = max(member_means)
        center_candidates[center] = [
            t for t in members if means_by_num[t] == max_member_mean
        ]
        center_means[center] = float(round(sum(member_means) / len(members), 4))

    max_center_mean = max(cast(float, val) for val in center_means.values())
    dominant_center_candidates: list[JsonValue] = [
        center
        for center in ("gut", "heart", "head")
        if center_means[center] == max_center_mean
    ]
    dominant_center: str | None = (
        cast(str, dominant_center_candidates[0])
        if len(dominant_center_candidates) == 1
        else None
    )

    gut_cands = center_candidates["gut"]
    heart_cands = center_candidates["heart"]
    head_cands = center_candidates["head"]
    gut_top: int | None = gut_cands[0] if len(gut_cands) == 1 else None
    heart_top: int | None = heart_cands[0] if len(heart_cands) == 1 else None
    head_top: int | None = head_cands[0] if len(head_cands) == 1 else None

    tritype_candidates_str: list[str] = []
    for g, h, d in product(gut_cands, heart_cands, head_cands):
        for code in _ordered_tie_permutations((g, h, d), means_by_num):
            if code not in tritype_candidates_str:
                tritype_candidates_str.append(code)

    has_tritype_tie = len(tritype_candidates_str) > 1
    if not has_tritype_tie and tritype_candidates_str:
        sole_code = tritype_candidates_str[0]
        tritype_code: str | None = sole_code
        ordered_types: list[JsonValue] = [int(ch) for ch in sole_code]
    else:
        tritype_code = None
        ordered_types = []

    tritype_candidates: list[JsonValue] = list(tritype_candidates_str)
    return {
        "gut_top": gut_top,
        "heart_top": heart_top,
        "head_top": head_top,
        "gut_candidates": list(gut_cands),
        "heart_candidates": list(heart_cands),
        "head_candidates": list(head_cands),
        "center_means": center_means,
        "dominant_center": dominant_center,
        "dominant_center_candidates": dominant_center_candidates,
        "ordered_types": ordered_types,
        "tritype_code": tritype_code,
        "has_tritype_tie": has_tritype_tie,
        "tritype_candidates": tritype_candidates,
    }


def score_enneagram(
    answers: Mapping[int, int],
) -> dict[str, JsonValue]:
    """Deterministically score validated 1..5 item responses for the 45-item Enneagram."""
    raw_result = score_likert_scale(
        ENNEAGRAM_SCALE_SPEC,
        answers,
        item_dimension_key="type_key",
        dimensions_key="types",
    )
    raw_types = cast(dict[str, dict[str, JsonValue]], raw_result["types"])

    means_by_key: dict[str, float | None] = {
        type_key: cast(float | None, raw_types[type_key]["mean"])
        for type_key in TYPE_ORDER
    }
    all_scored = all(mean is not None for mean in means_by_key.values())

    ipsative_shares: dict[str, float | None] = {k: None for k in TYPE_ORDER}
    z_scores: dict[str, float | None] = {k: None for k in TYPE_ORDER}
    ranks: dict[str, int | None] = {k: None for k in TYPE_ORDER}

    if all_scored:
        scored_means = {k: cast(float, v) for k, v in means_by_key.items()}
        total_mean = sum(scored_means.values())
        mu = total_mean / 9.0
        variance = sum((m - mu) ** 2 for m in scored_means.values()) / 9.0
        sigma = math.sqrt(variance)
        ranks = competition_ranks(means_by_key)
        for type_key, mean in scored_means.items():
            ipsative_shares[type_key] = float(round(mean / total_mean, 4))
            z_scores[type_key] = (
                float(round((mean - mu) / sigma, 4)) if sigma > 1e-12 else 0.0
            )

    types_payload: dict[str, JsonValue] = {}
    for type_key in TYPE_ORDER:
        (
            type_number,
            type_name,
            _label_zh,
            center,
            hornevian,
            harmonic,
            object_relations,
        ) = TYPE_METADATA[type_key]
        entry = dict(raw_types[type_key])
        types_payload[type_key] = {
            **entry,
            "type_number": type_number,
            "type_name": type_name,
            "center": center,
            "hornevian_group": hornevian,
            "harmonic_group": harmonic,
            "object_relations_group": object_relations,
            "ipsative_share": ipsative_shares[type_key],
            "z_score": z_scores[type_key],
            "rank": ranks[type_key],
        }

    primary_type: int | None = None
    primary_candidates: list[int] = []
    has_primary_tie: bool | None = None
    top_margin: float | None = None
    profile_differentiation: float | None = None
    wing: dict[str, JsonValue] | None = None
    tritype: dict[str, JsonValue] | None = None
    arrows: dict[str, JsonValue] | None = None
    triad_profiles: dict[str, JsonValue] | None = None
    candidate_profiles: list[JsonValue] = []
    ranking: list[JsonValue] = []

    if all_scored:
        means_by_num = {
            TYPE_METADATA[k][0]: cast(float, means_by_key[k]) for k in TYPE_ORDER
        }
        sorted_nums = sorted(range(1, 10), key=lambda t: (-means_by_num[t], t))
        max_mean = means_by_num[sorted_nums[0]]
        min_mean = means_by_num[sorted_nums[-1]]
        primary_candidates = [t for t in sorted_nums if means_by_num[t] == max_mean]
        has_primary_tie = len(primary_candidates) > 1
        top_margin = float(round(max_mean - means_by_num[sorted_nums[1]], 4))
        profile_differentiation = float(round(max_mean - min_mean, 4))
        for cand_type in primary_candidates:
            candidate_profiles.append(
                {
                    "type_number": cand_type,
                    "wing": _build_wing(cand_type, means_by_num),
                    "arrows": _build_arrows(cand_type, means_by_num),
                }
            )
        if not has_primary_tie:
            primary_type = primary_candidates[0]
            wing = _build_wing(primary_type, means_by_num)
            arrows = _build_arrows(primary_type, means_by_num)
        tritype = _build_tritype(means_by_num)
        triad_profiles = _build_triad_profiles(means_by_num)
        for t in sorted_nums:
            tk = f"type_{t}"
            ranking.append(
                {
                    "rank": ranks[tk],
                    "type_key": tk,
                    "type_number": t,
                    "mean": means_by_num[t],
                    "ipsative_share": ipsative_shares[tk],
                    "z_score": z_scores[tk],
                }
            )

    primary_type_candidates: list[JsonValue] = list(primary_candidates)

    result: dict[str, JsonValue] = {
        "mode": "score",
        "scale_id": SCALE_ID,
        "status": raw_result["status"],
        "answered_count": raw_result["answered_count"],
        "missing_count": raw_result["missing_count"],
        "total_items": TOTAL_ITEMS,
        "primary_type": primary_type,
        "primary_type_candidates": primary_type_candidates,
        "has_primary_tie": has_primary_tie,
        "top_margin": top_margin,
        "profile_differentiation": profile_differentiation,
        "types": types_payload,
        "wing": wing,
        "tritype": tritype,
        "arrows": arrows,
        "candidate_profiles": candidate_profiles,
        "triad_profiles": triad_profiles,
        "ranking": ranking,
        "response_diagnostics": compute_response_diagnostics(
            answers, item_ids=[item.item_id for item in ENNEAGRAM_ITEMS]
        ),
        "coverage": raw_result["coverage"],
        "item_breakdown": raw_result["item_breakdown"],
        "norms_available": False,
        "z_score_basis": "within_person_ipsative",
        "provenance": raw_result["provenance"],
    }
    unavailable = list(cast(list[str], raw_result.get("unavailable_fields") or []))
    if result.get("status") != "complete":
        for field_name in (
            "primary_type",
            "has_primary_tie",
            "top_margin",
            "profile_differentiation",
            "wing",
            "tritype",
            "arrows",
            "triad_profiles",
        ):
            if result.get(field_name) is None and field_name not in unavailable:
                unavailable.append(field_name)
    if unavailable:
        result["unavailable_fields"] = cast(JsonValue, unavailable)
    return result
