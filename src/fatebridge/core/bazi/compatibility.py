"""Two-person BaZi compatibility engine: cross-chart relations, 纳音, 鸳鸯合, 喜用互补, 神煞互照."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any, Mapping

from fatebridge.core.bazi.relations import (
    BRANCH_BREAKS,
    BRANCH_HIDDEN_COMBINATIONS,
    ELEMENT_TO_EN,
    group_relations,
    pair_relations,
)
from fatebridge.core.bazi.shensha import (
    GU_CHEN_TARGETS,
    GUA_SU_TARGETS,
    HONG_LUAN_TARGETS,
    PEACH_BLOSSOM_TARGETS,
    TIAN_XI_TARGETS,
    TIAN_YI_TABLES,
)
from fatebridge.utils.data import (
    BRANCH_COMBINATIONS,
    BRANCH_CONFLICTS,
    BRANCH_HARMS,
    BRANCH_HIDDEN_STEMS,
    DESTRUCTION_CYCLE,
    GENERATION_CYCLE,
    STEM_COMBINATIONS,
    STEM_ELEMENTS,
    Element,
    get_nayin,
    get_ten_god,
    kongwang_for_ganzhi,
)

Pillars = Mapping[str, tuple[str, str]]
ORDER = ("year", "month", "day", "hour")

_NAYIN_ELEMENT_CHAR = {
    "金": Element.METAL,
    "木": Element.WOOD,
    "水": Element.WATER,
    "火": Element.FIRE,
    "土": Element.EARTH,
}
_STEM_COMB_SET = {frozenset((a, b)) for a, b, _ in STEM_COMBINATIONS}


def cross_chart_relations(first: Pillars, second: Pillars) -> dict[str, Any]:
    """Cross-chart pairs (incl. 六破, 暗合, partial punishments), triples, half-triples, and arch pairs."""
    charts = {"person1": first, "person2": second}
    first_order = tuple(pos for pos in ORDER if pos in first)
    second_order = tuple(pos for pos in ORDER if pos in second)
    pillars = {
        f"{role}.{pos}": natal[pos]
        for role, natal in charts.items()
        for pos in ORDER
        if pos in natal
    }
    pair_facts = [
        row
        for left in first_order
        for right in second_order
        for row in pair_relations(f"person1.{left}", f"person2.{right}", pillars)
    ]
    for source, (stem, _) in pillars.items():
        source_element = STEM_ELEMENTS[stem][0]
        for target, (other_stem, _) in pillars.items():
            if source.split(".")[0] == target.split(".")[0]:
                continue
            if DESTRUCTION_CYCLE[source_element] == STEM_ELEMENTS[other_stem][0]:
                pair_facts.append(
                    {
                        "kind": "stem_control",
                        "level": "stem",
                        "positions": [source, target],
                        "characters": [stem, other_stem],
                        "distance": None,
                        "effect_status": "relation_only",
                    }
                )

    groups = group_relations(pillars)
    for relation in groups:
        roles = sorted({pos.split(".")[0] for pos in relation["positions"]})
        relation["source_scope"] = "cross_person" if len(roles) == 2 else roles[0]
        relation["natal_matches"] = [
            role
            for role, natal in charts.items()
            if set(relation["branches"]) <= {b for _, b in natal.values()}
        ]

    # Preserve directional_punishments summary for consumers
    directional_punishments = [
        {
            "source": row["positions"][0],
            "target": row["positions"][1],
            "branches": row["characters"],
        }
        for row in pair_facts
        if row["kind"] in {"partial_three_punishment", "zi_mao_punishment"}
    ]

    return {
        "pairs": pair_facts,
        "groups": groups,
        "directional_punishments": directional_punishments,
    }


def analyze_nayin_compatibility(first: Pillars, second: Pillars) -> dict[str, Any]:
    """Compare Year-pillar (年命) 纳音五行."""
    p1_ny = get_nayin(*first["year"])
    p2_ny = get_nayin(*second["year"])
    e1 = _NAYIN_ELEMENT_CHAR[p1_ny[-1]]
    e2 = _NAYIN_ELEMENT_CHAR[p2_ny[-1]]
    if e1 == e2:
        rel = "same_element"
    elif GENERATION_CYCLE[e1] == e2:
        rel = "person1_generates_person2"
    elif GENERATION_CYCLE[e2] == e1:
        rel = "person2_generates_person1"
    elif DESTRUCTION_CYCLE[e1] == e2:
        rel = "person1_controls_person2"
    else:
        rel = "person2_controls_person1"
    return {
        "person1_year_nayin": p1_ny,
        "person1_nayin_element": ELEMENT_TO_EN[e1],
        "person2_year_nayin": p2_ny,
        "person2_nayin_element": ELEMENT_TO_EN[e2],
        "relation": rel,
    }


def analyze_day_pillar_synergy(first: Pillars, second: Pillars) -> dict[str, Any]:
    """Detect 日柱天合地合 (鸳鸯合) and 天克地冲."""
    s1, b1 = first["day"]
    s2, b2 = second["day"]
    stem_comb = frozenset((s1, s2)) in _STEM_COMB_SET
    branch_comb = BRANCH_COMBINATIONS.get(b1) == b2
    yuanyang = stem_comb and branch_comb
    branch_clash = BRANCH_CONFLICTS.get(b1) == b2
    return {
        "person1_day_pillar": s1 + b1,
        "person2_day_pillar": s2 + b2,
        "stem_combination": stem_comb,
        "branch_six_harmony": branch_comb,
        "yuanyang_he": yuanyang,
        "branch_six_clash": branch_clash,
        "branch_six_harm": BRANCH_HARMS.get(b1) == b2,
        "branch_six_break": BRANCH_BREAKS.get(b1) == b2,
        "branch_hidden_harmony": frozenset((b1, b2)) in BRANCH_HIDDEN_COMBINATIONS,
        "tian_ke_di_chong": bool(
            branch_clash
            and STEM_ELEMENTS[s1][1] == STEM_ELEMENTS[s2][1]
            and (
                DESTRUCTION_CYCLE[STEM_ELEMENTS[s1][0]] == STEM_ELEMENTS[s2][0]
                or DESTRUCTION_CYCLE[STEM_ELEMENTS[s2][0]] == STEM_ELEMENTS[s1][0]
            )
        ),
    }


def analyze_element_complementarity(
    p1_useful: list[str],
    p1_avoid: list[str],
    p1_dist: dict[str, float],
    p2_useful: list[str],
    p2_avoid: list[str],
    p2_dist: dict[str, float],
) -> dict[str, Any]:
    """Measure mutual 喜用神 complementarity based on dominant elements (>=20%)."""
    p1_strong = [e for e, pct in p1_dist.items() if pct >= 20.0]
    p2_strong = [e for e, pct in p2_dist.items() if pct >= 20.0]
    p2_supplies_p1 = [e for e in p1_useful if e in p2_strong]
    p1_supplies_p2 = [e for e in p2_useful if e in p1_strong]
    p2_hits_p1_avoid = [e for e in p1_avoid if e in p2_strong]
    p1_hits_p2_avoid = [e for e in p2_avoid if e in p1_strong]
    return {
        "person1_useful_elements": p1_useful,
        "person2_useful_elements": p2_useful,
        "person2_supports_person1_useful": p2_supplies_p1,
        "person1_supports_person2_useful": p1_supplies_p2,
        "person2_overlaps_person1_avoid": p2_hits_p1_avoid,
        "person1_overlaps_person2_avoid": p1_hits_p2_avoid,
        "mutual_useful_overlap": [e for e in p1_useful if e in p2_useful],
    }


def analyze_cross_shensha(first: Pillars, second: Pillars) -> dict[str, Any]:
    """Check cross-chart 神煞互照 (天乙, 桃花, 红鸾, 天喜, 孤辰寡宿, 空亡填实)."""

    def _one_way(src: Pillars, dst: Pillars) -> list[dict[str, Any]]:
        hits: list[dict[str, Any]] = []
        dst_branches = {pos: dst[pos][1] for pos in ORDER if pos in dst}
        s_day_stem, s_day_branch = src["day"]
        s_year_branch = src["year"][1]

        ty_targets = set(TIAN_YI_TABLES["standard"][s_day_stem])
        ty_pos = [pos for pos, b in dst_branches.items() if b in ty_targets]
        if ty_pos:
            hits.append({"star": "tianyi_noble", "positions": ty_pos})

        hl_target = HONG_LUAN_TARGETS[s_year_branch]
        tx_target = TIAN_XI_TARGETS[s_year_branch]
        for label, t in (("hongluan", hl_target), ("tianxi", tx_target)):
            pos = [p for p, b in dst_branches.items() if b == t]
            if pos:
                hits.append({"star": label, "positions": pos})

        peach_targets = {
            t
            for g, t in PEACH_BLOSSOM_TARGETS
            if s_year_branch in g or s_day_branch in g
        }
        peach_pos = [p for p, b in dst_branches.items() if b in peach_targets]
        if peach_pos:
            hits.append({"star": "peach_blossom", "positions": peach_pos})

        for label, table in (("guchen", GU_CHEN_TARGETS), ("guasu", GUA_SU_TARGETS)):
            t = table[s_year_branch]
            pos = [p for p, b in dst_branches.items() if b == t]
            if pos:
                hits.append({"star": label, "positions": pos})

        day_kw = set(kongwang_for_ganzhi(f"{s_day_stem}{s_day_branch}")[:2])
        kw_pos = [p for p, b in dst_branches.items() if b in day_kw]
        if kw_pos:
            hits.append({"star": "kongwang_filled", "positions": kw_pos})
        return hits

    return {
        "person1_activated_by_person2": _one_way(first, second),
        "person2_activated_by_person1": _one_way(second, first),
    }


def compute_directional_ten_gods(first: Pillars, second: Pillars) -> dict[str, Any]:
    charts = {"person1": first, "person2": second}
    directional: dict[str, Any] = {}
    for source_role, target_role in (("person1", "person2"), ("person2", "person1")):
        target_day_stem = charts[target_role]["day"][0]
        directional[f"{source_role}_to_{target_role}"] = {
            "source": source_role,
            "target": target_role,
            "target_day_stem": target_day_stem,
            "stars": [
                {
                    "pillar": pos,
                    "stem": evidenced_stem,
                    "location": location,
                    "ten_god": get_ten_god(target_day_stem, evidenced_stem).value,
                }
                for pos, (stem, branch) in charts[source_role].items()
                for evidenced_stem, location in (
                    (stem, "heavenly_stem"),
                    *((h, "hidden_stem") for h in BRANCH_HIDDEN_STEMS[branch]),
                )
            ],
        }
    return directional


def _varying_positions(candidates: Sequence[Pillars]) -> tuple[str, ...]:
    return tuple(pos for pos in ORDER if len({c.get(pos) for c in candidates}) > 1)


def _compact_pillars_label(
    pillars: Pillars, positions: tuple[str, ...]
) -> dict[str, str]:
    return {
        pos: f"{pillars[pos][0]}{pillars[pos][1]}"
        for pos in positions
        if pos in pillars
    }


def _freeze_item(item: Any) -> str:
    return json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _invariant_dict_fields(
    items: Sequence[Mapping[str, Any]], keys: Sequence[str]
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in keys:
        first = items[0][key]
        out[key] = first if all(item[key] == first for item in items[1:]) else None
    return out


def analyze_nayin_compatibility_candidates(
    first_candidates: Sequence[Pillars], second_candidates: Sequence[Pillars]
) -> dict[str, Any]:
    """Evaluate Year-pillar 纳音 across all reachable candidate pairs; settle only invariant fields."""
    if len(first_candidates) == 1 and len(second_candidates) == 1:
        return analyze_nayin_compatibility(first_candidates[0], second_candidates[0])
    seen_year_pairs: list[tuple[Pillars, Pillars]] = []
    seen_keys: set[tuple[tuple[str, str], tuple[str, str]]] = set()
    for c1 in first_candidates:
        for c2 in second_candidates:
            yk = (c1["year"], c2["year"])
            if yk not in seen_keys:
                seen_keys.add(yk)
                seen_year_pairs.append((c1, c2))
    results = [analyze_nayin_compatibility(c1, c2) for c1, c2 in seen_year_pairs]
    if len(results) == 1:
        return results[0]
    keys = (
        "person1_year_nayin",
        "person1_nayin_element",
        "person2_year_nayin",
        "person2_nayin_element",
        "relation",
    )
    out = _invariant_dict_fields(results, keys)
    out["status"] = "boundary_ambiguous"
    out["candidates"] = [
        {
            "person1_year_pillar": f"{c1['year'][0]}{c1['year'][1]}",
            "person2_year_pillar": f"{c2['year'][0]}{c2['year'][1]}",
            **res,
        }
        for (c1, c2), res in zip(seen_year_pairs, results)
    ]
    return out


def analyze_day_pillar_synergy_candidates(
    first_candidates: Sequence[Pillars], second_candidates: Sequence[Pillars]
) -> dict[str, Any]:
    """Evaluate 日柱 synergy across all reachable candidate pairs; settle only invariant fields."""
    if len(first_candidates) == 1 and len(second_candidates) == 1:
        return analyze_day_pillar_synergy(first_candidates[0], second_candidates[0])
    seen_day_pairs: list[tuple[Pillars, Pillars]] = []
    seen_keys: set[tuple[tuple[str, str], tuple[str, str]]] = set()
    for c1 in first_candidates:
        for c2 in second_candidates:
            dk = (c1["day"], c2["day"])
            if dk not in seen_keys:
                seen_keys.add(dk)
                seen_day_pairs.append((c1, c2))
    results = [analyze_day_pillar_synergy(c1, c2) for c1, c2 in seen_day_pairs]
    if len(results) == 1:
        return results[0]
    keys = (
        "person1_day_pillar",
        "person2_day_pillar",
        "stem_combination",
        "branch_six_harmony",
        "yuanyang_he",
        "branch_six_clash",
        "branch_six_harm",
        "branch_six_break",
        "branch_hidden_harmony",
        "tian_ke_di_chong",
    )
    out = _invariant_dict_fields(results, keys)
    varying_keys = [k for k in keys[2:] if out[k] is None]
    out["status"] = "boundary_ambiguous"
    out["candidates"] = [
        {
            "person1_day_pillar": res["person1_day_pillar"],
            "person2_day_pillar": res["person2_day_pillar"],
            **{k: res[k] for k in varying_keys},
        }
        for res in results
    ]
    return out


def _compact_conditional_pair(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        k: v
        for k, v in item.items()
        if k not in {"level", "effect_status"} and not (k == "distance" and v is None)
    }


def _compact_conditional_group(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        k: v
        for k, v in item.items()
        if not (k == "natal_matches" and not v)
        and not (k == "bureau" and v is None)
        and k != "source_scope"
    }


def cross_chart_relations_candidates(
    first_candidates: Sequence[Pillars], second_candidates: Sequence[Pillars]
) -> dict[str, Any]:
    """Evaluate cross-chart relations across candidate pairs; emit only invariant items as settled."""
    if len(first_candidates) == 1 and len(second_candidates) == 1:
        return cross_chart_relations(first_candidates[0], second_candidates[0])
    pairs_list = [(c1, c2) for c1 in first_candidates for c2 in second_candidates]
    evals = [cross_chart_relations(c1, c2) for c1, c2 in pairs_list]

    def _intersect_items(field: str) -> tuple[list[dict[str, Any]], bool]:
        frozen_sets = [{_freeze_item(item) for item in ev[field]} for ev in evals]
        common_frozen = set.intersection(*frozen_sets)
        varies = any(fs != common_frozen for fs in frozen_sets)
        invariant = [
            item for item in evals[0][field] if _freeze_item(item) in common_frozen
        ]
        return invariant, varies

    inv_pairs, pairs_vary = _intersect_items("pairs")
    inv_groups, groups_vary = _intersect_items("groups")
    inv_punish, punish_vary = _intersect_items("directional_punishments")

    out: dict[str, Any] = {
        "pairs": inv_pairs,
        "groups": inv_groups,
        "directional_punishments": inv_punish,
    }
    if pairs_vary or groups_vary or punish_vary:
        p1_pos = _varying_positions(first_candidates)
        p2_pos = _varying_positions(second_candidates)
        inv_pair_keys = {_freeze_item(item) for item in inv_pairs}
        inv_group_keys = {_freeze_item(item) for item in inv_groups}
        inv_punish_keys = {_freeze_item(item) for item in inv_punish}
        out["status"] = "boundary_ambiguous"
        if len(first_candidates) > 1 and len(second_candidates) > 1:
            p1_lbls = [_compact_pillars_label(c1, p1_pos) for c1 in first_candidates]
            p2_lbls = [_compact_pillars_label(c2, p2_pos) for c2 in second_candidates]
            eval_grid: list[list[dict[str, Any]]] = []
            idx = 0
            for _ in first_candidates:
                row_ev: list[dict[str, Any]] = []
                for _ in second_candidates:
                    row_ev.append(evals[idx])
                    idx += 1
                eval_grid.append(row_ev)

            p1_cands: list[dict[str, Any]] = [
                {"person1_pillars": lbl} for lbl in p1_lbls
            ]
            p2_cands: list[dict[str, Any]] = [
                {"person2_pillars": lbl} for lbl in p2_lbls
            ]
            pair_grid: list[list[dict[str, Any]]] = [
                [
                    {"person1_pillars": p1_lbls[i], "person2_pillars": p2_lbls[j]}
                    for j in range(len(second_candidates))
                ]
                for i in range(len(first_candidates))
            ]

            for field, out_key, inv_keys, compactor in (
                (
                    "pairs",
                    "conditional_pairs",
                    inv_pair_keys,
                    _compact_conditional_pair,
                ),
                (
                    "groups",
                    "conditional_groups",
                    inv_group_keys,
                    _compact_conditional_group,
                ),
                (
                    "directional_punishments",
                    "conditional_directional_punishments",
                    inv_punish_keys,
                    lambda x: dict(x),
                ),
            ):
                item_by_fk: dict[str, dict[str, Any]] = {}
                cell_fks: list[list[set[str]]] = []
                for i in range(len(first_candidates)):
                    row_fks: list[set[str]] = []
                    for j in range(len(second_candidates)):
                        fks: set[str] = set()
                        for item in eval_grid[i][j][field]:
                            fk = _freeze_item(item)
                            if fk not in inv_keys:
                                fks.add(fk)
                                item_by_fk[fk] = item
                        row_fks.append(fks)
                    cell_fks.append(row_fks)

                p1_only_fks: list[set[str]] = [
                    set.intersection(
                        *(cell_fks[i][j] for j in range(len(second_candidates)))
                    )
                    for i in range(len(first_candidates))
                ]
                p2_only_fks: list[set[str]] = [
                    set.intersection(
                        *(cell_fks[i][j] for i in range(len(first_candidates)))
                    )
                    for j in range(len(second_candidates))
                ]
                for i, fks in enumerate(p1_only_fks):
                    if fks:
                        p1_cands[i][out_key] = [
                            compactor(item_by_fk[fk]) for fk in sorted(fks)
                        ]
                for j, fks in enumerate(p2_only_fks):
                    if fks:
                        p2_cands[j][out_key] = [
                            compactor(item_by_fk[fk]) for fk in sorted(fks)
                        ]
                for i in range(len(first_candidates)):
                    for j in range(len(second_candidates)):
                        rem = cell_fks[i][j] - p1_only_fks[i] - p2_only_fks[j]
                        if rem:
                            pair_grid[i][j][out_key] = [
                                compactor(item_by_fk[fk]) for fk in sorted(rem)
                            ]

            p1_rows = [c for c in p1_cands if len(c) > 1]
            p2_rows = [c for c in p2_cands if len(c) > 1]
            if p1_rows:
                out["person1_candidates"] = p1_rows
            if p2_rows:
                out["person2_candidates"] = p2_rows
            pair_rows = [cell for row in pair_grid for cell in row if len(cell) > 2]
            if pair_rows:
                out["candidates"] = pair_rows
        else:
            cand_rows: list[dict[str, Any]] = []
            for (c1, c2), ev in zip(pairs_list, evals):
                row: dict[str, Any] = {}
                if p1_pos:
                    row["person1_pillars"] = _compact_pillars_label(c1, p1_pos)
                if p2_pos:
                    row["person2_pillars"] = _compact_pillars_label(c2, p2_pos)
                c_pairs = [
                    _compact_conditional_pair(item)
                    for item in ev["pairs"]
                    if _freeze_item(item) not in inv_pair_keys
                ]
                c_groups = [
                    _compact_conditional_group(item)
                    for item in ev["groups"]
                    if _freeze_item(item) not in inv_group_keys
                ]
                c_punish = [
                    item
                    for item in ev["directional_punishments"]
                    if _freeze_item(item) not in inv_punish_keys
                ]
                if c_pairs:
                    row["conditional_pairs"] = c_pairs
                if c_groups:
                    row["conditional_groups"] = c_groups
                if c_punish:
                    row["conditional_directional_punishments"] = c_punish
                cand_rows.append(row)
            out["candidates"] = cand_rows
    return out


def analyze_cross_shensha_candidates(
    first_candidates: Sequence[Pillars], second_candidates: Sequence[Pillars]
) -> dict[str, Any]:
    """Evaluate cross-chart 神煞 across candidate pairs; keep invariant hits settled."""
    if len(first_candidates) == 1 and len(second_candidates) == 1:
        return analyze_cross_shensha(first_candidates[0], second_candidates[0])
    pairs_list = [(c1, c2) for c1 in first_candidates for c2 in second_candidates]
    evals = [analyze_cross_shensha(c1, c2) for c1, c2 in pairs_list]

    out: dict[str, Any] = {}
    any_varies = False
    inv_keys_by_dir: dict[str, set[str]] = {}
    for direction in ("person1_activated_by_person2", "person2_activated_by_person1"):
        frozen_sets = [{_freeze_item(item) for item in ev[direction]} for ev in evals]
        common = set.intersection(*frozen_sets)
        if any(fs != common for fs in frozen_sets):
            any_varies = True
        inv_keys_by_dir[direction] = common
        out[direction] = [
            item for item in evals[0][direction] if _freeze_item(item) in common
        ]

    if any_varies:
        p1_pos = _varying_positions(first_candidates)
        p2_pos = _varying_positions(second_candidates)
        out["status"] = "boundary_ambiguous"
        cand_rows: list[dict[str, Any]] = []
        for (c1, c2), ev in zip(pairs_list, evals):
            row: dict[str, Any] = {}
            if p1_pos:
                row["person1_pillars"] = _compact_pillars_label(c1, p1_pos)
            if p2_pos:
                row["person2_pillars"] = _compact_pillars_label(c2, p2_pos)
            h1 = [
                item
                for item in ev["person1_activated_by_person2"]
                if _freeze_item(item)
                not in inv_keys_by_dir["person1_activated_by_person2"]
            ]
            h2 = [
                item
                for item in ev["person2_activated_by_person1"]
                if _freeze_item(item)
                not in inv_keys_by_dir["person2_activated_by_person1"]
            ]
            if h1:
                row["person1_activated_by_person2"] = h1
            if h2:
                row["person2_activated_by_person1"] = h2
            if h1 or h2:
                cand_rows.append(row)
        out["candidates"] = cand_rows
    return out


def compute_directional_ten_gods_candidates(
    first_candidates: Sequence[Pillars], second_candidates: Sequence[Pillars]
) -> dict[str, Any]:
    """Evaluate directional ten-gods across candidate pairs; emit settled values only when invariant."""
    if len(first_candidates) == 1 and len(second_candidates) == 1:
        return compute_directional_ten_gods(first_candidates[0], second_candidates[0])
    pairs_list = [(c1, c2) for c1 in first_candidates for c2 in second_candidates]
    evals = [compute_directional_ten_gods(c1, c2) for c1, c2 in pairs_list]
    directional: dict[str, Any] = {}
    for key in ("person1_to_person2", "person2_to_person1"):
        entries = [ev[key] for ev in evals]
        first_entry = entries[0]
        target_stems = {e["target_day_stem"] for e in entries}
        frozen_stars = [{_freeze_item(s) for s in e["stars"]} for e in entries]
        common_stars = set.intersection(*frozen_stars)
        stars_vary = any(fs != common_stars for fs in frozen_stars)
        entry_out: dict[str, Any] = {
            "source": first_entry["source"],
            "target": first_entry["target"],
            "target_day_stem": (
                first_entry["target_day_stem"] if len(target_stems) == 1 else None
            ),
            "stars": [
                s for s in first_entry["stars"] if _freeze_item(s) in common_stars
            ],
        }
        if len(target_stems) > 1 or stars_vary:
            p1_pos = _varying_positions(first_candidates)
            p2_pos = _varying_positions(second_candidates)
            entry_out["status"] = "boundary_ambiguous"
            entry_out["candidates"] = [
                {
                    **(
                        {"person1_pillars": _compact_pillars_label(c1, p1_pos)}
                        if p1_pos
                        else {}
                    ),
                    **(
                        {"person2_pillars": _compact_pillars_label(c2, p2_pos)}
                        if p2_pos
                        else {}
                    ),
                    "target_day_stem": e["target_day_stem"],
                    "conditional_stars": [
                        s for s in e["stars"] if _freeze_item(s) not in common_stars
                    ],
                }
                for (c1, c2), e in zip(pairs_list, entries)
            ]
        directional[key] = entry_out
    return directional
