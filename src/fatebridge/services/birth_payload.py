"""Shared public birth-analysis payload, separate from service entry points."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from fatebridge.core.bazi.calendar import resolve_month_duty
from fatebridge.core.bazi.relations import (
    check_hidden_patterns,
    check_pillar_pair_patterns,
    check_pillar_patterns,
    check_stem_patterns,
)
from fatebridge.core.bazi.strength import analyze_elements_and_structure
from fatebridge.services._window_runner import fold_invariant_values
from fatebridge.services.birth_context import (
    BirthComputationContext,
    build_unknown_hour_coverage,
)
from fatebridge.services.timing_state import build_bazi_person_info
from fatebridge.utils.formatting import create_pillar_dict


def _pillars_str_map(pillars: dict[str, tuple[str, str]]) -> dict[str, str]:
    return {k: f"{v[0]}{v[1]}" for k, v in pillars.items()}


def _invariant_field(items: list[Mapping[str, object]], key: str) -> object:
    is_same, value = fold_invariant_values([item.get(key) for item in items])
    return value if is_same else None


def _build_patterns_payload(
    pillars: dict[str, tuple[str, str]],
    analysis: Mapping[str, object],
) -> dict[str, object]:
    return {
        "harmony": analysis["harmony_patterns"],
        "clash": analysis["clash_patterns"],
        "stems": check_stem_patterns(pillars),
        "hidden": check_hidden_patterns(pillars),
        "pillar_relationships": check_pillar_patterns(pillars),
        "pillar_pair_relationships": check_pillar_pair_patterns(pillars),
    }


def _build_unknown_hour_day_master(
    cand_pairs: list[tuple[dict[str, tuple[str, str]], dict[str, Any]]],
    dm_list: list[Mapping[str, object]],
    changsheng_school: str,
) -> dict[str, object]:
    day_master: dict[str, object] = {
        "stem": _invariant_field(dm_list, "stem"),
        "element": _invariant_field(dm_list, "element"),
        "polarity": _invariant_field(dm_list, "polarity"),
        "month_phase": _invariant_field(dm_list, "month_phase"),
        "in_season": _invariant_field(dm_list, "in_season"),
        "vigorous_roots": _invariant_field(dm_list, "vigorous_roots"),
        "strength": None,
        "support_share": None,
        "life_stages": _invariant_field(dm_list, "life_stages"),
        "changsheng_school": changsheng_school,
        "engineering_index": None,
    }
    if len(cand_pairs) > 1:
        day_master["candidates"] = [
            {
                "pillars": _pillars_str_map(cand),
                "stem": dm["stem"],
                "element": dm["element"],
                "polarity": dm["polarity"],
                "month_phase": dm["month_phase"],
                "in_season": dm["in_season"],
                "vigorous_roots": dm["vigorous_roots"],
                "life_stages": dm["life_stages"],
            }
            for cand, analysis in cand_pairs
            for dm in (analysis["day_master"],)
        ]
    return day_master


def _build_unknown_hour_structure_profile(
    cand_pairs: list[tuple[dict[str, tuple[str, str]], dict[str, Any]]],
    sp_list: list[dict[str, Any]],
    honest_status: str,
    day_and_month_invariant: bool,
    all_three_invariant: bool,
) -> dict[str, object]:
    first_recognized = sp_list[0]["recognized_structures"]
    invariant_recognized = [
        item
        for item in first_recognized
        if all(item in sp["recognized_structures"] for sp in sp_list[1:])
    ]
    same_month_pattern = len(cand_pairs) == 1 or all(
        sp["month_pattern"] == sp_list[0]["month_pattern"] for sp in sp_list[1:]
    )
    base_month_pattern = (
        {**sp_list[0]["month_pattern"], "scope": "three_pillars_only"}
        if day_and_month_invariant and same_month_pattern
        else None
    )
    structure_profile: dict[str, object] = {
        "assessment_status": honest_status,
        "month_pattern": base_month_pattern,
        "dominant_structure": None,
        "recognized_structures": invariant_recognized,
        "useful_elements": None,
        "avoid_elements": None,
        "neutral_elements": None,
        "fuyi_elements": None,
        "tiaohou_elements": (
            sp_list[0]["tiaohou_elements"] if day_and_month_invariant else None
        ),
        "tongguan_elements": None,
        "useful_ten_gods": None,
        "seasonal_climate": (
            sp_list[0]["seasonal_climate"] if day_and_month_invariant else None
        ),
        "harmony_patterns": (
            sp_list[0]["harmony_patterns"] if all_three_invariant else None
        ),
        "clash_patterns": (
            sp_list[0]["clash_patterns"] if all_three_invariant else None
        ),
    }
    if len(cand_pairs) > 1:
        structure_profile["candidates"] = [
            {
                "pillars": _pillars_str_map(cand),
                "month_pattern": analysis["structure_profile"]["month_pattern"],
                "seasonal_climate": (
                    {
                        k: v
                        for k, v in analysis["structure_profile"][
                            "seasonal_climate"
                        ].items()
                        if k != "observations"
                    }
                    if isinstance(
                        analysis["structure_profile"].get("seasonal_climate"), dict
                    )
                    else None
                ),
            }
            for cand, analysis in cand_pairs
        ]
    return structure_profile


def _build_unknown_hour_strength_model(
    ea: Mapping[str, object],
    cand_pairs: list[tuple[dict[str, tuple[str, str]], dict[str, Any]]],
    honest_status: str,
) -> dict[str, object]:
    sm_base = ea["strength_model"]
    assert isinstance(sm_base, Mapping)
    return {
        "model": sm_base["model"],
        "method_id": sm_base["method_id"],
        "basis": sm_base["basis"],
        "status": honest_status,
        "policy": sm_base["policy"],
        "strength_level": None,
        "numerical_strength_level": None,
        "decision_rule": None,
        "support_share": None,
        "support_strength": None,
        "weaken_strength": None,
        "effective_elements": None,
        "special_structure": None,
        "dominant_structure": None,
        "fuyi_elements": None,
        "fuyi_avoid_elements": None,
        "tongguan_elements": None,
        "tiaohou_elements": None,
        "useful_elements": None,
        "avoid_elements": None,
        "neutral_elements": None,
        "favorable_elements": None,
        "favorable_elements_status": honest_status,
        "candidates": [
            {
                "pillars": _pillars_str_map(cand),
                "hour_unknown_provisional": True,
                "strength_level": sm["strength_level"],
                "numerical_strength_level": sm["numerical_strength_level"],
                "support_share": sm["support_share"],
                "useful_elements": sm["useful_elements"],
                "avoid_elements": sm["avoid_elements"],
                "special_structure": sm["special_structure"],
            }
            for cand, analysis in cand_pairs
            for sm in (analysis["strength_model"],)
        ],
    }


def _guard_unknown_hour_duty(
    context: BirthComputationContext,
    candidates: tuple[dict[str, tuple[str, str]], ...],
    sensitive: set[str],
) -> dict[str, object] | None:
    duty = deepcopy(context.intra_month_duty)
    if not (isinstance(duty, dict) and (sensitive & {"month", "day"})):
        return duty
    if "month" in sensitive:
        return {
            "status": "boundary_ambiguous",
            "month_branch": None,
            "selected_stem": None,
            "ten_god": None,
            "candidates": [
                {
                    "pillars": _pillars_str_map(cand),
                    "month_branch": cand["month"][1],
                    "day_stem": cand["day"][0],
                }
                for cand in candidates
            ],
        }
    duty["status"] = "boundary_ambiguous"
    duty["ten_god"] = None
    if isinstance(duty.get("schedule"), list):
        duty["schedule"] = [
            {k: v for k, v in row.items() if k != "ten_god"} for row in duty["schedule"]
        ]
    days_since_start = context.birth_calendar_context["bazi_month_boundary"].get(
        "days_since_start"
    )
    duty["selected_ten_god_candidates"] = [
        {
            "day_pillar": f"{cand['day'][0]}{cand['day'][1]}",
            "ten_god": resolve_month_duty(
                cand["month"][1],
                days_since_start,
                day_stem=cand["day"][0],
                profile=context.duty_profile,
            ).get("ten_god"),
        }
        for cand in candidates
    ]
    return duty


def _build_unknown_hour_sections(
    context: BirthComputationContext,
    ea: dict[str, Any],
    coverage: dict[str, Any],
) -> dict[str, Any]:
    sensitive = set(coverage.get("boundary_sensitive_pillars", []))
    honest_status = "boundary_ambiguous" if sensitive else "incomplete_missing_hour"
    candidates = context.candidate_three_pillars or (context.birth_pillars,)
    cand_pairs = [
        (
            cand,
            analyze_elements_and_structure(
                cand, changsheng_school=context.changsheng_school
            ),
        )
        for cand in candidates
    ]
    dm_list = [analysis["day_master"] for _, analysis in cand_pairs]
    sp_list = [analysis["structure_profile"] for _, analysis in cand_pairs]
    day_and_month_invariant = not (sensitive & {"month", "day"})
    all_three_invariant = not (sensitive & {"year", "month", "day"})

    day_master = _build_unknown_hour_day_master(
        cand_pairs, dm_list, context.changsheng_school
    )
    structure_profile = _build_unknown_hour_structure_profile(
        cand_pairs,
        sp_list,
        honest_status,
        day_and_month_invariant,
        all_three_invariant,
    )
    strength_model = _build_unknown_hour_strength_model(ea, cand_pairs, honest_status)

    if not sensitive:
        ten_gods: dict[str, Any] = ea["ten_gods"]
    else:
        day_stem_invariant = _invariant_field(dm_list, "stem") is not None
        ten_gods = {
            pos: (
                ea["ten_gods"][pos]
                if day_stem_invariant and pos not in sensitive
                else None
            )
            for pos in ("year", "month", "day")
        }
        ten_gods["status"] = "boundary_ambiguous"
        ten_gods["candidates"] = [
            {
                "pillars": _pillars_str_map(cand),
                "ten_gods": {
                    pos: [
                        {"character": row["character"], "ten_god": row["ten_god"]}
                        for row in rows
                    ]
                    for pos, rows in analysis["ten_gods"].items()
                },
            }
            for cand, analysis in cand_pairs
        ]

    duty = _guard_unknown_hour_duty(context, candidates, sensitive)
    patterns: dict[str, object] = (
        _build_patterns_payload(context.birth_pillars, ea)
        if all_three_invariant
        else {
            "status": "boundary_ambiguous",
            "candidates": [
                {
                    "pillars": _pillars_str_map(cand),
                    **_build_patterns_payload(cand, analysis),
                }
                for cand, analysis in cand_pairs
            ],
        }
    )

    result: dict[str, object] = {
        "day_master": day_master,
        "favorable_elements": None,
        "favorable_elements_status": honest_status,
        "avoid_elements": None,
        "ten_gods": ten_gods,
        "structure_profile": structure_profile,
        "strength_model": strength_model,
        "intra_month_duty": duty,
        "patterns": patterns,
    }
    if sensitive:
        honest_pillars = create_pillar_dict(context.birth_pillars)
        for pos in ("year", "month", "day", "hour"):
            if pos in sensitive or pos not in context.birth_pillars:
                honest_pillars[pos] = None
        result["four_pillars"] = honest_pillars
        result["element_distribution"] = None
        result["element_seasonal_phase"] = None
    return result


def build_destiny_payload(
    context: BirthComputationContext,
    *,
    analysis_type: str = "bazi_overview",
) -> dict[str, Any]:
    """Render the clean, structured destiny-analysis payload from a shared birth context."""
    person = context.person
    normalized = context.normalized_birth_time
    ea = context.element_analysis
    unknown_hour = bool(getattr(person, "birth_time_unknown", False))

    payload: dict[str, Any] = {
        "analysis_type": analysis_type,
        "person_info": build_bazi_person_info(context),
        "four_pillars": create_pillar_dict(context.birth_pillars),
        "day_master": ea["day_master"],
        "element_distribution": ea["element_distribution"],
        "element_seasonal_phase": ea["element_seasonal_phase"],
        "favorable_elements": ea["favorable_elements"],
        "favorable_elements_status": ea["favorable_elements_status"],
        "avoid_elements": ea["avoid_elements"],
        "ten_gods": ea["ten_gods"],
        "structure_profile": ea["structure_profile"],
        "strength_model": ea["strength_model"],
        "intra_month_duty": context.intra_month_duty,
        "patterns": _build_patterns_payload(context.birth_pillars, ea),
        "calendar_context": context.birth_calendar_context,
    }
    if unknown_hour:
        coverage = context.coverage or build_unknown_hour_coverage(
            normalized.input_datetime.date(),
            normalized.timezone,
            mode="three_pillars_hour_unknown",
            omitted_components=[
                "hour_pillar",
                "hour_ten_gods",
                "hour_shensha",
                "minggong",
                "shengong",
                "dayun_exact_onset_hour",
            ],
            zi_hour_policy=context.zi_hour_policy,
            longitude=normalized.longitude,
            use_true_solar_time=bool(person.use_true_solar_time),
            solar_time_strategy=(normalized.solar_time_strategy or "apparent"),
        )
        payload["coverage"] = coverage
        payload.update(_build_unknown_hour_sections(context, ea, coverage))
    return payload
