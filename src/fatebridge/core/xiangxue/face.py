"""Deterministic classical physiognomy (面相) rule evaluation engine."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any

from fatebridge.core.almanac import get_solar_terms_for_year
from fatebridge.core.xiangxue.data import (
    ELEMENT_ZH,
    RELATION_ZH,
    collect_full_sources,
    collect_sources,
    five_element_relation,
    load_face_rules,
    seasonal_element_state,
)
from fatebridge.core.xiangxue.models import (
    FaceReadingRequest,
    ObservationBasis,
)

ENGINE_ID = "fatebridge-xiangxue-face-v1"
_BALANCED_MAX_DEV = 0.035
_MILD_MAX_DEV = 0.07
_LATE_SEASON_EARTH_DAYS = 18
_FAVORABLE_STATUSES = frozenset({"full_bright", "balanced"})


def _resolve_completed_age(
    birth_year: int,
    birth_month: int | None,
    birth_day: int | None,
    analysis_year: int,
    analysis_month: int | None,
    analysis_day: int | None,
) -> int:
    age = analysis_year - birth_year
    if (
        birth_month is not None
        and birth_day is not None
        and analysis_month is not None
        and analysis_day is not None
        and (analysis_month, analysis_day) < (birth_month, birth_day)
    ):
        age -= 1
    return max(0, age)


def _resolve_anatomical_side(
    side_rule: str,
    policy: str,
    gender: str | None,
) -> tuple[str | None, bool]:
    if side_rule == "center":
        return "center", False
    if policy == "left_first":
        return ("left" if side_rule == "primary_side" else "right"), False
    if policy == "right_first":
        return ("right" if side_rule == "primary_side" else "left"), False
    if gender == "male":
        return ("left" if side_rule == "primary_side" else "right"), False
    if gender == "female":
        return ("right" if side_rule == "primary_side" else "left"), False
    return None, True


def _resolve_solar_term_season(target: date) -> tuple[str, dict[str, Any]]:
    """Determine astronomical season and 18-day late-season earth window via solar terms."""
    starts: list[tuple[date, str]] = []
    for yr in (target.year, target.year + 1):
        for term in get_solar_terms_for_year(yr):
            if term.name == "立春":
                starts.append((term.moment.date(), "spring"))
            elif term.name == "立夏":
                starts.append((term.moment.date(), "summer"))
            elif term.name == "立秋":
                starts.append((term.moment.date(), "autumn"))
            elif term.name == "立冬":
                starts.append((term.moment.date(), "winter"))
    starts.sort(key=lambda item: item[0])

    next_start: tuple[date, str] | None = None
    prev_start: tuple[date, str] | None = None
    for d, season in starts:
        if d <= target:
            prev_start = (d, season)
        elif next_start is None:
            next_start = (d, season)
            break

    if next_start is not None:
        days_to_next = (next_start[0] - target).days
        if 0 < days_to_next <= _LATE_SEASON_EARTH_DAYS:
            return (
                "late_season_earth",
                {
                    "method": "solar_term_exact",
                    "target_date": target.isoformat(),
                    "next_season_term_date": next_start[0].isoformat(),
                    "next_season": next_start[1],
                    "days_until_next_season": days_to_next,
                    "late_season_earth_window_days": _LATE_SEASON_EARTH_DAYS,
                },
            )
    if prev_start is not None:
        return (
            prev_start[1],
            {
                "method": "solar_term_exact",
                "target_date": target.isoformat(),
                "season_start_date": prev_start[0].isoformat(),
                "next_season_term_date": (
                    next_start[0].isoformat() if next_start is not None else None
                ),
            },
        )
    fallback_start = date(target.year, 2, 4) - timedelta(days=0)
    return (
        "winter" if target < fallback_start else "spring",
        {"method": "solar_term_exact", "target_date": target.isoformat()},
    )


def _classify_face_element(
    forehead_width: float,
    cheekbone_width: float,
    jaw_width: float,
    face_length: float,
    bony_prominence: str | None,
    flesh_fullness: str | None,
) -> tuple[str, str, dict[str, float]]:
    f_to_c = forehead_width / cheekbone_width
    j_to_c = jaw_width / cheekbone_width
    l_to_w = face_length / cheekbone_width

    scores: dict[str, float] = {
        "metal": 0.0,
        "wood": 0.0,
        "water": 0.0,
        "fire": 0.0,
        "earth": 0.0,
    }
    if 1.18 <= l_to_w <= 1.38 and abs(f_to_c - j_to_c) <= 0.12 and j_to_c >= 0.80:
        scores["metal"] += 2.0
    if l_to_w >= 1.40:
        scores["wood"] += 2.0
    elif l_to_w >= 1.32:
        scores["wood"] += 1.0
    if l_to_w <= 1.18:
        scores["water"] += 1.8
    if f_to_c <= 0.90 and j_to_c <= 0.82:
        scores["fire"] += 2.0
    elif j_to_c <= 0.78:
        scores["fire"] += 1.5
    if 1.08 <= l_to_w <= 1.30 and j_to_c >= 0.88:
        scores["earth"] += 2.0

    if bony_prominence == "high":
        scores["wood"] += 0.8
        scores["fire"] += 0.6
    elif bony_prominence == "low":
        scores["water"] += 0.8
        scores["earth"] += 0.4
    elif bony_prominence == "moderate":
        scores["metal"] += 0.6

    if flesh_fullness == "full":
        scores["water"] += 0.8
        scores["earth"] += 0.8
    elif flesh_fullness == "lean":
        scores["wood"] += 0.8
        scores["fire"] += 0.5
    elif flesh_fullness == "moderate":
        scores["metal"] += 0.6

    ranked = sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))
    primary = ranked[0][0]
    secondary = ranked[1][0]
    ratios = {
        "forehead_to_cheek": round(f_to_c, 4),
        "jaw_to_cheek": round(j_to_c, 4),
        "length_to_width": round(l_to_w, 4),
    }
    return primary, secondary, ratios


def _build_annual_site_record(
    entry: dict[str, Any],
    *,
    requested_age: int,
    effective_age: int,
    cycle_index: int,
    policy: str,
    gender: str | None,
) -> tuple[dict[str, Any], bool]:
    anatomical_side, missing_gender = _resolve_anatomical_side(
        str(entry["side_rule"]), policy, gender
    )
    record: dict[str, Any] = {
        "age": requested_age,
        "effective_age": effective_age,
        "cycle_index": cycle_index,
        "site_id": str(entry["site_id"]),
        "name_zh": str(entry["name_zh"]),
        "side_rule": str(entry["side_rule"]),
        "anatomical_side": anatomical_side,
        "division": str(entry["division"]),
        "palace_id": str(entry["palace_id"]),
        "axis_index": entry["axis_index"],
        "verse_quote": str(entry["verse_quote"]),
        "source_ids": list(entry["source_ids"]),
    }
    return record, missing_gender


def _cite_rule(
    citations: list[dict[str, Any]],
    cited_source_ids: set[str],
    rule_id: str,
    label_zh: str,
    quote: str,
    sids: list[str],
) -> None:
    cited_source_ids.update(sids)
    citations.append(
        {
            "rule_id": rule_id,
            "label_zh": label_zh,
            "verse_quote": quote,
            "source_ids": list(sids),
        }
    )


def _evaluate_annual_age_site(
    request: FaceReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    warnings: list[str],
    unavailable_fields: list[str],
    audit_trace: dict[str, Any],
) -> dict[str, Any] | None:
    resolved_nominal_age: int | None = None
    resolved_completed_age: int | None = None
    if request.nominal_age is not None:
        resolved_nominal_age = request.nominal_age
    elif request.birth_year is not None and request.analysis_year is not None:
        resolved_nominal_age = request.analysis_year - request.birth_year + 1
        resolved_completed_age = _resolve_completed_age(
            request.birth_year,
            request.birth_month,
            request.birth_day,
            request.analysis_year,
            request.analysis_month,
            request.analysis_day,
        )
    if resolved_nominal_age is None:
        return None

    age_table = {int(row["age"]): row for row in rules["annual_age_sites"]}
    active_age = (
        resolved_completed_age
        if request.age_system == "completed_age" and resolved_completed_age is not None
        else resolved_nominal_age
    )
    if active_age < 1:
        active_age = 1
        warnings.append("周岁为 0 时按流年部位表第 1 岁起算。")
    eff_age = ((active_age - 1) % 100) + 1
    cycle_idx = ((active_age - 1) // 100) + 1
    site_entry = age_table[eff_age]
    site_record, missing_gender = _build_annual_site_record(
        site_entry,
        requested_age=active_age,
        effective_age=eff_age,
        cycle_index=cycle_idx,
        policy=request.laterality_policy,
        gender=request.gender,
    )
    if missing_gender:
        unavailable_fields.append("annual_age_site.anatomical_side")
        warnings.append(
            "当前流年部位分左右，且 laterality_policy='male_left_female_right' 下未提供 gender，未猜测左右侧。"
        )
    annual_payload: dict[str, Any] = {
        "age_system": request.age_system,
        "nominal_age": resolved_nominal_age,
        "completed_age": resolved_completed_age,
        "current_site": site_record,
    }
    if cycle_idx > 1:
        annual_payload["wrapped_above_100"] = True
        _cite_rule(
            classical_citations,
            cited_source_ids,
            "annual_age_wrap",
            "百岁复始",
            "若问人生过百岁，颐数朝上保长生，周而复始轮于面",
            list(site_entry["source_ids"]),
        )
    if request.age_window_span > 0:
        window_items: list[dict[str, Any]] = []
        for offset in range(-request.age_window_span, request.age_window_span + 1):
            w_age = active_age + offset
            if w_age < 1:
                continue
            w_eff = ((w_age - 1) % 100) + 1
            w_cycle = ((w_age - 1) // 100) + 1
            w_rec, _ = _build_annual_site_record(
                age_table[w_eff],
                requested_age=w_age,
                effective_age=w_eff,
                cycle_index=w_cycle,
                policy=request.laterality_policy,
                gender=request.gender,
            )
            window_items.append(w_rec)
        annual_payload["age_window"] = window_items

    _cite_rule(
        classical_citations,
        cited_source_ids,
        f"annual_age_{eff_age}",
        f"流年{eff_age}岁·{site_entry['name_zh']}",
        str(site_entry["verse_quote"]),
        list(site_entry["source_ids"]),
    )
    audit_trace["annual_age_resolution"] = {
        "active_age": active_age,
        "effective_age": eff_age,
        "cycle_index": cycle_idx,
        "laterality_policy": request.laterality_policy,
    }
    return annual_payload


def _evaluate_three_divisions(
    request: FaceReadingRequest,
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    audit_trace: dict[str, Any],
) -> dict[str, Any]:
    td = request.three_divisions
    assert td is not None
    basis: ObservationBasis = (
        td.observation_basis
        if td.observation_basis is not None
        else request.observation_basis
    )
    sids = ["s1_shenxiang_quanbian", "s2_mayi_shenxiang"]
    if td.upper is not None and td.middle is not None and td.lower is not None:
        total = td.upper + td.middle + td.lower
        r_up = round(td.upper / total, 4)
        r_mid = round(td.middle / total, 4)
        r_low = round(1.0 - r_up - r_mid, 4)
        max_dev = round(
            max(abs(r_up - 1.0 / 3.0), abs(r_mid - 1.0 / 3.0), abs(r_low - 1.0 / 3.0)),
            4,
        )
        if max_dev <= _BALANCED_MAX_DEV:
            balance = "balanced"
            dominant = "balanced"
        else:
            balance = (
                "mild_imbalance" if max_dev <= _MILD_MAX_DEV else "pronounced_imbalance"
            )
            raw_map = {"upper": r_up, "middle": r_mid, "lower": r_low}
            dominant = f"{max(raw_map, key=lambda k: raw_map[k])}_dominant"
        payload: dict[str, Any] = {
            "ratios": {"upper": r_up, "middle": r_mid, "lower": r_low},
            "max_deviation_from_third": max_dev,
            "balance_grade": balance,
            "dominant_division": dominant,
            "observation_basis": basis,
            "candidate_only": basis == "image_observed",
            "confidence": td.confidence,
            "source_ids": sids,
        }
        audit_trace["three_divisions_thresholds"] = {
            "balanced_max_dev": _BALANCED_MAX_DEV,
            "mild_max_dev": _MILD_MAX_DEV,
        }
    else:
        payload = {
            "ratios": None,
            "max_deviation_from_third": None,
            "balance_grade": (
                "balanced" if td.category == "balanced" else "reported_imbalance"
            ),
            "dominant_division": td.category,
            "observation_basis": basis,
            "candidate_only": basis == "image_observed",
            "confidence": td.confidence,
            "source_ids": sids,
        }
    _cite_rule(
        classical_citations,
        cited_source_ids,
        "three_divisions",
        "三停均等论",
        "三停平等，富贵荣华；上停主初年，中停主中年，下停主晚年",
        sids,
    )
    return payload


def _evaluate_face_shape(
    request: FaceReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
) -> dict[str, Any]:
    fg = request.face_geometry
    assert fg is not None
    basis: ObservationBasis = (
        fg.observation_basis
        if fg.observation_basis is not None
        else request.observation_basis
    )
    ratios: dict[str, float] | None = None
    secondary_element: str | None = None
    if (
        fg.forehead_width is not None
        and fg.cheekbone_width is not None
        and fg.jaw_width is not None
        and fg.face_length is not None
    ):
        primary_el, secondary_element, ratios = _classify_face_element(
            fg.forehead_width,
            fg.cheekbone_width,
            fg.jaw_width,
            fg.face_length,
            fg.bony_prominence,
            fg.flesh_fullness,
        )
        classification_method = "geometric_ratios"
    elif fg.five_element_type is not None:
        primary_el = fg.five_element_type
        classification_method = "explicit_five_element"
    else:
        ten_info = rules["ten_character_shapes"][str(fg.ten_character_type)]
        primary_el = str(ten_info["mapped_element"])
        classification_method = "mapped_from_ten_character"

    shape_info = rules["five_element_face_shapes"][primary_el]
    shape_payload: dict[str, Any] = {
        "primary_element": primary_el,
        "primary_name_zh": str(shape_info["name_zh"]),
        "secondary_element": secondary_element,
        "classification_method": classification_method,
        "ratios": ratios,
        "geometry_rule_zh": str(shape_info["geometry_rule_zh"]),
        "favorable_pair_zh": str(shape_info["favorable_pair_zh"]),
        "caution_pair_zh": str(shape_info["caution_pair_zh"]),
        "observation_basis": basis,
        "candidate_only": basis == "image_observed",
        "confidence": fg.confidence,
        "source_ids": list(shape_info["source_ids"]),
    }
    if fg.ten_character_type is not None:
        ten_entry = rules["ten_character_shapes"][fg.ten_character_type]
        shape_payload["ten_character_type"] = {
            "id": str(ten_entry["id"]),
            "char_zh": str(ten_entry["char_zh"]),
            "mapped_element": str(ten_entry["mapped_element"]),
            "geometric_profile_zh": str(ten_entry["geometric_profile_zh"]),
        }
    if request.subject_element is not None:
        rel = five_element_relation(request.subject_element, primary_el)
        shape_payload["subject_element_relation"] = {
            "subject_element": request.subject_element,
            "subject_element_zh": ELEMENT_ZH[request.subject_element],
            "face_element": primary_el,
            "face_element_zh": ELEMENT_ZH[primary_el],
            "relation": rel,
            "relation_zh": RELATION_ZH[rel],
        }
    _cite_rule(
        classical_citations,
        cited_source_ids,
        f"face_shape_{primary_el}",
        f"五形格局·{shape_info['name_zh']}",
        str(shape_info["verse_quote"]),
        list(shape_info["source_ids"]),
    )
    return shape_payload


def _evaluate_structural_group(
    observations: Mapping[Any, Any],
    definitions: Mapping[str, Any],
    *,
    flag_key: str,
    cited_source_ids: set[str],
) -> tuple[list[dict[str, Any]], int]:
    items: list[dict[str, Any]] = []
    fav_count = 0
    for item_id, status in observations.items():
        meta = definitions[item_id]
        is_fav = status in _FAVORABLE_STATUSES
        if is_fav:
            fav_count += 1
        items.append(
            {
                "id": item_id,
                "name_zh": str(meta["name_zh"]),
                "status": status,
                flag_key: is_fav,
                "role_zh": str(meta["role_zh"]),
                "source_ids": list(meta["source_ids"]),
            }
        )
        cited_source_ids.update(meta["source_ids"])
    return items, fav_count


def _evaluate_palace_list(
    request: FaceReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    assert request.palaces is not None
    palace_catalog: dict[str, Any] = dict(rules["twelve_palaces"])
    palace_catalog["xiang_mao"] = rules["twelfth_palace_variants"]["appearance_palace"]
    evaluated_palaces: list[dict[str, Any]] = []
    for obs in request.palaces:
        p_basis: ObservationBasis = (
            obs.observation_basis
            if obs.observation_basis is not None
            else request.observation_basis
        )
        meta = palace_catalog[obs.palace_id]
        is_fav = obs.status in _FAVORABLE_STATUSES
        if obs.palace_id in {"fu_mu", "xiang_mao"}:
            mismatch = (
                request.twelfth_palace_school == "parent_palace"
                and obs.palace_id == "xiang_mao"
            ) or (
                request.twelfth_palace_school == "appearance_palace"
                and obs.palace_id == "fu_mu"
            )
            conflicts.append(
                {
                    "code": (
                        "twelfth_palace_school_mismatch"
                        if mismatch
                        else "twelfth_palace_school_divergence"
                    ),
                    "school": request.twelfth_palace_school,
                    "observed_palace_id": obs.palace_id,
                    "message": (
                        "观测宫位与所选 twelfth_palace_school 口径不一致（《神相全编》作父母宫，《麻衣神相》部分刻本作相貌宫）。"
                        if mismatch
                        else "第十二宫存在古本流派分歧：父母宫（《神相全编》）与相貌宫（《麻衣神相》）。"
                    ),
                }
            )
        evaluated_palaces.append(
            {
                "palace_id": obs.palace_id,
                "name_zh": str(meta["name_zh"]),
                "status": obs.status,
                "assessment": "favorable" if is_fav else "caution",
                "criteria_zh": str(
                    meta["favorable_criteria_zh"]
                    if is_fav
                    else meta["unfavorable_criteria_zh"]
                ),
                "observation_basis": p_basis,
                "candidate_only": p_basis == "image_observed",
                "confidence": obs.confidence,
                "source_ids": list(meta["source_ids"]),
            }
        )
        cited_source_ids.update(meta["source_ids"])
    _cite_rule(
        classical_citations,
        cited_source_ids,
        "twelve_palaces",
        "面相十二宫",
        "命宫印堂、财帛鼻准、兄弟眉毛、田宅眼睑、父母日月角（或总论相貌宫）",
        ["s1_shenxiang_quanbian", "s2_mayi_shenxiang"],
    )
    return evaluated_palaces


def _evaluate_palaces_and_structures(
    request: FaceReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
) -> dict[str, Any]:
    twelfth_meta = rules["twelfth_palace_variants"][request.twelfth_palace_school]
    structures: dict[str, Any] = {
        "twelfth_palace_school": request.twelfth_palace_school,
        "twelfth_palace_definition": {
            "id": str(twelfth_meta["id"]),
            "name_zh": str(twelfth_meta["name_zh"]),
            "school_note_zh": str(twelfth_meta["school_note_zh"]),
            "source_ids": list(twelfth_meta["source_ids"]),
        },
    }
    if request.palaces is not None:
        structures["palaces"] = _evaluate_palace_list(
            request,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            conflicts=conflicts,
        )

    if request.five_mountains is not None:
        m_items, fav_count = _evaluate_structural_group(
            request.five_mountains,
            rules["five_mountains"],
            flag_key="favorable",
            cited_source_ids=cited_source_ids,
        )
        central_ok = request.five_mountains.get("central_nose") in _FAVORABLE_STATUSES
        alignment = (
            "complete_facing"
            if len(m_items) == 5 and fav_count == 5
            else (
                "partially_facing"
                if central_ok and fav_count >= 3
                else "unbalanced_or_incomplete"
            )
        )
        structures["five_mountains"] = {
            "alignment": alignment,
            "favorable_count": fav_count,
            "observed_count": len(m_items),
            "items": m_items,
        }
        _cite_rule(
            classical_citations,
            cited_source_ids,
            "five_mountains",
            "五岳朝拱",
            "五岳俱朝，中岳独尊，四岳相衬",
            ["s1_shenxiang_quanbian"],
        )

    if request.four_rivers is not None:
        r_items, r_fav = _evaluate_structural_group(
            request.four_rivers,
            rules["four_rivers"],
            flag_key="favorable",
            cited_source_ids=cited_source_ids,
        )
        structures["four_rivers"] = {
            "clarity": (
                "clear_flowing"
                if len(r_items) == 4 and r_fav == 4
                else "partial_or_caution"
            ),
            "favorable_count": r_fav,
            "observed_count": len(r_items),
            "items": r_items,
        }
        _cite_rule(
            classical_citations,
            cited_source_ids,
            "four_rivers",
            "四渎流通",
            "耳为江、目为河、口为淮、鼻为济，渎欲清深",
            ["s1_shenxiang_quanbian"],
        )

    if request.five_officials is not None:
        o_items, well_formed = _evaluate_structural_group(
            request.five_officials,
            rules["five_officials"],
            flag_key="well_formed",
            cited_source_ids=cited_source_ids,
        )
        structures["five_officials"] = {
            "well_formed_count": well_formed,
            "observed_count": len(o_items),
            "items": o_items,
        }
        _cite_rule(
            classical_citations,
            cited_source_ids,
            "five_officials",
            "五官总论",
            "耳采听、眉保寿、眼监察、鼻审辨、口出纳",
            ["s1_shenxiang_quanbian"],
        )

    return structures


def _evaluate_complexion_timing(
    request: FaceReadingRequest,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    warnings: list[str],
    unavailable_fields: list[str],
) -> dict[str, Any]:
    cx = request.complexion
    assert cx is not None
    c_basis: ObservationBasis = (
        cx.observation_basis
        if cx.observation_basis is not None
        else request.observation_basis
    )
    cx_rules = rules["complexion_rules"]
    season_code: str | None = cx.season
    season_meta: dict[str, Any] = {"method": "explicit"}
    if season_code is None and (
        request.analysis_year is not None
        and request.analysis_month is not None
        and request.analysis_day is not None
    ):
        season_code, season_meta = _resolve_solar_term_season(
            date(request.analysis_year, request.analysis_month, request.analysis_day)
        )
    color_info = cx_rules["color_elements"][cx.color]
    color_el = str(color_info["element"])
    iq = request.image_quality
    imaging_unreliable = c_basis == "image_observed" and (
        iq is None
        or iq.beauty_filter_detected is True
        or iq.lighting_calibrated is not True
    )
    cx_payload: dict[str, Any] = {
        "color": cx.color,
        "color_name_zh": str(color_info["name_zh"]),
        "color_element": color_el,
        "luster": cx.luster,
        "target_palace": cx.target_palace,
        "observation_basis": c_basis,
        "candidate_only": c_basis == "image_observed",
        "reliability": (
            "unreliable_due_to_imaging" if imaging_unreliable else "rule_ready"
        ),
        "season_resolution": season_meta,
        "confidence": cx.confidence,
        "source_ids": list(cx_rules["source_ids"]),
    }
    if imaging_unreliable:
        unavailable_fields.append("complexion_timing.verified_diagnosis")
        warnings.append(
            "气色观测来自未校色或存在美颜滤镜风险的图像，仅作候选提示，不作为可靠气色定断。"
        )
    if season_code is not None:
        season_info = cx_rules["season_elements"][season_code]
        season_el = str(season_info["element"])
        state_code = seasonal_element_state(color_el, season_el)
        cx_payload["season"] = season_code
        cx_payload["season_name_zh"] = str(season_info["name_zh"])
        cx_payload["seasonal_element"] = season_el
        cx_payload["classical_season_color_zh"] = str(season_info["classical_color_zh"])
        cx_payload["five_element_state"] = state_code
        cx_payload["state_note_zh"] = str(
            cx_rules["seasonal_state_notes_zh"][state_code]
        )
        if cx.luster == "dull_dark":
            cx_payload["luster_assessment"] = "weakened_or_caution"
        elif cx.luster == "luminous" and state_code in {
            "wang_prosperous",
            "xiang_supported",
        }:
            cx_payload["luster_assessment"] = "auspicious_bright"
        else:
            cx_payload["luster_assessment"] = "neutral_or_mixed"
    else:
        unavailable_fields.append("complexion_timing.season")
        warnings.append(
            "未提供 complexion.season 或完整 analysis_year/month/day，无法判定四时五行旺相休囚死。"
        )
    _cite_rule(
        classical_citations,
        cited_source_ids,
        "complexion_seasons",
        "四时气色旺相",
        str(cx_rules["verse_quote"]),
        list(cx_rules["source_ids"]),
    )
    return cx_payload


def evaluate_face_reading(request: FaceReadingRequest) -> dict[str, Any]:
    """Evaluate classical physiognomy rules deterministically from structured inputs."""
    rules = load_face_rules()
    source_registry: dict[str, Any] = rules["sources"]
    cited_source_ids: set[str] = set()
    classical_citations: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    warnings: list[str] = []
    unavailable_fields: list[str] = []
    computed_sections: list[str] = []
    audit_trace: dict[str, Any] = {}

    result: dict[str, Any] = {
        "analysis_type": "面相确定性规则计算",
        "ruleset": {
            "id": str(rules["ruleset_id"]),
            "bundle_version": str(rules["bundle_version"]),
        },
        "school_policies": {
            "laterality_policy": request.laterality_policy,
            "twelfth_palace_school": request.twelfth_palace_school,
            "age_system": request.age_system,
            "default_observation_basis": request.observation_basis,
        },
    }

    annual_payload = _evaluate_annual_age_site(
        request,
        rules,
        cited_source_ids=cited_source_ids,
        classical_citations=classical_citations,
        warnings=warnings,
        unavailable_fields=unavailable_fields,
        audit_trace=audit_trace,
    )
    if annual_payload is not None:
        result["annual_age_site"] = annual_payload
        computed_sections.append("annual_age_site")

    if request.three_divisions is not None:
        result["three_divisions"] = _evaluate_three_divisions(
            request,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            audit_trace=audit_trace,
        )
        computed_sections.append("three_divisions")

    if request.face_geometry is not None:
        result["face_shape"] = _evaluate_face_shape(
            request,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
        )
        computed_sections.append("face_shape")

    if any(
        x is not None
        for x in (
            request.palaces,
            request.five_mountains,
            request.four_rivers,
            request.five_officials,
        )
    ):
        result["palaces_and_structures"] = _evaluate_palaces_and_structures(
            request,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            conflicts=conflicts,
        )
        computed_sections.append("palaces_and_structures")

    if request.complexion is not None:
        result["complexion_timing"] = _evaluate_complexion_timing(
            request,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            warnings=warnings,
            unavailable_fields=unavailable_fields,
        )
        computed_sections.append("complexion_timing")

    if request.include_reference_tables:
        cited_source_ids.update(
            ["s1_shenxiang_quanbian", "s2_mayi_shenxiang", "s3_liuzhuang_xiangfa"]
        )

    result["reference_tables"] = {
        "thirteen_axis_sites": rules["thirteen_axis_sites"],
        "twelve_palaces": rules["twelve_palaces"],
        "twelfth_palace_variants": rules["twelfth_palace_variants"],
        "five_mountains": rules["five_mountains"],
        "four_rivers": rules["four_rivers"],
        "five_officials": rules["five_officials"],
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
