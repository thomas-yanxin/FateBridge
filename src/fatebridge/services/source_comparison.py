"""Literal classical-source index comparison; never reconstruct a birth datetime."""

from __future__ import annotations

from typing import Any

from fatebridge.core.bazi.sources import (
    compare_registered_annotations,
    input_consistency,
    pillar_values,
)
from fatebridge.core.bazi.strength import analyze_elements_and_structure
from fatebridge.utils.formatting import create_pillar_dict


def calculate_bazi_source_compare(
    year_pillar: str, month_pillar: str, day_pillar: str, hour_pillar: str
) -> dict[str, Any]:
    values = pillar_values(
        {"pillars": [year_pillar, month_pillar, day_pillar, hour_pillar]}
    )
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
    return {
        "analysis_type": "bazi_source_comparison",
        "four_pillars": create_pillar_dict(pillars),
        "analysis_context": {
            **input_consistency(values),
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
        "source_comparison": comparison,
    }
