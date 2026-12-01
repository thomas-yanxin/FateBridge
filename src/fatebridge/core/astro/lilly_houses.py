"""Separate Lilly's house facts from roles and incomplete judgement claims."""

from __future__ import annotations

from typing import Any, Callable

from fatebridge.core.planetary_event_order import ordered_contact
from fatebridge.utils.house_systems import (
    canonical_house_system_name,
    normalize_zodiac_type,
)

HOUSE_ORDER = (1, 10, 7, 4, 11, 5, 9, 3, 2, 8, 6, 12)
HOUSE_POINTS = {
    1: 5,
    10: 5,
    7: 4,
    4: 4,
    11: 4,
    2: 3,
    5: 3,
    9: 2,
    3: 1,
    12: -5,
    8: -2,
    6: -2,
}


def house_condition(
    occupied_house: int | None, house_system: str | None, zodiac_type: str | None
) -> dict[str, Any]:
    if occupied_house is not None and occupied_house not in HOUSE_ORDER:
        raise ValueError("Occupied house must be 1..12 or unknown")
    canonical_hs = (
        canonical_house_system_name(house_system)
        if isinstance(house_system, str) and house_system
        else house_system
    )
    canonical_zt = (
        normalize_zodiac_type(zodiac_type)
        if isinstance(zodiac_type, str) and zodiac_type
        else zodiac_type
    )
    return {
        "occupied_house": occupied_house,
        "house_class": (
            None
            if occupied_house is None
            else (
                "angular"
                if occupied_house in {1, 10, 7, 4}
                else "succedent" if occupied_house in {11, 2, 8, 5} else "cadent"
            )
        ),
        "p48_strength_rank": (
            None if occupied_house is None else HOUSE_ORDER.index(occupied_house) + 1
        ),
        "p48_rank_condition": "Ordinal comparison when two planets are otherwise equally dignified; distinct from p115 house points",
        "p115_house_points": (
            None if occupied_house is None else HOUSE_POINTS[occupied_house]
        ),
        "points_scope": "House row only",
        "assignment_policy": "Literal selected-chart occupied house; the separate house_assignment receipt evaluates p33 cusp virtue",
        "house_system": canonical_hs,
        "zodiac_type": canonical_zt,
        "source_method_scope": (
            "selected_regiomontanus_tropical_house_facts"
            if canonical_hs == "regiomontanus" and canonical_zt == "tropical"
            else "other_or_unknown_chart_method_modern_extension"
        ),
        "source_pages": [48, 50, 115],
    }


def _all(values: list[bool | None]) -> bool | None:
    return False if False in values else None if None in values else True


def dwelling_clause(
    states: dict[str, dict[str, Any]],
    querent: str,
    quesited: str,
    history: dict[str, Any],
    event_paths: dict[str, Any],
    phase: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any] | None],
) -> dict[str, Any]:
    """P126-127 rejects dwelling alone; compute named necessary subconditions.

    The Moon's last/next physical contacts and current separating/applying rays
    are checked separately from the stricter p126 reception/path conditions.
    """
    occupied = states[quesited].get("geometric_house")
    if occupied is None:
        occupied = states[quesited].get("house")
    in_first = None if occupied is None else occupied == 1
    distinct = len({querent, quesited, "moon"}) == 3
    prior = following = None
    last_source = next_target = separates = applies = None
    available = (
        history.get("status") == "computed"
        and history.get("constant_velocity_projection") is False
    )
    if available and distinct:
        events = history.get("events", [])
        unresolved = history.get("unresolved_intervals", [])
        prior, prior_order = ordered_contact(events, unresolved, "moon", past=True)
        following, following_order = ordered_contact(events, unresolved, "moon")
        last_source = (
            None
            if prior_order is not True or prior is None
            else quesited in prior["bodies"]
        )
        next_target = (
            None
            if following_order is not True or following is None
            else querent in following["bodies"]
        )
        source_phase = phase(states["moon"], states[quesited])
        target_phase = phase(states["moon"], states[querent])
        separates = (
            None
            if source_phase is None
            or prior is None
            or prior_order is not True
            or source_phase["phase"] == "unavailable"
            else source_phase["phase"] == "separating"
            and source_phase["aspect"] == prior["aspect"]
        )
        applies = (
            None
            if target_phase is None
            or following is None
            or following_order is not True
            or target_phase["phase"] == "unavailable"
            else target_phase["phase"] == "applying"
            and target_phase["aspect"] == following["aspect"]
        )
    lunar_sequence = (
        _all([last_source, next_target, separates, applies]) if distinct else None
    )
    premise = _all([in_first, lunar_sequence])
    indexes = [
        i
        for i, p in enumerate(event_paths.get("paths", []))
        if p["mode"] == "translation" and p["actors"] == [quesited, "moon", querent]
    ]
    return {
        "rule_id": "lilly_1647_p126_127_dwelling_necessary_conditions_v1",
        "source_pages": [126, 127],
        "quesited_occupied_house": occupied,
        "quesited_in_first_house": in_first,
        "dwelling_alone_sufficient": False,
        "distinct_lunar_transfer_actors": distinct,
        "moon_last_contact_is_quesited": last_source,
        "moon_next_contact_is_querent": next_target,
        "moon_separating_from_prior_source_ray_now": separates,
        "moon_applying_to_next_recipient_ray_now": applies,
        "lunar_sequence_subconditions_satisfied": lunar_sequence,
        "named_necessary_conditions_satisfied": premise,
        "prior_lunar_contact": prior,
        "next_lunar_contact": following,
        "matching_p126_event_path_indexes": indexes,
        "event_history_status": history.get("status", "unavailable"),
        "event_history_unavailable_reason": history.get("unavailable_reason"),
        "event_history_window_tt": history.get("window_tt"),
        "event_history_completeness_scope": history.get("completeness_scope"),
        "scope": "Question-epoch literal occupancy and last/next seven-planet longitude contacts in declared finite history",
    }
