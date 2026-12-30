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
from fatebridge.utils.data import load_package_json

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

_ENNEAGRAM_DATA = cast(
    dict[str, object], load_package_json("psychometrics", "enneagram_data.json")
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
    cast(EnneagramTypeKey, k): cast(
        tuple[
            int,
            str,
            str,
            EnneagramCenter,
            HornevianGroup,
            HarmonicGroup,
            ObjectRelationsGroup,
        ],
        tuple(v),
    )
    for k, v in cast(dict[str, list[object]], _ENNEAGRAM_DATA["type_metadata"]).items()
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


ENNEAGRAM_ITEMS: tuple[ScaleItem, ...] = tuple(
    _item(
        cast(int, row["item_id"]),
        cast(EnneagramTypeKey, row["dimension"]),
        cast(str, row["text"]),
        cast(str, row["gloss_zh"]),
    )
    for row in cast(list[dict[str, object]], _ENNEAGRAM_DATA["items"])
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
