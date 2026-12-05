"""Ziwei Doushu dual-chart overlay: bidirectional flying Sihua & palace alignment."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import cast

from pydantic import JsonValue

from fatebridge.core.ziwei.tables import MUTAGEN_KEY_TO_ZH, SIHUA_ORDER
from fatebridge.utils.data import (
    BRANCH_COMBINATIONS,
    BRANCH_CONFLICTS,
    BRANCH_HARMS,
    BRANCH_SELF_PUNISHMENTS,
    BRANCH_THREE_PUNISHMENTS,
    BRANCH_TRIPLE_COMBINATIONS,
    ZIWEI_BRANCH_SEQUENCE,
)

_SOURCE_PALACES: tuple[tuple[str, str], ...] = (
    ("ming_palace", "命宫"),
    ("fuqi_palace", "夫妻宫"),
)


def _branch_relations(branch_a: str, branch_b: str) -> list[JsonValue]:
    relations: list[JsonValue] = []
    if branch_a == branch_b:
        relations.append("same_branch")
        if branch_a in BRANCH_SELF_PUNISHMENTS:
            relations.append("self_punishment")
        return relations
    if BRANCH_COMBINATIONS.get(branch_a) == branch_b:
        relations.append("liuhe")
    if BRANCH_CONFLICTS.get(branch_a) == branch_b:
        relations.append("liuchong")
    if BRANCH_HARMS.get(branch_a) == branch_b:
        relations.append("liuhai")
    if any(
        branch_a in group and branch_b in group
        for group in BRANCH_TRIPLE_COMBINATIONS
    ):
        relations.append("sanhe")
    if any(
        branch_a in group and branch_b in group
        for group in BRANCH_THREE_PUNISHMENTS
    ):
        relations.append("xing")
    return relations


def _palaces_by_name(
    palaces: Sequence[Mapping[str, object]],
) -> dict[str, Mapping[str, object]]:
    return {str(p["palace_name"]): p for p in palaces}


def _palaces_by_branch(
    palaces: Sequence[Mapping[str, object]],
) -> dict[str, Mapping[str, object]]:
    return {str(p["palace_branch"]): p for p in palaces}


def _major_stars(palace: Mapping[str, object]) -> list[str]:
    structural = palace.get("structural_evidence")
    if isinstance(structural, Mapping):
        raw_major = structural.get("major_stars")
        if isinstance(raw_major, list):
            return [str(s) for s in raw_major]
    return []


def _opposite_branch(branch: str) -> str:
    idx = ZIWEI_BRANCH_SEQUENCE.index(branch)
    return ZIWEI_BRANCH_SEQUENCE[(idx + 6) % 12]


def _star_locations(
    palaces: Sequence[Mapping[str, object]],
) -> dict[str, tuple[Mapping[str, object], Mapping[str, object]]]:
    locations: dict[str, tuple[Mapping[str, object], Mapping[str, object]]] = {}
    for palace in palaces:
        stars_detail = palace.get("stars_detail")
        if not isinstance(stars_detail, list):
            continue
        for star in stars_detail:
            if isinstance(star, Mapping):
                star_name = str(star["name"])
                if star_name not in locations:
                    locations[star_name] = (palace, star)
    return locations


def _fly_sihua_into_partner(
    sender_palaces: Sequence[Mapping[str, object]],
    receiver_palaces: Sequence[Mapping[str, object]],
    sihua_rules: Mapping[str, Mapping[str, str]],
) -> dict[str, JsonValue]:
    sender_by_name = _palaces_by_name(sender_palaces)
    receiver_by_branch = _palaces_by_branch(receiver_palaces)
    receiver_stars = _star_locations(receiver_palaces)

    out: dict[str, JsonValue] = {}
    for key, palace_name in _SOURCE_PALACES:
        src = sender_by_name[palace_name]
        src_ganzhi = str(src["palace_ganzhi"])
        src_stem = src_ganzhi[0]
        src_branch = str(src["palace_branch"])
        rules = sihua_rules[src_stem]

        transforms: list[JsonValue] = []
        hits_ming: list[JsonValue] = []
        hits_fuqi: list[JsonValue] = []
        ji_clash_target: str | None = None

        for tr in SIHUA_ORDER:
            star_name = rules[tr]
            located = receiver_stars.get(star_name)
            if located is None:
                transforms.append(
                    {
                        "transformation": tr,
                        "transformation_zh": MUTAGEN_KEY_TO_ZH[tr],
                        "star": star_name,
                        "target_palace": None,
                        "target_branch": None,
                        "target_palace_ganzhi": None,
                        "target_star_brightness": None,
                        "opposite_palace": None,
                        "opposite_branch": None,
                        "hits_partner_ming": False,
                        "hits_partner_fuqi": False,
                        "clashes_partner_ming": False,
                        "clashes_partner_fuqi": False,
                    }
                )
                continue

            tgt_palace, star_entry = located
            tgt_name = str(tgt_palace["palace_name"])
            tgt_branch = str(tgt_palace["palace_branch"])
            tgt_ganzhi = str(tgt_palace["palace_ganzhi"])
            brightness = star_entry.get("brightness")
            opp_branch = _opposite_branch(tgt_branch)
            opp_name = str(receiver_by_branch[opp_branch]["palace_name"])

            is_ming = tgt_name == "命宫"
            is_fuqi = tgt_name == "夫妻宫"
            clashes_ming = tr == "ji" and opp_name == "命宫"
            clashes_fuqi = tr == "ji" and opp_name == "夫妻宫"

            if is_ming:
                hits_ming.append(tr)
            if is_fuqi:
                hits_fuqi.append(tr)
            if tr == "ji":
                ji_clash_target = opp_name

            transforms.append(
                {
                    "transformation": tr,
                    "transformation_zh": MUTAGEN_KEY_TO_ZH[tr],
                    "star": star_name,
                    "target_palace": tgt_name,
                    "target_branch": tgt_branch,
                    "target_palace_ganzhi": tgt_ganzhi,
                    "target_star_brightness": (
                        str(brightness) if brightness is not None else None
                    ),
                    "opposite_palace": opp_name,
                    "opposite_branch": opp_branch,
                    "hits_partner_ming": is_ming,
                    "hits_partner_fuqi": is_fuqi,
                    "clashes_partner_ming": clashes_ming,
                    "clashes_partner_fuqi": clashes_fuqi,
                }
            )

        out[key] = {
            "source_palace": palace_name,
            "source_branch": src_branch,
            "source_stem": src_stem,
            "source_palace_ganzhi": src_ganzhi,
            "transforms": transforms,
            "hits_partner_ming": hits_ming,
            "hits_partner_fuqi": hits_fuqi,
            "ji_clash_target_palace": ji_clash_target,
        }
    return out


def _palace_pair_fact(
    left_label: str,
    left_palace: Mapping[str, object],
    left_partner_by_branch: Mapping[str, Mapping[str, object]],
    right_label: str,
    right_palace: Mapping[str, object],
    right_partner_by_branch: Mapping[str, Mapping[str, object]],
) -> dict[str, JsonValue]:
    left_branch = str(left_palace["palace_branch"])
    right_branch = str(right_palace["palace_branch"])
    left_stars = _major_stars(left_palace)
    right_stars = _major_stars(right_palace)
    shared: list[JsonValue] = [
        item for item in sorted(set(left_stars) & set(right_stars))
    ]
    left_stars_json: list[JsonValue] = list(left_stars)
    right_stars_json: list[JsonValue] = list(right_stars)
    return {
        f"{left_label}_branch": left_branch,
        f"{left_label}_ganzhi": str(left_palace["palace_ganzhi"]),
        f"{left_label}_major_stars": left_stars_json,
        f"{left_label}_in_partner_palace": str(
            left_partner_by_branch[left_branch]["palace_name"]
        ),
        f"{right_label}_branch": right_branch,
        f"{right_label}_ganzhi": str(right_palace["palace_ganzhi"]),
        f"{right_label}_major_stars": right_stars_json,
        f"{right_label}_in_partner_palace": str(
            right_partner_by_branch[right_branch]["palace_name"]
        ),
        "branch_relations": _branch_relations(left_branch, right_branch),
        "shared_major_stars": shared,
    }


def build_ziwei_compatibility(
    chart1: Mapping[str, object],
    chart2: Mapping[str, object],
    *,
    sihua_rules: Mapping[str, Mapping[str, str]],
) -> dict[str, JsonValue]:
    """Compute bidirectional flying Sihua and palace-alignment overlay for two natal charts."""
    p1_palaces = cast(list[Mapping[str, object]], chart1["palaces"])
    p2_palaces = cast(list[Mapping[str, object]], chart2["palaces"])
    p1_by_name = _palaces_by_name(p1_palaces)
    p2_by_name = _palaces_by_name(p2_palaces)
    p1_by_branch = _palaces_by_branch(p1_palaces)
    p2_by_branch = _palaces_by_branch(p2_palaces)

    p1_to_p2 = _fly_sihua_into_partner(p1_palaces, p2_palaces, sihua_rules)
    p2_to_p1 = _fly_sihua_into_partner(p2_palaces, p1_palaces, sihua_rules)

    branch_overlay: list[JsonValue] = []
    for branch in ZIWEI_BRANCH_SEQUENCE:
        pal1 = p1_by_branch[branch]
        pal2 = p2_by_branch[branch]
        stars1 = _major_stars(pal1)
        stars2 = _major_stars(pal2)
        stars1_json: list[JsonValue] = list(stars1)
        stars2_json: list[JsonValue] = list(stars2)
        shared_json: list[JsonValue] = [
            item for item in sorted(set(stars1) & set(stars2))
        ]
        branch_overlay.append(
            {
                "branch": branch,
                "person1_palace": str(pal1["palace_name"]),
                "person1_ganzhi": str(pal1["palace_ganzhi"]),
                "person1_major_stars": stars1_json,
                "person2_palace": str(pal2["palace_name"]),
                "person2_ganzhi": str(pal2["palace_ganzhi"]),
                "person2_major_stars": stars2_json,
                "shared_major_stars": shared_json,
            }
        )

    palace_overlay: dict[str, JsonValue] = {
        "ming_to_ming": _palace_pair_fact(
            "person1_ming",
            p1_by_name["命宫"],
            p2_by_branch,
            "person2_ming",
            p2_by_name["命宫"],
            p1_by_branch,
        ),
        "person1_ming_to_person2_fuqi": _palace_pair_fact(
            "person1_ming",
            p1_by_name["命宫"],
            p2_by_branch,
            "person2_fuqi",
            p2_by_name["夫妻宫"],
            p1_by_branch,
        ),
        "person2_ming_to_person1_fuqi": _palace_pair_fact(
            "person2_ming",
            p2_by_name["命宫"],
            p1_by_branch,
            "person1_fuqi",
            p1_by_name["夫妻宫"],
            p2_by_branch,
        ),
        "branch_palace_overlay": branch_overlay,
    }

    ruleset = cast(Mapping[str, JsonValue], chart1.get("ruleset") or {})
    return {
        "person1_to_person2_flying_sihua": p1_to_p2,
        "person2_to_person1_flying_sihua": p2_to_p1,
        "palace_overlay": palace_overlay,
        "provenance": {
            "school": cast(JsonValue, chart1.get("school")),
            "astro_type": cast(JsonValue, chart1.get("astro_type")),
            "rule_profile": ruleset.get("id"),
            "sihua_source": ruleset.get("sihua_source"),
            "sihua_rule": ruleset.get("sihua_rule"),
            "day_divide": ruleset.get("day_divide"),
            "year_divide": ruleset.get("year_divide"),
            "ruleset": dict(ruleset),
        },
    }
