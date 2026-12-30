"""Deterministic classical physiognomy (面相) rule evaluation engine."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from typing import Any

from fatebridge.core.almanac import get_solar_terms_for_year
from fatebridge.core.xiangxue.data import (
    ELEMENT_ZH,
    RELATION_ZH,
    finalize_reading,
    five_element_relation,
    load_face_rules,
    seasonal_element_state,
)
from fatebridge.core.xiangxue.models import (
    FaceReadingRequest,
    FeatureStatus,
    ObservationBasis,
)

ENGINE_ID = "fatebridge-xiangxue-face-v1"
_BALANCED_MAX_DEV = Fraction("0.035")
_MILD_MAX_DEV = Fraction("0.07")
_LATE_SEASON_EARTH_DAYS = 18
_FAVORABLE_STATUSES = frozenset({"full_bright", "balanced"})


@dataclass
class _Observations:
    request: FaceReadingRequest
    palaces: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    unavailable_fields: list[str] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)

    def palace_available(self, palace_id: str, path: str) -> bool:
        if palace_id in self.palaces:
            return True
        self.conflicts.append(
            {
                "code": "twelfth_palace_school_mismatch",
                "school": self.request.twelfth_palace_school,
                "observed_palace_id": palace_id,
                "path": path,
                "message": "所报宫位不在当前十二宫口径内，保留观测，未按该口径判读。",
            }
        )
        if path not in self.unavailable_fields:
            self.unavailable_fields.append(path)
        return False

    def metadata(
        self,
        assessment_field: str,
        basis: ObservationBasis | None = None,
        confidence: float | None = None,
        *,
        require_calibration: bool = False,
    ) -> dict[str, Any]:
        basis = basis or self.request.observation_basis
        quality = self.request.image_quality
        unreliable_image = basis == "image_observed" and (
            (quality is not None and quality.poor_imaging)
            or (
                require_calibration
                and (quality is None or quality.lighting_calibrated is not True)
            )
        )
        reliability = "rule_ready"
        if unreliable_image:
            reliability = "unreliable_due_to_imaging"
            self.warnings.append(
                f"{assessment_field} 所依据的图像未满足质量要求，保留观测，暂不判读。"
            )
        elif confidence == 0:
            reliability = "zero_confidence"
            self.warnings.append(f"{assessment_field} 的观测置信度为零，暂不判读。")
        if reliability != "rule_ready":
            self.unavailable_fields.append(assessment_field)
        return {
            "observation_basis": basis,
            "confidence": confidence,
            "candidate_only": basis == "image_observed" or reliability != "rule_ready",
            "reliability": reliability,
        }


def _resolve_completed_age(
    birth_year: int,
    birth_month: int | None,
    birth_day: int | None,
    analysis_year: int,
    analysis_month: int | None,
    analysis_day: int | None,
) -> int | None:
    if (
        birth_month is None
        or birth_day is None
        or analysis_month is None
        or analysis_day is None
    ):
        return None
    age = analysis_year - birth_year
    if (analysis_month, analysis_day) < (birth_month, birth_day):
        age -= 1
    return max(0, age)


def _resolve_anatomical_side(
    side_rule: str,
    policy: str,
    gender: str | None,
) -> str | None:
    if side_rule == "center":
        return "center"
    if policy == "male_left_female_right" and gender is None:
        return None
    left_first = (
        gender == "male"
        if policy == "male_left_female_right"
        else policy == "left_first"
    )
    return "left" if left_first == (side_rule == "primary_side") else "right"


def _resolve_solar_term_season(target: date) -> tuple[str, dict[str, Any]]:
    """Use solar-term calendar dates and the 18 days preceding each season."""
    seasons = {"立春": "spring", "立夏": "summer", "立秋": "autumn", "立冬": "winter"}
    first_year = target.year - 1 if target.month <= 2 else target.year
    starts = sorted(
        (term.moment.date(), seasons[term.name])
        for year in (first_year, first_year + 1)
        for term in get_solar_terms_for_year(year)
        if term.name in seasons
    )
    start_date, season = max(pair for pair in starts if pair[0] <= target)
    next_date, next_season = min(pair for pair in starts if pair[0] > target)
    meta: dict[str, Any] = {
        "method": "solar_term_date",
        "target_date": target.isoformat(),
        "season_start_date": start_date.isoformat(),
        "next_season_term_date": next_date.isoformat(),
    }
    days_to_next = (next_date - target).days
    if days_to_next <= _LATE_SEASON_EARTH_DAYS:
        meta.update(
            next_season=next_season,
            days_until_next_season=days_to_next,
            late_season_earth_window_days=_LATE_SEASON_EARTH_DAYS,
        )
        return "late_season_earth", meta
    return season, meta


def _score_face_geometry(
    forehead_width: float,
    cheekbone_width: float,
    jaw_width: float,
    face_length: float,
    bony_prominence: str | None,
    flesh_fullness: str | None,
) -> tuple[dict[str, float], dict[str, float]]:
    unit = Fraction(str(cheekbone_width)) / 100
    forehead_pct = Fraction(str(forehead_width)) / unit
    jaw_pct = Fraction(str(jaw_width)) / unit
    length_pct = Fraction(str(face_length)) / unit

    scores: dict[str, float] = {
        "metal": 0.0,
        "wood": 0.0,
        "water": 0.0,
        "fire": 0.0,
        "earth": 0.0,
    }
    if 118 <= length_pct <= 138 and abs(forehead_pct - jaw_pct) <= 12 and jaw_pct >= 80:
        scores["metal"] += 2.0
    if length_pct >= 140:
        scores["wood"] += 2.0
    elif length_pct >= 132:
        scores["wood"] += 1.0
    if length_pct <= 118:
        scores["water"] += 1.8
    if forehead_pct <= 90 and jaw_pct <= 82:
        scores["fire"] += 2.0
    elif jaw_pct <= 78:
        scores["fire"] += 1.5
    if 108 <= length_pct <= 130 and jaw_pct >= 88:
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

    ratios = {
        "forehead_to_cheek": float(forehead_pct / 100),
        "jaw_to_cheek": float(jaw_pct / 100),
        "length_to_width": float(length_pct / 100),
    }
    return {key: round(score, 1) for key, score in scores.items()}, ratios


def _build_annual_site_record(
    age_table: dict[int, Any],
    requested_age: int,
    observations: _Observations,
    path: str,
) -> dict[str, Any]:
    request = observations.request
    cycle, offset = divmod(requested_age - 1, 100)
    entry = age_table[offset + 1]
    anatomical_side = _resolve_anatomical_side(
        str(entry["side_rule"]), request.laterality_policy, request.gender
    )
    if anatomical_side is None:
        observations.unavailable_fields.append(f"{path}.anatomical_side")
    site_id = str(entry["site_id"])
    name = str(entry["name_zh"])
    palace_id = entry["palace_id"]
    if palace_id not in observations.palaces:
        observations.unavailable_fields.append(f"{path}.palace_id")
        palace_id = None
    if site_id.endswith(("_left", "_right")):
        base, _, suffix = site_id.rpartition("_")
        old = "左" if suffix == "left" else "右"
        if anatomical_side is None:
            site_id = base
            name = name.removesuffix(f"（{old}）").removeprefix(old)
        else:
            site_id = f"{base}_{anatomical_side}"
            name = name.replace(old, "左" if anatomical_side == "left" else "右")
    return {
        "age": requested_age,
        "effective_age": offset + 1,
        "cycle_index": cycle + 1,
        "site_id": site_id,
        "name_zh": name,
        "source_site_id": entry["site_id"],
        "source_name_zh": entry["name_zh"],
        "side_rule": str(entry["side_rule"]),
        "anatomical_side": anatomical_side,
        "division": str(entry["division"]),
        "palace_id": palace_id,
        "source_palace_id": entry["palace_id"],
        "axis_index": entry["axis_index"],
        "verse_quote": str(entry["verse_quote"]),
        "source_ids": list(entry["source_ids"]),
    }


def _cite_rule(
    citations: list[dict[str, Any]],
    cited_source_ids: set[str],
    rule_id: str,
    label_zh: str,
    provenance: dict[str, Any],
    *,
    quote: str | None = None,
    convention: str | None = None,
) -> None:
    sids = provenance["source_ids"]
    cited_source_ids.update(sids)
    item: dict[str, Any] = {
        "rule_id": rule_id,
        "label_zh": label_zh,
        "locator_zh": provenance["locator_zh"],
        "evidence_type": provenance["evidence_type"],
        "source_ids": list(sids),
    }
    if quote is not None:
        item["verse_quote"] = quote
        item["source_ids"] = list(provenance.get("quotation_source_ids", sids))
        item["note_zh"] = provenance["note_zh"]
    elif convention is not None:
        item["evidence_type"] = "project_convention"
        item["summary_zh"] = convention
    else:
        item["summary_zh"] = provenance["note_zh"]
    citations.append(item)


def _evaluate_annual_age_site(
    observations: _Observations,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    audit_trace: dict[str, Any],
) -> dict[str, Any] | None:
    request = observations.request
    warnings = observations.warnings
    unavailable_fields = observations.unavailable_fields
    resolved_nominal_age = request.resolved_nominal_age
    resolved_completed_age: int | None = None
    if request.birth_year is not None and request.analysis_year is not None:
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
        if request.age_system == "completed_age"
        else resolved_nominal_age
    )
    assert active_age is not None
    if active_age < 1:
        active_age = 1
        warnings.append("周岁为 0 时按流年部位表第 1 岁起算。")
    site_record = _build_annual_site_record(
        age_table, active_age, observations, "annual_age_site.current_site"
    )
    eff_age = site_record["effective_age"]
    cycle_idx = site_record["cycle_index"]
    age_provenance = rules["rule_provenance"]["annual_age_sites"]
    calendar = "农历" if request.nominal_age_basis == "lunar_new_year" else "公历"
    annual_payload: dict[str, Any] = {
        "age_system": request.age_system,
        "nominal_age_basis": request.nominal_age_basis,
        "nominal_age": resolved_nominal_age,
        "completed_age": resolved_completed_age,
        "evidence_type": "project_convention",
        "method_zh": f"虚岁按{calendar}年份差加一，周岁按完整公历生日计算。周岁零岁查第一岁，百岁后循环查表。左右均以本人为准，底表名称另存。",
        "current_site": site_record,
    }
    if cycle_idx > 1:
        annual_payload["wrapped_above_100"] = True
        _cite_rule(
            classical_citations,
            cited_source_ids,
            "annual_age_wrap",
            "百岁复始",
            age_provenance,
            convention="项目按一百岁为一个周期，以一百零一岁对应第一岁。",
        )
    if request.age_window_span > 0:
        window_items: list[dict[str, Any]] = []
        for offset in range(-request.age_window_span, request.age_window_span + 1):
            w_age = active_age + offset
            if w_age < 1:
                continue
            w_rec = _build_annual_site_record(
                age_table,
                w_age,
                observations,
                f"annual_age_site.age_window[{len(window_items)}]",
            )
            window_items.append(w_rec)
        annual_payload["age_window"] = window_items
    if any(path.endswith(".anatomical_side") for path in unavailable_fields):
        warnings.append("流年部位涉及左右，未提供 gender，按当前口径无法确定本人侧别。")
    if any(path.endswith(".palace_id") for path in unavailable_fields):
        warnings.append(
            "流年底表含当前十二宫未收录的宫位，仅保留底表关联，未替换为其他宫位。"
        )

    _cite_rule(
        classical_citations,
        cited_source_ids,
        f"annual_age_{eff_age}",
        f"流年{eff_age}岁·{site_record['name_zh']}",
        age_provenance,
        quote=site_record["verse_quote"],
    )
    audit_trace["annual_age_resolution"] = {
        "active_age": active_age,
        "effective_age": eff_age,
        "cycle_index": cycle_idx,
        "laterality_policy": request.laterality_policy,
    }
    return annual_payload


def _division_ratios(lengths: dict[str, float]) -> tuple[dict[str, float], Fraction]:
    exact = {key: Fraction(str(value)) for key, value in lengths.items()}
    total = sum(exact.values())
    ratios = {key: value / total for key, value in exact.items()}
    equal_share = Fraction(1, len(lengths))
    maximum = max(abs(value - equal_share) for value in ratios.values())
    return {key: float(value) for key, value in ratios.items()}, maximum


def _evaluate_three_divisions(
    observations: _Observations,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
    audit_trace: dict[str, Any],
) -> dict[str, Any]:
    td = observations.request.three_divisions
    assert td is not None
    provenance = rules["rule_provenance"]["three_divisions"]
    _cite_rule(
        classical_citations,
        cited_source_ids,
        "three_divisions",
        "三停均等论",
        provenance,
    )
    payload = observations.metadata(
        "three_divisions.balance_grade", td.observation_basis, td.confidence
    )
    payload.update(
        reported_category=td.category,
        source_ids=list(provenance["source_ids"]),
        ratios=None,
        max_deviation_from_third=None,
        dominant_division=None,
        balance_grade=None,
    )
    ready = payload["reliability"] == "rule_ready"
    if td.upper is not None and td.middle is not None and td.lower is not None:
        lengths = {"upper": td.upper, "middle": td.middle, "lower": td.lower}
        payload["ratios"], max_dev = _division_ratios(lengths)
        payload["max_deviation_from_third"] = float(max_dev)
        payload["evidence_type"] = "project_convention"
        payload["thresholds"] = {
            "balanced_max_dev": float(_BALANCED_MAX_DEV),
            "mild_max_dev": float(_MILD_MAX_DEV),
        }
        audit_trace["three_divisions_thresholds"] = payload["thresholds"]
        if not ready:
            return payload
        if max_dev <= _BALANCED_MAX_DEV:
            payload.update(balance_grade="balanced", dominant_division="balanced")
        else:
            payload["balance_grade"] = (
                "mild_imbalance" if max_dev <= _MILD_MAX_DEV else "pronounced_imbalance"
            )
            maximum = max(lengths.values())
            leaders = [key for key, value in lengths.items() if value == maximum]
            if len(leaders) == 1:
                payload["dominant_division"] = f"{leaders[0]}_dominant"
            else:
                payload["dominant_candidates"] = leaders
                observations.unavailable_fields.append(
                    "three_divisions.dominant_division"
                )
                observations.warnings.append(
                    "三停中有两段并列最长，未指定唯一偏长部位。"
                )
        if (
            td.category is not None
            and td.category != payload["dominant_division"]
            and td.category.removesuffix("_dominant")
            not in payload.get("dominant_candidates", ())
        ):
            observations.conflicts.append(
                {
                    "code": "three_divisions_category_mismatch",
                    "message": "所报三停类别与长度计算结果不符，保留所报类别并单列长度计算结果。",
                }
            )
    elif ready:
        payload["balance_grade"] = (
            "balanced" if td.category == "balanced" else "reported_imbalance"
        )
        payload["dominant_division"] = td.category
    return payload


def _evaluate_face_shape(
    observations: _Observations,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
) -> dict[str, Any]:
    request = observations.request
    fg = request.face_geometry
    assert fg is not None
    shape_payload = observations.metadata(
        "face_shape.primary_element", fg.observation_basis, fg.confidence
    )
    shape_payload.update(
        primary_element=None,
        primary_name_zh=None,
        secondary_element=None,
        reported_five_element_type=fg.five_element_type,
        ratios=None,
        source_ids=[],
    )
    ready = shape_payload["reliability"] == "rule_ready"
    mapped: str | None = None
    if fg.ten_character_type is not None:
        ten_entry = rules["ten_character_shapes"][fg.ten_character_type]
        shape_payload["ten_character_type"] = {
            "id": ten_entry["id"],
            "char_zh": ten_entry["char_zh"],
        }
        if ready:
            mapped = str(ten_entry["mapped_element"])
            shape_payload["ten_character_type"] = {
                **ten_entry,
                "evidence_type": "project_convention",
            }
    reported = {tag for tag in (fg.five_element_type, mapped) if tag is not None}
    primary_el: str | None = fg.five_element_type or mapped
    leaders: list[str] = []
    width_mismatch = False
    shape_payload["classification_method"] = (
        "explicit_five_element"
        if fg.five_element_type is not None
        else "mapped_from_ten_character"
    )
    if (
        fg.forehead_width is not None
        and fg.cheekbone_width is not None
        and fg.jaw_width is not None
        and fg.face_length is not None
    ):
        scores, ratios = _score_face_geometry(
            fg.forehead_width,
            fg.cheekbone_width,
            fg.jaw_width,
            fg.face_length,
            fg.bony_prominence,
            fg.flesh_fullness,
        )
        shape_payload.update(
            classification_method="geometric_ratios",
            ratios=ratios,
            evidence_type="project_convention",
        )
        if not ready:
            return shape_payload
        if fg.ten_character_type is not None:
            width_mismatch = {
                "jia": fg.forehead_width <= fg.jaw_width,
                "you": fg.jaw_width <= fg.forehead_width,
                "shen": fg.cheekbone_width <= max(fg.forehead_width, fg.jaw_width),
                "feng": fg.jaw_width <= fg.cheekbone_width,
            }.get(fg.ten_character_type, False)
        shape_payload["scores"] = scores
        levels = sorted({s for s in scores.values() if s > 0}, reverse=True)
        leaders = [key for key, s in scores.items() if levels and s == levels[0]]
        shape_payload["primary_candidates"] = leaders
        primary_el = leaders[0] if len(leaders) == 1 else None
        if primary_el is None:
            observations.warnings.append(
                "五形几何评分最高分并列，未指定主形。"
                if leaders
                else "五形评分均为零，无法据此定形。"
            )
        elif len(levels) > 1:
            seconds = [key for key, s in scores.items() if s == levels[1]]
            shape_payload["secondary_candidates"] = seconds
            if len(seconds) == 1:
                shape_payload["secondary_element"] = seconds[0]
            else:
                observations.unavailable_fields.append("face_shape.secondary_element")
                observations.warnings.append("五形几何评分次高分并列，未指定辅形。")
    if not ready:
        return shape_payload
    if width_mismatch:
        observations.conflicts.append(
            {
                "code": "ten_character_geometry_mismatch",
                "ten_character_type": fg.ten_character_type,
                "message": "所报十字面形的宽窄关系与输入尺寸不符，保留所报面形和几何评分，暂不定形。",
            }
        )
    element_mismatch = len(reported) > 1 or bool(
        leaders and reported.difference(leaders)
    )
    if element_mismatch:
        observations.conflicts.append(
            {
                "code": "face_shape_mismatch",
                "message": "所报五形、十字面形映射或几何评分之间存在分歧，保留各项依据，暂不定形。",
            }
        )
    if width_mismatch or element_mismatch:
        primary_el = None
        shape_payload["secondary_element"] = None
    if primary_el is None:
        observations.unavailable_fields.append("face_shape.primary_element")
        shape_payload["candidate_only"] = True
        return shape_payload

    shape_info = rules["five_element_face_shapes"][primary_el]
    shape_payload.update(
        primary_element=primary_el,
        primary_name_zh=shape_info["name_zh"],
        geometry_rule_zh=shape_info["geometry_rule_zh"],
        favorable_pair_zh=shape_info["favorable_pair_zh"],
        caution_pair_zh=shape_info["caution_pair_zh"],
        source_ids=list(shape_info["source_ids"]),
    )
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
        rules["rule_provenance"]["five_element_face_shapes"],
        quote=shape_info["verse_quote"],
    )
    return shape_payload


def _evaluate_structural_group(
    observations: _Observations,
    key: str,
    statuses: Mapping[Any, FeatureStatus],
    definitions: Mapping[str, Any],
    *,
    cited_source_ids: set[str],
) -> dict[str, Any]:
    flag = "well_formed" if key == "five_officials" else "favorable"
    path = f"palaces_and_structures.{key}"
    group = observations.metadata(f"{path}.{flag}_count")
    ready = group["reliability"] == "rule_ready"
    items: list[dict[str, Any]] = []
    for item_id, status in statuses.items():
        meta = definitions[item_id]
        items.append(
            {
                "id": item_id,
                "name_zh": meta["name_zh"],
                "status": status,
                flag: status in _FAVORABLE_STATUSES if ready else None,
                "role_zh": meta["role_zh"],
                "source_ids": list(meta["source_ids"]),
            }
        )
        cited_source_ids.update(meta["source_ids"])
    group.update(
        items=items, observed_count=len(items), evidence_type="project_convention"
    )
    if not ready:
        return group
    count = sum(item[flag] for item in items)
    group[f"{flag}_count"] = count
    if key == "five_officials":
        return group
    if len(items) < len(definitions):
        field_name = "alignment" if key == "five_mountains" else "clarity"
        observations.unavailable_fields.append(f"{path}.{field_name}")
        observations.warnings.append(
            f"{key} 仅记录 {len(items)}/{len(definitions)} 处，未综合判级。"
        )
    elif key == "four_rivers":
        group["clarity"] = "clear_flowing" if count == 4 else "partial_or_caution"
    elif count == 5:
        group["alignment"] = "complete_facing"
    elif statuses["central_nose"] in _FAVORABLE_STATUSES and count >= 3:
        group["alignment"] = "partially_facing"
    else:
        group["alignment"] = "unbalanced_or_incomplete"
    return group


def _evaluate_palace_list(
    observations: _Observations,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
) -> list[dict[str, Any]]:
    request = observations.request
    assert request.palaces is not None
    variants = {meta["id"]: meta for meta in rules["twelfth_palace_variants"].values()}
    evaluated_palaces: list[dict[str, Any]] = []
    for index, obs in enumerate(request.palaces):
        path = f"palaces_and_structures.palaces[{index}].assessment"
        item = observations.metadata(path, obs.observation_basis, obs.confidence)
        meta = observations.palaces.get(obs.palace_id) or variants[obs.palace_id]
        item.update(
            palace_id=obs.palace_id,
            name_zh=meta["name_zh"],
            status=obs.status,
            source_ids=list(meta["source_ids"]),
        )
        if (
            observations.palace_available(obs.palace_id, path)
            and item["reliability"] == "rule_ready"
        ):
            is_fav = obs.status in _FAVORABLE_STATUSES
            item["assessment"] = "favorable" if is_fav else "caution"
            item["criteria_zh"] = meta[
                "favorable_criteria_zh" if is_fav else "unfavorable_criteria_zh"
            ]
        evaluated_palaces.append(item)
        cited_source_ids.update(meta["source_ids"])
    return evaluated_palaces


def _evaluate_palaces_and_structures(
    observations: _Observations,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
) -> dict[str, Any]:
    request = observations.request
    twelfth_meta = rules["twelfth_palace_variants"][request.twelfth_palace_school]
    cited_source_ids.update(twelfth_meta["source_ids"])
    structures: dict[str, Any] = {
        "twelfth_palace_school": request.twelfth_palace_school,
        "twelfth_palace_definition": {
            "id": twelfth_meta["id"],
            "name_zh": twelfth_meta["name_zh"],
            "evidence_type": twelfth_meta["evidence_type"],
            "school_note_zh": twelfth_meta["school_note_zh"],
            "source_ids": list(twelfth_meta["source_ids"]),
        },
    }
    if request.palaces is not None:
        structures["palaces"] = _evaluate_palace_list(
            observations,
            rules,
            cited_source_ids=cited_source_ids,
        )
        _cite_rule(
            classical_citations,
            cited_source_ids,
            "twelve_palaces",
            "面相十二宫",
            rules["rule_provenance"]["twelfth_palace_variants"],
        )

    for key, statuses, label in (
        ("five_mountains", request.five_mountains, "五岳朝拱"),
        ("four_rivers", request.four_rivers, "四渎流通"),
        ("five_officials", request.five_officials, "五官总论"),
    ):
        if statuses is None:
            continue
        structures[key] = _evaluate_structural_group(
            observations,
            key,
            statuses,
            rules[key],
            cited_source_ids=cited_source_ids,
        )
        _cite_rule(
            classical_citations,
            cited_source_ids,
            key,
            label,
            rules["rule_provenance"][key],
        )
    return structures


def _evaluate_complexion_timing(
    observations: _Observations,
    rules: dict[str, Any],
    *,
    cited_source_ids: set[str],
    classical_citations: list[dict[str, Any]],
) -> dict[str, Any]:
    request = observations.request
    cx = request.complexion
    assert cx is not None
    cx_rules = rules["complexion_rules"]
    color_info = cx_rules["color_elements"][cx.color]
    color_el = str(color_info["element"])
    cx_payload: dict[str, Any] = {
        **observations.metadata(
            "complexion_timing.luster_assessment",
            cx.observation_basis,
            cx.confidence,
            require_calibration=True,
        ),
        "color": cx.color,
        "color_name_zh": str(color_info["name_zh"]),
        "color_element": color_el,
        "luster": cx.luster,
        "target_palace": cx.target_palace,
        "evidence_type": "project_convention",
        "source_ids": list(cx_rules["source_ids"]),
    }
    if cx_payload["reliability"] == "unreliable_due_to_imaging":
        observations.unavailable_fields.append("complexion_timing.verified_diagnosis")
    if cx.target_palace and not observations.palace_available(
        cx.target_palace, "complexion_timing.luster_assessment"
    ):
        cx_payload.update(reliability="incompatible_palace", candidate_only=True)
    season_code: str | None = cx.season
    season_meta: dict[str, Any] = {
        "method": "explicit" if season_code else "unavailable"
    }
    if (
        request.analysis_year is not None
        and request.analysis_month is not None
        and request.analysis_day is not None
    ):
        calendar_season, calendar_meta = _resolve_solar_term_season(
            date(request.analysis_year, request.analysis_month, request.analysis_day)
        )
        if season_code is None:
            season_code, season_meta = calendar_season, calendar_meta
        else:
            season_meta.update(
                calendar_season=calendar_season, calendar_resolution=calendar_meta
            )
            if season_code != calendar_season:
                cx_payload["candidate_only"] = True
                observations.conflicts.append(
                    {
                        "code": "complexion_season_mismatch",
                        "explicit_season": season_code,
                        "calendar_season": calendar_season,
                        "message": "指定季节与分析日期按节气推得的季节不同，气色结果按指定季节计算。",
                    }
                )
    cx_payload["season_resolution"] = season_meta
    if season_code is not None:
        season_info = cx_rules["season_elements"][season_code]
        season_el = str(season_info["element"])
        state_code = seasonal_element_state(color_el, season_el)
        cx_payload["season"] = season_code
        cx_payload["season_name_zh"] = str(season_info["name_zh"])
        cx_payload["seasonal_element"] = season_el
        cx_payload["classical_season_color_zh"] = str(season_info["classical_color_zh"])
        cx_payload["five_element_state"] = state_code
        if cx_payload["reliability"] == "rule_ready":
            cx_payload["state_note_zh"] = cx_rules["seasonal_state_notes_zh"][
                state_code
            ]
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
        observations.unavailable_fields.append("complexion_timing.season")
        observations.warnings.append(
            "未提供 complexion.season 或完整 analysis_year/month/day，无法判定四时五行旺相休囚死。"
        )
    _cite_rule(
        classical_citations,
        cited_source_ids,
        "complexion_seasons",
        "四时气色旺相",
        rules["rule_provenance"]["complexion_rules"],
        quote=cx_rules["verse_quote"],
    )
    return cx_payload


def evaluate_face_reading(request: FaceReadingRequest) -> dict[str, Any]:
    """Evaluate classical physiognomy rules deterministically from structured inputs."""
    rules = load_face_rules()
    twelfth = rules["twelfth_palace_variants"][request.twelfth_palace_school]
    palaces = {
        key: meta for key, meta in rules["twelve_palaces"].items() if key != "fu_mu"
    }
    palaces[twelfth["id"]] = twelfth
    cited_source_ids: set[str] = set()
    classical_citations: list[dict[str, Any]] = []
    observations = _Observations(request, palaces)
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
            "nominal_age_basis": request.nominal_age_basis,
            "default_observation_basis": request.observation_basis,
        },
    }

    annual_payload = _evaluate_annual_age_site(
        observations,
        rules,
        cited_source_ids=cited_source_ids,
        classical_citations=classical_citations,
        audit_trace=audit_trace,
    )
    if annual_payload is not None:
        result["annual_age_site"] = annual_payload
        computed_sections.append("annual_age_site")

    if request.three_divisions is not None:
        result["three_divisions"] = _evaluate_three_divisions(
            observations,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
            audit_trace=audit_trace,
        )
        computed_sections.append("three_divisions")

    if request.five_eyes is not None:
        eyes = request.five_eyes
        provenance = rules["rule_provenance"]["five_eyes"]
        _cite_rule(
            classical_citations,
            cited_source_ids,
            "five_eyes",
            "五眼横向比例",
            provenance,
        )
        measurement = observations.metadata(
            "five_eyes.max_deviation_from_fifth",
            eyes.observation_basis,
            eyes.confidence,
        )
        measurement["ratios"], deviation = _division_ratios(eyes.widths)
        measurement["evidence_type"] = provenance["evidence_type"]
        if measurement["reliability"] == "rule_ready":
            measurement["max_deviation_from_fifth"] = float(deviation)
        result["five_eyes"] = measurement
        computed_sections.append("five_eyes")

    if request.face_geometry is not None:
        result["face_shape"] = _evaluate_face_shape(
            observations,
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
            observations,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
        )
        computed_sections.append("palaces_and_structures")

    if request.complexion is not None:
        result["complexion_timing"] = _evaluate_complexion_timing(
            observations,
            rules,
            cited_source_ids=cited_source_ids,
            classical_citations=classical_citations,
        )
        computed_sections.append("complexion_timing")

    result["reference_tables"] = {
        "rule_provenance": rules["rule_provenance"],
        "five_element_face_shapes": rules["five_element_face_shapes"],
        "ten_character_shapes": rules["ten_character_shapes"],
        "complexion_rules": rules["complexion_rules"],
        "thirteen_axis_sites": rules["thirteen_axis_sites"],
        "twelve_palaces": palaces,
        "twelfth_palace_variants": rules["twelfth_palace_variants"],
        "five_mountains": rules["five_mountains"],
        "four_rivers": rules["four_rivers"],
        "five_officials": rules["five_officials"],
    }
    result["classical_citations"] = classical_citations
    result["conflicts"] = observations.conflicts
    result["warnings"] = observations.warnings
    result["status"] = (
        "partial"
        if observations.unavailable_fields or observations.conflicts
        else "complete"
    )
    if observations.unavailable_fields:
        result["unavailable_fields"] = observations.unavailable_fields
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
