"""Pure deterministic two-person psychometric pair comparison."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, cast

from pydantic import JsonValue

from fatebridge.core.psychometrics.enneagram import TOTAL_ITEMS as ENNEAGRAM_TOTAL_ITEMS
from fatebridge.core.psychometrics.enneagram import TYPE_ORDER as ENNEAGRAM_TYPE_ORDER
from fatebridge.core.psychometrics.enneagram import score_enneagram
from fatebridge.core.psychometrics.ipip_big_five import (
    DOMAIN_ORDER as IPIP_DOMAIN_ORDER,
)
from fatebridge.core.psychometrics.ipip_big_five import TOTAL_ITEMS as IPIP_TOTAL_ITEMS
from fatebridge.core.psychometrics.ipip_big_five import score_ipip_big_five
from fatebridge.core.psychometrics.jungian_type import AXIS_ORDER as JUNGIAN_AXIS_ORDER
from fatebridge.core.psychometrics.jungian_type import (
    TOTAL_ITEMS as JUNGIAN_TOTAL_ITEMS,
)
from fatebridge.core.psychometrics.jungian_type import score_jungian_type
from fatebridge.core.psychometrics.romantic_competence import (
    DIMENSION_ORDER as ROMANTIC_DIMENSION_ORDER,
)
from fatebridge.core.psychometrics.romantic_competence import (
    TOTAL_ITEMS as ROMANTIC_TOTAL_ITEMS,
)
from fatebridge.core.psychometrics.romantic_competence import score_romantic_competence

PsychometricScale = Literal[
    "ipip_big_five", "jungian_type", "romantic_competence", "enneagram"
]

SCALE_TOTAL_ITEMS: dict[PsychometricScale, int] = {
    "ipip_big_five": IPIP_TOTAL_ITEMS,
    "jungian_type": JUNGIAN_TOTAL_ITEMS,
    "romantic_competence": ROMANTIC_TOTAL_ITEMS,
    "enneagram": ENNEAGRAM_TOTAL_ITEMS,
}


def _diff_pair(
    v1: object, v2: object, *, ndigits: int = 4
) -> tuple[float | None, float | None]:
    if (
        isinstance(v1, (int, float))
        and not isinstance(v1, bool)
        and isinstance(v2, (int, float))
        and not isinstance(v2, bool)
    ):
        delta = round(float(v1) - float(v2), ndigits)
        return delta, round(abs(delta), ndigits)
    return None, None


def _unrounded_mean(entry: Mapping[str, JsonValue]) -> float | None:
    if entry["mean"] is None:
        return None
    return cast(int, entry["raw_sum"]) / cast(int, entry["answered_count"])


def _compare_dimension_entries(
    keys: tuple[str, ...],
    d1: Mapping[str, Mapping[str, JsonValue]],
    d2: Mapping[str, Mapping[str, JsonValue]],
    *,
    extra_fields: tuple[str, ...] = (),
) -> dict[str, JsonValue]:
    out: dict[str, JsonValue] = {}
    for key in keys:
        e1 = d1[key]
        e2 = d2[key]
        m1 = e1.get("mean")
        m2 = e2.get("mean")
        delta, abs_delta = _diff_pair(_unrounded_mean(e1), _unrounded_mean(e2))
        row: dict[str, JsonValue] = {
            "dimension": key,
            "person1": m1,
            "person2": m2,
            "delta": delta,
            "abs_delta": abs_delta,
            "person1_status": e1.get("status"),
            "person2_status": e2.get("status"),
        }
        for field in extra_fields:
            row[f"person1_{field}"] = e1.get(field)
            row[f"person2_{field}"] = e2.get(field)
        out[key] = row
    return out


def _ipip_pairing(
    s1: Mapping[str, JsonValue],
    s2: Mapping[str, JsonValue],
    dimensions: Mapping[str, JsonValue],
) -> dict[str, JsonValue]:
    abs_deltas: dict[str, float] = {}
    for key, val in dimensions.items():
        row = cast(Mapping[str, JsonValue], val)
        ad = row.get("abs_delta")
        if isinstance(ad, (int, float)):
            abs_deltas[key] = float(ad)
    if abs_deltas:
        max_d = max(abs_deltas.values())
        min_d = min(abs_deltas.values())
        largest: list[JsonValue] = [k for k, v in abs_deltas.items() if v == max_d]
        smallest: list[JsonValue] = [k for k, v in abs_deltas.items() if v == min_d]
    else:
        largest = []
        smallest = []
    nm1 = cast(Mapping[str, JsonValue], s1["neuroticism_mirror"]).get("mean")
    nm2 = cast(Mapping[str, JsonValue], s2["neuroticism_mirror"]).get("mean")
    stability = cast(Mapping[str, JsonValue], dimensions["emotional_stability"])
    stability_delta = cast(float | None, stability["delta"])
    return {
        "largest_abs_delta_dimensions": largest,
        "smallest_abs_delta_dimensions": smallest,
        "person1_neuroticism_mirror_mean": nm1,
        "person2_neuroticism_mirror_mean": nm2,
        "neuroticism_mirror_delta": (
            -stability_delta if stability_delta is not None else None
        ),
        "neuroticism_mirror_abs_delta": stability["abs_delta"],
    }


def _jungian_pairing(
    s1: Mapping[str, JsonValue],
    s2: Mapping[str, JsonValue],
) -> dict[str, JsonValue]:
    d1 = cast(Mapping[str, Mapping[str, JsonValue]], s1["dichotomies"])
    d2 = cast(Mapping[str, Mapping[str, JsonValue]], s2["dichotomies"])
    shared_letters: list[JsonValue] = []
    differing_letters: list[JsonValue] = []
    tied_or_incomplete: list[JsonValue] = []

    for axis in JUNGIAN_AXIS_ORDER:
        p1 = d1[axis].get("dominant_pole")
        p2 = d2[axis].get("dominant_pole")
        if (
            not isinstance(p1, str)
            or not isinstance(p2, str)
            or p1 == "tie"
            or p2 == "tie"
        ):
            tied_or_incomplete.append(axis)
        elif p1 == p2:
            shared_letters.append({"axis": axis, "letter": p1})
        else:
            differing_letters.append({"axis": axis, "person1": p1, "person2": p2})

    t1 = s1.get("temperament_code")
    t2 = s2.get("temperament_code")
    same_temp: bool | None = (
        (t1 == t2) if isinstance(t1, str) and isinstance(t2, str) else None
    )

    stack1_raw = s1.get("cognitive_function_stack")
    stack2_raw = s2.get("cognitive_function_stack")
    ego1: list[JsonValue] = (
        [cast(Mapping[str, JsonValue], item)["function"] for item in stack1_raw[:4]]
        if isinstance(stack1_raw, list)
        else []
    )
    ego2: list[JsonValue] = (
        [cast(Mapping[str, JsonValue], item)["function"] for item in stack2_raw[:4]]
        if isinstance(stack2_raw, list)
        else []
    )
    shared_ego: list[JsonValue] = [fn for fn in ego1 if fn in ego2]

    return {
        "person1_type_code": s1.get("type_code"),
        "person2_type_code": s2.get("type_code"),
        "person1_has_tie": s1.get("has_tie"),
        "person2_has_tie": s2.get("has_tie"),
        "person1_candidate_type_codes": s1.get("candidate_type_codes"),
        "person2_candidate_type_codes": s2.get("candidate_type_codes"),
        "person1_temperament_code": t1,
        "person2_temperament_code": t2,
        "same_temperament": same_temp,
        "shared_letters": shared_letters,
        "differing_letters": differing_letters,
        "tied_or_incomplete_axes": tied_or_incomplete,
        "person1_ego_functions": ego1,
        "person2_ego_functions": ego2,
        "shared_ego_functions": shared_ego,
    }


def _romantic_pairing(
    s1: Mapping[str, JsonValue],
    s2: Mapping[str, JsonValue],
) -> dict[str, JsonValue]:
    att1 = cast(Mapping[str, JsonValue], s1["attachment_model"])
    att2 = cast(Mapping[str, JsonValue], s2["attachment_model"])
    eng1 = cast(Mapping[str, JsonValue], s1["engineering_indices"])
    eng2 = cast(Mapping[str, JsonValue], s2["engineering_indices"])
    q1 = att1.get("quadrant")
    q2 = att2.get("quadrant")
    candidates1 = set(cast(list[str], att1["candidate_quadrants"]))
    candidates2 = set(cast(list[str], att2["candidate_quadrants"]))
    same_q: bool | None = None
    if candidates1 and candidates2:
        if candidates1.isdisjoint(candidates2):
            same_q = False
        elif len(candidates1) == len(candidates2) == 1:
            same_q = True
    r1_sec = _unrounded_mean(
        cast(Mapping[str, Mapping[str, JsonValue]], s1["dimensions"])[
            "attachment_security"
        ]
    )
    r2_sec = _unrounded_mean(
        cast(Mapping[str, Mapping[str, JsonValue]], s2["dimensions"])[
            "attachment_security"
        ]
    )
    r1_int = _unrounded_mean(
        cast(Mapping[str, Mapping[str, JsonValue]], s1["dimensions"])[
            "intimacy_openness"
        ]
    )
    r2_int = _unrounded_mean(
        cast(Mapping[str, Mapping[str, JsonValue]], s2["dimensions"])[
            "intimacy_openness"
        ]
    )
    anx1 = (6.0 - r1_sec) if r1_sec is not None else None
    anx2 = (6.0 - r2_sec) if r2_sec is not None else None
    avo1 = (6.0 - r1_int) if r1_int is not None else None
    avo2 = (6.0 - r2_int) if r2_int is not None else None
    d1_map = cast(Mapping[str, Mapping[str, JsonValue]], s1["dimensions"])
    d2_map = cast(Mapping[str, Mapping[str, JsonValue]], s2["dimensions"])
    ov_vals1 = [_unrounded_mean(d1_map[k]) for k in ROMANTIC_DIMENSION_ORDER]
    ov_vals2 = [_unrounded_mean(d2_map[k]) for k in ROMANTIC_DIMENSION_ORDER]
    raw_ov1 = (
        sum(v for v in ov_vals1 if v is not None) / len(ov_vals1)
        if all(v is not None for v in ov_vals1)
        else None
    )
    raw_ov2 = (
        sum(v for v in ov_vals2 if v is not None) / len(ov_vals2)
        if all(v is not None for v in ov_vals2)
        else None
    )
    anx_delta, anx_abs = _diff_pair(anx1, anx2)
    avo_delta, avo_abs = _diff_pair(avo1, avo2)
    ov_delta, ov_abs = _diff_pair(raw_ov1, raw_ov2)
    return {
        "person1_quadrant": q1,
        "person2_quadrant": q2,
        "same_quadrant": same_q,
        "person1_is_borderline": att1.get("is_borderline"),
        "person2_is_borderline": att2.get("is_borderline"),
        "person1_candidate_quadrants": att1.get("candidate_quadrants"),
        "person2_candidate_quadrants": att2.get("candidate_quadrants"),
        "person1_anxiety_score": att1.get("anxiety_score"),
        "person2_anxiety_score": att2.get("anxiety_score"),
        "anxiety_delta": anx_delta,
        "anxiety_abs_delta": anx_abs,
        "person1_avoidance_score": att1.get("avoidance_score"),
        "person2_avoidance_score": att2.get("avoidance_score"),
        "avoidance_delta": avo_delta,
        "avoidance_abs_delta": avo_abs,
        "person1_overall_mean": eng1.get("overall_mean"),
        "person2_overall_mean": eng2.get("overall_mean"),
        "overall_mean_delta": ov_delta,
        "overall_mean_abs_delta": ov_abs,
    }


def _enneagram_pairing(
    s1: Mapping[str, JsonValue],
    s2: Mapping[str, JsonValue],
) -> dict[str, JsonValue]:
    p1_primary = s1.get("primary_type")
    p2_primary = s2.get("primary_type")
    same_primary: bool | None = (
        (p1_primary == p2_primary)
        if isinstance(p1_primary, int) and isinstance(p2_primary, int)
        else None
    )
    w1_raw = s1.get("wing")
    w2_raw = s2.get("wing")
    w1 = w1_raw.get("wing_code") if isinstance(w1_raw, Mapping) else None
    w2 = w2_raw.get("wing_code") if isinstance(w2_raw, Mapping) else None

    tri1_raw = s1.get("tritype")
    tri2_raw = s2.get("tritype")
    tri1 = tri1_raw if isinstance(tri1_raw, Mapping) else {}
    tri2 = tri2_raw if isinstance(tri2_raw, Mapping) else {}

    dc1 = tri1.get("dominant_center")
    dc2 = tri2.get("dominant_center")
    same_dc: bool | None = (
        (dc1 == dc2) if isinstance(dc1, str) and isinstance(dc2, str) else None
    )

    cm1 = tri1.get("center_means")
    cm2 = tri2.get("center_means")
    center_deltas: dict[str, JsonValue] = {}
    if isinstance(cm1, Mapping) and isinstance(cm2, Mapping):
        for center in ("gut", "heart", "head"):
            v1 = cm1.get(center)
            v2 = cm2.get(center)
            d, ad = _diff_pair(v1, v2)
            center_deltas[center] = {
                "person1": v1,
                "person2": v2,
                "delta": d,
                "abs_delta": ad,
            }

    tp1 = s1.get("triad_profiles")
    tp2 = s2.get("triad_profiles")
    h1 = (
        cast(Mapping[str, JsonValue], tp1["hornevian"]).get("dominant")
        if isinstance(tp1, Mapping) and isinstance(tp1.get("hornevian"), Mapping)
        else None
    )
    h2 = (
        cast(Mapping[str, JsonValue], tp2["hornevian"]).get("dominant")
        if isinstance(tp2, Mapping) and isinstance(tp2.get("hornevian"), Mapping)
        else None
    )
    hm1 = (
        cast(Mapping[str, JsonValue], tp1["harmonic"]).get("dominant")
        if isinstance(tp1, Mapping) and isinstance(tp1.get("harmonic"), Mapping)
        else None
    )
    hm2 = (
        cast(Mapping[str, JsonValue], tp2["harmonic"]).get("dominant")
        if isinstance(tp2, Mapping) and isinstance(tp2.get("harmonic"), Mapping)
        else None
    )

    return {
        "person1_primary_type": p1_primary,
        "person2_primary_type": p2_primary,
        "same_primary_type": same_primary,
        "person1_primary_type_candidates": s1.get("primary_type_candidates"),
        "person2_primary_type_candidates": s2.get("primary_type_candidates"),
        "person1_wing": w1,
        "person2_wing": w2,
        "person1_tritype_code": tri1.get("tritype_code"),
        "person2_tritype_code": tri2.get("tritype_code"),
        "person1_dominant_center": dc1,
        "person2_dominant_center": dc2,
        "same_dominant_center": same_dc,
        "person1_center_means": cm1 if isinstance(cm1, Mapping) else None,
        "person2_center_means": cm2 if isinstance(cm2, Mapping) else None,
        "center_deltas": center_deltas,
        "person1_hornevian_dominant": h1,
        "person2_hornevian_dominant": h2,
        "same_hornevian_group": (
            (h1 == h2) if isinstance(h1, str) and isinstance(h2, str) else None
        ),
        "person1_harmonic_dominant": hm1,
        "person2_harmonic_dominant": hm2,
        "same_harmonic_group": (
            (hm1 == hm2) if isinstance(hm1, str) and isinstance(hm2, str) else None
        ),
    }


def compare_psychometrics(
    *,
    scale: PsychometricScale,
    person1_answers: Mapping[int, int],
    person2_answers: Mapping[int, int],
) -> dict[str, JsonValue]:
    """Deterministically compare two individuals on the same psychometric scale."""
    if scale == "ipip_big_five":
        s1 = score_ipip_big_five(person1_answers)
        s2 = score_ipip_big_five(person2_answers)
        dimensions = _compare_dimension_entries(
            IPIP_DOMAIN_ORDER,
            cast(Mapping[str, Mapping[str, JsonValue]], s1["domains"]),
            cast(Mapping[str, Mapping[str, JsonValue]], s2["domains"]),
            extra_fields=("pomp_score",),
        )
        pairing = _ipip_pairing(s1, s2, dimensions)
    elif scale == "jungian_type":
        s1 = score_jungian_type(person1_answers)
        s2 = score_jungian_type(person2_answers)
        dimensions = _compare_dimension_entries(
            JUNGIAN_AXIS_ORDER,
            cast(Mapping[str, Mapping[str, JsonValue]], s1["dichotomies"]),
            cast(Mapping[str, Mapping[str, JsonValue]], s2["dichotomies"]),
            extra_fields=("dominant_pole", "polarity_score"),
        )
        pairing = _jungian_pairing(s1, s2)
    elif scale == "romantic_competence":
        s1 = score_romantic_competence(person1_answers)
        s2 = score_romantic_competence(person2_answers)
        dimensions = _compare_dimension_entries(
            ROMANTIC_DIMENSION_ORDER,
            cast(Mapping[str, Mapping[str, JsonValue]], s1["dimensions"]),
            cast(Mapping[str, Mapping[str, JsonValue]], s2["dimensions"]),
            extra_fields=("normalized_100", "rank"),
        )
        pairing = _romantic_pairing(s1, s2)
    elif scale == "enneagram":
        s1 = score_enneagram(person1_answers)
        s2 = score_enneagram(person2_answers)
        dimensions = _compare_dimension_entries(
            ENNEAGRAM_TYPE_ORDER,
            cast(Mapping[str, Mapping[str, JsonValue]], s1["types"]),
            cast(Mapping[str, Mapping[str, JsonValue]], s2["types"]),
            extra_fields=("ipsative_share", "z_score", "rank"),
        )
        pairing = _enneagram_pairing(s1, s2)
    else:
        raise ValueError(f"Unsupported psychometric scale: {scale}")

    unscored_dims: list[str] = [
        key
        for key, row in dimensions.items()
        if isinstance(row, Mapping) and row.get("delta") is None
    ]
    status: Literal["complete", "partial", "insufficient_items"]
    if s1.get("status") == "complete" and s2.get("status") == "complete":
        status = "complete"
    elif (
        dimensions
        and len(unscored_dims) == len(dimensions)
        and s1.get("status") != "complete"
        and s2.get("status") != "complete"
    ):
        status = "insufficient_items"
    else:
        status = "partial"
    missing_inputs: list[JsonValue] = []
    if s1.get("status") != "complete":
        missing_inputs.append("person1_answers")
    if s2.get("status") != "complete":
        missing_inputs.append("person2_answers")
    out: dict[str, JsonValue] = {
        "status": status,
        "scale": scale,
        "scale_id": s1.get("scale_id"),
        "total_items": s1.get("total_items"),
        "person1_summary": {
            "status": s1.get("status"),
            "answered_count": s1.get("answered_count"),
            "missing_count": s1.get("missing_count"),
            "response_diagnostics": s1.get("response_diagnostics"),
        },
        "person2_summary": {
            "status": s2.get("status"),
            "answered_count": s2.get("answered_count"),
            "missing_count": s2.get("missing_count"),
            "response_diagnostics": s2.get("response_diagnostics"),
        },
        "dimensions": dimensions,
        "structural_pairing": pairing,
        "coverage": {
            "mode": "questionnaire_pair",
            "requested_analysis_status": status,
            "person1_status": s1.get("status"),
            "person2_status": s2.get("status"),
            "scored_dimensions": [k for k in dimensions if k not in unscored_dims],
            "unscored_dimensions": list[JsonValue](unscored_dims),
            "missing_inputs": missing_inputs,
        },
        "provenance": s1.get("provenance"),
    }
    if unscored_dims:
        out["unavailable_fields"] = [f"dimensions.{k}" for k in unscored_dims]
    return out
