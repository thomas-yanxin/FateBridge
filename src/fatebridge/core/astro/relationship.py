"""Relationship mode/focus selection and final payload orchestration."""

from __future__ import annotations

from typing import Any

from pydantic import JsonValue
from typing_extensions import TypedDict

from fatebridge.core.astro.aspects import (
    _build_directional_relative_antiscia,
    _build_directional_relative_aspects,
    _build_directional_relative_midpoints,
    _flatten_directional_relative_aspects,
)
from fatebridge.core.astro.birth import AstroBirthInfo, require_resolved_birth_timezone
from fatebridge.core.astro.profiles import (
    _derive_engine_profile,
    _resolve_relative_house_system,
    _resolve_relative_zodiacal_mode,
)
from fatebridge.core.astro.reference import (
    RELATIONSHIP_FOCUS_DEFS,
    RELATIVE_MODE_LABELS_ZH,
)
from fatebridge.core.astro.relationship_charts import (
    _build_marks_chart,
    _build_relative_base_chart,
    _build_relative_influence_pair,
    _build_timespace_chart,
    _composite_chart,
)
from fatebridge.core.astro.relationship_geometry import DAVISON_VARIANTS, davison_birth


class RelationshipFocusFacts(TypedDict):
    focus: str
    focus_label_zh: str
    emphasis_houses: list[int]
    emphasis_bodies: list[str]
    focused_synastry_aspects: list[dict[str, JsonValue]]
    focused_aspect_count: int


def _normalize_relative_mode(value: str | None) -> str:
    if value is None:
        return "compare"
    if isinstance(value, str) and value in RELATIVE_MODE_LABELS_ZH:
        return value
    raise ValueError(
        "relative_mode must be one of: compare, composite, influence, timespace, marks"
    )


def relationship_focus_block(
    focus: str | None, synastry_aspects: list[dict[str, JsonValue]]
) -> RelationshipFocusFacts:
    """Retain contacts involving either of the selected focus's significators."""
    if focus is None:
        normalized = "general"
    elif focus in ("general", "marriage", "romance"):
        normalized = focus
    else:
        raise ValueError(
            "relationship_focus must be 'general', 'marriage', or 'romance'"
        )
    if normalized == "general":
        return {
            "focus": "general",
            "focus_label_zh": "泛",
            "emphasis_houses": [],
            "emphasis_bodies": [],
            "focused_synastry_aspects": [],
            "focused_aspect_count": 0,
        }
    focus_definition = RELATIONSHIP_FOCUS_DEFS[normalized]
    significators = set(focus_definition["bodies"])
    focused_aspects = [
        aspect
        for aspect in synastry_aspects
        if aspect.get("source") in significators
        or aspect.get("target") in significators
    ]
    return {
        "focus": normalized,
        "focus_label_zh": focus_definition["label_zh"],
        "emphasis_houses": list(focus_definition["houses"]),
        "emphasis_bodies": list(focus_definition["bodies"]),
        "focused_synastry_aspects": focused_aspects,
        "focused_aspect_count": len(focused_aspects),
    }


def _synastry_points(chart: dict[str, Any]) -> list[dict[str, Any]]:
    """Combine chart planets with resolved Ascendant and Midheaven for modern synastry."""
    points = list(chart.get("planets", []))
    angles = chart.get("angles") or {}
    for angle_id in ("ascendant", "midheaven"):
        angle = angles.get(angle_id)
        if isinstance(angle, dict) and angle.get("longitude") is not None:
            points.append({"id": angle_id, "longitude": angle["longitude"]})
    return points


def build_relative_payload(
    inner_birth: AstroBirthInfo,
    outer_birth: AstroBirthInfo,
    relative_mode: str | None = None,
    hsys: str = "placidus",
    zodiacal: int = 0,
    relationship_focus: str | None = None,
    davison_variant: str = "uncorrected",
    composite_house_method: str = "mc_latitude",
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    """Calculate both natal charts and the selected relationship layer."""
    require_resolved_birth_timezone(inner_birth.timezone_source)
    require_resolved_birth_timezone(outer_birth.timezone_source)
    normalized_mode = _normalize_relative_mode(relative_mode)
    relative_house_system = _resolve_relative_house_system(hsys)
    zodiacal_info = _resolve_relative_zodiacal_mode(zodiacal)
    inner_chart = _build_relative_base_chart(
        inner_birth,
        house_system_info=relative_house_system,
        zodiacal_info=zodiacal_info,
        high_latitude_fallback=high_latitude_fallback,
    )
    outer_chart = _build_relative_base_chart(
        outer_birth,
        house_system_info=relative_house_system,
        zodiacal_info=zodiacal_info,
        high_latitude_fallback=high_latitude_fallback,
    )
    inner_synastry_points = _synastry_points(inner_chart)
    outer_synastry_points = _synastry_points(outer_chart)
    inner_to_outer_aspects = _build_directional_relative_aspects(
        inner_synastry_points, outer_synastry_points
    )
    outer_to_inner_aspects = _build_directional_relative_aspects(
        outer_synastry_points, inner_synastry_points
    )
    synastry_aspects = _flatten_directional_relative_aspects(
        inner_to_outer_aspects, source_key="source", target_key="target"
    )
    synastry_aspects = sorted(
        synastry_aspects,
        key=lambda item: (item["orb"], item["source"], item["target"]),
    )
    if davison_variant not in DAVISON_VARIANTS:
        raise ValueError("davison_variant必须为uncorrected、corrected或spherical")
    if (
        normalized_mode not in {"timespace", "marks"}
        and davison_variant != "uncorrected"
    ):
        raise ValueError("davison_variant仅适用于TimeSpace和Marks，不能静默忽略")
    marks_charts: dict[str, dict[str, Any]] = {}
    if normalized_mode == "composite":
        primary_chart = _composite_chart(
            inner_chart,
            outer_chart,
            house_system=relative_house_system["key"],
            zodiacal_info=zodiacal_info,
            composite_house_method=composite_house_method,
            midpoint_latitude=(inner_birth.latitude + outer_birth.latitude) / 2.0,
            high_latitude_fallback=high_latitude_fallback,
        )
    elif normalized_mode == "timespace":
        primary_chart = _build_timespace_chart(
            inner_birth,
            outer_birth,
            house_system_info=relative_house_system,
            zodiacal_info=zodiacal_info,
            davison_variant=davison_variant,
            high_latitude_fallback=high_latitude_fallback,
        )
    elif normalized_mode == "marks":
        relationship_birth, _ = davison_birth(
            inner_birth, outer_birth, variant=davison_variant
        )
        marks_charts = {
            role: _build_marks_chart(
                person,
                relationship_birth,
                house_system_info=relative_house_system,
                zodiacal_info=zodiacal_info,
                davison_variant=davison_variant,
                high_latitude_fallback=high_latitude_fallback,
            )
            for role, person in (("inner", inner_birth), ("outer", outer_birth))
        }
        primary_chart = {}
    else:
        primary_chart = {}
    inner_influence, outer_influence = _build_relative_influence_pair(
        inner_chart,
        outer_chart,
        house_system=relative_house_system["key"],
        zodiacal_info=zodiacal_info,
    )
    inner_to_outer_midpoint = _build_directional_relative_midpoints(
        inner_synastry_points, outer_synastry_points
    )
    outer_to_inner_midpoint = _build_directional_relative_midpoints(
        outer_synastry_points, inner_synastry_points
    )
    inner_to_outer_antiscia = _build_directional_relative_antiscia(
        inner_chart["planets"], outer_chart["planets"]
    )
    outer_to_inner_antiscia = _build_directional_relative_antiscia(
        outer_chart["planets"], inner_chart["planets"]
    )
    inner_to_outer_contra_antiscia = _build_directional_relative_antiscia(
        inner_chart["planets"], outer_chart["planets"], contra=True
    )
    outer_to_inner_contra_antiscia = _build_directional_relative_antiscia(
        outer_chart["planets"], inner_chart["planets"], contra=True
    )
    inner_chart_profile = inner_chart["chart_profile"]
    outer_chart_profile = outer_chart["chart_profile"]
    primary_chart_profile = primary_chart.get("chart_profile", {})
    engine_profile = _derive_engine_profile(
        inner_chart_profile,
        outer_chart_profile,
        primary_chart_profile,
        *(mc.get("chart_profile", {}) for mc in marks_charts.values()),
    )
    if normalized_mode == "compare":
        primary_layer = "directional_synastry"
    elif normalized_mode == "composite":
        primary_layer = "composite_chart"
    elif normalized_mode == "influence":
        primary_layer = "influence_chart_pair"
    elif normalized_mode == "timespace":
        primary_layer = "timespace_chart"
    else:
        assert normalized_mode == "marks"
        primary_layer = "marks_chart_pair"

    relationship_profile: dict[str, Any] = {
        "chart_type": "relative",
        "relative_mode_normalized": normalized_mode,
        "relative_mode_label_zh": RELATIVE_MODE_LABELS_ZH[normalized_mode],
        "house_system": relative_house_system["key"],
        "house_system_label_zh": relative_house_system["label_zh"],
        "zodiac_mode": zodiacal_info["zodiac"],
        "zodiac_label_zh": zodiacal_info["label_zh"],
        **engine_profile,
        "primary_layer": primary_layer,
        "mode_status": "implemented",
    }
    if normalized_mode in {"timespace", "marks"}:
        relationship_profile["davison_variant"] = davison_variant
    if primary_chart:
        relationship_profile["derivation_policy"] = primary_chart_profile[
            "derivation_policy"
        ]
    elif marks_charts:
        relationship_profile["derivation_policy"] = marks_charts["inner"][
            "chart_profile"
        ]["derivation_policy"]
    relationship_profile["relative_midpoint_policy"] = (
        "unrounded shorter-arc points; exact diametric pairs retain both undecided candidates"
    )
    relationship_profile["focus"] = relationship_focus_block(
        relationship_focus, synastry_aspects
    )
    payload: dict[str, Any] = {
        "relationship_profile": relationship_profile,
        "inner_chart": inner_chart,
        "outer_chart": outer_chart,
        "synastry_aspects": synastry_aspects,
        "in_to_out_aspects": inner_to_outer_aspects,
        "out_to_in_aspects": outer_to_inner_aspects,
        "in_to_out_midpoint": inner_to_outer_midpoint,
        "out_to_in_midpoint": outer_to_inner_midpoint,
        "in_to_out_antiscia": inner_to_outer_antiscia,
        "out_to_in_antiscia": outer_to_inner_antiscia,
        "in_to_out_contra_antiscia": inner_to_outer_contra_antiscia,
        "out_to_in_contra_antiscia": outer_to_inner_contra_antiscia,
        "inner": inner_influence,
        "outer": outer_influence,
    }
    if normalized_mode == "marks":
        payload["marks_charts"] = marks_charts
    else:
        payload["chart"] = primary_chart
    if normalized_mode == "composite" and primary_chart.get("planets"):
        primary_synastry_points = _synastry_points(primary_chart)
        payload["composite_to_inner_aspects"] = _build_directional_relative_aspects(
            primary_synastry_points, inner_synastry_points
        )
        payload["composite_to_outer_aspects"] = _build_directional_relative_aspects(
            primary_synastry_points, outer_synastry_points
        )
    return payload
