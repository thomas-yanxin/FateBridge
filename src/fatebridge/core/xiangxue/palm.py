"""Deterministic Chinese and Western palmistry (手相) rule evaluation engine."""

from __future__ import annotations

from fractions import Fraction
from typing import Any, NamedTuple

from fatebridge.core.xiangxue.data import (
    ELEMENT_ZH,
    RELATION_ZH,
    finalize_reading,
    five_element_relation,
    load_palm_rules,
)
from fatebridge.core.xiangxue.models import (
    ObservationBasis,
    PalmGeometryInput,
    PalmReadingRequest,
    PalmRegionObservation,
)

ENGINE_ID = "fatebridge-xiangxue-palm-v1"
_HEAD_HEART = ("head_line", "heart_line")
_LEFT_FINGERS = (
    "left_thumb",
    "left_index",
    "left_middle",
    "left_ring",
    "left_pinky",
)
_RIGHT_FINGERS = (
    "right_thumb",
    "right_index",
    "right_middle",
    "right_ring",
    "right_pinky",
)


def _interpolate_age(anchors: list[list[float]], ratio: float) -> float:
    if ratio <= anchors[0][0]:
        return float(anchors[0][1])
    for i in range(1, len(anchors)):
        r0, a0 = float(anchors[i - 1][0]), float(anchors[i - 1][1])
        r1, a1 = float(anchors[i][0]), float(anchors[i][1])
        if ratio <= r1:
            span = r1 - r0
            if span == 0:
                return a1
            return a0 + (ratio - r0) / span * (a1 - a0)
    return float(anchors[-1][1])


def _inverse_ratio(anchors: list[list[float]], age: float) -> float | None:
    if age < anchors[0][1]:
        return None
    for i in range(1, len(anchors)):
        r0, a0 = float(anchors[i - 1][0]), float(anchors[i - 1][1])
        r1, a1 = float(anchors[i][0]), float(anchors[i][1])
        if age <= a1:
            span = a1 - a0
            if age == a1 or span == 0:
                return r1
            progress = (Fraction(str(age)) - Fraction(str(a0))) / (
                Fraction(str(a1)) - Fraction(str(a0))
            )
            start, end = Fraction(str(r0)), Fraction(str(r1))
            return float(start + progress * (end - start))
    return None


def _resolve_laterality(
    policy: str,
    gender: str | None,
    dominant_hand: str | None,
    conflicts: list[dict[str, Any]],
    unavailable_fields: list[str],
    warnings: list[str],
    *,
    require_hands: bool,
) -> dict[str, Any]:
    innate: str | None = None
    acquired: str | None = None
    if policy == "left_innate_right_acquired":
        innate, acquired = "left", "right"
    elif policy == "male_left_female_right":
        if gender == "male":
            innate, acquired = "left", "right"
        elif gender == "female":
            innate, acquired = "right", "left"
        elif require_hands:
            unavailable_fields.append("laterality.acquired_hand")
            warnings.append(
                "laterality_policy='male_left_female_right' 下未提供 gender，未猜测先天/后天手。"
            )
    else:
        if dominant_hand == "right":
            innate, acquired = "left", "right"
        elif dominant_hand == "left":
            innate, acquired = "right", "left"
        elif require_hands:
            unavailable_fields.append("laterality.acquired_hand")
            warnings.append(
                "laterality_policy='dominant_acquired' 下未提供 dominant_hand，未默认假定惯用右手。"
            )

    if dominant_hand is not None and gender is not None:
        dom_acquired = dominant_hand
        trad_acquired = "right" if gender == "male" else "left"
        if dom_acquired != trad_acquired:
            conflicts.append(
                {
                    "code": "laterality_school_conflict",
                    "dominant_acquired_hand": dom_acquired,
                    "male_left_female_right_acquired_hand": trad_acquired,
                    "message": "按惯用手口径（dominant_acquired）与按男左女右传统口径（male_left_female_right）得到的先天/后天手相反。",
                }
            )
    return {
        "policy": policy,
        "innate_hand": innate,
        "acquired_hand": acquired,
        "dominant_hand": dominant_hand,
        "gender": gender,
    }


def _poor_image(request: PalmReadingRequest, basis: ObservationBasis) -> bool:
    return (
        basis == "image_observed"
        and request.image_quality is not None
        and request.image_quality.poor_imaging
    )


class _ShapeEvidence(NamedTuple):
    candidates: list[str]
    excluded: set[str]


def _shape_evidence(
    pg: PalmGeometryInput,
    aspect: Fraction | None,
    finger_ratio: Fraction | None,
    thresholds: dict[str, Any],
    borderline_flags: list[str],
) -> dict[str, _ShapeEvidence]:
    western: list[str] = []
    chinese: list[str] = []
    cheiro: list[str] = []
    tip = pg.fingertip_shape
    thick = pg.palm_thickness == "thick"
    knotty = pg.joint_knottiness == "knotty"
    long_palm: bool | None = None
    long_fingers: bool | None = None
    if tip in {"spatulate", "conic", "mixed"}:
        cheiro.append(tip)
    if tip == "conic" and thick:
        chinese.append("water")
    if aspect is not None and finger_ratio is not None:
        long_palm = aspect >= Fraction(str(thresholds["palm_aspect_threshold"]))
        long_fingers = finger_ratio >= Fraction(
            str(thresholds["finger_palm_threshold"])
        )
        western.append(
            ("water" if long_fingers else "fire")
            if long_palm
            else ("air" if long_fingers else "earth")
        )
        if aspect >= Fraction("1.12") and knotty and not thick:
            chinese.append("wood")
        if aspect >= Fraction("1.10") and tip == "pointed":
            chinese.append("fire")
        if aspect < Fraction("1.06") and not long_fingers and thick:
            chinese.append("earth")
        if not long_palm and tip == "square":
            chinese.append("metal")
            cheiro.append("square")
        if tip == "pointed" and long_fingers:
            cheiro.append("psychic")
        if knotty and long_fingers:
            cheiro.append("philosophic")
        if thick and finger_ratio < Fraction("0.72"):
            cheiro.append("elementary")

    if "palm_aspect_borderline" in borderline_flags:
        long_palm = None
    if "finger_to_palm_borderline" in borderline_flags:
        long_fingers = None
    known_tip = tip not in {None, "mixed"}
    thin = pg.palm_thickness == "thin"
    smooth = pg.joint_knottiness == "smooth"
    square_conflict = long_palm is True or (known_tip and tip != "square")
    chinese_opposites = {
        "metal": square_conflict,
        "wood": smooth or thick or long_palm is False,
        "water": thin or (known_tip and tip != "conic"),
        "fire": long_palm is False or (known_tip and tip != "pointed"),
        "earth": thin or long_palm is True or long_fingers is True,
    }
    cheiro_opposites = {
        "square": square_conflict,
        "elementary": thin or long_fingers is True,
        "philosophic": smooth or long_fingers is False,
        "conic": known_tip and tip != "conic",
        "psychic": long_fingers is False or (known_tip and tip != "pointed"),
    }
    return {
        "western_four_element": _ShapeEvidence(western, set()),
        "chinese_five_element": _ShapeEvidence(
            chinese,
            {k for k, v in chinese_opposites.items() if v},
        ),
        "cheiro_seven_type": _ShapeEvidence(
            cheiro, {k for k, v in cheiro_opposites.items() if v}
        ),
    }


def _cite_palm_rule(
    citations: list[dict[str, Any]],
    cited_source_ids: set[str],
    rule_id: str,
    label_zh: str,
    note: str,
    sids: list[str],
    evidence_type: str = "project_convention",
) -> None:
    cited_source_ids.update(sids)
    citations.append(
        {
            "rule_id": rule_id,
            "label_zh": label_zh,
            "note_zh": note,
            "evidence_type": evidence_type,
            "source_ids": list(sids),
        }
    )


def _compute_palm_ratios(
    pg: PalmGeometryInput, thresholds: dict[str, Any]
) -> tuple[Fraction | None, Fraction | None, list[str]]:
    if (
        pg.palm_length is None
        or pg.palm_width is None
        or pg.middle_finger_length is None
    ):
        return None, None, []
    p_low, p_high = (
        float(thresholds["palm_aspect_borderline"][0]),
        float(thresholds["palm_aspect_borderline"][1]),
    )
    f_low, f_high = (
        float(thresholds["finger_palm_borderline"][0]),
        float(thresholds["finger_palm_borderline"][1]),
    )
    aspect_exact = Fraction(str(pg.palm_length)) / Fraction(str(pg.palm_width))
    f_ratio_exact = Fraction(str(pg.middle_finger_length)) / Fraction(
        str(pg.palm_length)
    )
    borderline_flags: list[str] = []
    if Fraction(str(p_low)) <= aspect_exact <= Fraction(str(p_high)):
        borderline_flags.append("palm_aspect_borderline")
    if Fraction(str(f_low)) <= f_ratio_exact <= Fraction(str(f_high)):
        borderline_flags.append("finger_to_palm_borderline")
    return aspect_exact, f_ratio_exact, borderline_flags


def _evaluate_hand_shape(
    request: PalmReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    audit_trace: dict[str, Any],
    conflicts: list[dict[str, Any]],
    unavailable_fields: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    pg = request.palm_geometry
    assert pg is not None
    basis = pg.observation_basis or request.observation_basis
    poor_image = _poor_image(request, basis)
    thresholds = rules["western_four_element_thresholds"]
    audit_trace["four_element_thresholds"] = thresholds
    aspect, finger_ratio, borderline_flags = _compute_palm_ratios(pg, thresholds)
    shape_payload: dict[str, Any] = {
        "ratios": (
            {
                "palm_aspect_ratio": float(aspect),
                "finger_to_palm_ratio": float(finger_ratio),
            }
            if aspect is not None and finger_ratio is not None
            else None
        ),
        "borderline_flags": borderline_flags,
        "observation_basis": basis,
        "candidate_only": basis == "image_observed" or pg.confidence == 0,
        "unreliable_due_to_imaging": poor_image,
        "confidence": pg.confidence,
    }
    if poor_image or pg.confidence == 0:
        unavailable_fields.append("hand_shape.classification")
        warnings.append("手型影像质量不足或观测置信度为零，保留测量比值，暂缓分型。")
        return shape_payload

    evidence = _shape_evidence(pg, aspect, finger_ratio, thresholds, borderline_flags)
    systems = (
        (
            "western_four_elements",
            "western_four_element",
            "western_four_element_hands",
            pg.western_element_type,
            "western_hand",
            "四元素手型",
        ),
        (
            "chinese_five_elements",
            "chinese_five_element",
            "chinese_five_element_hands",
            pg.chinese_element_type,
            "chinese_hand",
            "五行手型",
        ),
        (
            "cheiro_seven_types",
            "cheiro_seven_type",
            "cheiro_seven_hand_types",
            pg.cheiro_type,
            "cheiro_hand",
            "Cheiro七型",
        ),
    )
    for system, key, table, reported, prefix, label in systems:
        if request.hand_shape_system not in {"both", system}:
            continue
        candidates = evidence[key].candidates
        if (
            reported in evidence[key].excluded
            or (reported is not None and candidates and reported not in candidates)
            or (reported is None and len(candidates) > 1)
        ):
            conflicts.append(
                {
                    "code": "hand_shape_conflict",
                    "system": system,
                    "reported": reported,
                    "candidates": candidates,
                    "message": f"{label}观测特征指向多个类型或与报称类型冲突，暂缓分型。",
                }
            )
            unavailable_fields.append(f"hand_shape.{key}")
            continue
        if reported is None and not candidates:
            unavailable_fields.append(f"hand_shape.{key}")
            warnings.append(f"{label}缺少匹配的观测特征或报称类型。")
            continue
        classification = reported or candidates[0]
        info = rules[table][classification]
        shape_payload[key] = {
            **info,
            "classification_basis": "reported" if reported else "derived",
            "candidate_only": basis == "image_observed"
            or bool(borderline_flags)
            or (reported is None and key != "western_four_element"),
        }
        if key == "chinese_five_element" and request.subject_element is not None:
            rel = five_element_relation(request.subject_element, classification)
            shape_payload[key]["subject_element_relation"] = {
                "subject_element": request.subject_element,
                "subject_element_zh": ELEMENT_ZH[request.subject_element],
                "hand_element": classification,
                "hand_element_zh": ELEMENT_ZH[classification],
                "relation": rel,
                "relation_zh": RELATION_ZH[rel],
            }
        _cite_palm_rule(
            classical_citations,
            cited_source_ids,
            f"{prefix}_{classification}",
            f"{label}·{info['name_zh']}",
            str(info["rule_zh"]),
            list(info["source_ids"]),
            "paraphrase" if key == "cheiro_seven_type" else "project_convention",
        )
    return shape_payload


def _observed_region(
    request: PalmReadingRequest, obs: PalmRegionObservation, region: dict[str, Any]
) -> dict[str, Any]:
    basis = obs.observation_basis or request.observation_basis
    return {
        **region,
        "prominence": obs.prominence,
        "markings": list(obs.markings or []),
        "observation_basis": basis,
        "candidate_only": basis == "image_observed" or obs.confidence == 0,
        "unreliable_due_to_imaging": _poor_image(request, basis),
        "confidence": obs.confidence,
    }


def _evaluate_trigrams_and_mounts(
    request: PalmReadingRequest,
    regions: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    unavailable_fields: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    assert request.trigram_observations is not None
    mapped_items: list[dict[str, Any]] = []
    observed_map: dict[str, str] = {}
    region_sources: set[str] = set()
    for obs in request.trigram_observations:
        base = regions[obs.trigram_id]
        observed_map[obs.trigram_id] = obs.prominence
        mapped_items.append(_observed_region(request, obs, base))
        region_sources.update(base["source_ids"])

    if request.trigram_layout_school == "houtian_standard" and {
        "qian",
        "gen",
    }.intersection(observed_map):
        conflicts.append(
            {
                "code": "qian_gen_correspondence_note",
                "school": request.trigram_layout_school,
                "message": "掌中八卦乾/艮与西洋月丘/金星丘的对应有异说，本结果按 houtian_standard 输出。",
            }
        )
    outer = [v for k, v in observed_map.items() if k != "mingtang"]
    required = len(regions) - 1
    balance = "not_evaluated"
    if any(
        r["unreliable_due_to_imaging"] or r["confidence"] == 0 for r in mapped_items
    ):
        unavailable_fields.append("trigrams_and_mounts.mingtang_balance")
        warnings.append(
            "掌区影像质量不足或观测置信度为零，保留已录入的隆凹计数，暂缓明堂判断。"
        )
    elif observed_map.get("mingtang") == "depressed":
        balance = (
            "mingtang_depressed_and_outer_full"
            if outer.count("prominent") == required
            else "mingtang_depressed_only"
        )
    _cite_palm_rule(
        classical_citations,
        cited_source_ids,
        "palm_trigrams",
        "掌中八卦与掌区对照",
        "项目按所选流派对照掌区。明堂凹且外围八宫均有隆起记录时，才标记外围全隆。",
        sorted(region_sources),
    )
    return {
        "layout_school": request.trigram_layout_school,
        "mingtang_balance": balance,
        "mingtang_evidence": {
            "mingtang_prominence": observed_map.get("mingtang"),
            "outer_observed_count": len(outer),
            "outer_required_for_full": required,
            "outer_prominent_count": outer.count("prominent"),
            "outer_depressed_count": outer.count("depressed"),
            "outer_balanced_count": outer.count("balanced"),
            "outer_flat_count": outer.count("flat"),
            "candidate_only": any(r["candidate_only"] for r in mapped_items),
            "evidence_type": "project_convention",
        },
        "regions": mapped_items,
    }


def _evaluate_lines_and_patterns(
    request: PalmReadingRequest,
    rules: dict[str, Any],
    absent_lines: set[str],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    unavailable_fields: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    ml = request.major_lines
    assert ml is not None
    basis = ml.observation_basis or request.observation_basis
    poor_image = _poor_image(request, basis)
    unreliable = poor_image or ml.confidence == 0
    reported_lines: list[dict[str, Any]] = []
    for line_id, meta in rules["major_lines"].items():
        quality = getattr(ml, line_id)
        if quality is not None:
            reported_lines.append({**meta, "quality": quality})
            cited_source_ids.update(meta["source_ids"])

    three_lines = ("life_line", *_HEAD_HEART)
    patterns = {
        "simian_crease": (ml.head_and_heart_merged, _HEAD_HEART),
        "pseudo_simian": (ml.pseudo_simian_bridge, _HEAD_HEART),
        "chuan_palm": (ml.life_head_origin == "three_independent", three_lines),
        "joined_origin": (
            ml.life_head_origin == "joined_life_head",
            ("life_line", "head_line"),
        ),
        "ingot_pattern": (ml.ingot_closed, ()),
        "m_pattern": (ml.m_pattern_present, (*three_lines, "fate_line")),
        "fuzi_eye": (ml.fuzi_eye_present, ()),
    }
    reported = [pid for pid, (present, _) in patterns.items() if present]
    incompatible = {"pseudo_simian", "chuan_palm", "m_pattern"}.intersection(reported)
    blocked: set[str] = set()
    if ml.ingot_closed and absent_lines == rules["major_lines"].keys():
        blocked.add("ingot_pattern")
        conflicts.append(
            {
                "code": "ingot_without_major_lines",
                "pattern": "ingot_pattern",
                "message": "全部掌纹均报为缺失，无法确认主辅线闭合的元宝纹。",
            }
        )
    if ml.head_and_heart_merged and incompatible:
        incompatible.add("simian_crease")
        blocked.update(incompatible)
        conflicts.append(
            {
                "code": "incompatible_compound_patterns",
                "patterns": sorted(incompatible),
                "message": "智慧线与感情线完全合并，和要求两线分立的纹样记录冲突。",
            }
        )
    if (
        ml.head_and_heart_merged
        and ml.head_line not in {None, "absent"}
        and ml.heart_line not in {None, "absent"}
        and ml.head_line != ml.heart_line
    ):
        blocked.add("simian_crease")
        conflicts.append(
            {
                "code": "merged_line_quality_conflict",
                "head_line": ml.head_line,
                "heart_line": ml.heart_line,
                "message": "智慧线与感情线报为完全合并，但两项整线评级不一致，请复核。",
            }
        )
    if ml.life_head_origin == "separated_life_head" and (
        missing_origin := absent_lines.intersection(("life_line", "head_line"))
    ):
        conflicts.append(
            {
                "code": "origin_depends_on_absent_line",
                "absent_lines": sorted(missing_origin),
                "message": "分离起点与主线缺失的记录冲突。",
            }
        )
        unavailable_fields.append("lines_and_patterns.life_head_origin")
    if unreliable:
        unavailable_fields.append("lines_and_patterns.compound_patterns")
        warnings.append(
            "掌纹影像质量不足或观测置信度为零，保留原始记录，暂缓复合纹判断。"
        )
    triggered_patterns: list[dict[str, Any]] = []
    for pid in reported:
        missing = absent_lines.intersection(patterns[pid][1])
        if missing:
            conflicts.append(
                {
                    "code": "pattern_depends_on_absent_line",
                    "pattern": pid,
                    "absent_lines": sorted(missing),
                    "message": "该纹样依赖的掌纹已明确标记为不存在。",
                }
            )
        if missing or pid in blocked:
            unavailable_fields.append(f"lines_and_patterns.compound_patterns.{pid}")
            continue
        if unreliable:
            continue
        meta = rules["compound_patterns"][pid]
        triggered_patterns.append(dict(meta))
        _cite_palm_rule(
            classical_citations,
            cited_source_ids,
            pid,
            str(meta["name_zh"]),
            str(meta["condition_zh"]),
            list(meta["source_ids"]),
        )

    return {
        "reported_lines": reported_lines,
        "life_head_origin": ml.life_head_origin,
        "reported_pattern_flags": {
            field: value
            for field, value in ml.model_dump(exclude_none=True).items()
            if isinstance(value, bool)
        },
        "reported_pattern_ids": reported,
        "compound_patterns": triggered_patterns,
        "observation_basis": basis,
        "candidate_only": basis == "image_observed" or unreliable,
        "unreliable_due_to_imaging": poor_image,
        "confidence": ml.confidence,
    }


def _evaluate_line_timing(
    request: PalmReadingRequest,
    rules: dict[str, Any],
    resolved_age: int | None,
    absent_lines: set[str],
    merged: bool,
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    unavailable_fields: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    timing_cfg = rules["line_timing_anchors"][request.timing_school]
    band: int | None = timing_cfg["age_band_plus_minus"]
    crossings = request.saturn_crossings
    blocked_lines: dict[str, str] = {}
    anchors_by_line: dict[str, list[list[float]]]
    if crossings is None:
        anchors_by_line = timing_cfg["lines"]
        if merged:
            blocked_lines.update(dict.fromkeys(_HEAD_HEART, "merged_lines"))
        blocked_lines.update(dict.fromkeys(absent_lines, "absent_line"))
    else:
        positions = (0.0, crossings.head_ratio, crossings.heart_ratio, 1.0)
        anchors_by_line = {
            "fate_line": [
                [p, a] for p, a in zip(positions, timing_cfg["ages"], strict=True)
            ]
        }
        missing = absent_lines.intersection((*_HEAD_HEART, "fate_line"))
        if missing or merged:
            blocked_lines["fate_line"] = "incompatible_crossings"
            conflicts.append(
                {
                    "code": "incompatible_crossings",
                    "absent_lines": sorted(missing),
                    "message": "掌纹缺失或两线合一，无法确认两个独立交点。",
                }
            )
        elif _poor_image(request, request.observation_basis):
            blocked_lines["fate_line"] = "poor_imaging"
        if blocked_lines:
            unavailable_fields.append("line_timing.active_anchors")
            warnings.append("无法核实事业线交点，暂缓定年与反查。")
    cited_source_ids.update(timing_cfg["source_ids"])
    ranges = {
        line: [points[0][1], points[-1][1]] for line, points in anchors_by_line.items()
    }
    timing_block: dict[str, Any] = {
        "school": request.timing_school,
        "evidence_type": timing_cfg["evidence_type"],
        "interpolation": "piecewise_linear",
        "interpolation_evidence_type": "project_convention",
        "active_anchors": {
            line: points
            for line, points in anchors_by_line.items()
            if line not in blocked_lines
        },
        "age_band_plus_minus": band,
        "line_age_ranges": ranges,
        "line_directions_zh": {
            line: rules["major_lines"][line]["direction_zh"] for line in ranges
        },
        "position_ratio_definition_zh": (
            "沿指定方向，从主线起点到观测点的弧长除以主线总弧长。起点为 0，终点为 1。"
            "断裂处以相邻断端间直线补足，分叉处须先确认主干。事件类型由调用者提供。"
        ),
        "disclaimer_zh": str(timing_cfg["disclaimer_zh"]),
        "source_ids": list(timing_cfg["source_ids"]),
    }
    if crossings is not None:
        timing_block["position_ratio_definition_zh"] = (
            "沿事业线从腕横纹至中指根部量取弧长占比，两个交点和事件须使用同一条参考路径。"
        )
        timing_block["line_directions_zh"] = {"fate_line": "从腕横纹向中指根部"}
        timing_block["candidate_only"] = request.observation_basis == "image_observed"
    event_results: list[dict[str, Any]] = []
    withheld: list[dict[str, Any]] = []
    for i, ev in enumerate(request.line_events or []):
        basis = ev.observation_basis or request.observation_basis
        event = {
            "event_index": i,
            "line": ev.line,
            "position_ratio": ev.position_ratio,
            "event_type": ev.event_type,
            "observation_basis": basis,
            "candidate_only": basis == "image_observed"
            or timing_block.get("candidate_only", False),
        }
        if ev.line in blocked_lines or _poor_image(request, basis):
            unavailable_fields.append(
                f"line_timing.withheld_events.{len(withheld)}.estimated_age"
            )
            withheld.append(
                {**event, "reason": blocked_lines.get(ev.line, "poor_imaging")}
            )
            if ev.line in absent_lines:
                conflicts.append(
                    {
                        "code": "event_on_absent_line",
                        "line": ev.line,
                        "event_index": i,
                        "message": "事件所在掌纹已明确标记为不存在，未估算年龄。",
                    }
                )
            continue
        age = round(_interpolate_age(anchors_by_line[ev.line], ev.position_ratio), 1)
        lower, upper = ranges[ev.line]
        event_results.append(
            {
                **event,
                "estimated_age": age,
                "age_band": (
                    [
                        max(lower, round(age - band, 1)),
                        min(upper, round(age + band, 1)),
                    ]
                    if band is not None
                    else None
                ),
                "age_band_clipped": band is not None
                and (age - band < lower or age + band > upper),
            }
        )
    if request.line_events:
        timing_block["event_anchors"] = event_results
    if withheld:
        timing_block["withheld_events"] = withheld
        warnings.append("部分掌纹事件未定年，原因见 withheld_events。")

    ratios: dict[str, float] = {}
    if resolved_age is not None:
        out_of_range = []
        for line, points in anchors_by_line.items():
            ratio = _inverse_ratio(points, resolved_age)
            if ratio is None:
                out_of_range.append(line)
            if ratio is None or line in blocked_lines:
                unavailable_fields.append(f"line_timing.expected_ratios_for_age.{line}")
            elif (
                crossings is not None
                and round(_interpolate_age(points, ratio), 1) != resolved_age
            ):
                unavailable_fields.append(f"line_timing.expected_ratios_for_age.{line}")
                warnings.append("实测交点间距过小，当前数值精度无法表示该年龄的位置。")
            else:
                ratios[line] = ratio if crossings is not None else round(ratio, 4)
        if out_of_range:
            warnings.append(
                f"{resolved_age} 岁超出 {', '.join(out_of_range)} 的定年范围，未反查位置。"
            )
        if absent_lines.intersection(anchors_by_line):
            warnings.append("已明确标记为不存在的掌纹不反查年龄位置。")
        if merged and crossings is None:
            warnings.append("智慧线与感情线完全合并，无法按两个独立方向反查年龄位置。")
        timing_block.update(
            nominal_age=resolved_age,
            expected_ratios_for_age=ratios,
            out_of_range_lines=out_of_range,
        )
    if event_results or ratios or (crossings and not blocked_lines):
        _cite_palm_rule(
            classical_citations,
            cited_source_ids,
            f"timing_{request.timing_school}",
            "掌纹流年定年锚点",
            str(timing_cfg["disclaimer_zh"]),
            list(timing_cfg["source_ids"]),
            timing_cfg["evidence_type"],
        )
    return timing_block


def _evaluate_fingerprints(
    request: PalmReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    warnings: list[str],
    unavailable_fields: list[str],
) -> dict[str, Any]:
    fp = request.fingerprints
    assert fp is not None
    whorl_count = sum(1 for v in fp.values() if v == "whorl")
    loop_count = sum(1 for v in fp.values() if v == "loop")
    arch_count = sum(1 for v in fp.values() if v == "arch")
    left_present = [k for k in _LEFT_FINGERS if k in fp]
    right_present = [k for k in _RIGHT_FINGERS if k in fp]
    is_complete_10 = len(fp) == 10
    poor_image = _poor_image(request, request.observation_basis)
    if not is_complete_10:
        unavailable_fields.append("fingerprints.other_hand")
        warnings.append(f"仅录入 {len(fp)} 指，按已知指计数，未套用十指歌诀。")
    if arch_count:
        warnings.append("录入的弓纹单独计数，斗箕二分类歌诀不适用。")
    if poor_image:
        warnings.append("指纹影像质量不足，仅保留候选计数。")
    w_info = None
    if arch_count or poor_image:
        unavailable_fields.append("fingerprints.whorl_table_entry")
    elif is_complete_10:
        w_info = rules["fingerprint_whorl_table"][str(whorl_count)]
        _cite_palm_rule(
            classical_citations,
            cited_source_ids,
            "fingerprint_whorl",
            "指纹斗箕歌诀参照",
            str(w_info["folk_pattern_zh"]),
            list(w_info["source_ids"]),
        )
    sig = "|".join(
        "".join(fp[k][0].upper() if k in fp else "?" for k in hand)
        for hand in (_LEFT_FINGERS, _RIGHT_FINGERS)
    )
    return {
        "recorded_finger_count": len(fp),
        "left_finger_count": len(left_present),
        "right_finger_count": len(right_present),
        "is_complete_ten_fingers": is_complete_10,
        "whorl_count": whorl_count,
        "loop_count": loop_count,
        "arch_count": arch_count,
        "canonical_signature": sig,
        "whorl_table_entry": dict(w_info) if w_info is not None else None,
        "unreliable_due_to_imaging": poor_image,
        "observation_basis": request.observation_basis,
        "candidate_only": request.observation_basis == "image_observed",
    }


def evaluate_palm_reading(request: PalmReadingRequest) -> dict[str, Any]:
    """Evaluate Chinese and Western palmistry rules deterministically."""
    rules = load_palm_rules()
    cited_source_ids: set[str] = set()
    classical_citations: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    warnings: list[str] = []
    unavailable_fields: list[str] = []
    computed_sections: list[str] = []
    audit_trace: dict[str, Any] = {}

    resolved_age = request.resolved_nominal_age
    laterality = _resolve_laterality(
        request.laterality_policy,
        request.gender,
        request.dominant_hand,
        conflicts,
        unavailable_fields,
        warnings,
        require_hands=any(
            (
                resolved_age is not None,
                request.palm_geometry,
                request.trigram_observations,
                request.mount_observations,
                request.major_lines,
                request.line_events,
                request.saturn_crossings,
                request.fingerprints,
            )
        ),
    )
    laterality["inspected_hand"] = request.hand

    result: dict[str, Any] = {
        "analysis_type": "手相确定性规则计算",
        "ruleset": {
            "id": str(rules["ruleset_id"]),
            "bundle_version": str(rules["bundle_version"]),
        },
        "school_policies": {
            "nominal_age_basis": request.nominal_age_basis,
            "laterality_policy": request.laterality_policy,
            "trigram_layout_school": request.trigram_layout_school,
            "hand_shape_system": request.hand_shape_system,
            "timing_school": request.timing_school,
            "default_observation_basis": request.observation_basis,
        },
        "laterality": laterality,
    }
    computed_sections.append("laterality")

    if request.palm_geometry is not None:
        result["hand_shape"] = _evaluate_hand_shape(
            request,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            audit_trace=audit_trace,
            conflicts=conflicts,
            unavailable_fields=unavailable_fields,
            warnings=warnings,
        )
        computed_sections.append("hand_shape")

    variant = rules["trigram_layout_variants"].get(request.trigram_layout_school)
    overrides = variant["overrides"] if variant else {}
    regions = {
        key: {**region, **overrides.get(key, {})}
        for key, region in rules["palm_trigrams_and_mounts"].items()
    }
    if variant and (request.trigram_observations or request.include_reference_tables):
        conflicts.append(
            {
                "code": "trigram_layout_school_variant",
                "school": request.trigram_layout_school,
                "message": str(variant["note_zh"]),
            }
        )
    if request.trigram_observations is not None:
        result["trigrams_and_mounts"] = _evaluate_trigrams_and_mounts(
            request,
            regions,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            conflicts=conflicts,
            unavailable_fields=unavailable_fields,
            warnings=warnings,
        )
        computed_sections.append("trigrams_and_mounts")

    if request.mount_observations is not None:
        mounts = rules["western_mounts"]
        result["western_mounts"] = {
            obs.mount_id: _observed_region(request, obs, mounts[obs.mount_id])
            for obs in request.mount_observations
        }
        source = rules["rule_provenance"]["western_mounts"]
        _cite_palm_rule(
            classical_citations,
            cited_source_ids,
            "western_mounts",
            "西式掌丘与火星平原",
            source["note_zh"],
            source["source_ids"],
            source["evidence_type"],
        )
        computed_sections.append("western_mounts")

    absent_lines: set[str] = set()
    merged = False
    if request.major_lines is not None:
        ml = request.major_lines
        if ml.confidence != 0 and not _poor_image(
            request, ml.observation_basis or request.observation_basis
        ):
            absent_lines = {
                line for line in rules["major_lines"] if getattr(ml, line) == "absent"
            }
            merged = ml.head_and_heart_merged is True
        result["lines_and_patterns"] = _evaluate_lines_and_patterns(
            request,
            rules,
            absent_lines,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            conflicts=conflicts,
            unavailable_fields=unavailable_fields,
            warnings=warnings,
        )
        computed_sections.append("lines_and_patterns")

    if (
        request.line_events is not None
        or resolved_age is not None
        or request.saturn_crossings
    ):
        result["line_timing"] = _evaluate_line_timing(
            request,
            rules,
            resolved_age,
            absent_lines,
            merged,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            conflicts=conflicts,
            unavailable_fields=unavailable_fields,
            warnings=warnings,
        )
        computed_sections.append("line_timing")

    if request.fingerprints is not None:
        result["fingerprints"] = _evaluate_fingerprints(
            request,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            warnings=warnings,
            unavailable_fields=unavailable_fields,
        )
        computed_sections.append("fingerprints")

    provenance = dict(rules["rule_provenance"])
    provenance["whorl_table"] = provenance.pop("fingerprint_whorl_table")
    result["reference_tables"] = {
        "rule_provenance": provenance,
        "major_lines": rules["major_lines"],
        "line_timing_anchors": rules["line_timing_anchors"],
        "whorl_table": rules["fingerprint_whorl_table"],
        "trigram_layout_variants": rules["trigram_layout_variants"],
        "palm_trigrams_and_mounts": regions,
        "western_mounts": rules["western_mounts"],
        "western_four_element_thresholds": rules["western_four_element_thresholds"],
        "western_four_element_hands": rules["western_four_element_hands"],
        "chinese_five_element_hands": rules["chinese_five_element_hands"],
        "cheiro_seven_hand_types": rules["cheiro_seven_hand_types"],
        "compound_patterns": rules["compound_patterns"],
    }
    result["classical_citations"] = classical_citations
    result["conflicts"] = conflicts
    result["warnings"] = warnings
    result["status"] = "partial" if unavailable_fields else "complete"
    if unavailable_fields:
        result["unavailable_fields"] = unavailable_fields
    result["coverage"] = {
        "computed_sections": computed_sections,
        "reference_tables_requested": request.include_reference_tables,
    }
    result["engine"] = ENGINE_ID
    result["audit_details"] = {
        "ruleset_id": str(rules["ruleset_id"]),
        "bundle_version": str(rules["bundle_version"]),
        "trace": audit_trace,
    }
    return finalize_reading(
        result,
        rules,
        cited_source_ids,
        include_reference_tables=request.include_reference_tables,
    )
