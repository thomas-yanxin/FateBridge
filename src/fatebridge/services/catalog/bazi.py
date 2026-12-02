"""Bazi tool declarations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import (
    bind_kwargs,
    bind_person,
    request_model_ref,
    service_ref,
)
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    OutputContractError,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_BAZI_REQ = "fatebridge.core.requests.bazi"
_BAZI_OUT = "fatebridge.core.contracts.bazi"


def _validate_bazi_anchors(
    spec: ToolSpec,
    result: ServiceResult,
    _request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    from fatebridge.core.contracts.bazi import (
        require_complete_bazi_anchors,
    )

    try:
        require_complete_bazi_anchors(spec.name, result)
    except ValueError as exc:
        raise OutputContractError("完整八字输出缺少计算依据") from exc


calculate_bazi_birth = service_ref("fatebridge.services.bazi", "calculate_bazi_birth")
calculate_bazi_source_compare = service_ref(
    "fatebridge.services.source_comparison", "calculate_bazi_source_compare"
)
calculate_bazi_overview = service_ref(
    "fatebridge.services.bazi", "calculate_bazi_overview"
)


_BAZI_COMMON_OMIT_VIEWS: dict[str, OmitView] = {
    "calendar_basis": OmitView(
        paths=("calendar_context",),
        purpose="复核同次出生历法与节气上下文。",
    ),
    "patterns": OmitView(
        paths=("patterns",),
        purpose="查看三合、半合、拱合、六冲、六害、六破、暗合与天干关系。",
    ),
    "strength_model": OmitView(
        paths=(
            "strength_model",
            "day_master.strength",
            "day_master.support_share",
            "day_master.engineering_index",
            "favorable_elements",
            "favorable_elements_status",
            "avoid_elements",
            "structure_profile.dominant_structure.useful_elements",
            "structure_profile.dominant_structure.avoid_elements",
            "structure_profile.useful_elements",
            "structure_profile.avoid_elements",
            "structure_profile.neutral_elements",
            "structure_profile.fuyi_elements",
            "structure_profile.tiaohou_elements",
            "structure_profile.tongguan_elements",
            "structure_profile.useful_ten_gods",
        ),
        purpose="展开工程加权身强模型参数、扶抑/通关/喜用忌神裁定及阈值特殊格局。",
    ),
}


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="bazi_overview",
        bind=bind_person(calculate_bazi_overview),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziOverviewRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "BaziOverviewOutput"),
        summary="八字综合命理：命盘、格局、调候、喜用神与司令分野。",
        operation_label_zh="命理分析",
        tradition="bazi",
        intent=("natal",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=(
            "八字",
            "四柱",
            "命盘",
            "综合命理",
            "格局",
            "喜用神",
            "调候",
            "未知时辰",
            "无需生时",
            "三柱",
            "bazi",
            "natal",
            "four pillars",
        ),
        rest_path="/api/bazi/overview",
        cpu_bound=True,
        output_validators=(_validate_bazi_anchors,),
        omit_views=_BAZI_COMMON_OMIT_VIEWS,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="bazi_birth_chart",
        bind=bind_person(calculate_bazi_birth),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziBirthRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "BaziBirthChartOutput"),
        summary="八字标准命盘：四柱、三垣/胎息、十神、神煞、空亡、司令、大运/小运概略。",
        operation_label_zh="八字命盘",
        tradition="bazi",
        intent=("natal",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=(
            "八字",
            "八字命盘",
            "四柱",
            "三垣",
            "胎息",
            "十神",
            "神煞",
            "空亡",
            "司令",
            "未知时辰",
            "三柱",
            "bazi",
            "birth chart",
            "four pillars",
        ),
        rest_path="/api/bazi/birth-chart",
        cpu_bound=True,
        output_validators=(_validate_bazi_anchors,),
        omit_views={
            "calendar_basis": OmitView(
                paths=("calendar_context",),
                purpose="复核出生历法与节气上下文。",
            ),
            "analysis_calendar": OmitView(
                paths=("analysis_calendar",),
                purpose="复核分析日历法与节气上下文。",
            ),
            "patterns": _BAZI_COMMON_OMIT_VIEWS["patterns"],
            "strength_model": _BAZI_COMMON_OMIT_VIEWS["strength_model"],
            "shensha": OmitView(
                paths=("shensha", "shensha_triggered", "three_origins_shensha"),
                purpose="查看全部神煞条目、已触发神煞及三垣胎息神煞。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="bazi_source_comparison",
        bind=bind_kwargs(calculate_bazi_source_compare),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziSourceCompareRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "CompareBaziSourcesOutput"),
        summary="按字面四柱计算旺衰并核对同柱原典编释，列出差异与未收录；不反推生日。",
        operation_label_zh="原典四柱核对",
        tradition="bazi",
        intent=("reference",),
        input_modes=("reference_lookup",),
        keywords=(
            "八字",
            "原典核对",
            "古籍对照",
            "字面四柱",
            "旺衰",
            "三命通会",
            "渊海子平",
            "bazi",
            "source comparison",
            "reference",
        ),
        rest_path="/api/bazi/source-comparison",
        cpu_bound=True,
    ),
]
