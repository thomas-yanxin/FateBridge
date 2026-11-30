"""Fengshui tool declarations, per-tool schemas (<6 KB), and default_omit views."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_request, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    InputMode,
    Intent,
    OmitView,
    ServiceResult,
    ToolSpec,
    ToolTier,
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


_XUANKONG_OMIT_VIEWS: dict[str, OmitView] = {
    "natal_candidates": OmitView(
        paths=(
            "layers.xuankong_natal.period_context.timing",
            "layers.xuankong_natal.candidates.*.flight_details",
            "layers.xuankong_natal.candidates.*.structure.classical_patterns",
            "layers.xuankong_natal.candidates.*.structure.combination_of_ten",
        ),
        purpose="展开玄空宅盘候选星盘的飞星轨迹、古典格局与合十明细。",
    ),
    "natal_patterns": OmitView(
        paths=(
            "layers.xuankong_natal.period_context.timing",
            "layers.xuankong_natal.chart.flight_details",
            "layers.xuankong_natal.chart.structure.classical_patterns",
            "layers.xuankong_natal.chart.structure.combination_of_ten",
            "layers.xuankong_natal.candidates.*.flight_details",
            "layers.xuankong_natal.candidates.*.structure.classical_patterns",
            "layers.xuankong_natal.candidates.*.structure.combination_of_ten",
        ),
        purpose="展开玄空主盘与候选盘的飞星轨迹、古典格局与合十对照。",
    ),
    "natal_interpretation": OmitView(
        paths=("layers.xuankong_natal.interpretation.candidates.*.palaces",),
        purpose="展开玄空有限解释中各候选盘的九宫当令明细。",
    ),
}


def _explicit_daily_hourly(request: BaseModel) -> bool:
    return "include_daily_hourly" in request.model_fields_set and bool(
        getattr(request, "include_daily_hourly", False)
    )


def _build_fengshui_specs() -> list[ToolSpec]:
    specs: list[ToolSpec] = []
    entries: tuple[
        tuple[
            str,
            str,
            str,
            str,
            str,
            str,
            tuple[Intent, ...],
            tuple[InputMode, ...],
            ToolTier,
            tuple[str, ...],
            dict[str, OmitView],
        ],
        ...,
    ] = (
        (
            "directions",
            "风水方位",
            "calculate_directions",
            "DirectionsRequest",
            "DirectionsOutput",
            "后天八卦方位、空亡兼向细分；可选 WMM2025/IGRF-14(1900-2030) 地磁换算候选。",
            ("spatial", "reference"),
            ("spatial", "reference_lookup"),
            "specialized",
            (
                "风水",
                "方位",
                "罗盘",
                "二十四山",
                "后天八卦",
                "空亡",
                "兼向",
                "地磁偏角",
                "朝向",
                "买房",
                "搬家",
                "租房",
                "户型",
                "办公",
                "工位",
                "布局",
                "无需生时",
                "fengshui",
                "directions",
                "compass",
                "house",
                "moving",
            ),
            {},
        ),
        (
            "minggua",
            "风水命卦",
            "calculate_minggua",
            "MingguaRequest",
            "MingguaOutput",
            "住户命卦及个人八方关系；布局分析请用 fengshui_assess 的 analyze_layout。",
            ("natal", "spatial"),
            ("birth_date_only", "spatial"),
            "primary",
            (
                "风水",
                "命卦",
                "东四命",
                "西四命",
                "个人八方",
                "未知时辰",
                "无需生时",
                "买房",
                "搬家",
                "租房",
                "户型",
                "办公",
                "工位",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "fengshui",
                "minggua",
                "house",
                "moving",
            ),
            {
                "time_context": OmitView(
                    paths=("layers.minggua.time_context.timing",),
                    purpose="出生换年历法与节气边界时序依据。",
                ),
            },
        ),
        (
            "bazhai",
            "八宅风水",
            "calculate_bazhai",
            "BazhaiRequest",
            "BazhaiOutput",
            "八宅坐山宅盘、逐人命盘、游年星宫生克与阳宅三要（门主灶）。",
            ("spatial",),
            ("spatial",),
            "specialized",
            (
                "风水",
                "八宅",
                "阳宅",
                "坐山",
                "游年",
                "阳宅三要",
                "门主灶",
                "东四宅",
                "西四宅",
                "买房",
                "搬家",
                "租房",
                "户型",
                "办公",
                "工位",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "无需生时",
                "fengshui",
                "bazhai",
                "house",
                "moving",
            ),
            {
                "house_details": OmitView(
                    paths=("layers.bazhai.house.sitting_bearing",),
                    purpose="宅坐山方位角细分与兼向详情。",
                ),
                "occupant_sectors": OmitView(
                    paths=(
                        "layers.bazhai.occupants.*.time_context.timing",
                        "layers.bazhai.occupants.*.candidates.*.sectors",
                    ),
                    purpose="各住户命卦换年时序与候选八方星宫生克详情。",
                ),
                "conflicts": OmitView(
                    paths=("conflicts",),
                    purpose="宅盘与住户、住户之间八方吉凶分歧对照。",
                ),
            },
        ),
        (
            "jinsuo",
            "金锁玉关",
            "calculate_jinsuo",
            "JinsuoRequest",
            "JinsuoOutput",
            "金锁玉关八宫与二十四山砂水偏好及逐项特征判定。",
            ("spatial",),
            ("spatial",),
            "specialized",
            (
                "风水",
                "金锁玉关",
                "金锁",
                "二十四山",
                "砂水",
                "阳宅",
                "买房",
                "搬家",
                "租房",
                "户型",
                "办公",
                "工位",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "无需生时",
                "fengshui",
                "jinsuo",
                "house",
                "moving",
            ),
            {
                "twenty_four_mountains": OmitView(
                    paths=("layers.jinsuo.twenty_four_mountains",),
                    purpose="金锁玉关二十四山砂水偏好完整对照表。",
                ),
            },
        ),
        (
            "annual_stars",
            "流年飞星",
            "calculate_annual_stars",
            "AnnualRequest",
            "AnnualStarsOutput",
            "立春换年的年度九宫紫白飞星及岁煞（太岁/岁破/三煞/五黄/二黑）。",
            ("spatial", "timing"),
            ("spatial", "event_clock"),
            "primary",
            (
                "风水",
                "流年飞星",
                "紫白飞星",
                "九宫飞星",
                "太岁",
                "岁破",
                "三煞",
                "五黄",
                "二黑",
                "今年运势",
                "流年",
                "运势",
                "买房",
                "搬家",
                "租房",
                "户型",
                "办公",
                "工位",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "无需生时",
                "fengshui",
                "annual stars",
                "flying stars",
                "house",
                "moving",
                "timing",
            ),
            {
                "flight_timing": OmitView(
                    paths=(
                        "layers.annual_stars.time_context.timing",
                        "layers.annual_stars.flight_path",
                    ),
                    purpose="飞星入中顺飞轨迹与立春交节时刻详情。",
                ),
            },
        ),
        (
            "monthly_stars",
            "流月飞星",
            "calculate_monthly_stars",
            "MonthlyRequest",
            "MonthlyStarsOutput",
            "十二节换月九宫紫白飞星，并支持日紫白、时紫白计算。",
            ("spatial", "timing"),
            ("spatial", "event_clock"),
            "specialized",
            (
                "风水",
                "流月飞星",
                "紫白飞星",
                "九宫飞星",
                "日紫白",
                "时紫白",
                "今年运势",
                "太岁",
                "买房",
                "搬家",
                "租房",
                "户型",
                "办公",
                "工位",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "无需生时",
                "fengshui",
                "monthly stars",
                "flying stars",
                "house",
                "moving",
                "timing",
            ),
            {
                "flight_timing": OmitView(
                    paths=(
                        "layers.monthly_stars.time_context.timing",
                        "layers.monthly_stars.flight_path",
                    ),
                    purpose="月紫白飞星轨迹与十二节交节时刻详情。",
                ),
                "daily_hourly_palaces": OmitView(
                    paths=(
                        "layers.monthly_stars.daily_stars.palaces",
                        "layers.monthly_stars.hourly_stars.palaces",
                    ),
                    purpose="日紫白与时紫白九宫完整飞星盘面。",
                    unomit_when=_explicit_daily_hourly,
                ),
            },
        ),
        (
            "xuankong_house_chart",
            "玄空宅盘",
            "calculate_xuankong_natal",
            "XuankongRequest",
            "XuankongOutput",
            "中州派玄空运山向宅盘、空亡兼向、连珠三般卦、七星打劫、令星入囚与正副城门。",
            ("spatial",),
            ("spatial",),
            "specialized",
            (
                "风水",
                "玄空",
                "玄空飞星",
                "玄空宅盘",
                "中州派",
                "阳宅",
                "山向",
                "九运",
                "城门",
                "买房",
                "搬家",
                "租房",
                "户型",
                "办公",
                "工位",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "无需生时",
                "fengshui",
                "xuankong",
                "flying stars",
                "house",
                "moving",
            ),
            _XUANKONG_OMIT_VIEWS,
        ),
        (
            "assess",
            "风水布局评估",
            "calculate_fengshui_assessment",
            "AssessRequest",
            "AssessOutput",
            "家居风水多层合参主入口（八宅/金锁/玄空/年/月/日/时紫白四层叠盘）。",
            ("spatial", "timing"),
            ("spatial",),
            "primary",
            (
                "风水",
                "风水评估",
                "阳宅",
                "家居风水",
                "多层合参",
                "八宅",
                "金锁",
                "玄空",
                "紫白飞星",
                "买房",
                "搬家",
                "租房",
                "户型",
                "办公",
                "工位",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "无需生时",
                "fengshui",
                "assessment",
                "layout",
                "house",
                "moving",
            ),
            {
                "layout_details": OmitView(
                    paths=(
                        "conflicts",
                        "layout_analysis.adjustment_options",
                        "layout_analysis.element_relationships",
                    ),
                    purpose="布局调整候选方位、五行生克关系与吉凶分歧。",
                ),
                "bazhai_details": OmitView(
                    paths=(
                        "layers.bazhai.house.sitting_bearing",
                        "layers.bazhai.house.sectors",
                        "layers.bazhai.house_candidates.*.sectors",
                        "layers.bazhai.occupants.*.time_context.timing",
                        "layers.bazhai.occupants.*.candidates.*.sectors",
                        "layers.bazhai.placement_findings",
                    ),
                    purpose="八宅宅盘八方星宫、住户命卦盘及摆位明细。",
                ),
                "jinsuo_details": OmitView(
                    paths=(
                        "layers.jinsuo.twenty_four_mountains",
                        "layers.jinsuo.feature_findings",
                    ),
                    purpose="金锁玉关二十四山偏好表与逐项特征判定。",
                ),
                "annual_stars_details": OmitView(
                    paths=(
                        "layers.annual_stars.time_context.timing",
                        "layers.annual_stars.palaces",
                        "layers.annual_stars.flight_path",
                    ),
                    purpose="流年九宫紫白盘面、飞星轨迹与立春交节时刻。",
                ),
                "monthly_stars_details": OmitView(
                    paths=(
                        "layers.monthly_stars.time_context.timing",
                        "layers.monthly_stars.palaces",
                        "layers.monthly_stars.flight_path",
                        "layers.monthly_stars.daily_stars.palaces",
                        "layers.monthly_stars.hourly_stars.palaces",
                    ),
                    purpose="流月、日、时九宫紫白盘面与交节时刻详情。",
                ),
                **_XUANKONG_OMIT_VIEWS,
            },
        ),
    )
    for (
        public_name,
        label,
        service,
        req_model,
        out_model,
        summary,
        intent,
        input_modes,
        tier,
        keywords,
        omit_views,
    ) in entries:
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
                tradition="fengshui",
                intent=intent,
                input_modes=input_modes,
                tier=tier,
                keywords=keywords,
                rest_path="/api/fengshui/" + public_name.replace("_", "-"),
                cli_request_file=True,
                omit_views=omit_views,
                summary_builder=_build_fengshui_summary,
                reproducibility=ReproducibilityPolicy(),
                approximate_record=detect_fengshui_approximate,
                batch_policy=batch_policy,
            )
        )
    return specs


SPECS: list[ToolSpec] = _build_fengshui_specs()
