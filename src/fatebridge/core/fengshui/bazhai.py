"""BaZhai sitting-trigram charts, 1864 MingGua, YouNian element relations, and YangZhai SanYao."""

from __future__ import annotations

from typing import Any

from fatebridge.core.divination import BAGUA_BY_NAME
from fatebridge.core.fengshui.calendar import (
    SANYUAN_EPOCH_YEAR,
    boundary_dates,
    boundary_model_policy,
    lichun_resolution,
    normalize_approximate_resolution,
    year_context,
)
from fatebridge.core.fengshui.directions import (
    ELEMENT_TO_EN,
    EN_ELEMENT_CONTROLS,
    EN_ELEMENT_GENERATES,
    SLUG_TO_MOUNTAIN,
    TRIGRAM_TO_ZH,
    raw_rule_data,
    sitting_from_facing,
    sitting_from_mountain,
    sitting_support,
    wrap9,
)
from fatebridge.core.fengshui.models import BazhaiRequest, House, MingguaRequest

_FLIPS = (3, 2, 1, 2, 3, 2, 1)
_MASKS = (0, 4, 6, 7, 5, 1, 3, 2)
_EAST_TRIGRAMS = frozenset({"坎", "离", "震", "巽"})
_TRIGRAM_BITS = {
    name: sum(bit << i for i, bit in enumerate(info["lines"]))
    for name, info in BAGUA_BY_NAME.items()
}


def you_nian_trace(base_bits: int, target_bits: int) -> dict[str, Any]:
    mask = base_bits ^ target_bits
    step = _MASKS.index(mask)
    changed = [line for line in (1, 2, 3) if mask & (1 << (line - 1))]
    return {
        "operation_count": step,
        "cumulative_flip_sequence": list(_FLIPS[:step]),
        "net_changed_lines": changed,
        "net_changed_line_count": len(changed),
        "changed_line_mask": mask,
    }


def palace_star_relationship(
    palace_element: str, star_name: str, star_element: str
) -> dict[str, Any]:
    if palace_element == star_element:
        code, label = "same_element", "宫星比和"
    elif EN_ELEMENT_GENERATES[palace_element] == star_element:
        code, label = "palace_generates_star", "宫生星"
    elif EN_ELEMENT_GENERATES[star_element] == palace_element:
        code, label = "star_generates_palace", "星生宫"
    elif EN_ELEMENT_CONTROLS[palace_element] == star_element:
        code, label = "palace_controls_star", "宫克星"
    else:
        code, label = "star_controls_palace", "星克宫"
    return {
        "palace_element": palace_element,
        "star_element": star_element,
        "star_name": star_name,
        "relationship": code,
        "traditional_label": label,
    }


def placement_application(palace: dict[str, Any]) -> dict[str, Any]:
    return {
        "star": palace["star"],
        "palace_star_relation": palace["palace_star_relation"],
    }


def sectors(base: str, subject_id: str, basis: str) -> dict[str, Any]:
    stars = raw_rule_data("bazhai_stars")
    directions = raw_rule_data("directions")
    base_bits = _TRIGRAM_BITS[base]
    result: dict[str, Any] = {}
    for direction, info in directions.items():
        mask = base_bits ^ _TRIGRAM_BITS[info["trigram"]]
        star = stars[str(mask)]
        step = _MASKS.index(mask)
        rel = palace_star_relationship(info["element"], star["name"], star["element"])
        result[direction] = {
            "star": star,
            "changed_line_mask": mask,
            "operation_count": step,
            "palace_star_relation": rel["relationship"],
        }
    return result


def _trigram_pair_relation(
    from_role: str, from_trigram: str, to_role: str, to_trigram: str
) -> dict[str, Any]:
    """Compute YouNian star and five-element relation between two SanYao trigrams."""
    stars = raw_rule_data("bazhai_stars")
    star = stars[str(_TRIGRAM_BITS[from_trigram] ^ _TRIGRAM_BITS[to_trigram])]
    from_elem = ELEMENT_TO_EN[BAGUA_BY_NAME[from_trigram]["element"]]
    to_elem = ELEMENT_TO_EN[BAGUA_BY_NAME[to_trigram]["element"]]
    if from_elem == to_elem:
        elem_rel, elem_label = "same_element", f"{from_role}{to_role}比和"
    elif EN_ELEMENT_GENERATES[from_elem] == to_elem:
        elem_rel, elem_label = "first_generates_second", f"{from_role}生{to_role}"
    elif EN_ELEMENT_GENERATES[to_elem] == from_elem:
        elem_rel, elem_label = "second_generates_first", f"{to_role}生{from_role}"
    elif EN_ELEMENT_CONTROLS[from_elem] == to_elem:
        elem_rel, elem_label = "first_controls_second", f"{from_role}克{to_role}"
    else:
        elem_rel, elem_label = "second_controls_first", f"{to_role}克{from_role}"
    return {
        "from_trigram": from_trigram,
        "to_trigram": to_trigram,
        "from_element": from_elem,
        "to_element": to_elem,
        "younian_star": star,
        "element_relation": elem_rel,
        "element_label": elem_label,
        "same_group": (from_trigram in _EAST_TRIGRAMS)
        == (to_trigram in _EAST_TRIGRAMS),
    }


def yangzhai_sanyao(
    house_sitting_trigram: str | None, placements: list[Any]
) -> dict[str, Any] | None:
    """Evaluate 《阳宅三要》 (门/主/灶) trigram relations & East/West 4-house coherence."""
    directions = raw_rule_data("directions")
    entries_by_role: dict[str, list[tuple[str, Any]]] = {
        "door": [],
        "master_room": [],
        "stove": [],
    }
    for p in placements:
        if p.purpose == "door" and p.location_direction is not None:
            entries_by_role["door"].append((p.location_direction, p))
        elif p.purpose == "bed" and p.location_direction is not None:
            entries_by_role["master_room"].append((p.location_direction, p))
        elif p.purpose == "stove" and p.facing_direction is not None:
            entries_by_role["stove"].append((p.facing_direction, p))

    role_dirs: dict[str, str] = {}
    selected_objects: dict[str, str | None] = {}
    ambiguous_roles: dict[str, list[str]] = {}
    candidates_summary: dict[str, list[dict[str, Any]]] = {}
    for role in ("door", "master_room", "stove"):
        entries = sorted(
            entries_by_role[role],
            key=lambda item: (item[0], getattr(item[1], "object_id", None) or ""),
        )
        if not entries:
            continue
        distinct_dirs = sorted({d for d, _ in entries})
        primaries = [
            item for item in entries if getattr(item[1], "is_primary", None) is True
        ]
        if len(primaries) == 1:
            chosen_dir, chosen_obj = primaries[0]
            role_dirs[role] = chosen_dir
            selected_objects[role] = getattr(chosen_obj, "object_id", None)
        elif len(distinct_dirs) == 1:
            chosen_dir, chosen_obj = entries[0]
            role_dirs[role] = chosen_dir
            selected_objects[role] = getattr(chosen_obj, "object_id", None)
        else:
            ambiguous_roles[role] = distinct_dirs
            candidates_summary[role] = [
                {
                    "object_id": getattr(obj, "object_id", None),
                    "direction": direction,
                    "is_primary": getattr(obj, "is_primary", None),
                }
                for direction, obj in entries
            ]

    if not role_dirs and not ambiguous_roles:
        return None

    nodes: dict[str, dict[str, Any]] = {}
    if house_sitting_trigram is not None:
        nodes["house_sitting"] = {
            "trigram": house_sitting_trigram,
            "element": ELEMENT_TO_EN[BAGUA_BY_NAME[house_sitting_trigram]["element"]],
            "group": "east" if house_sitting_trigram in _EAST_TRIGRAMS else "west",
        }
    for role, direction in role_dirs.items():
        info = directions[direction]
        tri = info["trigram"]
        nodes[role] = {
            "direction": direction,
            "trigram": tri,
            "element": info["element"],
            "group": "east" if tri in _EAST_TRIGRAMS else "west",
        }

    groups = {n["group"] for n in nodes.values()}
    for conflict_dirs in ambiguous_roles.values():
        for direction in conflict_dirs:
            tri = directions[direction]["trigram"]
            groups.add("east" if tri in _EAST_TRIGRAMS else "west")
    coherence = (
        "east_four_coherent"
        if groups == {"east"}
        else "west_four_coherent" if groups == {"west"} else "east_west_mixed"
    )
    relations: dict[str, Any] = {}
    if "house_sitting" in nodes and "door" in nodes:
        relations["house_to_door"] = _trigram_pair_relation(
            "宅", nodes["house_sitting"]["trigram"], "门", nodes["door"]["trigram"]
        )
    if "house_sitting" in nodes and "master_room" in nodes:
        relations["house_to_master"] = _trigram_pair_relation(
            "宅",
            nodes["house_sitting"]["trigram"],
            "主",
            nodes["master_room"]["trigram"],
        )
    if "door" in nodes and "master_room" in nodes:
        relations["door_to_master"] = _trigram_pair_relation(
            "门", nodes["door"]["trigram"], "主", nodes["master_room"]["trigram"]
        )
    if "master_room" in nodes and "stove" in nodes:
        relations["master_to_stove"] = _trigram_pair_relation(
            "主", nodes["master_room"]["trigram"], "灶", nodes["stove"]["trigram"]
        )
    if "door" in nodes and "stove" in nodes:
        relations["door_to_stove"] = _trigram_pair_relation(
            "门", nodes["door"]["trigram"], "灶", nodes["stove"]["trigram"]
        )
    result: dict[str, Any] = {
        "nodes": nodes,
        "selection_status": (
            "ambiguous_multiple_placements" if ambiguous_roles else "resolved"
        ),
        "selected_object_ids": selected_objects,
        **({"ambiguous_roles": ambiguous_roles} if ambiguous_roles else {}),
        **({"role_candidates": candidates_summary} if candidates_summary else {}),
        "east_west_coherence": coherence,
        "relations": relations,
        "complete_sanyao": (
            not ambiguous_roles
            and all(k in role_dirs for k in ("door", "master_room", "stove"))
        ),
    }
    if ambiguous_roles:
        result["status"] = "ambiguous_multiple_roles"
        result["ambiguous_roles"] = ambiguous_roles
    return result


def _minggua_candidate(
    year: int,
    convention: str,
    subject_id: str,
    *,
    candidate_only: bool = False,
) -> dict[str, Any]:
    directions = raw_rule_data("directions")
    raw = wrap9(1 - (year - 1864) if convention == "male" else 5 + (year - 1864))
    number = (2 if convention == "male" else 8) if raw == 5 else raw
    trigram = next(
        i["trigram"] for i in directions.values() if i["palace_number"] == number
    )
    entry: dict[str, Any] = {
        "effective_year": year,
        "gender": convention,
        "raw_number": raw,
        "palace_number": number,
        "substitution": raw == 5,
        "trigram": trigram,
        "group": "east" if number in {1, 3, 4, 9} else "west",
        "sectors": sectors(trigram, subject_id, "personal_minggua"),
    }
    if candidate_only:
        entry["candidate_only"] = True
    return entry


def minggua(req: MingguaRequest, subject_id: str = "occupant") -> dict[str, Any]:
    resolved_at = req.resolved_birth_at()
    eff_date = req.resolved_birth_date()
    time = year_context(
        req.effective_birth_year,
        resolved_at,
        req.birth_timezone,
        req.year_boundary,
        resolve_interval=resolved_at is not None,
    )
    year = time["effective_year"]
    missing = []
    required_year_input = "birth_date_or_effective_birth_year"
    if time.get("effective_year_status") == "requires_confirmation":
        year = None
        required_year_input = (
            "confirmed_effective_birth_year_due_to_undefined_local_clock"
            if req.year_boundary == "january_1"
            else "confirmed_effective_birth_year_due_to_boundary_precision"
        )
    if eff_date is not None and resolved_at is None:
        day = eff_date
        resolution = (
            normalize_approximate_resolution(
                lichun_resolution(day.year, req.birth_timezone)
            )
            if req.year_boundary == "lichun"
            else None
        )
        projected_boundary = (
            boundary_dates(resolution, req.birth_timezone)
            if resolution is not None
            else None
        )
        unresolved_boundary_date = resolution is not None and projected_boundary is None
        boundary_day, possible_dates = projected_boundary or (None, set())
        uncertain_boundary = bool(
            resolution
            and boundary_day is not None
            and day in possible_dates
            and day != boundary_day
        )
        year = (
            None
            if unresolved_boundary_date or day == boundary_day or uncertain_boundary
            else day.year - int(boundary_day is not None and day < boundary_day)
        )
        time = {
            "effective_year": year,
            "year_boundary": req.year_boundary,
            "timezone_name": req.birth_timezone,
            "input_basis": "civil_date_no_fabricated_birth_hour",
            "birth_date": day.isoformat(),
        }
        if resolution is not None:
            time["boundary_resolution"] = resolution
            policy = boundary_model_policy(resolution, date_only=True)
            if uncertain_boundary and policy is not None:
                time["boundary_precision_policy"] = {
                    **policy,
                    "boundary_possible_civil_dates": sorted(
                        d.isoformat() for d in possible_dates
                    ),
                }
        if unresolved_boundary_date:
            time["effective_year_status"] = "requires_confirmation"
            required_year_input = (
                "confirmed_effective_birth_year_due_to_undefined_local_clock"
            )
        elif uncertain_boundary:
            time["effective_year_status"] = "requires_confirmation"
            time["candidate_effective_years"] = [day.year - 1, day.year]
            required_year_input = (
                "confirmed_effective_birth_year_due_to_boundary_precision"
            )
        else:
            if year is None:
                time["effective_year_status"] = "requires_confirmation"
                time["candidate_effective_years"] = [day.year - 1, day.year]
            required_year_input = "birth_hour_on_year_boundary"
    if year is None:
        missing.append(f"occupants.{subject_id}.{required_year_input}")
    known_gender = req.gender if req.gender in ("male", "female") else None
    if known_gender is None:
        missing.append(f"occupants.{subject_id}.gender")

    candidates: list[dict[str, Any]] = []
    conventions = [known_gender] if known_gender else ["male", "female"]
    if year is not None:
        for convention in conventions:
            candidates.append(_minggua_candidate(year, convention, subject_id))
    else:
        raw_cands = time.get("candidate_effective_years")
        if isinstance(raw_cands, list):
            for cand_year in raw_cands:
                if isinstance(cand_year, int):
                    for convention in conventions:
                        candidates.append(
                            _minggua_candidate(
                                cand_year, convention, subject_id, candidate_only=True
                            )
                        )
    return {
        "status": "partial" if missing else "complete",
        "subject_id": subject_id,
        "time_context": time,
        "candidates": candidates,
        "missing_inputs": missing,
    }


def _house_inputs(req: BazhaiRequest) -> tuple[House | None, float, str]:
    natal = getattr(req, "xuankong", None)
    house = req.house or (natal.house if natal is not None else None)
    origin = "house" if req.house is not None else "xuankong.house"
    radius = (
        house.bearing_uncertainty_degrees
        if (house and house.bearing_uncertainty_degrees is not None)
        else 0.0
    )
    return house, radius, origin


def bazhai(req: BazhaiRequest) -> dict[str, Any]:
    house = None
    house_candidates: list[dict[str, Any]] = []
    orientation = None
    missing: list[str] = []
    declared_house, radius, origin = _house_inputs(req)

    if declared_house is not None:
        data = declared_house.model_dump(exclude={"bearing_uncertainty_degrees"})
        sitting = (
            TRIGRAM_TO_ZH[data["sitting_trigram"]]
            if data["sitting_trigram"] is not None
            else None
        )
        if data["facing_degrees"] is not None:
            bearing = sitting_from_facing(
                data["facing_degrees"], data["north_reference"]
            )
            data["facing_degrees"] %= 360
            if radius > 0:
                supported = sitting_support(
                    data["facing_degrees"], radius, data["north_reference"]
                )
                if sitting is not None:
                    supported = [
                        s for s in supported if s["sitting_trigram"] == sitting
                    ]
                if not supported:
                    raise ValueError("宅向误差区间与已确认 sitting_trigram 不一致")
                ambiguous = len(supported) > 1
                for support in supported:
                    trigram = support["sitting_trigram"]
                    house_candidates.append(
                        {
                            **data,
                            "sitting_trigram": trigram,
                            "candidate_id": f"house-sitting:{trigram}",
                            "candidate_only": ambiguous,
                            "bearing_support": support,
                            "sectors": sectors(
                                trigram, data["object_id"], "house_sitting_trigram"
                            ),
                        }
                    )
                orientation = {
                    "status": (
                        "candidate_only" if ambiguous else "resolved_sitting_trigram"
                    ),
                    "house_input_path": origin,
                    "nominal_facing_degrees": data["facing_degrees"],
                    "nominal_sitting_bearing": bearing,
                    "bearing_uncertainty_degrees": radius,
                }
                if ambiguous:
                    missing.append("house.unambiguous_sitting_trigram")
                else:
                    house = house_candidates[0]
            else:
                sitting = bearing["trigram"]
                data["sitting_bearing"] = bearing
        elif data.get("facing_mountain") is not None:
            mountain_bearing = sitting_from_mountain(
                SLUG_TO_MOUNTAIN[data["facing_mountain"]]
            )
            sitting = mountain_bearing["trigram"]
            data["sitting_bearing"] = mountain_bearing
        if sitting is not None and not house_candidates:
            house = {
                **data,
                "sitting_trigram": sitting,
                "sectors": sectors(sitting, data["object_id"], "house_sitting_trigram"),
            }
    if house is None and not house_candidates:
        missing.append("house.sitting_trigram_or_confirmed_facing")

    occupants = [minggua(o, o.subject_id or "occupant") for o in req.occupants]
    for o in occupants:
        missing.extend(o["missing_inputs"])
    if not occupants:
        missing.append("occupants")

    findings = []
    for placement in req.placements:
        assert placement.object_id is not None
        if placement.location_direction is None:
            missing.append(f"placements.{placement.object_id}.location_direction")
        bases = []
        if house_candidates:
            for cand in house_candidates:
                bases.append(
                    (
                        cand["object_id"],
                        "house",
                        cand["sectors"],
                        None,
                        {"house_candidate_id": cand["candidate_id"]},
                        cand["candidate_only"],
                    )
                )
        elif house is not None:
            bases.append(
                (house["object_id"], "house", house["sectors"], None, {}, False)
            )
        for o in occupants:
            if placement.applies_to_occupant(o["subject_id"]):
                for entry in o["candidates"]:
                    entry_ctx = (
                        {"candidate_effective_year": entry["effective_year"]}
                        if o["status"] == "partial" and "effective_year" in entry
                        else {}
                    )
                    bases.append(
                        (
                            o["subject_id"],
                            "occupant",
                            entry["sectors"],
                            entry["gender"],
                            entry_ctx,
                            o["status"] == "partial",
                        )
                    )
        for subject_id, basis, chart, convention, cand_ctx, cand_only in bases:
            for aspect, direction in (
                ("location", placement.location_direction),
                ("facing", placement.facing_direction),
            ):
                if direction is None:
                    continue
                finding: dict[str, Any] = {
                    "subject_id": subject_id,
                    "subject_kind": basis,
                    **({"gender": convention} if convention is not None else {}),
                    **cand_ctx,
                    "object_id": placement.object_id,
                    "purpose": placement.purpose,
                    "aspect": aspect,
                    **(
                        {"facing_role": placement.facing_role}
                        if aspect == "facing" and placement.facing_role
                        else {}
                    ),
                    "direction": direction,
                    **placement_application(chart[direction]),
                }
                if cand_only:
                    finding["candidate_only"] = True
                findings.append(finding)
    if (
        req.placements
        and house is None
        and not house_candidates
        and not any(o["candidates"] for o in occupants)
    ):
        missing.append("placements.usable_house_or_personal_chart")

    sanyao = yangzhai_sanyao(
        house["sitting_trigram"] if house else None, req.placements
    )
    return {
        "status": "partial" if missing else "complete",
        "house": house if house is not None else {},
        **(
            {
                "house_candidates": house_candidates,
                "house_orientation_context": orientation,
            }
            if house_candidates
            else {}
        ),
        "occupants": occupants,
        "placement_findings": findings,
        **({"yangzhai_sanyao": sanyao} if sanyao is not None else {}),
        "missing_inputs": missing,
    }
