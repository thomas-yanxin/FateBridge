"""Compute both natal inputs once and publish cross-chart relations, 纳音, 鸳鸯合, 喜用互补, 神煞互照."""

from __future__ import annotations

from typing import Literal

from pydantic import JsonValue

from fatebridge.core.bazi.compatibility import (
    analyze_cross_shensha_candidates,
    analyze_day_pillar_synergy_candidates,
    analyze_nayin_compatibility_candidates,
    compute_directional_ten_gods_candidates,
    cross_chart_relations_candidates,
)
from fatebridge.core.bazi.policies import ZiHourPolicy
from fatebridge.core.bazi.relations import ELEMENT_TO_EN, element_relation
from fatebridge.services.birth_context import build_birth_computation_context
from fatebridge.services.birth_payload import build_destiny_payload
from fatebridge.utils.birth_input import PersonInfo
from fatebridge.utils.data import STEM_ELEMENTS, Element


def _evaluate_element_relationship(
    p1_candidates: tuple[dict[str, tuple[str, str]], ...],
    p2_candidates: tuple[dict[str, tuple[str, str]], ...],
    p1_fallback_element: str | None,
    p2_fallback_element: str | None,
) -> dict[str, JsonValue]:
    if len(p1_candidates) == 1 and len(p2_candidates) == 1:
        assert p1_fallback_element is not None and p2_fallback_element is not None
        elem_rel = element_relation(
            Element[str(p1_fallback_element).upper()],
            Element[str(p2_fallback_element).upper()],
        )
        return {
            "person1_element": p1_fallback_element,
            "person2_element": p2_fallback_element,
            "relationship_type": elem_rel,
        }
    seen_stems: list[tuple[str, str]] = []
    for c1 in p1_candidates:
        for c2 in p2_candidates:
            pair = (c1["day"][0], c2["day"][0])
            if pair not in seen_stems:
                seen_stems.append(pair)
    rows: list[dict[str, JsonValue]] = []
    for s1, s2 in seen_stems:
        e1 = STEM_ELEMENTS[s1][0]
        e2 = STEM_ELEMENTS[s2][0]
        rows.append(
            {
                "person1_day_stem": s1,
                "person2_day_stem": s2,
                "person1_element": ELEMENT_TO_EN[e1],
                "person2_element": ELEMENT_TO_EN[e2],
                "relationship_type": element_relation(e1, e2),
            }
        )
    p1_elems = {row["person1_element"] for row in rows}
    p2_elems = {row["person2_element"] for row in rows}
    rels = {row["relationship_type"] for row in rows}
    out: dict[str, JsonValue] = {
        "person1_element": rows[0]["person1_element"] if len(p1_elems) == 1 else None,
        "person2_element": rows[0]["person2_element"] if len(p2_elems) == 1 else None,
        "relationship_type": rows[0]["relationship_type"] if len(rels) == 1 else None,
    }
    if len(p1_elems) > 1 or len(p2_elems) > 1 or len(rels) > 1:
        out["status"] = "boundary_ambiguous"
        dedup_cands: list[JsonValue] = []
        seen_cand_keys: set[tuple[object, object]] = set()
        for row in rows:
            key = (
                row["person1_element"] if len(p1_elems) > 1 else None,
                row["person2_element"] if len(p2_elems) > 1 else None,
            )
            if key in seen_cand_keys:
                continue
            seen_cand_keys.add(key)
            cand: dict[str, JsonValue] = {}
            if len(p1_elems) > 1:
                cand["person1_day_stem"] = row["person1_day_stem"]
                cand["person1_element"] = row["person1_element"]
            if len(p2_elems) > 1:
                cand["person2_day_stem"] = row["person2_day_stem"]
                cand["person2_element"] = row["person2_element"]
            cand["relationship_type"] = row["relationship_type"]
            dedup_cands.append(cand)
        out["candidates"] = dedup_cands
    return out


def calculate_compatibility_analysis(
    person1: PersonInfo,
    person2: PersonInfo,
    relationship_type: Literal[
        "general", "marriage", "friendship", "business", "family"
    ] = "general",
    *,
    person1_zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
    person2_zi_hour_policy: ZiHourPolicy = "day_rollover_at_23",
) -> dict[str, JsonValue]:
    """Build both natal charts once and compute full compatibility facts."""
    contexts = {
        "person1": build_birth_computation_context(
            person1,
            field_prefix="person1_",
            zi_hour_policy=person1_zi_hour_policy,
        ),
        "person2": build_birth_computation_context(
            person2,
            field_prefix="person2_",
            zi_hour_policy=person2_zi_hour_policy,
        ),
    }
    natal_charts = {
        role: build_destiny_payload(context) for role, context in contexts.items()
    }
    p1_candidates = contexts["person1"].candidate_three_pillars or (
        contexts["person1"].birth_pillars,
    )
    p2_candidates = contexts["person2"].candidate_three_pillars or (
        contexts["person2"].birth_pillars,
    )
    unknown_roles = [
        role for role in ("person1", "person2") if "coverage" in natal_charts[role]
    ]
    any_boundary_sensitive = any(
        bool(
            (natal_charts[role].get("coverage") or {}).get("boundary_sensitive_pillars")
        )
        for role in unknown_roles
    )
    comp_status = (
        "boundary_ambiguous"
        if any_boundary_sensitive
        else (
            "incomplete_missing_hour"
            if unknown_roles
            else "not_adjudicated_engineering_cutoff_omitted"
        )
    )

    payload: dict[str, JsonValue] = {
        "relationship_type": relationship_type,
        "person_info": {
            role: {
                "name": chart["person_info"]["name"],
                "birth_datetime": chart["person_info"]["birth_datetime"],
                "normalized_birth_datetime": chart["person_info"][
                    "normalized_birth_datetime"
                ],
                "gender": chart["person_info"]["gender"],
            }
            for role, chart in natal_charts.items()
        },
        "natal_contexts": {
            role: {
                "four_pillars": chart["four_pillars"],
                "calendar_context": chart["calendar_context"],
                "element_distribution": chart["element_distribution"],
                "day_master": chart["day_master"],
                "preference_assessment": {
                    "assessment_status": chart["structure_profile"][
                        "assessment_status"
                    ],
                    "dominant_structure": (
                        chart["structure_profile"].get("dominant_structure") or {}
                    ).get("label"),
                    "useful_elements": chart["structure_profile"]["useful_elements"],
                    "avoid_elements": chart["structure_profile"]["avoid_elements"],
                    "neutral_elements": chart["structure_profile"]["neutral_elements"],
                },
            }
            for role, chart in natal_charts.items()
        },
        "element_relationship": _evaluate_element_relationship(
            p1_candidates,
            p2_candidates,
            natal_charts["person1"]["day_master"].get("element"),
            natal_charts["person2"]["day_master"].get("element"),
        ),
        "nayin_comparison": analyze_nayin_compatibility_candidates(
            p1_candidates, p2_candidates
        ),
        "day_pillar_synergy": analyze_day_pillar_synergy_candidates(
            p1_candidates, p2_candidates
        ),
        "element_complementarity": {
            "status": comp_status,
            "basis": "element_distribution_without_20pct_engineering_cutoff",
            "person1_element_distribution": (
                None
                if "person1" in unknown_roles
                else natal_charts["person1"]["element_distribution"]
            ),
            "person2_element_distribution": (
                None
                if "person2" in unknown_roles
                else natal_charts["person2"]["element_distribution"]
            ),
        },
        "cross_shensha": analyze_cross_shensha_candidates(p1_candidates, p2_candidates),
        "cross_chart_relations": cross_chart_relations_candidates(
            p1_candidates, p2_candidates
        ),
        "directional_ten_gods": compute_directional_ten_gods_candidates(
            p1_candidates, p2_candidates
        ),
    }
    if unknown_roles:
        omitted_components: list[JsonValue] = []
        boundary_warnings: list[JsonValue] = []
        persons_coverage: dict[str, JsonValue] = {}
        for role in unknown_roles:
            cov = natal_charts[role]["coverage"]
            persons_coverage[role] = {
                k: v
                for k, v in cov.items()
                if k
                not in {
                    "boundary_warnings",
                    "omitted_components",
                    "reference_clock_policy",
                    "computed_pillars",
                    "known_pillars",
                    "three_pillar_candidates",
                    "lunar_date_candidates",
                }
            }
            omitted_components.extend([f"{role}.hour_pillar", f"{role}.hour_ten_gods"])
            for warning in cov.get("boundary_warnings", []):
                boundary_warnings.append(f"[{role}] {warning}")
            if "day" in cov.get("boundary_sensitive_pillars", []):
                boundary_warnings.append(
                    f"[{role}] 日柱存在边界敏感性，day_pillar_synergy 与 directional_ten_gods 随候选项变化。"
                )
        omitted_components.extend(
            [
                "cross_chart_hour_relations",
                "cross_shensha_hour_hits",
                "directional_ten_gods_hour_stars",
            ]
        )
        unknown_hour_persons: list[JsonValue] = list(unknown_roles)
        payload["coverage"] = {
            "mode": "three_pillars_hour_unknown",
            "unknown_hour_persons": unknown_hour_persons,
            "persons": persons_coverage,
            "omitted_components": omitted_components,
            "boundary_warnings": boundary_warnings,
        }
    return payload
