"""Literal classical-source index comparison; never reconstruct a birth datetime."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from pydantic import JsonValue

from fatebridge.core.bazi.sources import (
    compare_registered_annotations,
    input_consistency,
    pillar_values,
)
from fatebridge.core.bazi.strength import analyze_elements_and_structure
from fatebridge.utils.formatting import create_pillar_dict


def _record_source_label(record: Mapping[str, object]) -> str:
    src_ref = record.get("source_reference")
    if isinstance(src_ref, Mapping):
        title = src_ref.get("title")
        if isinstance(title, str) and title.strip():
            return title.strip()
    for key in ("reference_id", "case_id"):
        val = record.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def calculate_bazi_source_compare(
    year_pillar: str, month_pillar: str, day_pillar: str, hour_pillar: str
) -> dict[str, JsonValue]:
    values = pillar_values(
        {"pillars": [year_pillar, month_pillar, day_pillar, hour_pillar]}
    )
    consistency = input_consistency(values)
    pillars = {
        p: (s[0], s[1]) for p, s in zip(("year", "month", "day", "hour"), values)
    }
    analysis = analyze_elements_and_structure(pillars)
    strength_model = analysis["strength_model"]
    strength_level = strength_model["strength_level"]
    comparison = compare_registered_annotations(
        pillars,
        strength_level,
        strength_model_name=strength_model["model"],
        strength_model_basis=strength_model["basis"],
    )
    known_count = int(comparison["known_annotation_count"])
    top_status: str = "complete" if known_count > 0 else "partial"
    records = cast(list[Mapping[str, object]], comparison.get("records") or [])
    computed_strength = comparison.get("computed_strength")
    retained_expected = list(comparison.get("retained_expected_strengths") or [])

    conflicts: list[JsonValue] = []
    if int(comparison["differing_known_count"]) > 0:
        diff_records = [r for r in records if r.get("comparison") == "differs"]
        ref_vals = sorted(
            {
                str(r["retained_strength_annotation"])
                for r in diff_records
                if r.get("retained_strength_annotation") is not None
            }
        )
        diff_sources = sorted(
            {label for r in diff_records if (label := _record_source_label(r))}
        )
        conflicts.append(
            {
                "conflict_id": "bazi_strength_vs_classical",
                "scope": "strength_level",
                "kind": "computed_vs_classical_annotation",
                "computed_value": cast(JsonValue, computed_strength),
                "reference_values": list[JsonValue](ref_vals),
                "sources": list[JsonValue](diff_sources),
            }
        )
    if len(retained_expected) > 1:
        annotated_records = [
            r for r in records if r.get("retained_strength_annotation") is not None
        ]
        all_sources = sorted(
            {label for r in annotated_records if (label := _record_source_label(r))}
        )
        conflicts.append(
            {
                "conflict_id": "bazi_classical_internal_divergence",
                "scope": "strength_level",
                "kind": "classical_annotation_divergence",
                "computed_value": cast(JsonValue, computed_strength),
                "reference_values": list[JsonValue](retained_expected),
                "sources": list[JsonValue](all_sources),
            }
        )

    for position in ("month", "hour"):
        scope = f"{position}_pillar"
        check = consistency.get(f"{scope}_consistency")
        if check is not None and not check["matches"]:
            conflicts.append(
                {
                    "conflict_id": f"bazi_{scope}_consistency",
                    "scope": scope,
                    "kind": "literal_pillar_vs_modern_rule",
                    "computed_value": check["expected_pillars"],
                    "reference_values": ["".join(pillars[position])],
                    "sources": [check["rule"]],
                }
            )

    coverage: dict[str, JsonValue] = {
        "mode": "classical_source_index",
        "requested_analysis_status": top_status,
        "literal_match_count": comparison["literal_match_count"],
        "known_annotation_count": known_count,
        "unknown_or_unannotated_count": comparison["unknown_or_unannotated_count"],
        "missing_inputs": ([] if known_count > 0 else ["registered_known_annotations"]),
    }

    return {
        "analysis_type": "bazi_source_comparison",
        "status": top_status,
        "four_pillars": cast(JsonValue, create_pillar_dict(pillars)),
        "analysis_context": {
            **consistency,
            "input_kind": "literal_four_pillars",
            "birth_datetime_reconstructed": False,
        },
        "current_calculation": {
            "strength_level": strength_level,
            "strength_model_basis": strength_model["basis"],
            "strength_model": strength_model,
            "day_master": analysis["day_master"],
            "favorable_elements": analysis["favorable_elements"],
            "dominant_structure": analysis["structure_profile"]["dominant_structure"],
        },
        "source_comparison": cast(JsonValue, comparison),
        "coverage": coverage,
        "conflicts": conflicts,
    }
