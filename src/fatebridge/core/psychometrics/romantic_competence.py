"""Deterministic scoring and item specification for the 30-item Romantic Competence scale."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Literal, cast

from pydantic import JsonValue

from fatebridge.core.psychometrics.engine import (
    RESPONSE_ANCHORS_AGREEMENT,
    DimensionSpec,
    Keying,
    ScaleItem,
    ScaleSpec,
    build_scale_provenance,
    competition_ranks,
    compute_response_diagnostics,
    list_scale_items,
    normalized_mean_100,
    score_likert_scale,
)

RomanticDimension = Literal[
    "attachment_security",
    "intimacy_openness",
    "communication_repair",
    "empathy_attunement",
    "boundary_autonomy",
]
AttachmentQuadrant = Literal[
    "secure",
    "preoccupied",
    "dismissing_avoidant",
    "fearful_avoidant",
    "borderline",
]

SCALE_ID = "romantic_competence_30"
METHOD_ID = "fatebridge.romantic_competence_30.contract_v1"
ITEMS_PER_DIMENSION = 6
MIN_ANSWERED_PER_DIMENSION = 5
TOTAL_ITEMS = 30
MIDPOINT = 3.0

DIMENSION_ORDER: tuple[RomanticDimension, ...] = (
    "attachment_security",
    "intimacy_openness",
    "communication_repair",
    "empathy_attunement",
    "boundary_autonomy",
)

DIMENSION_METADATA: dict[RomanticDimension, tuple[int, str, str]] = {
    "attachment_security": (1, "Attachment Security", "依恋安全感"),
    "intimacy_openness": (2, "Intimacy Openness", "亲密开放度"),
    "communication_repair": (3, "Communication & Repair", "沟通与冲突修复"),
    "empathy_attunement": (4, "Empathy & Attunement", "共情与情绪协调"),
    "boundary_autonomy": (5, "Boundary & Autonomy", "边界与自我自主"),
}

RESPONSE_ANCHORS: dict[str, str] = dict(RESPONSE_ANCHORS_AGREEMENT)


def _item(
    item_id: int,
    dimension: RomanticDimension,
    keying: Keying,
    text: str,
    gloss_zh: str,
) -> ScaleItem:
    return ScaleItem(
        item_id=item_id,
        dimension=dimension,
        keying=keying,
        text=text,
        gloss_zh=gloss_zh,
    )


# 30-item open 1..5 Likert scale: 5 dimensions x 6 items (3 +1 forward, 3 -1 reverse).
ROMANTIC_COMPETENCE_ITEMS: tuple[ScaleItem, ...] = (
    # Round 1 (+1)
    _item(
        1,
        "attachment_security",
        1,
        "I feel confident that a close partner values our bond even during brief distance.",
        "即使短暂保持距离，我也相信伴侣依然重视这段关系。",
    ),
    _item(
        2,
        "intimacy_openness",
        1,
        "I feel comfortable sharing my deeper feelings and vulnerabilities with a partner.",
        "我能够自在地向伴侣分享内心深处的感受与脆弱。",
    ),
    _item(
        3,
        "communication_repair",
        1,
        "After a disagreement, I take constructive steps to reconnect and clarify misunderstandings.",
        "发生分歧后，我会主动采取建设性方式重新连接并澄清误会。",
    ),
    _item(
        4,
        "empathy_attunement",
        1,
        "I notice subtle shifts in a partner's mood and respond with genuine care.",
        "我能察觉伴侣情绪的细微变化，并给予真诚的回应与关切。",
    ),
    _item(
        5,
        "boundary_autonomy",
        1,
        "I maintain my own interests and personal standards while being in a committed relationship.",
        "在亲密关系中，我仍能保持自己的兴趣爱好与个人原则。",
    ),
    # Round 2 (-1)
    _item(
        6,
        "attachment_security",
        -1,
        "I frequently worry that a partner will lose interest or leave me unexpectedly.",
        "我常担心伴侣会突然失去兴趣或离开我。",
    ),
    _item(
        7,
        "intimacy_openness",
        -1,
        "I prefer to keep emotional distance so I do not become overly dependent.",
        "我倾向保持情感距离，以免对伴侣产生过度依赖。",
    ),
    _item(
        8,
        "communication_repair",
        -1,
        "During conflict, I tend to shut down or bring up unrelated past grievances.",
        "在冲突中，我容易冷处理或翻出不相关的旧账。",
    ),
    _item(
        9,
        "empathy_attunement",
        -1,
        "When a partner is upset, I find it hard to understand why they feel that way.",
        "当伴侣情绪低落时，我很难理解对方为什么会有那样的感受。",
    ),
    _item(
        10,
        "boundary_autonomy",
        -1,
        "I often agree to things I do not want just to keep my partner happy.",
        "为了迎合伴侣开心，我经常勉强答应自己并不愿意的事。",
    ),
    # Round 3 (+1)
    _item(
        11,
        "attachment_security",
        1,
        "When a partner needs solo time, I feel calm rather than threatened.",
        "当伴侣需要独处时间时，我能保持平静而不会感到受威胁。",
    ),
    _item(
        12,
        "intimacy_openness",
        1,
        "I welcome emotional closeness and mutual reliance in romantic relationships.",
        "我在恋爱关系中乐于接纳情感亲近与彼此依靠。",
    ),
    _item(
        13,
        "communication_repair",
        1,
        "I can express dissatisfaction using calm, specific statements rather than blame.",
        "我能用平静、具体的表达说明不满，而不是一味指责。",
    ),
    _item(
        14,
        "empathy_attunement",
        1,
        "I listen carefully to understand my partner's perspective before defending my own.",
        "在替自己辩解之前，我会先认真倾听并理解伴侣的视角。",
    ),
    _item(
        15,
        "boundary_autonomy",
        1,
        "I can say no kindly and clearly when a partner's request crosses my limits.",
        "当伴侣的要求超出我的底线时，我能温和而清晰地说不。",
    ),
    # Round 4 (-1)
    _item(
        16,
        "attachment_security",
        -1,
        "Delayed replies from a partner easily trigger anxious worst-case thoughts for me.",
        "伴侣回复消息稍慢，就容易让我产生焦虑和最坏的猜测。",
    ),
    _item(
        17,
        "intimacy_openness",
        -1,
        "I feel uneasy when a relationship starts becoming deeply intimate or serious.",
        "当一段关系变得非常亲密或认真时，我会感到不自在。",
    ),
    _item(
        18,
        "communication_repair",
        -1,
        "Unresolved arguments often linger between us because neither of us addresses them directly.",
        "未解决的争执常常持续搁置，因为我习惯回避直接沟通。",
    ),
    _item(
        19,
        "empathy_attunement",
        -1,
        "I often dismiss a partner's distress as an overreaction instead of validating it.",
        "我常把伴侣的困扰看作小题大做，而忽略去共情和确认其感受。",
    ),
    _item(
        20,
        "boundary_autonomy",
        -1,
        "My daily mood and sense of self-worth depend almost entirely on my partner's approval.",
        "我每天的心情和自我价值感几乎完全取决于伴侣的认可。",
    ),
    # Round 5 (+1)
    _item(
        21,
        "attachment_security",
        1,
        "I trust that small misunderstandings do not mean a relationship is falling apart.",
        "我相信小的误会并不意味着整段关系正在破裂。",
    ),
    _item(
        22,
        "intimacy_openness",
        1,
        "I openly ask for affection, support, or reassurance when I genuinely need it.",
        "当我真正需要关爱、支持或安抚时，我能坦诚地向伴侣提出。",
    ),
    _item(
        23,
        "communication_repair",
        1,
        "I am willing to apologize sincerely when my actions hurt my partner.",
        "当我的行为伤害到伴侣时，我愿意真诚道歉并承担责任。",
    ),
    _item(
        24,
        "empathy_attunement",
        1,
        "I adapt my communication tone thoughtfully to match what my partner can receive.",
        "我会体贴地调整沟通语气，使之符合伴侣当下的承受与接受状态。",
    ),
    _item(
        25,
        "boundary_autonomy",
        1,
        "I respect my partner's independent friendships and personal space without resentment.",
        "我能尊重伴侣独立的社交圈和个人空间，而不会心生怨怼。",
    ),
    # Round 6 (-1)
    _item(
        26,
        "attachment_security",
        -1,
        "I feel a constant need to test or seek repeated proof of my partner's commitment.",
        "我总觉得需要不断试探或反复确认伴侣的承诺。",
    ),
    _item(
        27,
        "intimacy_openness",
        -1,
        "I rarely talk about personal struggles with a partner, preferring to handle everything alone.",
        "我极少向伴侣倾诉个人困扰，更习惯独自扛下所有事情。",
    ),
    _item(
        28,
        "communication_repair",
        -1,
        "Once upset in an argument, I say harsh things I later regret.",
        "在争吵情绪上来时，我会说出事后让自己后悔的伤人话。",
    ),
    _item(
        29,
        "empathy_attunement",
        -1,
        "I tend to focus strictly on my own goals during shared decisions, overlooking my partner's feelings.",
        "在做共同决定时，我往往只盯着自己的目标而忽略伴侣感受。",
    ),
    _item(
        30,
        "boundary_autonomy",
        -1,
        "I feel responsible for fixing every negative emotion my partner experiences.",
        "我觉得自己有责任去平复或解决伴侣经历的每一种负面情绪。",
    ),
)

ITEMS_BY_ID: dict[int, ScaleItem] = {
    item.item_id: item for item in ROMANTIC_COMPETENCE_ITEMS
}
ITEMS_BY_DIMENSION: dict[RomanticDimension, tuple[ScaleItem, ...]] = {
    dim: tuple(item for item in ROMANTIC_COMPETENCE_ITEMS if item.dimension == dim)
    for dim in DIMENSION_ORDER
}

ROMANTIC_SCALE_SPEC = ScaleSpec(
    scale_id=SCALE_ID,
    method_id=METHOD_ID,
    scale_name="Romantic Competence Assessment (30-item)",
    scale_name_zh="恋爱能力五维30题评估量表（含二维依恋模型）",
    author="FateBridge Open Psychometrics (Bartholomew & Horowitz 1991 2D attachment construct)",
    license="Apache-2.0",
    dimensions=tuple(
        DimensionSpec(
            key=dim,
            order=DIMENSION_METADATA[dim][0],
            name=DIMENSION_METADATA[dim][1],
            label_zh=DIMENSION_METADATA[dim][2],
            total_items=ITEMS_PER_DIMENSION,
            min_answered=MIN_ANSWERED_PER_DIMENSION,
        )
        for dim in DIMENSION_ORDER
    ),
    items=ROMANTIC_COMPETENCE_ITEMS,
    response_scale=RESPONSE_ANCHORS,
    reverse_scoring_rule="6 - raw_score for keying=-1",
    missing_item_policy="prorate_dimension_mean_if_answered_ge_5_else_insufficient_items",
    items_per_dimension=ITEMS_PER_DIMENSION,
    min_answered_per_dimension=MIN_ANSWERED_PER_DIMENSION,
    provenance_dimensions_key="dimensions",
    provenance_items_per_dim_key="items_per_dimension",
    provenance_min_answered_key="min_answered_per_dimension",
)


def _classify_attachment_quadrant(
    anxiety_score: float | None,
    avoidance_score: float | None,
) -> AttachmentQuadrant | None:
    if anxiety_score is None or avoidance_score is None:
        return None
    if anxiety_score == MIDPOINT or avoidance_score == MIDPOINT:
        return "borderline"
    if anxiety_score < MIDPOINT and avoidance_score < MIDPOINT:
        return "secure"
    if anxiety_score > MIDPOINT and avoidance_score < MIDPOINT:
        return "preoccupied"
    if anxiety_score < MIDPOINT and avoidance_score > MIDPOINT:
        return "dismissing_avoidant"
    return "fearful_avoidant"


def _candidate_attachment_quadrants(
    anxiety_score: float | None,
    avoidance_score: float | None,
) -> list[AttachmentQuadrant]:
    if anxiety_score is None or avoidance_score is None:
        return []
    anx_low = anxiety_score <= MIDPOINT
    anx_high = anxiety_score >= MIDPOINT
    av_low = avoidance_score <= MIDPOINT
    av_high = avoidance_score >= MIDPOINT
    candidates: list[AttachmentQuadrant] = []
    if anx_low and av_low:
        candidates.append("secure")
    if anx_high and av_low:
        candidates.append("preoccupied")
    if anx_low and av_high:
        candidates.append("dismissing_avoidant")
    if anx_high and av_high:
        candidates.append("fearful_avoidant")
    return candidates


def scale_provenance() -> dict[str, JsonValue]:
    """Return structured Tier-2 provenance for the 30-item Romantic Competence scale."""
    return build_scale_provenance(ROMANTIC_SCALE_SPEC)


def list_romantic_competence_items(
    dimension: RomanticDimension | None = None,
) -> dict[str, JsonValue]:
    """Return the 30-item Romantic Competence questionnaire (or one dimension subset)."""
    return list_scale_items(
        ROMANTIC_SCALE_SPEC,
        dimension=dimension,
        dimension_filter_key="dimension_filter",
        item_dimension_key="dimension",
    )


def score_romantic_competence(
    answers: Mapping[int, int],
) -> dict[str, JsonValue]:
    """Deterministically score validated 1..5 item responses for Romantic Competence."""
    raw_result = score_likert_scale(
        ROMANTIC_SCALE_SPEC,
        answers,
        item_dimension_key="dimension",
        dimensions_key="dimensions",
    )
    raw_dims = cast(dict[str, dict[str, JsonValue]], raw_result["dimensions"])

    means_by_dim: dict[str, float | None] = {
        dim: cast(float | None, raw_dims[dim]["mean"]) for dim in DIMENSION_ORDER
    }
    raw_means_by_dim: dict[str, float | None] = {
        dim: (
            float(cast(int, raw_dims[dim]["raw_sum"]))
            / float(cast(int, raw_dims[dim]["answered_count"]))
            if raw_dims[dim]["mean"] is not None
            else None
        )
        for dim in DIMENSION_ORDER
    }
    ranks = competition_ranks(means_by_dim)

    dimensions_payload: dict[str, JsonValue] = {}
    for dim in DIMENSION_ORDER:
        entry = dict(raw_dims[dim])
        dimensions_payload[dim] = {
            **entry,
            "normalized_100": normalized_mean_100(raw_means_by_dim[dim]),
            "rank": ranks[dim],
        }

    sec_mean = raw_means_by_dim["attachment_security"]
    int_mean = raw_means_by_dim["intimacy_openness"]
    anxiety_score: float | None = (
        float(round(6.0 - sec_mean, 4)) if sec_mean is not None else None
    )
    avoidance_score: float | None = (
        float(round(6.0 - int_mean, 4)) if int_mean is not None else None
    )
    anxiety_margin: float | None = (
        float(round(abs(anxiety_score - MIDPOINT), 4))
        if anxiety_score is not None
        else None
    )
    avoidance_margin: float | None = (
        float(round(abs(avoidance_score - MIDPOINT), 4))
        if avoidance_score is not None
        else None
    )
    distance_from_secure_origin: float | None = (
        float(round(math.hypot(anxiety_score - 1.0, avoidance_score - 1.0), 4))
        if anxiety_score is not None and avoidance_score is not None
        else None
    )
    quadrant = _classify_attachment_quadrant(anxiety_score, avoidance_score)
    candidate_quadrants: list[JsonValue] = list(
        _candidate_attachment_quadrants(anxiety_score, avoidance_score)
    )
    model_of_self: float | None = (
        float(round(sec_mean - MIDPOINT, 4)) if sec_mean is not None else None
    )
    model_of_other: float | None = (
        float(round(int_mean - MIDPOINT, 4)) if int_mean is not None else None
    )
    circumplex_angle_deg: float | None = (
        float(round(math.degrees(math.atan2(model_of_other, model_of_self)) % 360.0, 2))
        if model_of_self is not None
        and model_of_other is not None
        and (model_of_self != 0.0 or model_of_other != 0.0)
        else None
    )
    security_index_100: float | None = (
        float(
            round(
                (1.0 - distance_from_secure_origin / math.hypot(4.0, 4.0)) * 100.0,
                2,
            )
        )
        if distance_from_secure_origin is not None
        else None
    )
    # Preserve Kleene OR (matching tests/psychometrics/test_psychometrics_suite.py):
    # if one axis equals 3.0, the chart is borderline even when the other is None.
    is_borderline: bool | None
    if anxiety_score == MIDPOINT or avoidance_score == MIDPOINT:
        is_borderline = True
    elif anxiety_score is None or avoidance_score is None:
        is_borderline = None
    else:
        is_borderline = False

    attachment_model: dict[str, JsonValue] = {
        "anxiety_score": anxiety_score,
        "avoidance_score": avoidance_score,
        "midpoint": MIDPOINT,
        "quadrant": quadrant,
        "is_borderline": is_borderline,
        "candidate_quadrants": candidate_quadrants,
        "model_of_self": model_of_self,
        "model_of_other": model_of_other,
        "circumplex_angle_deg": circumplex_angle_deg,
        "anxiety_margin": anxiety_margin,
        "avoidance_margin": avoidance_margin,
    }

    scored_means = {
        dim: mean for dim, mean in raw_means_by_dim.items() if mean is not None
    }
    scored_dims_json: list[JsonValue] = [
        dim for dim in DIMENSION_ORDER if means_by_dim[dim] is not None
    ]
    unscored_dims_json: list[JsonValue] = [
        dim for dim in DIMENSION_ORDER if means_by_dim[dim] is None
    ]
    scored_count = len(scored_means)
    is_complete = scored_count == len(DIMENSION_ORDER)
    if is_complete:
        values = list(scored_means.values())
        raw_overall = sum(values) / len(values)
        overall_mean: float | None = float(round(raw_overall, 4))
        overall_index_100 = normalized_mean_100(raw_overall)
        max_mean = max(values)
        min_mean = min(values)
        dimension_spread: float | None = float(round(max_mean - min_mean, 4))
        highest_dimensions: list[JsonValue] = [
            dim for dim in DIMENSION_ORDER if scored_means[dim] == max_mean
        ]
        lowest_dimensions: list[JsonValue] = [
            dim for dim in DIMENSION_ORDER if scored_means[dim] == min_mean
        ]
    else:
        overall_mean = None
        overall_index_100 = None
        dimension_spread = None
        highest_dimensions = []
        lowest_dimensions = []

    composite: dict[str, JsonValue] = {
        "is_complete": is_complete,
        "scored_dimension_count": scored_count,
        "scored_dimensions": scored_dims_json,
        "unscored_dimensions": unscored_dims_json,
        "dimension_spread": dimension_spread,
        "highest_dimensions": highest_dimensions,
        "lowest_dimensions": lowest_dimensions,
    }

    result: dict[str, JsonValue] = {
        "mode": "score",
        "scale_id": SCALE_ID,
        "status": raw_result["status"],
        "answered_count": raw_result["answered_count"],
        "missing_count": raw_result["missing_count"],
        "total_items": TOTAL_ITEMS,
        "dimensions": dimensions_payload,
        "attachment_model": attachment_model,
        "composite": composite,
        "engineering_indices": {
            "security_index_100": security_index_100,
            "distance_from_secure_origin": distance_from_secure_origin,
            "overall_mean": overall_mean,
            "overall_index_100": overall_index_100,
            "formulas": {
                "distance_from_secure_origin": "hypot(anxiety_score - 1.0, avoidance_score - 1.0)",
                "security_index_100": "(1.0 - distance_from_secure_origin / hypot(4.0, 4.0)) * 100.0",
                "overall_mean": "mean(5_dimension_means) when is_complete else null",
                "overall_index_100": "((overall_mean - 1.0) / 4.0) * 100.0",
            },
            "cutpoints": {
                "attachment_midpoint": MIDPOINT,
                "security_origin": {"anxiety_score": 1.0, "avoidance_score": 1.0},
                "max_distance_from_secure_origin": float(
                    round(math.hypot(4.0, 4.0), 4)
                ),
                "basis": "engineering_convention_not_normed_cutoffs",
            },
        },
        "response_diagnostics": compute_response_diagnostics(
            answers, item_ids=[item.item_id for item in ROMANTIC_COMPETENCE_ITEMS]
        ),
        "coverage": raw_result["coverage"],
        "item_breakdown": raw_result["item_breakdown"],
        "norms_available": False,
        "provenance": {
            **cast(dict[str, JsonValue], raw_result["provenance"]),
            "cutpoint_policy": {
                "attachment_quadrant_midpoint": MIDPOINT,
                "borderline_rule": "anxiety_score == 3.0 or avoidance_score == 3.0",
                "basis": "scale_midpoint_convention_not_normed_cutoffs",
            },
        },
    }
    unavailable = list(cast(list[str], raw_result.get("unavailable_fields") or []))
    if result.get("status") != "complete":
        for flag, dep_name in (
            (attachment_model["quadrant"] is None, "attachment_model.quadrant"),
            (
                attachment_model["is_borderline"] is None,
                "attachment_model.is_borderline",
            ),
            (model_of_self is None, "attachment_model.model_of_self"),
            (model_of_other is None, "attachment_model.model_of_other"),
            (
                circumplex_angle_deg is None,
                "attachment_model.circumplex_angle_deg",
            ),
            (overall_mean is None, "engineering_indices.overall_mean"),
            (overall_index_100 is None, "engineering_indices.overall_index_100"),
        ):
            if flag and dep_name not in unavailable:
                unavailable.append(dep_name)
    if unavailable:
        result["unavailable_fields"] = cast(JsonValue, unavailable)
    return result
