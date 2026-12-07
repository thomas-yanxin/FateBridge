"""Pure deterministic rectification primitives: shichen slots, marker diffs, and event matching."""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from typing_extensions import TypedDict

from fatebridge.utils.data import (
    BRANCH_COMBINATIONS,
    BRANCH_CONFLICTS,
    BRANCH_HARMS,
    BRANCH_SELF_PUNISHMENTS,
    BRANCH_THREE_PUNISHMENTS,
    DESTRUCTION_CYCLE,
    STEM_COMBINATIONS,
    STEM_ELEMENTS,
)

BRANCH_BREAK_PAIRS: tuple[tuple[str, str], ...] = (
    ("子", "酉"),
    ("午", "卯"),
    ("寅", "亥"),
    ("辰", "丑"),
    ("巳", "申"),
    ("戌", "未"),
)
BRANCH_BREAKS: dict[str, str] = {
    left: right for a, b in BRANCH_BREAK_PAIRS for left, right in ((a, b), (b, a))
}

BRANCH_HIDDEN_COMBINATIONS: dict[frozenset[str], str] = {
    frozenset({"寅", "丑"}): "甲己合土/丙辛合水/戊癸合火（通禄暗合）",
    frozenset({"午", "亥"}): "丁壬合木/甲己合土（通禄暗合）",
    frozenset({"卯", "申"}): "乙庚合金（通禄暗合）",
    frozenset({"子", "巳"}): "戊癸合火（通禄暗合）",
}

SHICHEN_MIDPOINTS: tuple[tuple[int, str, str], ...] = (
    (0, "子", "00:00"),
    (2, "丑", "02:00"),
    (4, "寅", "04:00"),
    (6, "卯", "06:00"),
    (8, "辰", "08:00"),
    (10, "巳", "10:00"),
    (12, "午", "12:00"),
    (14, "未", "14:00"),
    (16, "申", "16:00"),
    (18, "酉", "18:00"),
    (20, "戌", "20:00"),
    (22, "亥", "22:00"),
)

_BRANCH_BY_HOUR: tuple[str, ...] = (
    "子",
    "丑",
    "丑",
    "寅",
    "寅",
    "卯",
    "卯",
    "辰",
    "辰",
    "巳",
    "巳",
    "午",
    "午",
    "未",
    "未",
    "申",
    "申",
    "酉",
    "酉",
    "戌",
    "戌",
    "亥",
    "亥",
    "子",
)

_STEM_COMB_SETS = frozenset(frozenset((a, b)) for a, b, _ in STEM_COMBINATIONS)

MAJOR_TRANSIT_ASPECTS: tuple[tuple[str, float], ...] = (
    ("conjunction", 0.0),
    ("sextile", 60.0),
    ("square", 90.0),
    ("trine", 120.0),
    ("opposition", 180.0),
)

ZIWEI_RECTIFICATION_PALACES: frozenset[str] = frozenset({"命宫", "夫妻宫", "官禄宫"})


class ShichenSlot(TypedDict):
    slot_id: str
    hour: int
    minute: int
    shichen: str


class DiscriminatingAxis(TypedDict):
    axis: str
    tradition: str
    distinct_values: list[object]
    slot_values: list[dict[str, object]]


class BaziEventRelationHit(TypedDict):
    relation: str
    liunian_pillar: str
    hour_pillar: str
    detail: str | None


class WesternAngleTransitHit(TypedDict):
    transit_body: str
    natal_angle: str
    aspect: str
    exact_angle: float
    orb: float


class ZiweiSihuaEventHit(TypedDict):
    transformation: str
    star: str
    natal_palace_name: str
    natal_branch: str
    is_shen_gong: bool
    matched_targets: list[str]


def build_shichen_slots(start_hour: int, end_hour: int) -> list[ShichenSlot]:
    """Generate discrete candidate slots aligned to 2-hour Chinese shichen midpoints."""
    if not (0 <= start_hour <= end_hour <= 23):
        raise ValueError(
            "start_hour and end_hour must satisfy 0 <= start_hour <= end_hour <= 23"
        )
    slots: list[ShichenSlot] = [
        {
            "slot_id": label,
            "hour": hour,
            "minute": 0,
            "shichen": branch,
        }
        for hour, branch, label in SHICHEN_MIDPOINTS
        if start_hour <= hour <= end_hour
    ]
    if end_hour == 23 and all(s["hour"] != 23 for s in slots):
        slots.append(
            {
                "slot_id": "23:30",
                "hour": 23,
                "minute": 30,
                "shichen": "晚子",
            }
        )
    if not slots:
        slots.append(
            {
                "slot_id": f"{start_hour:02d}:00",
                "hour": start_hour,
                "minute": 0,
                "shichen": _BRANCH_BY_HOUR[start_hour],
            }
        )
    return slots


def _freeze_marker_value(value: object) -> object:
    if isinstance(value, list):
        return tuple(_freeze_marker_value(item) for item in value)
    if isinstance(value, dict):
        return tuple((k, _freeze_marker_value(v)) for k, v in sorted(value.items()))
    return value


def compute_marker_diff(
    slot_ids: Sequence[str],
    markers_by_slot: Sequence[Mapping[str, Mapping[str, object]]],
    axis_specs: Sequence[tuple[str, str]],
) -> tuple[dict[str, dict[str, object]], list[DiscriminatingAxis]]:
    """Partition structural markers across candidates into invariant_markers vs discriminating_axes."""
    invariant: dict[str, dict[str, object]] = {}
    discriminating: list[DiscriminatingAxis] = []
    for tradition, field in axis_specs:
        axis_name = f"{tradition}.{field}"
        slot_values: list[dict[str, object]] = []
        distinct_values: list[object] = []
        seen_frozen: set[object] = set()
        all_none = True
        for slot_id, per_tradition in zip(slot_ids, markers_by_slot):
            t_map = per_tradition.get(tradition)
            val = t_map.get(field) if isinstance(t_map, Mapping) else None
            if val is not None:
                all_none = False
            slot_values.append({"slot_id": slot_id, "value": val})
            frozen = _freeze_marker_value(val)
            if frozen not in seen_frozen:
                seen_frozen.add(frozen)
                distinct_values.append(val)
        if all_none:
            continue
        if len(distinct_values) == 1:
            invariant.setdefault(tradition, {})[field] = distinct_values[0]
        else:
            discriminating.append(
                {
                    "axis": axis_name,
                    "tradition": tradition,
                    "distinct_values": distinct_values,
                    "slot_values": slot_values,
                }
            )
    return invariant, discriminating


def match_bazi_hour_pillar_relations(
    liunian_stem: str,
    liunian_branch: str,
    hour_stem: str,
    hour_branch: str,
) -> list[BaziEventRelationHit]:
    """Compute deterministic stem/branch relations between event liunian and candidate hour pillar."""
    liunian_pillar = f"{liunian_stem}{liunian_branch}"
    hour_pillar = f"{hour_stem}{hour_branch}"
    hits: list[BaziEventRelationHit] = []

    def add(relation: str, detail: str | None = None) -> None:
        hits.append(
            {
                "relation": relation,
                "liunian_pillar": liunian_pillar,
                "hour_pillar": hour_pillar,
                "detail": detail,
            }
        )

    if frozenset((liunian_stem, hour_stem)) in _STEM_COMB_SETS:
        add("stem_combination", f"{liunian_stem}{hour_stem}")
    if DESTRUCTION_CYCLE[STEM_ELEMENTS[liunian_stem][0]] == STEM_ELEMENTS[hour_stem][0]:
        add("stem_overcoming", f"{liunian_stem}克{hour_stem}")
    elif (
        DESTRUCTION_CYCLE[STEM_ELEMENTS[hour_stem][0]] == STEM_ELEMENTS[liunian_stem][0]
    ):
        add("stem_overcome_by_hour", f"{hour_stem}克{liunian_stem}")

    if BRANCH_COMBINATIONS[liunian_branch] == hour_branch:
        add("branch_combination", f"{liunian_branch}{hour_branch}")
    if BRANCH_CONFLICTS[liunian_branch] == hour_branch:
        add("branch_clash", f"{liunian_branch}{hour_branch}")
        if (
            DESTRUCTION_CYCLE[STEM_ELEMENTS[liunian_stem][0]]
            == STEM_ELEMENTS[hour_stem][0]
            or DESTRUCTION_CYCLE[STEM_ELEMENTS[hour_stem][0]]
            == STEM_ELEMENTS[liunian_stem][0]
        ) and STEM_ELEMENTS[liunian_stem][1] == STEM_ELEMENTS[hour_stem][1]:
            add("fanyin", f"{liunian_pillar}<->{hour_pillar}")
    if BRANCH_HARMS[liunian_branch] == hour_branch:
        add("branch_harm", f"{liunian_branch}{hour_branch}")
    if BRANCH_BREAKS[liunian_branch] == hour_branch:
        add("branch_break", f"{liunian_branch}{hour_branch}")
    branches_pair = frozenset((liunian_branch, hour_branch))
    if liunian_branch != hour_branch and branches_pair in BRANCH_HIDDEN_COMBINATIONS:
        add("branch_hidden_combination", BRANCH_HIDDEN_COMBINATIONS[branches_pair])
    if liunian_branch == hour_branch and liunian_branch in BRANCH_SELF_PUNISHMENTS:
        add("self_punishment", f"{liunian_branch}{hour_branch}")
    for pgroup in BRANCH_THREE_PUNISHMENTS:
        if len(branches_pair) == 2 and branches_pair <= set(pgroup):
            add(
                "branch_punishment" if len(pgroup) == 2 else "partial_punishment",
                "".join(pgroup),
            )
    if liunian_pillar == hour_pillar:
        add("pillar_repeat", liunian_pillar)
    return hits


def _circular_separation(lon_a: float, lon_b: float) -> float:
    diff = abs((lon_a - lon_b) % 360.0)
    return min(diff, 360.0 - diff)


def match_angle_transits(
    transit_longitudes: Mapping[str, float],
    *,
    asc_longitude: float | None,
    mc_longitude: float | None,
    orb_limit: float = 2.0,
) -> list[WesternAngleTransitHit]:
    """Match transit planets to candidate ASC/MC within orb_limit degrees."""
    angles: list[tuple[str, float]] = []
    if asc_longitude is not None and math.isfinite(asc_longitude):
        angles.append(("ascendant", asc_longitude))
    if mc_longitude is not None and math.isfinite(mc_longitude):
        angles.append(("midheaven", mc_longitude))
    if not angles:
        return []
    hits: list[WesternAngleTransitHit] = []
    for body, t_lon in transit_longitudes.items():
        if not math.isfinite(t_lon):
            continue
        for angle_name, a_lon in angles:
            sep = _circular_separation(t_lon, a_lon)
            best: tuple[str, float, float] | None = None
            for aspect_name, exact_angle in MAJOR_TRANSIT_ASPECTS:
                orb = abs(sep - exact_angle)
                if orb <= orb_limit and (best is None or orb < best[2]):
                    best = (aspect_name, exact_angle, orb)
            if best is not None:
                hits.append(
                    {
                        "transit_body": body,
                        "natal_angle": angle_name,
                        "aspect": best[0],
                        "exact_angle": best[1],
                        "orb": round(best[2], 4),
                    }
                )
    hits.sort(key=lambda h: (h["orb"], h["transit_body"], h["natal_angle"]))
    return hits


def match_ziwei_liunian_sihua(
    sihua_map: Mapping[str, str],
    palaces: Sequence[Mapping[str, object]],
    *,
    shen_branch: str,
) -> list[ZiweiSihuaEventHit]:
    """Match event year's Ziwei SiHua stars landing on candidate Ming/Shen/Fuqi/Guanlu palaces."""
    hits: list[ZiweiSihuaEventHit] = []
    for transformation, star_name in sihua_map.items():
        for palace in palaces:
            stars_detail = palace.get("stars_detail")
            if not isinstance(stars_detail, Sequence):
                continue
            has_star = any(
                isinstance(s, Mapping) and s.get("name") == star_name
                for s in stars_detail
            )
            if not has_star:
                continue
            pname = str(palace.get("palace_name") or "")
            pbranch = str(palace.get("palace_branch") or "")
            is_shen = pbranch == shen_branch
            matched_targets: list[str] = []
            if pname in ZIWEI_RECTIFICATION_PALACES:
                matched_targets.append(pname)
            if is_shen:
                matched_targets.append("身宫")
            if matched_targets:
                hits.append(
                    {
                        "transformation": transformation,
                        "star": star_name,
                        "natal_palace_name": pname,
                        "natal_branch": pbranch,
                        "is_shen_gong": is_shen,
                        "matched_targets": matched_targets,
                    }
                )
    return hits
