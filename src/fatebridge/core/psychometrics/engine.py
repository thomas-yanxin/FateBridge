"""Shared deterministic 1..5 Likert scale specification and scoring engine."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from pydantic import JsonValue

Keying = Literal[1, -1]
DimensionStatus = Literal["complete", "prorated", "insufficient_items"]
ScaleStatus = Literal["complete", "partial", "insufficient_items"]

RESPONSE_ANCHORS_ACCURACY: dict[str, str] = {
    "1": "Very Inaccurate",
    "2": "Moderately Inaccurate",
    "3": "Neither Accurate Nor Inaccurate",
    "4": "Moderately Accurate",
    "5": "Very Accurate",
}

RESPONSE_ANCHORS_AGREEMENT: dict[str, str] = {
    "1": "Strongly Disagree",
    "2": "Disagree",
    "3": "Neither Agree nor Disagree",
    "4": "Agree",
    "5": "Strongly Agree",
}


@dataclass(frozen=True)
class ScaleItem:
    """Single item in a deterministic 1..5 Likert psychometric scale."""

    item_id: int
    dimension: str
    keying: Keying
    text: str
    gloss_zh: str
    low_anchor: str | None = None
    high_anchor: str | None = None
    low_anchor_zh: str | None = None
    high_anchor_zh: str | None = None


@dataclass(frozen=True)
class DimensionSpec:
    """Definition and proration threshold for one psychometric dimension."""

    key: str
    name: str
    label_zh: str
    total_items: int
    min_answered: int
    order: int | None = None
    metadata: Mapping[str, JsonValue] = field(default_factory=dict)


@dataclass(frozen=True)
class ScaleSpec:
    """Complete immutable specification for a deterministic 1..5 Likert scale."""

    scale_id: str
    method_id: str
    scale_name: str
    scale_name_zh: str
    author: str
    license: str
    dimensions: tuple[DimensionSpec, ...]
    items: tuple[ScaleItem, ...]
    response_scale: Mapping[str, str]
    reverse_scoring_rule: str
    missing_item_policy: str
    scale_url: str | None = None
    scoring_url: str | None = None
    items_per_dimension: int | None = None
    min_answered_per_dimension: int | None = None
    provenance_dimensions_key: str = "dimensions"
    provenance_items_per_dim_key: str = "items_per_dimension"
    provenance_min_answered_key: str = "min_answered_per_dimension"
    provenance_extra: Mapping[str, JsonValue] = field(default_factory=dict)


def build_scale_provenance(spec: ScaleSpec) -> dict[str, JsonValue]:
    """Build structured Tier-2 provenance metadata from a ScaleSpec."""
    dim_meta: dict[str, JsonValue] = {}
    for dim in spec.dimensions:
        entry: dict[str, JsonValue] = {}
        if dim.order is not None:
            entry["factor"] = dim.order
        entry["name"] = dim.name
        entry["label_zh"] = dim.label_zh
        for extra_k, extra_v in dim.metadata.items():
            entry[extra_k] = extra_v
        dim_meta[dim.key] = entry

    provenance: dict[str, JsonValue] = {
        "method_id": spec.method_id,
        "scale_id": spec.scale_id,
        "scale_name": spec.scale_name,
        "scale_name_zh": spec.scale_name_zh,
        "author": spec.author,
        "license": spec.license,
    }
    if spec.scale_url is not None:
        provenance["scale_url"] = spec.scale_url
    if spec.scoring_url is not None:
        provenance["scoring_url"] = spec.scoring_url
    provenance[spec.provenance_dimensions_key] = dim_meta
    provenance["response_scale"] = dict(spec.response_scale)
    provenance["reverse_scoring_rule"] = spec.reverse_scoring_rule
    provenance["missing_item_policy"] = spec.missing_item_policy
    if spec.min_answered_per_dimension is not None:
        provenance[spec.provenance_min_answered_key] = spec.min_answered_per_dimension
    if spec.items_per_dimension is not None:
        provenance[spec.provenance_items_per_dim_key] = spec.items_per_dimension
    provenance["total_items"] = len(spec.items)
    for extra_k, extra_v in spec.provenance_extra.items():
        provenance[extra_k] = extra_v
    return provenance


def list_scale_items(
    spec: ScaleSpec,
    *,
    dimension: str | None = None,
    dimension_filter_key: str = "dimension_filter",
    item_dimension_key: str = "dimension",
) -> dict[str, JsonValue]:
    """Return the full questionnaire item catalog or a single dimension subset."""
    valid_dims = {dim.key for dim in spec.dimensions}
    if dimension is not None and dimension not in valid_dims:
        raise ValueError(f"无效维度筛选：{dimension}")

    selected = (
        tuple(item for item in spec.items if item.dimension == dimension)
        if dimension is not None
        else spec.items
    )
    items: list[JsonValue] = []
    for item in selected:
        row: dict[str, JsonValue] = {
            "item_id": item.item_id,
            item_dimension_key: item.dimension,
            "keying": item.keying,
            "text": item.text,
            "gloss_zh": item.gloss_zh,
        }
        if item.low_anchor is not None:
            row["low_anchor"] = item.low_anchor
        if item.high_anchor is not None:
            row["high_anchor"] = item.high_anchor
        if item.low_anchor_zh is not None:
            row["low_anchor_zh"] = item.low_anchor_zh
        if item.high_anchor_zh is not None:
            row["high_anchor_zh"] = item.high_anchor_zh
        items.append(row)

    payload: dict[str, JsonValue] = {
        "mode": "list_items",
        "scale_id": spec.scale_id,
    }
    if dimension is not None:
        payload[dimension_filter_key] = dimension
    payload["response_scale"] = dict(spec.response_scale)
    payload["item_count"] = len(items)
    payload["response_scale"] = dict(spec.response_scale)
    payload["items"] = items
    payload["provenance"] = build_scale_provenance(spec)
    return payload


def score_likert_scale(
    spec: ScaleSpec,
    answers: Mapping[int, int],
    *,
    item_dimension_key: str = "dimension",
    dimensions_key: str = "dimensions",
) -> dict[str, JsonValue]:
    """Deterministically validate and score 1..5 Likert answers against a ScaleSpec."""
    total_items = len(spec.items)
    valid_ids = {item.item_id for item in spec.items}
    for item_id, raw_score in answers.items():
        if isinstance(item_id, bool) or item_id not in valid_ids:
            raise ValueError(f"无效题号：{item_id}（必须为 1–{total_items} 整数）")
        if (
            isinstance(raw_score, bool)
            or not isinstance(raw_score, int)
            or not (1 <= raw_score <= 5)
        ):
            raise ValueError(f"第 {item_id} 题作答无效：{raw_score}（必须为 1–5 整数）")

    dim_keys = [dim.key for dim in spec.dimensions]
    raw_sums: dict[str, int] = {key: 0 for key in dim_keys}
    answered_counts: dict[str, int] = {key: 0 for key in dim_keys}
    missing_ids_by_dim: dict[str, list[int]] = {key: [] for key in dim_keys}
    breakdown: list[JsonValue] = []

    for item in spec.items:
        submitted = answers.get(item.item_id)
        if submitted is None:
            missing_ids_by_dim[item.dimension].append(item.item_id)
            breakdown.append(
                {
                    "item_id": item.item_id,
                    item_dimension_key: item.dimension,
                    "keying": item.keying,
                    "raw_score": None,
                    "scored_value": None,
                    "status": "missing",
                }
            )
            continue
        scored_value = submitted if item.keying == 1 else 6 - submitted
        raw_sums[item.dimension] += scored_value
        answered_counts[item.dimension] += 1
        breakdown.append(
            {
                "item_id": item.item_id,
                item_dimension_key: item.dimension,
                "keying": item.keying,
                "raw_score": submitted,
                "scored_value": scored_value,
                "status": "answered",
            }
        )

    dimensions_payload: dict[str, JsonValue] = {}
    insufficient_dims = 0
    scored_dims: list[JsonValue] = []
    prorated_dims: list[JsonValue] = []
    unscored_dims: list[str] = []
    missing_inputs: list[JsonValue] = []
    for dim in spec.dimensions:
        answered = answered_counts[dim.key]
        missing_ids: list[JsonValue] = list(missing_ids_by_dim[dim.key])
        missing = len(missing_ids)
        raw_sum = raw_sums[dim.key]
        if answered == dim.total_items:
            status: DimensionStatus = "complete"
            mean: float | None = float(round(raw_sum / answered, 4))
            prorated_sum: float | None = float(raw_sum)
            scored_dims.append(dim.key)
        elif answered >= dim.min_answered:
            status = "prorated"
            mean = float(round(raw_sum / answered, 4))
            prorated_sum = float(round(raw_sum * dim.total_items / answered, 4))
            scored_dims.append(dim.key)
            prorated_dims.append(dim.key)
            missing_inputs.append(f"items:{dim.key}")
        else:
            status = "insufficient_items"
            mean = None
            prorated_sum = None
            insufficient_dims += 1
            unscored_dims.append(dim.key)
            missing_inputs.append(f"items:{dim.key}")
        dimensions_payload[dim.key] = {
            item_dimension_key: dim.key,
            "label_zh": dim.label_zh,
            "status": status,
            "answered_count": answered,
            "missing_count": missing,
            "total_items": dim.total_items,
            "missing_item_ids": missing_ids,
            "raw_sum": raw_sum,
            "prorated_sum": prorated_sum,
            "mean": mean,
        }

    total_answered = sum(answered_counts.values())
    total_missing = total_items - total_answered
    if total_answered == total_items:
        overall_status: ScaleStatus = "complete"
    elif insufficient_dims == len(spec.dimensions):
        overall_status = "insufficient_items"
    else:
        overall_status = "partial"

    unscored_json: list[JsonValue] = list(unscored_dims)
    out: dict[str, JsonValue] = {
        "mode": "score",
        "scale_id": spec.scale_id,
        "status": overall_status,
        "answered_count": total_answered,
        "missing_count": total_missing,
        "total_items": total_items,
        dimensions_key: dimensions_payload,
        "coverage": {
            "mode": "questionnaire",
            "requested_analysis_status": (
                "complete" if overall_status == "complete" else "partial"
            ),
            "answered_count": total_answered,
            "missing_count": total_missing,
            "total_items": total_items,
            "scored_dimensions": scored_dims,
            "prorated_dimensions": prorated_dims,
            "unscored_dimensions": unscored_json,
            "missing_inputs": missing_inputs,
        },
        "item_breakdown": breakdown,
        "provenance": build_scale_provenance(spec),
    }
    if unscored_dims:
        out["unavailable_fields"] = [
            f"{dimensions_key}.{dim_key}" for dim_key in unscored_dims
        ]
    return out


def normalized_mean_100(mean: float | None) -> float | None:
    """Linearly map a 1..5 Likert mean onto 0..100."""
    if mean is None:
        return None
    return float(round(((mean - 1.0) / 4.0) * 100.0, 2))


def competition_ranks(scores: Mapping[str, float | None]) -> dict[str, int | None]:
    """Return 1-based standard competition ranks (descending) with None preserved."""
    valid_values = [val for val in scores.values() if val is not None]
    ranks: dict[str, int | None] = {}
    for key, val in scores.items():
        if val is None:
            ranks[key] = None
        else:
            ranks[key] = 1 + sum(1 for other in valid_values if other > val)
    return ranks


def compute_response_diagnostics(
    answers: Mapping[int, int],
    *,
    item_ids: Sequence[int] | None = None,
    min_score: int = 1,
    max_score: int = 5,
) -> dict[str, JsonValue]:
    """Compute pure statistical response-pattern diagnostics on raw item answers."""
    ordered_ids = list(item_ids) if item_ids is not None else sorted(answers)
    ordered_values = [answers[iid] for iid in ordered_ids if iid in answers]
    count = len(ordered_values)
    if count == 0:
        return {
            "answered_count": 0,
            "raw_mean": None,
            "raw_std": None,
            "min_value": None,
            "max_value": None,
            "distinct_values_used": 0,
            "midpoint_ratio": None,
            "extreme_response_ratio": None,
            "all_answered_identical": False,
            "is_straightlined": False,
            "max_consecutive_identical_run": 0,
        }

    mean_exact = sum(ordered_values) / count
    variance = sum((v - mean_exact) ** 2 for v in ordered_values) / count
    midpoint = (min_score + max_score) / 2.0
    midpoint_count = sum(1 for v in ordered_values if float(v) == midpoint)
    extreme_count = sum(1 for v in ordered_values if v in (min_score, max_score))

    max_run = 0
    current_run = 0
    prev_val: int | None = None
    prev_id: int | None = None
    for iid in ordered_ids:
        if iid not in answers:
            current_run = 0
            prev_val = None
            continue
        if item_ids is None and prev_id is not None and iid != prev_id + 1:
            current_run = 0
            prev_val = None
        val = answers[iid]
        if prev_val is not None and val == prev_val:
            current_run += 1
        else:
            current_run = 1
        prev_val = val
        prev_id = iid
        if current_run > max_run:
            max_run = current_run

    distinct_count = len(set(ordered_values))
    return {
        "answered_count": count,
        "raw_mean": float(round(mean_exact, 4)),
        "raw_std": float(round(math.sqrt(variance), 4)),
        "min_value": min(ordered_values),
        "max_value": max(ordered_values),
        "distinct_values_used": distinct_count,
        "midpoint_ratio": float(round(midpoint_count / count, 4)),
        "extreme_response_ratio": float(round(extreme_count / count, 4)),
        "all_answered_identical": distinct_count == 1,
        "is_straightlined": max_run >= 5,
        "max_consecutive_identical_run": max_run,
    }
