"""Relationship mode/focus selection and final payload orchestration."""

from __future__ import annotations

from itertools import product
from typing import Any

from fatebridge.core.astro.aspects import (
    _build_directional_relative_antiscia,
    _build_directional_relative_aspects,
    _build_directional_relative_midpoints,
    _flatten_directional_relative_aspects,
)
from fatebridge.core.astro.astrology_tables import (
    ELEMENT_BY_SIGN,
    MODALITY_BY_SIGN,
    SIGN_LABELS_ZH,
)
from fatebridge.core.astro.birth import (
    AstroBirthInfo,
    GeocentricBirthInfo,
    require_resolved_birth_timezone,
)
from fatebridge.core.astro.geometry import normalize_angle
from fatebridge.core.astro.profiles import (
    _derive_engine_profile,
    _resolve_relative_house_system,
    _resolve_relative_zodiacal_mode,
)
from fatebridge.core.astro.reference import RELATIVE_MODE_LABELS_ZH
from fatebridge.core.astro.relationship_charts import (
    _build_marks_chart,
    _build_relative_base_chart,
    _build_relative_influence_pair,
    _build_timespace_chart,
    _composite_chart,
)
from fatebridge.core.astro.relationship_geometry import DAVISON_VARIANTS, davison_birth


def _normalize_relative_mode(value: str | None) -> str:
    if value is None:
        return "compare"
    if isinstance(value, str) and value in RELATIVE_MODE_LABELS_ZH:
        return value
    raise ValueError(
        "relative_mode must be one of: compare, composite, influence, timespace, marks, composite_tertiary"
    )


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
    davison_variant: str = "uncorrected",
    composite_house_method: str = "mc_latitude",
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    """Calculate both natal charts and the selected relationship layer."""
    require_resolved_birth_timezone(inner_birth.timezone_source)
    require_resolved_birth_timezone(outer_birth.timezone_source)
    normalized_mode = _normalize_relative_mode(relative_mode)
    if normalized_mode == "composite_tertiary":
        raise ValueError(
            "composite_tertiary requires analysis_datetime via build_composite_tertiary_payload"
        )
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
    synastry_aspects = [
        {**item, "source_chart": "inner", "target_chart": "outer"}
        for item in _flatten_directional_relative_aspects(
            inner_to_outer_aspects, source_key="source", target_key="target"
        )
    ]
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
    elif normalized_mode != "compare" and primary_chart:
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


def _aggregate_unknown_party_chart(
    sample_charts: list[dict[str, Any]],
    birth_info: AstroBirthInfo | GeocentricBirthInfo,
) -> dict[str, Any]:
    by_id_list = [{str(p["id"]): p for p in c["planets"]} for c in sample_charts]
    ordered_ids = [str(p["id"]) for p in sample_charts[0]["planets"]]
    planets_out: list[dict[str, Any]] = []
    for pid in ordered_ids:
        lons = [float(m[pid]["longitude"]) for m in by_id_list]
        base = lons[0]
        rel = [((lon - base + 180.0) % 360.0) - 180.0 for lon in lons]
        signs: list[str] = []
        for m in by_id_list:
            s = str(m[pid]["sign"])
            if s not in signs:
                signs.append(s)
        inv_sign = signs[0] if len(signs) == 1 else None
        planets_out.append(
            {
                "id": pid,
                "longitude": None,
                "longitude_range": {
                    "min": normalize_angle(base + min(rel)),
                    "max": normalize_angle(base + max(rel)),
                    "span_degrees": round(max(rel) - min(rel), 6),
                },
                "sign": inv_sign,
                "sign_zh": SIGN_LABELS_ZH[inv_sign] if inv_sign else None,
                "sign_invariant": len(signs) == 1,
                "sign_candidates": signs,
                "house": None,
                "element": ELEMENT_BY_SIGN[inv_sign] if inv_sign else None,
                "modality": MODALITY_BY_SIGN[inv_sign] if inv_sign else None,
            }
        )
    sample_profile = sample_charts[0]["chart_profile"]
    profile = {
        key: sample_profile[key]
        for key in (
            "chart_type",
            "zodiac",
            "zodiac_label_zh",
            "coordinate_precision",
            "node_mode",
            "tradition",
            "engine_precision",
            "engine_backend",
            "ephemeris_model",
            "calendar",
            "time_scale",
            "aspect_policy",
            "high_latitude_fallback",
        )
        if key in sample_profile
    }
    profile.update(house_system=None, birth_time_unknown=True)
    person_info = dict(sample_charts[0]["person_info"])
    person_info["birth_datetime"] = (
        f"{birth_info.local_datetime.strftime('%Y-%m-%d')} (birth_time_unknown)"
    )
    person_info["utc_datetime"] = None
    return {
        "status": "partial",
        "person_info": person_info,
        "chart_profile": profile,
        "planets": planets_out,
        "angles": None,
        "houses": None,
    }


def build_unknown_time_relative_payload(
    *,
    inner_samples: list[AstroBirthInfo | GeocentricBirthInfo],
    outer_samples: list[AstroBirthInfo | GeocentricBirthInfo],
    inner_unknown: bool,
    outer_unknown: bool,
    relative_mode: str | None = None,
    hsys: str = "placidus",
    zodiacal: int = 0,
    davison_variant: str = "uncorrected",
    composite_house_method: str = "mc_latitude",
    high_latitude_fallback: str = "error",
) -> dict[str, Any]:
    """Compute invariant synastry and bounded slow-planet facts when >=1 birth time is unknown."""
    del composite_house_method
    if not inner_unknown and not outer_unknown:
        inner_b = inner_samples[0]
        outer_b = outer_samples[0]
        assert isinstance(inner_b, AstroBirthInfo) and isinstance(
            outer_b, AstroBirthInfo
        )
        return build_relative_payload(
            inner_b,
            outer_b,
            relative_mode=relative_mode,
            hsys=hsys,
            zodiacal=zodiacal,
            davison_variant=davison_variant,
            high_latitude_fallback=high_latitude_fallback,
        )
    for sample in (*inner_samples, *outer_samples):
        require_resolved_birth_timezone(sample.timezone_source)
    normalized_mode = _normalize_relative_mode(relative_mode)
    if normalized_mode == "composite_tertiary":
        raise ValueError(
            "composite_tertiary requires analysis_datetime via build_composite_tertiary_payload"
        )
    if davison_variant not in DAVISON_VARIANTS:
        raise ValueError("davison_variant必须为uncorrected、corrected或spherical")
    if (
        normalized_mode not in {"timespace", "marks"}
        and davison_variant != "uncorrected"
    ):
        raise ValueError("davison_variant仅适用于TimeSpace和Marks，不能静默忽略")
    relative_house_system = _resolve_relative_house_system(hsys)
    zodiacal_info = _resolve_relative_zodiacal_mode(zodiacal)

    inner_charts = [
        _build_relative_base_chart(
            s,
            house_system_info=relative_house_system,
            zodiacal_info=zodiacal_info,
            high_latitude_fallback=high_latitude_fallback,
        )
        for s in inner_samples
    ]
    outer_charts = [
        _build_relative_base_chart(
            s,
            house_system_info=relative_house_system,
            zodiacal_info=zodiacal_info,
            high_latitude_fallback=high_latitude_fallback,
        )
        for s in outer_samples
    ]
    inner_points_list = [
        list(c["planets"]) if inner_unknown else _synastry_points(c)
        for c in inner_charts
    ]
    outer_points_list = [
        list(c["planets"]) if outer_unknown else _synastry_points(c)
        for c in outer_charts
    ]

    aspect_map: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    total_pairs = len(inner_points_list) * len(outer_points_list)
    for ip, op in product(inner_points_list, outer_points_list):
        directional = _build_directional_relative_aspects(ip, op)
        flat = _flatten_directional_relative_aspects(
            directional, source_key="source", target_key="target"
        )
        for row in flat:
            key = (str(row["source"]), str(row["target"]), str(row["aspect"]))
            aspect_map.setdefault(key, []).append(row)

    invariant_synastry: list[dict[str, Any]] = []
    time_sensitive_aspects: list[dict[str, Any]] = []
    for (src, tgt, asp), hits in aspect_map.items():
        orbs = [float(h["orb"]) for h in hits]
        entry = {
            "source": src,
            "source_chart": "inner",
            "target": tgt,
            "target_chart": "outer",
            "aspect": asp,
            "orb": min(orbs),
            "orb_range": {"min": min(orbs), "max": max(orbs)},
            "invariant": len(hits) == total_pairs,
        }
        if len(hits) == total_pairs:
            invariant_synastry.append(entry)
        else:
            time_sensitive_aspects.append(entry)
    invariant_synastry.sort(
        key=lambda r: (float(r["orb"]), str(r["source"]), str(r["target"]))
    )
    time_sensitive_aspects.sort(
        key=lambda r: (float(r["orb"]), str(r["source"]), str(r["target"]))
    )

    inner_summary = (
        _aggregate_unknown_party_chart(inner_charts, inner_samples[0])
        if inner_unknown
        else inner_charts[0]
    )
    outer_summary = (
        _aggregate_unknown_party_chart(outer_charts, outer_samples[0])
        if outer_unknown
        else outer_charts[0]
    )
    primary_layer = {
        "compare": "directional_synastry",
        "composite": "composite_chart",
        "influence": "influence_chart_pair",
        "timespace": "timespace_chart",
        "marks": "marks_chart_pair",
    }[normalized_mode]
    engine_profile = _derive_engine_profile(
        inner_charts[0]["chart_profile"],
        outer_charts[0]["chart_profile"],
    )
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
        "mode_status": "partial_birth_time_unknown",
        "derivation_policy": {
            "method_id": "unknown_birth_time_day_sampling",
            "time_policy": "civil_day_00_06_12_18_2359",
            "positions_from_single_instant": False,
        },
        "relative_midpoint_policy": (
            "unrounded shorter-arc points; exact diametric pairs retain both undecided candidates"
        ),
    }
    if normalized_mode in {"timespace", "marks"}:
        relationship_profile["davison_variant"] = davison_variant

    def _aggregate_slow_samples(samples: list[dict[str, Any]]) -> dict[str, Any]:
        if not samples:
            return {"status": "partial", "planets": [], "angles": None, "houses": None}
        by_id = [{str(p["id"]): p for p in c["planets"]} for c in samples]
        agg_planets: list[dict[str, Any]] = []
        for p in samples[0]["planets"]:
            pid = str(p["id"])
            if pid == "moon":
                continue
            lons = [float(m[pid]["longitude"]) for m in by_id]
            base = lons[0]
            rel = [((lon - base + 180.0) % 360.0) - 180.0 for lon in lons]
            signs = list(dict.fromkeys(str(m[pid]["sign"]) for m in by_id))
            inv_sign = signs[0] if len(signs) == 1 else None
            agg_planets.append(
                {
                    "id": pid,
                    "longitude": None,
                    "longitude_range": {
                        "min": normalize_angle(base + min(rel)),
                        "max": normalize_angle(base + max(rel)),
                        "span_degrees": round(max(rel) - min(rel), 6),
                    },
                    "sign": inv_sign,
                    "sign_invariant": len(signs) == 1,
                    "sign_candidates": signs,
                    "house": None,
                }
            )
        return {
            "status": "partial",
            "planets": agg_planets,
            "angles": None,
            "houses": None,
        }

    unavailable = ["angles", "houses", "in_to_out_midpoint", "out_to_in_midpoint"]
    mode_extras: dict[str, Any] = {}
    if normalized_mode in {"composite", "timespace", "marks"}:
        unavailable.extend(["chart.angles", "chart.houses", "moon_exact_longitude"])
        if normalized_mode == "marks":
            inner_mark_samples: list[dict[str, Any]] = []
            outer_mark_samples: list[dict[str, Any]] = []
            for ib, ob in product(inner_samples, outer_samples):
                if not isinstance(ib, AstroBirthInfo) or not isinstance(
                    ob, AstroBirthInfo
                ):
                    raise ValueError(
                        f"relative_mode={normalized_mode!r} 需要双方经纬度坐标"
                    )
                rb, _ = davison_birth(ib, ob, variant=davison_variant)
                inner_mb, _ = davison_birth(ib, rb, variant=davison_variant)
                outer_mb, _ = davison_birth(ob, rb, variant=davison_variant)
                inner_mark_samples.append(
                    _build_relative_base_chart(
                        inner_mb,
                        house_system_info=relative_house_system,
                        zodiacal_info=zodiacal_info,
                        high_latitude_fallback=high_latitude_fallback,
                    )
                )
                outer_mark_samples.append(
                    _build_relative_base_chart(
                        outer_mb,
                        house_system_info=relative_house_system,
                        zodiacal_info=zodiacal_info,
                        high_latitude_fallback=high_latitude_fallback,
                    )
                )
            if inner_mark_samples and outer_mark_samples:
                mode_extras["marks_charts"] = {
                    "inner": _aggregate_slow_samples(inner_mark_samples),
                    "outer": _aggregate_slow_samples(outer_mark_samples),
                }
        else:
            slow_samples: list[dict[str, Any]] = []
            if normalized_mode == "composite":
                inner_lat = getattr(inner_samples[0], "latitude", None)
                outer_lat = getattr(outer_samples[0], "latitude", None)
                mid_lat = (
                    (inner_lat + outer_lat) / 2.0
                    if inner_lat is not None and outer_lat is not None
                    else None
                )
                for ic, oc in product(inner_charts, outer_charts):
                    comp = _composite_chart(
                        ic,
                        oc,
                        house_system=relative_house_system["key"],
                        zodiacal_info=zodiacal_info,
                        composite_house_method="mc_latitude",
                        midpoint_latitude=mid_lat,
                        high_latitude_fallback=high_latitude_fallback,
                    )
                    slow_samples.append(comp)
            else:
                for ib, ob in product(inner_samples, outer_samples):
                    if not isinstance(ib, AstroBirthInfo) or not isinstance(
                        ob, AstroBirthInfo
                    ):
                        raise ValueError(
                            f"relative_mode={normalized_mode!r} 需要双方经纬度坐标"
                        )
                    rb, _ = davison_birth(ib, ob, variant=davison_variant)
                    ts = _build_relative_base_chart(
                        rb,
                        house_system_info=relative_house_system,
                        zodiacal_info=zodiacal_info,
                        high_latitude_fallback=high_latitude_fallback,
                    )
                    slow_samples.append(ts)
            if slow_samples:
                mode_extras["chart"] = _aggregate_slow_samples(slow_samples)

    return {
        "status": "partial",
        "relationship_profile": relationship_profile,
        "coverage": {
            "mode": "birth_time_unknown",
            "inner_birth_time_unknown": inner_unknown,
            "outer_birth_time_unknown": outer_unknown,
            "inner_sample_count": len(inner_charts),
            "outer_sample_count": len(outer_charts),
        },
        "unavailable_fields": unavailable,
        "inner_chart": inner_summary,
        "outer_chart": outer_summary,
        "synastry_aspects": invariant_synastry,
        "time_sensitive_aspects": time_sensitive_aspects,
        **mode_extras,
    }
