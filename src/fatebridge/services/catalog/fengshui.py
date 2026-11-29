"""Fengshui tool declarations, per-tool schemas (<6 KB), and default_omit views."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_request, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    EvidenceView,
    EvidenceViews,
    ServiceResult,
    ToolSpec,
)
from fatebridge.core.reproducibility import ReproducibilityPolicy

if TYPE_CHECKING:
    from pydantic import BaseModel


def detect_fengshui_approximate(record: ServiceResult) -> bool:
    """Identify a degraded Feng Shui solar-term computation record."""
    return (
        record.get("approximate") is True
        and isinstance(record.get("provider"), str)
        and isinstance(record.get("moment"), str)
        and "precision_scope" in record
    )


def _load_fengshui_model(model_name: str) -> type[BaseModel]:
    from fatebridge.core.fengshui import models

    model: type[BaseModel] = getattr(models, model_name)
    return model


_XUANKONG_NATAL_OMIT: tuple[str, ...] = (
    "layers.xuankong_natal.period_context.timing",
    "layers.xuankong_natal.chart.flight_details",
    "layers.xuankong_natal.chart.structure.classical_patterns",
    "layers.xuankong_natal.chart.structure.combination_of_ten",
    "layers.xuankong_natal.candidates.*.flight_details",
    "layers.xuankong_natal.candidates.*.structure.classical_patterns",
    "layers.xuankong_natal.candidates.*.structure.combination_of_ten",
    "layers.xuankong_natal.interpretation.candidates.*.palaces",
)


def _build_fengshui_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    parts: list[str] = []
    layers = delivered.get("layers")
    if isinstance(layers, Mapping):
        for name, layer in layers.items():
            if not isinstance(layer, Mapping):
                continue
            layer_status = layer.get("status")
            periods = layer.get("periods")
            if isinstance(layer_status, str):
                label = f"{name}: {layer_status}"
                if isinstance(periods, list):
                    label = f"{label} ({len(periods)} periods)"
                parts.append(label)
            else:
                parts.append(str(name))
    layout = delivered.get("layout_analysis")
    if isinstance(layout, Mapping):
        layout_status = layout.get("status")
        parts.append(
            f"layout: {layout_status}" if isinstance(layout_status, str) else "layout"
        )
    xuankong = layers.get("xuankong_natal") if isinstance(layers, Mapping) else None
    if isinstance(xuankong, Mapping):
        city_gate = xuankong.get("city_gate_analysis")
        if isinstance(city_gate, Mapping):
            cg_status = city_gate.get("status")
            parts.append(
                f"city_gate: {cg_status}" if isinstance(cg_status, str) else "city_gate"
            )
    if parts:
        return "；".join(parts)
    status = delivered.get("status")
    return f"status: {status}" if isinstance(status, str) else "fengshui"


def _merge_views(
    existing: EvidenceViews | None,
    additions: EvidenceViews,
    *,
    fallback_purposes: Mapping[str, str] | None = None,
) -> EvidenceViews:
    merged: EvidenceViews = {}
    if existing:
        for name, view in existing.items():
            copy_view: EvidenceView = {
                **view,
                "fields": list(view["fields"]),
            }
            if not copy_view.get("purpose"):
                if fallback_purposes and name in fallback_purposes:
                    copy_view["purpose"] = fallback_purposes[name]
                elif isinstance(copy_view.get("scope"), str):
                    copy_view["purpose"] = copy_view["scope"].split("。", 1)[0]
            merged[name] = copy_view
    for name, view in additions.items():
        if name not in merged:
            merged[name] = {**view, "fields": list(view["fields"])}
    return merged


def _minggua_views(existing: EvidenceViews | None) -> EvidenceViews:
    return _merge_views(
        existing,
        {
            "time_context": {
                "purpose": "出生换年历法与节气边界时序依据",
                "fields": [
                    "status",
                    "layers.minggua.time_context",
                    "layers.minggua.missing_inputs",
                ],
            }
        },
    )


def _bazhai_views(existing: EvidenceViews | None) -> EvidenceViews:
    return _merge_views(
        existing,
        {
            "house_details": {
                "purpose": "宅坐山方位细节、二十四山兼向与八宫宅盘",
                "fields": [
                    "status",
                    "layers.bazhai.house",
                    "layers.bazhai.yangzhai_sanyao",
                ],
            },
            "occupant_sectors": {
                "purpose": "各住户命卦八方星宫生克详情",
                "fields": ["status", "layers.bazhai.occupants"],
            },
            "conflicts": {
                "purpose": "宅盘与住户、住户之间八方吉凶分歧对照",
                "fields": ["status", "conflicts"],
            },
        },
    )


def _jinsuo_views(existing: EvidenceViews | None) -> EvidenceViews:
    return _merge_views(
        existing,
        {
            "twenty_four_mountains": {
                "purpose": "金锁玉关二十四山砂水偏好完整对照表",
                "fields": [
                    "status",
                    "layers.jinsuo.twenty_four_mountains",
                    "layers.jinsuo.feature_findings",
                ],
            }
        },
    )


def _annual_stars_views(existing: EvidenceViews | None) -> EvidenceViews:
    return _merge_views(
        existing,
        {
            "flight_timing": {
                "purpose": "飞星入中顺飞轨迹与立春交节时刻详情",
                "fields": [
                    "status",
                    "layers.annual_stars.time_context",
                    "layers.annual_stars.flight_path",
                ],
            },
            "window_periods": {
                "when": "传入 window_start 或 window_end 扫描多年时",
                "purpose": "时间窗口内逐年紫白九宫盘面",
                "fields": ["status", "layers.annual_stars.periods"],
            },
        },
    )


def _monthly_stars_views(existing: EvidenceViews | None) -> EvidenceViews:
    return _merge_views(
        existing,
        {
            "flight_timing": {
                "purpose": "月紫白飞星轨迹与十二节交节时刻详情",
                "fields": [
                    "status",
                    "layers.monthly_stars.time_context",
                    "layers.monthly_stars.flight_path",
                ],
            },
            "daily_hourly_palaces": {
                "when": "传入 query_at 且 include_daily_hourly=True 时",
                "purpose": "日紫白与时紫白九宫完整飞星盘面",
                "fields": [
                    "status",
                    "layers.monthly_stars.daily_stars",
                    "layers.monthly_stars.hourly_stars",
                ],
            },
            "window_periods": {
                "when": "传入 window_start 或 window_end 扫描多月时",
                "purpose": "时间窗口内逐月紫白九宫盘面",
                "fields": ["status", "layers.monthly_stars.periods"],
            },
        },
    )


def _xuankong_views(existing: EvidenceViews | None) -> EvidenceViews:
    return _merge_views(
        existing,
        {
            "natal_candidates": {
                "purpose": "玄空宅盘定运、朝向与全部候选盘",
                "fields": [
                    "status",
                    "layers.xuankong_natal.status",
                    "layers.xuankong_natal.period_context",
                    "layers.xuankong_natal.orientation_context",
                    "layers.xuankong_natal.candidates",
                    "layers.xuankong_natal.missing_inputs",
                ],
            },
            "natal_patterns": {
                "purpose": "玄空宅盘格局与原典数字对照",
                "fields": [
                    "status",
                    "layers.xuankong_natal.status",
                    "layers.xuankong_natal.period_context",
                    "layers.xuankong_natal.orientation_context",
                    "layers.xuankong_natal.chart",
                    "layers.xuankong_natal.candidates",
                    "layers.xuankong_natal.missing_inputs",
                ],
            },
            "natal_interpretation": {
                "when": '传入 interpretation 参数（如 {"current_period_number": 9}）时',
                "purpose": "玄空有限解释与各候选九宫当令",
                "fields": [
                    "status",
                    "layers.xuankong_natal.status",
                    "layers.xuankong_natal.interpretation",
                    "layers.xuankong_natal.missing_inputs",
                ],
            },
        },
        fallback_purposes={
            "natal_candidates": "玄空宅盘定运、朝向与全部候选盘",
            "natal_patterns": "玄空宅盘格局与原典数字对照",
            "natal_interpretation": "玄空有限解释与各候选九宫当令",
        },
    )


def _assess_views(existing: EvidenceViews | None) -> EvidenceViews:
    return _merge_views(
        existing,
        {
            "layout_details": {
                "purpose": "布局调整候选方位、五行生克关系与吉凶分歧",
                "fields": ["status", "layout_analysis", "conflicts"],
            },
            "bazhai_details": {
                "purpose": "八宅宅盘八方星宫、住户命卦盘及摆位明细",
                "fields": ["status", "layers.bazhai"],
            },
            "jinsuo_details": {
                "purpose": "金锁玉关二十四山偏好表与逐项特征判定",
                "fields": ["status", "layers.jinsuo"],
            },
            "annual_stars_details": {
                "purpose": "流年九宫紫白盘面、飞星轨迹与立春交节时刻",
                "fields": ["status", "layers.annual_stars"],
            },
            "monthly_stars_details": {
                "when": "传入 query_at 或 monthly 且 methods 包含 monthly_stars 时",
                "purpose": "流月、日、时九宫紫白盘面与交节时刻详情",
                "fields": ["status", "layers.monthly_stars"],
            },
            "natal_candidates": {
                "when": "传入 built_year 且 methods 包含 xuankong_natal 时",
                "purpose": "玄空宅盘候选星盘与定运朝向依据",
                "fields": [
                    "status",
                    "layers.xuankong_natal.status",
                    "layers.xuankong_natal.period_context",
                    "layers.xuankong_natal.orientation_context",
                    "layers.xuankong_natal.candidates",
                    "layers.xuankong_natal.missing_inputs",
                ],
            },
            "natal_patterns": {
                "when": "传入 built_year 且 methods 包含 xuankong_natal 时",
                "purpose": "玄空宅盘格局与挨星盘面",
                "fields": [
                    "status",
                    "layers.xuankong_natal.status",
                    "layers.xuankong_natal.period_context",
                    "layers.xuankong_natal.orientation_context",
                    "layers.xuankong_natal.chart",
                    "layers.xuankong_natal.candidates",
                    "layers.xuankong_natal.missing_inputs",
                ],
            },
            "natal_interpretation": {
                "when": "传入 xuankong.interpretation 且 methods 包含 xuankong_natal 时",
                "purpose": "玄空有限解释与各候选九宫当令",
                "fields": [
                    "status",
                    "layers.xuankong_natal.status",
                    "layers.xuankong_natal.interpretation",
                    "layers.xuankong_natal.missing_inputs",
                ],
            },
        },
    )


_EVIDENCE_VIEWS_BUILDERS = {
    "minggua": _minggua_views,
    "bazhai": _bazhai_views,
    "jinsuo": _jinsuo_views,
    "annual_stars": _annual_stars_views,
    "monthly_stars": _monthly_stars_views,
    "xuankong_house_chart": _xuankong_views,
    "assess": _assess_views,
}


def _build_fengshui_specs() -> list[ToolSpec]:
    specs: list[ToolSpec] = []
    for public_name, label, service, req_model, out_model, summary, default_omit in (
        (
            "directions",
            "风水方位",
            "calculate_directions",
            "DirectionsRequest",
            "DirectionsOutput",
            "后天八卦方位、空亡兼向细分；可选 WMM2025/IGRF-14(1900-2030) 地磁换算候选。",
            (),
        ),
        (
            "minggua",
            "风水命卦",
            "calculate_minggua",
            "MingguaRequest",
            "MingguaOutput",
            "住户命卦及个人八方关系；布局分析请用 fengshui_assess 的 analyze_layout。",
            ("layers.minggua.time_context.timing",),
        ),
        (
            "bazhai",
            "八宅风水",
            "calculate_bazhai",
            "BazhaiRequest",
            "BazhaiOutput",
            "八宅坐山宅盘、逐人命盘、游年星宫生克与阳宅三要（门主灶）。",
            (
                "conflicts",
                "layers.bazhai.house.sitting_bearing",
                "layers.bazhai.occupants.*.time_context.timing",
                "layers.bazhai.occupants.*.candidates.*.sectors",
            ),
        ),
        (
            "jinsuo",
            "金锁玉关",
            "calculate_jinsuo",
            "JinsuoRequest",
            "JinsuoOutput",
            "金锁玉关八宫与二十四山砂水偏好及逐项特征判定。",
            ("layers.jinsuo.twenty_four_mountains",),
        ),
        (
            "annual_stars",
            "流年飞星",
            "calculate_annual_stars",
            "AnnualRequest",
            "AnnualStarsOutput",
            "立春换年的年度九宫紫白飞星及岁煞（太岁/岁破/三煞/五黄/二黑）。",
            (
                "layers.annual_stars.time_context.timing",
                "layers.annual_stars.flight_path",
            ),
        ),
        (
            "monthly_stars",
            "流月飞星",
            "calculate_monthly_stars",
            "MonthlyRequest",
            "MonthlyStarsOutput",
            "十二节换月九宫紫白飞星，并支持日紫白、时紫白计算。",
            (
                "layers.monthly_stars.time_context.timing",
                "layers.monthly_stars.flight_path",
                "layers.monthly_stars.daily_stars.palaces",
                "layers.monthly_stars.hourly_stars.palaces",
            ),
        ),
        (
            "xuankong_house_chart",
            "玄空宅盘",
            "calculate_xuankong_natal",
            "XuankongRequest",
            "XuankongOutput",
            "中州派玄空运山向宅盘、空亡兼向、连珠三般卦、七星打劫、令星入囚与正副城门。",
            _XUANKONG_NATAL_OMIT,
        ),
        (
            "assess",
            "风水布局评估",
            "calculate_fengshui_assessment",
            "AssessRequest",
            "AssessOutput",
            "家居风水多层合参主入口（八宅/金锁/玄空/年/月/日/时紫白四层叠盘）。",
            (
                "conflicts",
                "layers.bazhai.house.sitting_bearing",
                "layers.bazhai.house.sectors",
                "layers.bazhai.house_candidates.*.sectors",
                "layers.bazhai.occupants.*.time_context.timing",
                "layers.bazhai.occupants.*.candidates.*.sectors",
                "layers.bazhai.placement_findings",
                "layers.jinsuo.twenty_four_mountains",
                "layers.jinsuo.feature_findings",
                "layers.annual_stars.time_context.timing",
                "layers.annual_stars.palaces",
                "layers.annual_stars.flight_path",
                "layers.monthly_stars.time_context.timing",
                "layers.monthly_stars.palaces",
                "layers.monthly_stars.flight_path",
                "layers.monthly_stars.daily_stars.palaces",
                "layers.monthly_stars.hourly_stars.palaces",
                *_XUANKONG_NATAL_OMIT,
                "layout_analysis.adjustment_options",
                "layout_analysis.element_relationships",
            ),
        ),
    ):
        tool_name = f"fengshui_{public_name}"
        if public_name == "minggua":
            batch_policy = BatchInputPolicy(subject_mode="exclusive_birth_record")
        elif public_name in {"bazhai", "assess"}:
            batch_policy = BatchInputPolicy(
                subject_mode="subject_list", list_field="occupants"
            )
        else:
            batch_policy = BatchInputPolicy()
        required_output_fields = (
            ("status", "coverage")
            if public_name == "assess"
            else ("status", "layers", "coverage")
        )
        specs.append(
            ToolSpec(
                name=tool_name,
                bind=bind_request(service_ref("fatebridge.services.fengshui", service)),
                request_model_loader=partial(_load_fengshui_model, req_model),
                output_model_loader=partial(_load_fengshui_model, out_model),
                required_output_fields=required_output_fields,
                summary=summary,
                operation_label_zh=label,
                family="fengshui",
                rest_path="/api/fengshui/" + public_name.replace("_", "-"),
                cli_request_file=True,
                default_omit=default_omit,
                evidence_views_builder=_EVIDENCE_VIEWS_BUILDERS.get(public_name),
                summary_builder=_build_fengshui_summary,
                reproducibility=ReproducibilityPolicy(),
                approximate_record=detect_fengshui_approximate,
                batch_policy=batch_policy,
            )
        )
    return specs


SPECS: list[ToolSpec] = _build_fengshui_specs()
