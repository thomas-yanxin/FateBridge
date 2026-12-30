"""Fengshui tool declarations, per-tool schemas (<6 KB), and default_omit views."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_request, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    ConditionalSubjectRestriction,
    InputMode,
    Intent,
    OmitView,
    OutputContractError,
    OutputValidator,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel


def _load_fengshui_model(model_name: str) -> type[BaseModel]:
    from fatebridge.core.fengshui import models

    model: type[BaseModel] = getattr(models, model_name)
    return model


_XUANKONG_OMIT_VIEWS: dict[str, OmitView] = {
    "natal_candidates": OmitView(
        paths=(
            "layers.xuankong_natal.period_context.timing",
            "layers.xuankong_natal.candidates.*.flight_details",
        ),
        purpose="展开玄空宅盘各候选盘的定运时点与飞星轨迹明细。",
    ),
    "natal_patterns": OmitView(
        paths=(
            "layers.xuankong_natal.candidates.*.structure.classical_patterns",
            "layers.xuankong_natal.candidates.*.structure.combination_of_ten",
        ),
        purpose="展开玄空宅盘各候选盘的古典格局与合十对照。",
    ),
    "natal_interpretation": OmitView(
        paths=("layers.xuankong_natal.interpretation.candidates.*.palaces",),
        purpose="展开玄空有限解释中各候选盘的九宫当令明细。",
    ),
}


def _validate_flying_stars_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    scope = getattr(request, "scope", None)
    model_map = {
        "annual": "AnnualStarsOutput",
        "monthly": "MonthlyStarsOutput",
        "house_chart": "XuankongOutput",
    }
    model_name = model_map.get(str(scope))
    if model_name is None:
        return
    from pydantic import ValidationError

    try:
        _load_fengshui_model(model_name).model_validate(
            result, context={"full_result": True}
        )
    except ValidationError as exc:
        raise OutputContractError(
            f"fengshui_flying_stars (scope={scope}) 输出未通过契约校验"
        ) from exc


def _validate_school_analysis_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    school = getattr(request, "school", None)
    model_map = {
        "bazhai": "BazhaiOutput",
        "jinsuo": "JinsuoOutput",
    }
    model_name = model_map.get(str(school))
    if model_name is None:
        return
    from pydantic import ValidationError

    try:
        _load_fengshui_model(model_name).model_validate(
            result, context={"full_result": True}
        )
    except ValidationError as exc:
        raise OutputContractError(
            f"fengshui_school_analysis (school={school}) 输出未通过契约校验"
        ) from exc


_FLYING_STARS_VALIDATORS: dict[str, tuple[OutputValidator, ...]] = {
    "flying_stars": (_validate_flying_stars_output,),
    "school_analysis": (_validate_school_analysis_output,),
}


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
                "布局",
                "无需生时",
                "fengshui",
                "directions",
                "compass",
                "house",
            ),
            {},
        ),
        (
            "minggua",
            "风水命卦",
            "calculate_minggua",
            "MingguaRequest",
            "MingguaOutput",
            "住户命卦及个人八方关系。",
            ("natal", "spatial"),
            ("birth_date_only", "spatial"),
            (
                "风水",
                "命卦",
                "东四命",
                "西四命",
                "个人八方",
                "未知时辰",
                "无需生时",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "fengshui",
                "minggua",
                "house",
            ),
            {
                "time_context": OmitView(
                    paths=("layers.minggua.time_context.timing",),
                    purpose="出生换年历法与节气边界时序依据。",
                ),
            },
        ),
        (
            "school_analysis",
            "八宅/金锁风水",
            "calculate_school_analysis",
            "FengshuiSchoolAnalysisRequest",
            "FengshuiSchoolAnalysisOutput",
            "阳宅单派分析统一入口：school='bazhai'（八宅坐山宅盘、逐人命卦与阳宅三要）或 school='jinsuo'（金锁玉关二十四山砂水偏好与环境特征判定）。",
            ("spatial",),
            ("spatial",),
            (
                "风水",
                "八宅",
                "金锁玉关",
                "金锁",
                "二十四山",
                "砂水",
                "阳宅",
                "坐山",
                "游年",
                "阳宅三要",
                "门主灶",
                "东四宅",
                "西四宅",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "无需生时",
                "fengshui",
                "bazhai",
                "jinsuo",
                "house",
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
                "twenty_four_mountains": OmitView(
                    paths=("layers.jinsuo.twenty_four_mountains",),
                    purpose="金锁玉关二十四山砂水偏好完整对照表。",
                ),
            },
        ),
        (
            "flying_stars",
            "飞星风水",
            "calculate_flying_stars",
            "FlyingStarsRequest",
            "FlyingStarsOutput",
            "九宫飞星与玄空统一入口：scope='annual'（流年飞星及岁煞）、scope='monthly'（十二节流月与日/时紫白）或 scope='house_chart'（中州派玄空运山向宅盘与正副城门）。",
            ("spatial", "timing"),
            ("spatial", "event_clock"),
            (
                "风水",
                "流年飞星",
                "流月飞星",
                "紫白飞星",
                "九宫飞星",
                "玄空",
                "玄空飞星",
                "玄空宅盘",
                "中州派",
                "阳宅",
                "山向",
                "九运",
                "城门",
                "日紫白",
                "时紫白",
                "太岁",
                "岁破",
                "三煞",
                "五黄",
                "二黑",
                "流年",
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "无需生时",
                "fengshui",
                "annual stars",
                "monthly stars",
                "xuankong",
                "flying stars",
                "house",
                "timing",
            ),
            {
                "annual_stars_details": OmitView(
                    paths=(
                        "layers.annual_stars.time_context.timing",
                        "layers.annual_stars.flight_path",
                    ),
                    purpose="年飞星入中顺飞轨迹与立春交节时刻详情。",
                ),
                "monthly_stars_details": OmitView(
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
                ),
                **_XUANKONG_OMIT_VIEWS,
            },
        ),
        (
            "assess",
            "风水布局评估",
            "calculate_fengshui_assessment",
            "AssessRequest",
            "AssessOutput",
            "家居风水多层合参工具（八宅/金锁/玄空/年/月/日/时紫白四层叠盘）。",
            ("spatial", "timing"),
            ("spatial",),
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
                "朝向",
                "方位",
                "布局",
                "罗盘",
                "无需生时",
                "fengshui",
                "assessment",
                "layout",
                "house",
            ),
            {
                "layout_details": OmitView(
                    paths=("layout_analysis.element_relationships",),
                    purpose="五行生克关系与布局细节推导明细。",
                ),
                "bazhai_details": OmitView(
                    paths=(
                        "layers.bazhai.house.sitting_bearing",
                        "layers.bazhai.house.sectors",
                        "layers.bazhai.house_candidates.*.sectors",
                        "layers.bazhai.occupants.*.time_context.timing",
                        "layers.bazhai.occupants.*.candidates.*.sectors",
                        "layers.bazhai.placement_findings",
                        "layers.bazhai.yangzhai_sanyao",
                    ),
                    purpose="八宅宅盘八方星宫、住户命卦盘、摆位明细与阳宅三要。",
                ),
                "jinsuo_details": OmitView(
                    paths=(
                        "layers.jinsuo.twenty_four_mountains",
                        "layers.jinsuo.feature_findings",
                        "layers.jinsuo.preferences",
                    ),
                    purpose="金锁玉关二十四山偏好表、八方砂水偏好与逐项特征判定。",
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
        keywords,
        omit_views,
    ) in entries:
        tool_name = f"fengshui_{public_name}"
        if public_name == "minggua":
            batch_policy = BatchInputPolicy(subject_mode="birth_fields")
        elif public_name == "school_analysis":
            batch_policy = BatchInputPolicy(
                subject_mode="subject_list",
                list_field="occupants",
                subject_restrictions=(
                    ConditionalSubjectRestriction(
                        arg_name="school",
                        disallowed_value="jinsuo",
                        message="fengshui_school_analysis 在 school='jinsuo' 时不支持 subject/subjects 住户映射，请改用 school='bazhai'",
                    ),
                ),
            )
        elif public_name == "assess":
            batch_policy = BatchInputPolicy(
                subject_mode="subject_list", list_field="occupants"
            )
        else:
            batch_policy = BatchInputPolicy()
        specs.append(
            ToolSpec(
                name=tool_name,
                bind=bind_request(service_ref("fatebridge.services.fengshui", service)),
                request_model_loader=partial(_load_fengshui_model, req_model),
                output_model_loader=partial(_load_fengshui_model, out_model),
                summary=summary,
                operation_label_zh=label,
                tradition="fengshui",
                epistemic_class="symbolic_calendrical",
                intent=intent,
                input_modes=input_modes,
                keywords=keywords,
                rest_path="/api/fengshui/" + public_name.replace("_", "-"),
                omit_views=omit_views,
                output_validators=_FLYING_STARS_VALIDATORS.get(public_name, ()),
                batch_policy=batch_policy,
            )
        )
    return specs


SPECS: list[ToolSpec] = _build_fengshui_specs()
