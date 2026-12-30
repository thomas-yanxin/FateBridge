"""Deterministic scoring and item specification for the 32-item Jungian Type scale."""

from __future__ import annotations

from collections.abc import Mapping
from itertools import product
from typing import Literal, cast

from pydantic import JsonValue

from fatebridge.core.psychometrics.engine import (
    DimensionSpec,
    Keying,
    ScaleItem,
    ScaleSpec,
    build_scale_provenance,
    compute_response_diagnostics,
    list_scale_items,
    score_likert_scale,
)
from fatebridge.utils.data import load_package_json

JungianAxis = Literal["ie", "sn", "tf", "jp"]
ClarityBand = Literal["tie", "slight", "moderate", "clear", "very_clear"]
TemperamentCode = Literal["NT", "NF", "SJ", "SP"]

SCALE_ID = "jungian_type_32"
METHOD_ID = "fatebridge.jungian_type_32.contract_v1"
ITEMS_PER_AXIS = 8
MIN_ANSWERED_PER_AXIS = 6
TOTAL_ITEMS = 32
MIDPOINT = 3.0

AXIS_ORDER: tuple[JungianAxis, ...] = ("ie", "sn", "tf", "jp")

AXIS_METADATA: dict[JungianAxis, tuple[str, str, str, str]] = {
    "ie": ("I", "E", "Introversion–Extraversion", "内倾(I) / 外倾(E)"),
    "sn": ("S", "N", "Sensing–Intuition", "实感(S) / 直觉(N)"),
    "tf": ("T", "F", "Thinking–Feeling", "思考(T) / 情感(F)"),
    "jp": ("J", "P", "Judging–Perceiving", "判断(J) / 感知(P)"),
}

RESPONSE_ANCHORS: dict[str, str] = {
    "1": "Strongly favors left pole",
    "2": "Moderately favors left pole",
    "3": "Balanced / neutral",
    "4": "Moderately favors right pole",
    "5": "Strongly favors right pole",
}

_GRANT_ROLES: tuple[str, ...] = (
    "dominant",
    "auxiliary",
    "tertiary",
    "inferior",
    "opposing",
    "critical_parent",
    "trickster",
    "demon",
)

_OPPOSITE_LETTER: dict[str, str] = {
    "N": "S",
    "S": "N",
    "T": "F",
    "F": "T",
}


def _bipolar(
    item_id: int,
    axis: JungianAxis,
    keying: Keying,
    low_anchor: str,
    high_anchor: str,
    low_anchor_zh: str,
    high_anchor_zh: str,
) -> ScaleItem:
    return ScaleItem(
        item_id=item_id,
        dimension=axis,
        keying=keying,
        text=f"{low_anchor} <-> {high_anchor}",
        gloss_zh=f"{low_anchor_zh} <-> {high_anchor_zh}",
        low_anchor=low_anchor,
        high_anchor=high_anchor,
        low_anchor_zh=low_anchor_zh,
        high_anchor_zh=high_anchor_zh,
    )


JUNGIAN_ITEMS: tuple[ScaleItem, ...] = tuple(
    _bipolar(
        cast(int, row["item_id"]),
        cast(JungianAxis, row["dimension"]),
        cast(Keying, row["keying"]),
        cast(str, row["low_anchor"]),
        cast(str, row["high_anchor"]),
        cast(str, row["low_anchor_zh"]),
        cast(str, row["high_anchor_zh"]),
    )
    for row in cast(
        list[dict[str, object]],
        load_package_json("psychometrics", "jungian_items.json"),
    )
)

ITEMS_BY_ID: dict[int, ScaleItem] = {item.item_id: item for item in JUNGIAN_ITEMS}
ITEMS_BY_AXIS: dict[JungianAxis, tuple[ScaleItem, ...]] = {
    axis: tuple(item for item in JUNGIAN_ITEMS if item.dimension == axis)
    for axis in AXIS_ORDER
}

JUNGIAN_SCALE_SPEC = ScaleSpec(
    scale_id=SCALE_ID,
    method_id=METHOD_ID,
    scale_name="Jungian Type Bipolar Scale (32-item)",
    scale_name_zh="荣格心理类型双极32题量表（含I/E与16型四维）",
    author="FateBridge Open Psychometrics (Jungian 4-dichotomy & Grant-Beebe 8-function framework)",
    license="Apache-2.0",
    dimensions=tuple(
        DimensionSpec(
            key=axis,
            name=AXIS_METADATA[axis][2],
            label_zh=AXIS_METADATA[axis][3],
            total_items=ITEMS_PER_AXIS,
            min_answered=MIN_ANSWERED_PER_AXIS,
            metadata={
                "low_pole": AXIS_METADATA[axis][0],
                "high_pole": AXIS_METADATA[axis][1],
            },
        )
        for axis in AXIS_ORDER
    ),
    items=JUNGIAN_ITEMS,
    response_scale=RESPONSE_ANCHORS,
    reverse_scoring_rule="6 - raw_score for keying=-1 (maps raw 1..5 onto low_pole..high_pole)",
    missing_item_policy="prorate_axis_mean_if_answered_ge_6_else_insufficient_items",
    items_per_dimension=ITEMS_PER_AXIS,
    min_answered_per_dimension=MIN_ANSWERED_PER_AXIS,
    provenance_dimensions_key="dichotomies",
    provenance_items_per_dim_key="items_per_axis",
    provenance_min_answered_key="min_answered_per_axis",
)


def _clarity_band(margin: float | None) -> ClarityBand | None:
    if margin is None:
        return None
    if margin == 0.0:
        return "tie"
    if margin < 0.25:
        return "slight"
    if margin < 0.75:
        return "moderate"
    if margin < 1.25:
        return "clear"
    return "very_clear"


def _grant_function_stack(type_code: str) -> list[JsonValue]:
    """Build the 8-function Harold Grant / Beebe cognitive stack for an untied 4-letter type."""
    ie, sn, tf, jp = type_code[0], type_code[1], type_code[2], type_code[3]
    dom_att = "e" if ie == "E" else "i"
    aux_att = "i" if dom_att == "e" else "e"

    if jp == "J":
        if ie == "E":
            dom_letter, aux_letter = tf, sn
        else:
            dom_letter, aux_letter = sn, tf
    else:
        if ie == "E":
            dom_letter, aux_letter = sn, tf
        else:
            dom_letter, aux_letter = tf, sn

    tert_letter = _OPPOSITE_LETTER[aux_letter]
    inf_letter = _OPPOSITE_LETTER[dom_letter]

    ego_pairs = (
        (dom_letter, dom_att),
        (aux_letter, aux_att),
        (tert_letter, dom_att),
        (inf_letter, aux_att),
    )
    shadow_pairs = tuple(
        (letter, "i" if att == "e" else "e") for letter, att in ego_pairs
    )
    all_pairs = (*ego_pairs, *shadow_pairs)

    stack: list[JsonValue] = []
    for idx, (letter, att) in enumerate(all_pairs):
        stack.append(
            {
                "position": idx + 1,
                "role": _GRANT_ROLES[idx],
                "function": f"{letter}{att}",
                "attitude": "extraverted" if att == "e" else "introverted",
                "kind": "perceiving" if letter in ("S", "N") else "judging",
            }
        )
    return stack


def _resolve_temperament(
    sn_pole: str | None,
    tf_pole: str | None,
    jp_pole: str | None,
) -> TemperamentCode | None:
    if sn_pole == "N":
        if tf_pole == "T":
            return "NT"
        if tf_pole == "F":
            return "NF"
        return None
    if sn_pole == "S":
        if jp_pole == "J":
            return "SJ"
        if jp_pole == "P":
            return "SP"
        return None
    return None


def scale_provenance() -> dict[str, JsonValue]:
    """Return structured Tier-2 provenance for the 32-item Jungian Type scale."""
    return {
        **build_scale_provenance(JUNGIAN_SCALE_SPEC),
        "norms_available": False,
        "cutpoint_policy": {
            "clarity_band_margins": {
                "tie": 0.0,
                "slight_upper_exclusive": 0.25,
                "moderate_upper_exclusive": 0.75,
                "clear_upper_exclusive": 1.25,
                "very_clear_lower_inclusive": 1.25,
            },
            "basis": "engineering_convention_not_normed_cutoffs",
        },
    }


def list_jungian_type_items(
    axis: JungianAxis | None = None,
) -> dict[str, JsonValue]:
    """Return the 32-item Jungian Type bipolar questionnaire (or one axis subset)."""
    return list_scale_items(
        JUNGIAN_SCALE_SPEC,
        dimension=axis,
        dimension_filter_key="axis_filter",
        item_dimension_key="axis",
    )


def score_jungian_type(
    answers: Mapping[int, int],
) -> dict[str, JsonValue]:
    """Deterministically score validated 1..5 bipolar responses for Jungian Type."""
    raw_result = score_likert_scale(
        JUNGIAN_SCALE_SPEC,
        answers,
        item_dimension_key="axis",
        dimensions_key="dichotomies",
    )
    raw_dichotomies = cast(dict[str, dict[str, JsonValue]], raw_result["dichotomies"])

    dichotomies_payload: dict[str, JsonValue] = {}
    clarity_bands: dict[str, JsonValue] = {}
    axis_poles: dict[JungianAxis, str | None] = {}
    axis_options: list[tuple[str, ...]] = []
    all_axes_scored = True
    any_axis_tied = False

    for axis in AXIS_ORDER:
        low_pole, high_pole, _name_en, _label_zh = AXIS_METADATA[axis]
        entry = dict(raw_dichotomies[axis])
        mean = cast(float | None, entry["mean"])
        if mean is None:
            polarity_score: float | None = None
            high_pole_pct: float | None = None
            low_pole_pct: float | None = None
            dominant_pole: str | None = None
            margin: float | None = None
            all_axes_scored = False
        else:
            raw_mean = float(cast(int, entry["raw_sum"])) / float(
                cast(int, entry["answered_count"])
            )
            polarity_score = float(round((raw_mean - MIDPOINT) / 2.0, 4))
            high_pole_pct = float(round(((raw_mean - 1.0) / 4.0) * 100.0, 2))
            low_pole_pct = float(round(100.0 - high_pole_pct, 2))
            margin = float(round(abs(raw_mean - MIDPOINT), 4))
            if raw_mean == MIDPOINT:
                dominant_pole = "tie"
                any_axis_tied = True
                axis_options.append((low_pole, high_pole))
            elif raw_mean < MIDPOINT:
                dominant_pole = low_pole
                axis_options.append((low_pole,))
            else:
                dominant_pole = high_pole
                axis_options.append((high_pole,))

        axis_poles[axis] = dominant_pole
        clarity_bands[axis] = _clarity_band(margin)
        dichotomies_payload[axis] = {
            **entry,
            "low_pole": low_pole,
            "high_pole": high_pole,
            "midpoint": MIDPOINT,
            "polarity_score": polarity_score,
            "low_pole_pct": low_pole_pct,
            "high_pole_pct": high_pole_pct,
            "dominant_pole": dominant_pole,
            "margin_from_midpoint": margin,
        }

    has_tie: bool | None = (
        True if any_axis_tied else (False if all_axes_scored else None)
    )

    if all_axes_scored:
        type_letters = [
            "X" if axis_poles[axis] == "tie" else cast(str, axis_poles[axis])
            for axis in AXIS_ORDER
        ]
        type_code: str | None = "".join(type_letters)
        candidate_type_codes: list[JsonValue] = [
            "".join(combo) for combo in product(*axis_options)
        ]
    else:
        type_code = None
        candidate_type_codes = []

    temperament_code = _resolve_temperament(
        axis_poles["sn"], axis_poles["tf"], axis_poles["jp"]
    )
    cognitive_function_stack = (
        _grant_function_stack(type_code)
        if type_code is not None and has_tie is False
        else None
    )

    result: dict[str, JsonValue] = {
        "mode": "score",
        "scale_id": SCALE_ID,
        "status": raw_result["status"],
        "answered_count": raw_result["answered_count"],
        "missing_count": raw_result["missing_count"],
        "total_items": TOTAL_ITEMS,
        "ie_classification": axis_poles["ie"],
        "type_code": type_code,
        "has_tie": has_tie,
        "candidate_type_codes": candidate_type_codes,
        "temperament_code": temperament_code,
        "dichotomies": dichotomies_payload,
        "cognitive_function_stack": cognitive_function_stack,
        "engineering_indices": {
            "clarity_bands": clarity_bands,
            "formulas": {
                "margin_from_midpoint": "abs(mean - 3.0)",
            },
            "cutpoints": {
                "tie": "margin == 0.0",
                "slight": "0.0 < margin < 0.25",
                "moderate": "0.25 <= margin < 0.75",
                "clear": "0.75 <= margin < 1.25",
                "very_clear": "margin >= 1.25",
            },
        },
        "response_diagnostics": compute_response_diagnostics(
            answers, item_ids=[item.item_id for item in JUNGIAN_ITEMS]
        ),
        "coverage": raw_result["coverage"],
        "item_breakdown": raw_result["item_breakdown"],
        "norms_available": False,
        "provenance": {
            **cast(dict[str, JsonValue], raw_result["provenance"]),
            "cutpoint_policy": scale_provenance()["cutpoint_policy"],
        },
    }
    unavailable = list(cast(list[str], raw_result.get("unavailable_fields") or []))
    if result.get("status") != "complete":
        for field_name in (
            "type_code",
            "has_tie",
            "temperament_code",
            "cognitive_function_stack",
        ):
            if result.get(field_name) is None and field_name not in unavailable:
                unavailable.append(field_name)
    if unavailable:
        result["unavailable_fields"] = cast(JsonValue, unavailable)
    return result
