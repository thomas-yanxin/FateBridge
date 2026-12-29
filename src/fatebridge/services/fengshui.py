"""Feng Shui services: clean multi-layer structural calculation and composition."""

from __future__ import annotations

from collections.abc import Mapping
from itertools import combinations
from typing import Any

from fatebridge.core.fengshui.assess import analyze_layout
from fatebridge.core.fengshui.bazhai import bazhai, minggua
from fatebridge.core.fengshui.calendar import normalize_approximate_resolution
from fatebridge.core.fengshui.directions import bearing_context, raw_rule_data
from fatebridge.core.fengshui.geomagnetic import geomagnetic_reference
from fatebridge.core.fengshui.jinsuo import jinsuo
from fatebridge.core.fengshui.models import (
    AnnualRequest,
    AssessRequest,
    BazhaiRequest,
    DirectionsRequest,
    FengshuiSchoolAnalysisRequest,
    FlyingStarsRequest,
    JinsuoRequest,
    MingguaRequest,
    MonthlyRequest,
    Placement,
    XuankongRequest,
)
from fatebridge.core.fengshui.xuankong import (
    XuankongNatalResult,
    analyze_natal_interpretation,
    xuankong_natal,
)
from fatebridge.core.fengshui.zibai import (
    annual_stars,
    build_palace_overlay,
    monthly_stars,
)


def _normalize_layer_resolutions(node: Any) -> Any:
    if isinstance(node, dict):
        updated = {key: _normalize_layer_resolutions(val) for key, val in node.items()}
        return normalize_approximate_resolution(updated)
    if isinstance(node, list):
        return [_normalize_layer_resolutions(item) for item in node]
    return node


def compose_fengshui_result(
    layers: dict[str, Any],
    conflicts: list[dict[str, object]],
    layout: Mapping[str, object] | None = None,
    palace_overlay: Mapping[str, object] | None = None,
) -> dict[str, object]:
    layers = _normalize_layer_resolutions(layers)
    missing = [m for layer in layers.values() for m in layer["missing_inputs"]]
    status = "partial" if missing else "complete"
    natal_selected = "xuankong_natal" in layers

    coverage: dict[str, object] = {
        "implemented_layers": list(layers),
        "missing_inputs": missing,
        "unavailable_layers": [
            n
            for n in raw_rule_data("unavailable_layers")
            if n not in {"xuankong_natal", "monthly_stars"}
        ],
        "not_requested_layers": [
            n
            for n in (
                "bazhai",
                "jinsuo",
                "annual_stars",
                "monthly_stars",
                "xuankong_natal",
            )
            if n not in layers
        ],
    }

    result: dict[str, object] = {
        "analysis_type": "家居风水分层计算" if natal_selected else "家居风水基础计算",
        "engine": (
            "fatebridge-fengshui-natal-v1"
            if natal_selected
            else "fatebridge-fengshui-foundation-v1"
        ),
        "status": status,
        "layers": layers,
        "coverage": coverage,
        "conflicts": conflicts,
    }
    if palace_overlay is not None:
        result["palace_overlay"] = palace_overlay
    if layout is not None:
        result["layout_analysis"] = layout
        raw_layout_missing = layout.get("missing_inputs")
        if isinstance(raw_layout_missing, (list, tuple)):
            for m in raw_layout_missing:
                if m not in missing:
                    missing.append(m)
        coverage["requested_analysis_status"] = (
            "partial"
            if status == "partial" or layout["status"] == "partial"
            else "complete"
        )

    interpretation = layers.get("xuankong_natal", {}).get("interpretation")
    if interpretation is not None:
        coverage["natal_interpretation_status"] = interpretation["status"]
        raw_interp_missing = interpretation.get("missing_inputs")
        if isinstance(raw_interp_missing, (list, tuple)):
            for m in raw_interp_missing:
                if m not in missing:
                    missing.append(m)
        coverage["requested_analysis_status"] = (
            "partial"
            if interpretation["status"] == "partial"
            or coverage.get("requested_analysis_status", status) == "partial"
            else "complete"
        )

    city_gate = layers.get("xuankong_natal", {}).get("city_gate_analysis")
    if city_gate is not None:
        coverage["city_gate_status"] = city_gate["status"]
        raw_cg_missing = city_gate.get("missing_inputs")
        if isinstance(raw_cg_missing, (list, tuple)):
            for m in raw_cg_missing:
                if m not in missing:
                    missing.append(m)
        coverage["requested_analysis_status"] = (
            "partial"
            if city_gate["status"] == "partial"
            or coverage.get("requested_analysis_status", status) == "partial"
            else "complete"
        )

    if missing or coverage.get("requested_analysis_status") == "partial":
        result["status"] = "partial"
        coverage["missing_inputs"] = missing

    return result


def calculate_directions(request: DirectionsRequest) -> dict[str, object]:
    bearing: dict[str, object] = {}
    if request.bearing_degrees is not None:
        assert request.north_reference is not None
        bearing = dict(
            bearing_context(request.bearing_degrees, request.north_reference)
        )
    result: dict[str, object] = {
        "status": "complete",
        "directions": raw_rule_data("directions"),
        "missing_inputs": [],
        "bearing": bearing,
    }
    if request.geomagnetic_reference is not None:
        result["geomagnetic_reference"] = geomagnetic_reference(
            request.geomagnetic_reference,
            request.bearing_degrees,
            request.north_reference,
        )
    return compose_fengshui_result({"directions": result}, [])


def calculate_minggua(request: MingguaRequest) -> dict[str, object]:
    return compose_fengshui_result({"minggua": minggua(request)}, [])


def calculate_bazhai(request: BazhaiRequest) -> dict[str, object]:
    layer = bazhai(request)
    return compose_fengshui_result({"bazhai": layer}, _differences({"bazhai": layer}))


def calculate_jinsuo(request: JinsuoRequest) -> dict[str, object]:
    return compose_fengshui_result({"jinsuo": jinsuo(request)}, [])


def calculate_annual_stars(request: AnnualRequest) -> dict[str, object]:
    return compose_fengshui_result({"annual_stars": annual_stars(request)}, [])


def calculate_monthly_stars(request: MonthlyRequest) -> dict[str, object]:
    return compose_fengshui_result({"monthly_stars": monthly_stars(request)}, [])


def _natal_layer(
    request: XuankongRequest, placements: list[Placement] | None = None
) -> XuankongNatalResult:
    layer = xuankong_natal(request)
    if request.interpretation is not None:
        layer["interpretation"] = analyze_natal_interpretation(
            request.interpretation, layer, placements or []
        )
    return layer


def calculate_xuankong_natal(request: XuankongRequest) -> dict[str, object]:
    return compose_fengshui_result({"xuankong_natal": _natal_layer(request)}, [])


def calculate_flying_stars(request: FlyingStarsRequest) -> dict[str, object]:
    if request.scope == "annual":
        return calculate_annual_stars(request.to_annual_request())
    if request.scope == "monthly":
        return calculate_monthly_stars(request.to_monthly_request())
    return calculate_xuankong_natal(request.to_xuankong_request())


def calculate_school_analysis(
    request: FengshuiSchoolAnalysisRequest,
) -> dict[str, object]:
    if request.school == "bazhai":
        return calculate_bazhai(request.to_bazhai_request())
    return calculate_jinsuo(request.to_jinsuo_request())


def _differences(layers: dict[str, Any]) -> list[dict[str, object]]:
    differences: list[dict[str, object]] = []
    bazhai_layer = layers.get("bazhai", {})
    charts = []
    if bazhai_layer.get("house"):
        house = bazhai_layer["house"]
        charts.append((house["object_id"], "house", house["sectors"]))
    for occupant in bazhai_layer.get("occupants", []):
        if occupant["status"] == "complete":
            charts.append(
                (
                    occupant["subject_id"],
                    "occupant",
                    occupant["candidates"][0]["sectors"],
                )
            )
    directions = raw_rule_data("directions")
    for a, b in combinations(charts, 2):
        for direction in directions:
            first, second = a[2][direction]["star"], b[2][direction]["star"]
            if first["polarity"] != second["polarity"]:
                differences.append(
                    {
                        "kind": (
                            "personal_direction_difference"
                            if a[1] == b[1] == "occupant"
                            else "house_person_scope_difference"
                        ),
                        "direction": direction,
                        "entries": [
                            {
                                "subject_id": c[0],
                                "star": c[2][direction]["star"]["name"],
                                "polarity": c[2][direction]["star"]["polarity"],
                            }
                            for c in (a, b)
                        ],
                    }
                )
    return differences


def calculate_fengshui_assessment(request: AssessRequest) -> dict[str, object]:
    layers: dict[str, Any] = {}
    if "bazhai" in request.selected_methods:
        layers["bazhai"] = bazhai(request)
    if "jinsuo" in request.selected_methods:
        layers["jinsuo"] = jinsuo(JinsuoRequest(features=request.features))
    if "annual_stars" in request.selected_methods:
        layers["annual_stars"] = annual_stars(
            AnnualRequest(
                effective_year=request.effective_year,
                analysis_datetime=(
                    None
                    if request.effective_year is not None
                    else request.analysis_datetime
                ),
                analysis_timezone=request.analysis_timezone,
            )
        )
    if "xuankong_natal" in request.selected_methods:
        if request.xuankong is None:
            natal = XuankongRequest(house=request.house)
        elif request.xuankong.house is None and request.house is not None:
            natal = XuankongRequest(
                house=request.house,
                period=request.xuankong.period,
                current_period_number=request.xuankong.current_period_number,
                interpretation=request.xuankong.interpretation,
                city_gate=request.xuankong.city_gate,
            )
        else:
            natal = request.xuankong
        layers["xuankong_natal"] = _natal_layer(natal, request.placements)
    if "monthly_stars" in request.selected_methods:
        monthly = request.monthly or MonthlyRequest(
            analysis_datetime=request.analysis_datetime,
            analysis_timezone=request.analysis_timezone,
        )
        layers["monthly_stars"] = monthly_stars(monthly)

    layers = {name: layers[name] for name in request.selected_methods}
    layout = analyze_layout(request, layers) if request.placements else None
    palace_overlay = build_palace_overlay(layers)
    diffs = _differences(layers)
    annual_layer = layers.get("annual_stars")
    monthly_layer = layers.get("monthly_stars")
    if isinstance(annual_layer, dict) and isinstance(monthly_layer, dict):
        ann_year = annual_layer.get("effective_year") or (
            annual_layer.get("year_basis", {}).get("effective_year")
            if isinstance(annual_layer.get("year_basis"), dict)
            else None
        )
        mon_year = (
            monthly_layer.get("effective_year")
            or (
                monthly_layer.get("time_context", {}).get("effective_solar_year")
                if isinstance(monthly_layer.get("time_context"), dict)
                else None
            )
            or (
                monthly_layer.get("month_basis", {}).get("effective_year")
                if isinstance(monthly_layer.get("month_basis"), dict)
                else None
            )
            or (
                monthly_layer.get("year_basis", {}).get("effective_year")
                if isinstance(monthly_layer.get("year_basis"), dict)
                else None
            )
        )
        if ann_year is not None and mon_year is not None and ann_year != mon_year:
            diffs.append(
                {
                    "type": "cross_layer_year_mismatch",
                    "layers": ["annual_stars", "monthly_stars"],
                    "annual_effective_year": ann_year,
                    "monthly_effective_year": mon_year,
                    "note": (
                        f"annual_stars 按 {ann_year} 年计算，而 monthly_stars 按 {mon_year} 年计算"
                        "（因显式传入的 effective_year 与 analysis_datetime 年份不同）。"
                    ),
                }
            )
    return compose_fengshui_result(
        layers, diffs, layout=layout, palace_overlay=palace_overlay
    )
