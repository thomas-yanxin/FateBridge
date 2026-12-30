"""Deterministic Chinese and Western palmistry (手相) rule evaluation engine."""

from __future__ import annotations

from fractions import Fraction
from typing import Any

from fatebridge.core.xiangxue.data import (
    ELEMENT_ZH,
    RELATION_ZH,
    collect_full_sources,
    collect_sources,
    five_element_relation,
    load_palm_rules,
)
from fatebridge.core.xiangxue.models import (
    ObservationBasis,
    PalmReadingRequest,
)

ENGINE_ID = "fatebridge-xiangxue-palm-v1"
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


def _inverse_ratio(anchors: list[list[float]], age: float) -> float:
    if age <= anchors[0][1]:
        return float(anchors[0][0])
    for i in range(1, len(anchors)):
        r0, a0 = float(anchors[i - 1][0]), float(anchors[i - 1][1])
        r1, a1 = float(anchors[i][0]), float(anchors[i][1])
        if age <= a1:
            span = a1 - a0
            if span == 0:
                return r1
            return r0 + (age - a0) / span * (r1 - r0)
    return float(anchors[-1][0])


def _resolve_laterality(
    policy: str,
    gender: str | None,
    dominant_hand: str | None,
    conflicts: list[dict[str, Any]],
    unavailable_fields: list[str],
    warnings: list[str],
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
        else:
            unavailable_fields.append("laterality.acquired_hand")
            warnings.append(
                "laterality_policy='male_left_female_right' 下未提供 gender，未猜测先天/后天手。"
            )
    else:
        if dominant_hand == "right":
            innate, acquired = "left", "right"
        elif dominant_hand == "left":
            innate, acquired = "right", "left"
        else:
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


def _classify_chinese_element_hand(
    aspect: float | None,
    finger_ratio: float | None,
    fingertip: str | None,
    thickness: str | None,
    knottiness: str | None,
) -> str:
    if aspect is None or finger_ratio is None:
        if fingertip in {"pointed"}:
            return "fire"
        if fingertip in {"conic"}:
            return "water"
        if knottiness == "knotty":
            return "wood"
        if thickness == "thick":
            return "earth"
        return "metal"
    if aspect >= 1.12 and knottiness == "knotty":
        return "wood"
    if aspect >= 1.10 and fingertip == "pointed":
        return "fire"
    if aspect >= 1.06 and thickness == "thick":
        return "water"
    if aspect < 1.06 and finger_ratio < 0.85 and thickness == "thick":
        return "earth"
    if aspect < 1.08:
        return "metal"
    return "wood" if finger_ratio >= 0.85 else "fire"


def _classify_cheiro_type(
    aspect: float | None,
    finger_ratio: float | None,
    fingertip: str | None,
    thickness: str | None,
    knottiness: str | None,
) -> str:
    if fingertip == "spatulate":
        return "spatulate"
    if fingertip == "pointed" and (finger_ratio is None or finger_ratio >= 0.85):
        return "psychic"
    if knottiness == "knotty" and (finger_ratio is None or finger_ratio >= 0.85):
        return "philosophic"
    if fingertip == "conic":
        return "conic"
    if thickness == "thick" and finger_ratio is not None and finger_ratio < 0.72:
        return "elementary"
    if fingertip == "square" or (aspect is not None and aspect < 1.08):
        return "square"
    return "mixed"


def _cite_palm_rule(
    citations: list[dict[str, Any]],
    cited_source_ids: set[str],
    rule_id: str,
    label_zh: str,
    note: str,
    sids: list[str],
) -> None:
    cited_source_ids.update(sids)
    citations.append(
        {
            "rule_id": rule_id,
            "label_zh": label_zh,
            "note_zh": note,
            "source_ids": list(sids),
        }
    )


def _compute_palm_ratios(
    pg: Any, thresholds: dict[str, Any]
) -> tuple[float | None, float | None, Fraction | None, Fraction | None, list[str]]:
    if (
        pg.palm_length is None
        or pg.palm_width is None
        or pg.middle_finger_length is None
    ):
        return None, None, None, None, []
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
    return (
        float(aspect_exact),
        float(f_ratio_exact),
        aspect_exact,
        f_ratio_exact,
        borderline_flags,
    )


def _evaluate_hand_shape(
    request: PalmReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    audit_trace: dict[str, Any],
) -> dict[str, Any]:
    pg = request.palm_geometry
    assert pg is not None
    basis: ObservationBasis = (
        pg.observation_basis
        if pg.observation_basis is not None
        else request.observation_basis
    )
    thresholds = rules["western_four_element_thresholds"]
    aspect, f_ratio, aspect_exact, f_ratio_exact, borderline_flags = (
        _compute_palm_ratios(pg, thresholds)
    )
    p_thresh = float(thresholds["palm_aspect_threshold"])
    f_thresh = float(thresholds["finger_palm_threshold"])

    shape_payload: dict[str, Any] = {
        "ratios": (
            {
                "palm_aspect_ratio": round(aspect, 4),
                "finger_to_palm_ratio": round(f_ratio, 4),
            }
            if aspect is not None and f_ratio is not None
            else None
        ),
        "borderline_flags": borderline_flags,
        "observation_basis": basis,
        "candidate_only": basis == "image_observed",
        "confidence": pg.confidence,
    }

    if request.hand_shape_system in {"both", "western_four_elements"}:
        w_type: str | None = pg.western_element_type
        if w_type is None and aspect_exact is not None and f_ratio_exact is not None:
            is_long_palm = aspect_exact >= Fraction(str(p_thresh))
            is_long_fingers = f_ratio_exact >= Fraction(str(f_thresh))
            w_type = (
                ("water" if is_long_fingers else "fire")
                if is_long_palm
                else ("air" if is_long_fingers else "earth")
            )
        if w_type is not None:
            w_info = rules["western_four_element_hands"][w_type]
            shape_payload["western_four_element"] = {
                "element": w_type,
                "name_zh": str(w_info["name_zh"]),
                "rule_zh": str(w_info["rule_zh"]),
                "traits_zh": str(w_info["traits_zh"]),
                "source_ids": list(w_info["source_ids"]),
            }
            _cite_palm_rule(
                classical_citations,
                cited_source_ids,
                f"western_hand_{w_type}",
                f"四元素手型·{w_info['name_zh']}",
                str(w_info["rule_zh"]),
                list(w_info["source_ids"]),
            )

    if request.hand_shape_system in {"both", "chinese_five_elements"}:
        c_type = pg.chinese_element_type or _classify_chinese_element_hand(
            aspect,
            f_ratio,
            pg.fingertip_shape,
            pg.palm_thickness,
            pg.joint_knottiness,
        )
        c_info = rules["chinese_five_element_hands"][c_type]
        c_block: dict[str, Any] = {
            "element": c_type,
            "name_zh": str(c_info["name_zh"]),
            "rule_zh": str(c_info["rule_zh"]),
            "traits_zh": str(c_info["traits_zh"]),
            "source_ids": list(c_info["source_ids"]),
        }
        if request.subject_element is not None:
            rel = five_element_relation(request.subject_element, c_type)
            c_block["subject_element_relation"] = {
                "subject_element": request.subject_element,
                "subject_element_zh": ELEMENT_ZH[request.subject_element],
                "hand_element": c_type,
                "hand_element_zh": ELEMENT_ZH[c_type],
                "relation": rel,
                "relation_zh": RELATION_ZH[rel],
            }
        shape_payload["chinese_five_element"] = c_block
        _cite_palm_rule(
            classical_citations,
            cited_source_ids,
            f"chinese_hand_{c_type}",
            f"五行手型·{c_info['name_zh']}",
            str(c_info["rule_zh"]),
            list(c_info["source_ids"]),
        )

    if request.hand_shape_system in {"both", "cheiro_seven_types"}:
        ch_type = pg.cheiro_type or _classify_cheiro_type(
            aspect,
            f_ratio,
            pg.fingertip_shape,
            pg.palm_thickness,
            pg.joint_knottiness,
        )
        ch_info = rules["cheiro_seven_hand_types"][ch_type]
        shape_payload["cheiro_seven_type"] = {
            "id": str(ch_info["id"]),
            "name_zh": str(ch_info["name_zh"]),
            "rule_zh": str(ch_info["rule_zh"]),
            "source_ids": list(ch_info["source_ids"]),
        }
        _cite_palm_rule(
            classical_citations,
            cited_source_ids,
            f"cheiro_hand_{ch_type}",
            f"Cheiro七型·{ch_info['name_zh']}",
            str(ch_info["rule_zh"]),
            list(ch_info["source_ids"]),
        )

    audit_trace["four_element_thresholds"] = thresholds
    return shape_payload


def _evaluate_trigrams_and_mounts(
    request: PalmReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
) -> dict[str, Any]:
    assert request.trigram_observations is not None
    base_regions: dict[str, Any] = rules["palm_trigrams_and_mounts"]
    variant_overrides: dict[str, Any] = {}
    if request.trigram_layout_school == "kan_wrist_qian_radial":
        variant = rules["trigram_layout_variants"]["kan_wrist_qian_radial"]
        variant_overrides = variant["overrides"]
        conflicts.append(
            {
                "code": "trigram_layout_school_variant",
                "school": request.trigram_layout_school,
                "message": str(variant["note_zh"]),
            }
        )
    mapped_items: list[dict[str, Any]] = []
    observed_map: dict[str, str] = {}
    has_qian_or_gen_note = False
    for obs in request.trigram_observations:
        t_basis: ObservationBasis = (
            obs.observation_basis
            if obs.observation_basis is not None
            else request.observation_basis
        )
        base = dict(base_regions[obs.trigram_id])
        if obs.trigram_id in variant_overrides:
            base.update(variant_overrides[obs.trigram_id])
        if (
            obs.trigram_id in {"qian", "gen"}
            and request.trigram_layout_school == "houtian_standard"
            and not has_qian_or_gen_note
        ):
            conflicts.append(
                {
                    "code": "qian_gen_correspondence_note",
                    "school": request.trigram_layout_school,
                    "message": "掌中八卦乾/艮与西洋月丘/金星丘在中西融合文献中存在局部对调异说，本结果按 houtian_standard 输出。",
                }
            )
            has_qian_or_gen_note = True
        observed_map[obs.trigram_id] = obs.prominence
        mapped_items.append(
            {
                "trigram_id": obs.trigram_id,
                "trigram_zh": str(base["trigram_zh"]),
                "luoshu_number": int(base["luoshu_number"]),
                "element": str(base["element"]),
                "western_mount_id": str(base["western_mount_id"]),
                "western_mount_zh": str(base["western_mount_zh"]),
                "prominence": obs.prominence,
                "markings": list(obs.markings) if obs.markings else [],
                "domain_zh": str(base["domain_zh"]),
                "observation_basis": t_basis,
                "candidate_only": t_basis == "image_observed",
                "confidence": obs.confidence,
                "source_ids": list(base["source_ids"]),
            }
        )
        cited_source_ids.update(base["source_ids"])

    mingtang_status = observed_map.get("mingtang")
    outer_prominent = sum(
        1 for k, v in observed_map.items() if k != "mingtang" and v == "prominent"
    )
    mingtang_rule = (
        "mingtang_depressed_and_outer_full"
        if mingtang_status == "depressed" and outer_prominent >= 2
        else (
            "mingtang_depressed_only"
            if mingtang_status == "depressed"
            else "not_evaluated"
        )
    )
    _cite_palm_rule(
        classical_citations,
        cited_source_ids,
        "palm_trigrams",
        "掌中八卦与西洋九丘",
        "一坎二坤三震四巽五明堂六乾七兑八艮九离；明堂宜微凹，外围八卦宜丰隆",
        ["p1_shenxiang_quanbian_zhang", "p4_cheiro_1897"],
    )
    return {
        "layout_school": request.trigram_layout_school,
        "mingtang_balance": mingtang_rule,
        "regions": mapped_items,
    }


def _evaluate_lines_and_patterns(
    request: PalmReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
) -> dict[str, Any]:
    ml = request.major_lines
    assert ml is not None
    l_basis: ObservationBasis = (
        ml.observation_basis
        if ml.observation_basis is not None
        else request.observation_basis
    )
    line_defs = rules["major_lines"]
    reported_lines: list[dict[str, Any]] = []
    for line_id in (
        "life_line",
        "head_line",
        "heart_line",
        "fate_line",
        "sun_line",
        "marriage_lines",
        "health_line",
    ):
        qual = getattr(ml, line_id)
        if qual is None:
            continue
        meta = line_defs[line_id]
        reported_lines.append(
            {
                "id": line_id,
                "name_zh": str(meta["name_zh"]),
                "quality": qual,
                "domain_zh": str(meta["domain_zh"]),
                "source_ids": list(meta["source_ids"]),
            }
        )
        cited_source_ids.update(meta["source_ids"])

    pattern_defs = rules["compound_patterns"]
    triggered_patterns: list[dict[str, Any]] = []
    pattern_ids: list[str] = []
    if ml.head_and_heart_merged is True:
        pattern_ids.append("simian_crease")
    elif ml.pseudo_simian_bridge is True:
        pattern_ids.append("pseudo_simian")
    if ml.life_head_origin == "three_independent":
        pattern_ids.append("chuan_palm")
    elif ml.life_head_origin == "joined_life_head":
        pattern_ids.append("joined_origin")
    if ml.ingot_closed is True:
        pattern_ids.append("ingot_pattern")
    if ml.m_pattern_present is True:
        pattern_ids.append("m_pattern")
    if ml.fuzi_eye_present is True:
        pattern_ids.append("fuzi_eye")

    for pid in pattern_ids:
        meta = pattern_defs[pid]
        triggered_patterns.append(
            {
                "id": pid,
                "name_zh": str(meta["name_zh"]),
                "condition_zh": str(meta["condition_zh"]),
                "meaning_zh": str(meta["meaning_zh"]),
                "source_ids": list(meta["source_ids"]),
            }
        )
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
        "compound_patterns": triggered_patterns,
        "observation_basis": l_basis,
        "candidate_only": l_basis == "image_observed",
        "confidence": ml.confidence,
    }


def _evaluate_line_timing(
    request: PalmReadingRequest,
    rules: dict[str, Any],
    resolved_age: int | None,
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
) -> dict[str, Any]:
    timing_cfg = rules["line_timing_anchors"][request.timing_school]
    band = int(timing_cfg["age_band_plus_minus"])
    anchors_by_line: dict[str, list[list[float]]] = timing_cfg["lines"]
    timing_block: dict[str, Any] = {
        "school": request.timing_school,
        "age_band_plus_minus": band,
        "disclaimer_zh": str(timing_cfg["disclaimer_zh"]),
        "source_ids": list(timing_cfg["source_ids"]),
    }
    if request.line_events is not None:
        event_results: list[dict[str, Any]] = []
        for ev in request.line_events:
            e_basis: ObservationBasis = (
                ev.observation_basis
                if ev.observation_basis is not None
                else request.observation_basis
            )
            est_age = round(
                _interpolate_age(anchors_by_line[ev.line], ev.position_ratio), 1
            )
            event_results.append(
                {
                    "line": ev.line,
                    "position_ratio": ev.position_ratio,
                    "event_type": ev.event_type,
                    "estimated_age": est_age,
                    "age_band": [
                        max(0.0, round(est_age - band, 1)),
                        round(est_age + band, 1),
                    ],
                    "observation_basis": e_basis,
                    "candidate_only": e_basis == "image_observed",
                }
            )
        timing_block["event_anchors"] = event_results
    if resolved_age is not None:
        timing_block["nominal_age"] = resolved_age
        timing_block["expected_ratios_for_age"] = {
            line_id: round(_inverse_ratio(anchors, float(resolved_age)), 4)
            for line_id, anchors in anchors_by_line.items()
        }
    _cite_palm_rule(
        classical_citations,
        cited_source_ids,
        f"timing_{request.timing_school}",
        "掌纹流年定年锚点",
        str(timing_cfg["disclaimer_zh"]),
        list(timing_cfg["source_ids"]),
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
    if not is_complete_10:
        unavailable_fields.append("fingerprints.other_hand")
        warnings.append(
            f"当前仅录入 {len(fp)} 指指纹，按已知指计斗箕；补齐十指可获完整斗箕歌诀对照。"
        )
    w_info = rules["fingerprint_whorl_table"][str(min(whorl_count, 10))]
    sig = (
        "".join(fp[k][0].upper() for k in _LEFT_FINGERS if k in fp)
        + "|"
        + "".join(fp[k][0].upper() for k in _RIGHT_FINGERS if k in fp)
    )
    _cite_palm_rule(
        classical_citations,
        cited_source_ids,
        "fingerprint_whorl",
        "指纹斗箕歌诀参照",
        str(w_info["folk_pattern_zh"]),
        list(w_info["source_ids"]),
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
        "whorl_table_entry": (
            {
                "whorl_count": int(w_info["whorl_count"]),
                "folk_pattern_zh": str(w_info["folk_pattern_zh"]),
                "structural_summary_zh": str(w_info["structural_summary_zh"]),
                "source_ids": list(w_info["source_ids"]),
            }
            if is_complete_10
            else None
        ),
        "observation_basis": request.observation_basis,
        "candidate_only": request.observation_basis == "image_observed",
    }


def evaluate_palm_reading(request: PalmReadingRequest) -> dict[str, Any]:
    """Evaluate Chinese and Western palmistry rules deterministically."""
    rules = load_palm_rules()
    source_registry: dict[str, Any] = rules["sources"]
    cited_source_ids: set[str] = set()
    classical_citations: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    warnings: list[str] = []
    unavailable_fields: list[str] = []
    computed_sections: list[str] = []
    audit_trace: dict[str, Any] = {}

    laterality = _resolve_laterality(
        request.laterality_policy,
        request.gender,
        request.dominant_hand,
        conflicts,
        unavailable_fields,
        warnings,
    )
    laterality["inspected_hand"] = request.hand

    result: dict[str, Any] = {
        "analysis_type": "手相确定性规则计算",
        "ruleset": {
            "id": str(rules["ruleset_id"]),
            "bundle_version": str(rules["bundle_version"]),
        },
        "school_policies": {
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
        )
        computed_sections.append("hand_shape")

    if request.trigram_observations is not None:
        result["trigrams_and_mounts"] = _evaluate_trigrams_and_mounts(
            request,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            conflicts=conflicts,
        )
        computed_sections.append("trigrams_and_mounts")

    if request.major_lines is not None:
        result["lines_and_patterns"] = _evaluate_lines_and_patterns(
            request,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
        )
        computed_sections.append("lines_and_patterns")

    resolved_age: int | None = None
    if request.nominal_age is not None:
        resolved_age = request.nominal_age
    elif request.birth_year is not None and request.analysis_year is not None:
        resolved_age = max(1, request.analysis_year - request.birth_year + 1)

    if request.line_events is not None or resolved_age is not None:
        result["line_timing"] = _evaluate_line_timing(
            request,
            rules,
            resolved_age,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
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

    if request.include_reference_tables:
        cited_source_ids.update(
            ["p1_shenxiang_quanbian_zhang", "p3_xiangli_hengzhen", "p4_cheiro_1897"]
        )

    result["reference_tables"] = {
        "palm_trigrams_and_mounts": rules["palm_trigrams_and_mounts"],
        "western_four_element_thresholds": rules["western_four_element_thresholds"],
        "western_four_element_hands": rules["western_four_element_hands"],
        "chinese_five_element_hands": rules["chinese_five_element_hands"],
        "cheiro_seven_hand_types": rules["cheiro_seven_hand_types"],
        "compound_patterns": rules["compound_patterns"],
    }
    result["classical_citations"] = classical_citations
    result["sources"] = collect_sources(source_registry, cited_source_ids)
    result["conflicts"] = conflicts
    result["warnings"] = warnings
    result["status"] = "partial" if unavailable_fields else "complete"
    if unavailable_fields:
        result["unavailable_fields"] = unavailable_fields
    result["coverage"] = {
        "computed_sections": computed_sections,
        "reference_tables_requested": request.include_reference_tables,
        "cited_source_count": len(cited_source_ids),
    }
    result["engine"] = ENGINE_ID
    result["audit_details"] = {
        "ruleset_id": str(rules["ruleset_id"]),
        "bundle_version": str(rules["bundle_version"]),
        "trace": audit_trace,
        "full_sources": collect_full_sources(source_registry, cited_source_ids),
    }
    return result
