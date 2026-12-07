"""Shared public birth-analysis payload, separate from service entry points."""

from __future__ import annotations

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
from fatebridge.services.birth_context import (
    BirthComputationContext,
    build_unknown_hour_coverage,
)
from fatebridge.utils.birth_input import canonical_gender
from fatebridge.utils.formatting import (
    create_pillar_dict,
    format_birth_datetime_display,
)


def _pillars_str_map(pillars: dict[str, tuple[str, str]]) -> dict[str, str]:
    return {k: f"{v[0]}{v[1]}" for k, v in pillars.items()}


def _invariant_field(items: list[dict[str, Any]], key: str) -> Any:
    first = items[0].get(key)
    return first if all(item.get(key) == first for item in items[1:]) else None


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

    day_master: dict[str, Any] = {
        "stem": _invariant_field(dm_list, "stem"),
        "element": _invariant_field(dm_list, "element"),
        "polarity": _invariant_field(dm_list, "polarity"),
        "month_phase": _invariant_field(dm_list, "month_phase"),
        "in_season": _invariant_field(dm_list, "in_season"),
        "vigorous_roots": _invariant_field(dm_list, "vigorous_roots"),
        "strength": None,
        "support_share": None,
        "life_stages": _invariant_field(dm_list, "life_stages"),
        "changsheng_school": context.changsheng_school,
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

    day_and_month_invariant = not (sensitive & {"month", "day"})
    all_three_invariant = not (sensitive & {"year", "month", "day"})
    first_recognized = sp_list[0]["recognized_structures"]
    invariant_recognized = [
        item
        for item in first_recognized
        if all(item in sp["recognized_structures"] for sp in sp_list[1:])
    ]
    base_month_pattern = (
        {**sp_list[0]["month_pattern"], "scope": "three_pillars_only"}
        if day_and_month_invariant and len(cand_pairs) == 1
        else (
            {**sp_list[0]["month_pattern"], "scope": "three_pillars_only"}
            if all(
                sp["month_pattern"] == sp_list[0]["month_pattern"] for sp in sp_list[1:]
            )
            and day_and_month_invariant
            else None
        )
    )
    structure_profile: dict[str, Any] = {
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

    strength_model: dict[str, Any] = {
        "model": ea["strength_model"]["model"],
        "method_id": ea["strength_model"]["method_id"],
        "basis": ea["strength_model"]["basis"],
        "status": honest_status,
        "policy": ea["strength_model"]["policy"],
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

    if not sensitive:
        ten_gods: dict[str, Any] = ea["ten_gods"]
    else:
        day_stem_invariant = _invariant_field(dm_list, "stem") is not None
        ten_gods = {}
        for pos in ("year", "month", "day"):
            if day_stem_invariant and pos not in sensitive:
                ten_gods[pos] = ea["ten_gods"][pos]
            else:
                ten_gods[pos] = None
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

    duty = deepcopy(context.intra_month_duty)
    if isinstance(duty, dict) and (sensitive & {"month", "day"}):
        if "month" in sensitive:
            duty = {
                "status": "boundary_ambiguous",
                "branch": None,
                "selected_stem": None,
                "selected_ten_god": None,
                "candidates": [
                    {
                        "pillars": _pillars_str_map(cand),
                        "branch": cand["month"][1],
                        "day_stem": cand["day"][0],
                    }
                    for cand in candidates
                ],
            }
        else:
            duty["status"] = "boundary_ambiguous"
            duty["selected_ten_god"] = None
            if isinstance(duty.get("schedule"), list):
                duty["schedule"] = [
                    {k: v for k, v in row.items() if k != "ten_god"}
                    for row in duty["schedule"]
                ]
            duty["selected_ten_god_candidates"] = [
                {
                    "day_pillar": f"{cand['day'][0]}{cand['day'][1]}",
                    "selected_ten_god": resolve_month_duty(
                        cand["month"][1],
                        context.birth_calendar_context["bazi_month_boundary"].get(
                            "days_since_start"
                        ),
                        day_stem=cand["day"][0],
                        profile=context.duty_profile,
                    ).get("selected_ten_god"),
                }
                for cand in candidates
            ]

    if all_three_invariant:
        patterns: dict[str, Any] = {
            "harmony": ea["harmony_patterns"],
            "clash": ea["clash_patterns"],
            "stems": check_stem_patterns(context.birth_pillars),
            "hidden": check_hidden_patterns(context.birth_pillars),
            "pillar_relationships": check_pillar_patterns(context.birth_pillars),
            "pillar_pair_relationships": check_pillar_pair_patterns(
                context.birth_pillars
            ),
        }
    else:
        patterns = {
            "status": "boundary_ambiguous",
            "candidates": [
                {
                    "pillars": _pillars_str_map(cand),
                    "harmony": analysis["harmony_patterns"],
                    "clash": analysis["clash_patterns"],
                    "stems": check_stem_patterns(cand),
                    "hidden": check_hidden_patterns(cand),
                    "pillar_relationships": check_pillar_patterns(cand),
                    "pillar_pair_relationships": check_pillar_pair_patterns(cand),
                }
                for cand, analysis in cand_pairs
            ],
        }

    result: dict[str, Any] = {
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
    birth_datetime = normalized.input_datetime
    corrected = normalized.corrected_datetime
    include_minutes = (
        person.birth_minute != 0 or normalized.applied or corrected.minute != 0
    )

    ea = context.element_analysis
    structure_profile = ea["structure_profile"]
    unknown_hour = bool(getattr(person, "birth_time_unknown", False))
    birth_display = (
        f"{birth_datetime.year:04d}年{birth_datetime.month:02d}月{birth_datetime.day:02d}日 (时辰未知)"
        if unknown_hour
        else format_birth_datetime_display(
            birth_datetime,
            include_minutes=include_minutes,
            include_seconds=person.birth_second is not None,
        )
    )
    normalized_display = (
        None
        if unknown_hour
        else format_birth_datetime_display(
            corrected,
            include_minutes=True,
            include_seconds=person.birth_second is not None,
        )
    )

    payload: dict[str, Any] = {
        "analysis_type": analysis_type,
        "person_info": {
            "name": person.name or "未提供",
            "birth_datetime": birth_display,
            "normalized_birth_datetime": normalized_display,
            "gender": canonical_gender(person.gender),
            "birth_place": person.birth_place or "未提供",
            "birth_timezone": normalized.timezone,
            "birth_longitude": normalized.longitude,
            "zi_hour_policy": context.zi_hour_policy,
            "time_adjustment": normalized.as_dict(),
        },
        "four_pillars": create_pillar_dict(context.birth_pillars),
        "day_master": ea["day_master"],
        "element_distribution": ea["element_distribution"],
        "element_seasonal_phase": ea["element_seasonal_phase"],
        "favorable_elements": ea["favorable_elements"],
        "favorable_elements_status": ea["favorable_elements_status"],
        "avoid_elements": ea["avoid_elements"],
        "ten_gods": ea["ten_gods"],
        "structure_profile": structure_profile,
        "strength_model": ea["strength_model"],
        "intra_month_duty": context.intra_month_duty,
        "patterns": {
            "harmony": ea["harmony_patterns"],
            "clash": ea["clash_patterns"],
            "stems": check_stem_patterns(context.birth_pillars),
            "hidden": check_hidden_patterns(context.birth_pillars),
            "pillar_relationships": check_pillar_patterns(context.birth_pillars),
            "pillar_pair_relationships": check_pillar_pair_patterns(
                context.birth_pillars
            ),
        },
        "calendar_context": context.birth_calendar_context,
    }
    if unknown_hour:
        coverage = context.coverage or build_unknown_hour_coverage(
            birth_datetime.date(),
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
