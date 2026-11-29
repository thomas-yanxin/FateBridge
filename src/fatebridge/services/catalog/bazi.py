"""Bazi tool declarations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import (
    ServiceRef,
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
from fatebridge.core.reproducibility import ReproducibilityPolicy

if TYPE_CHECKING:
    from pydantic import BaseModel

_BAZI_REQ = "fatebridge.core.requests.bazi"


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
calculate_bazi_career = service_ref("fatebridge.services.bazi", "calculate_bazi_career")
calculate_bazi_children = service_ref(
    "fatebridge.services.bazi", "calculate_bazi_children"
)
calculate_bazi_education = service_ref(
    "fatebridge.services.bazi", "calculate_bazi_education"
)
calculate_bazi_health = service_ref("fatebridge.services.bazi", "calculate_bazi_health")
calculate_bazi_marriage = service_ref(
    "fatebridge.services.bazi", "calculate_bazi_marriage"
)
calculate_bazi_personality = service_ref(
    "fatebridge.services.bazi", "calculate_bazi_personality"
)
calculate_bazi_relatives = service_ref(
    "fatebridge.services.bazi", "calculate_bazi_relatives"
)
calculate_bazi_romance = service_ref(
    "fatebridge.services.bazi", "calculate_bazi_romance"
)
calculate_bazi_wealth = service_ref("fatebridge.services.bazi", "calculate_bazi_wealth")
calculate_bazi_overview = service_ref(
    "fatebridge.services.bazi", "calculate_bazi_overview"
)


_BAZI_COMMON_OMIT_VIEWS: dict[str, OmitView] = {
    "calendar_basis": OmitView(
        paths=("calendar_context",),
        purpose="复核同次出生历法、节气来源与实际星历模型。",
    ),
    "patterns": OmitView(
        paths=("patterns",),
        purpose="查看三合、半合、拱合、六冲、六害、六破、暗合与天干关系。",
    ),
}

_BAZI_DIMENSION_OMIT_VIEWS: dict[str, OmitView] = {
    "natal_context": OmitView(
        paths=("structure_profile", "ten_gods", "intra_month_duty"),
        purpose="展开原局格局画像、十神分布与人元司令分野。",
    ),
    **_BAZI_COMMON_OMIT_VIEWS,
}


def _bazi_dimension_spec(
    name: str, service: ServiceRef, model_name: str, label: str
) -> ToolSpec:
    return ToolSpec(
        name=f"bazi_{name}",
        bind=bind_person(service),
        request_model_loader=request_model_ref(_BAZI_REQ, model_name),
        required_output_fields=(
            "four_pillars",
            "day_master",
            "timing_context",
            "topic_facts",
        ),
        summary=f"{label}：四柱星宫、大运流年交互与专题取证。",
        operation_label_zh=label,
        family="bazi",
        tradition="bazi",
        intent=("natal", "timing"),
        rest_path=f"/api/bazi/{name}",
        cpu_bound=True,
        output_validators=(_validate_bazi_anchors,),
        omit_views=_BAZI_DIMENSION_OMIT_VIEWS,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    )


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="bazi_overview",
        bind=bind_person(calculate_bazi_overview),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziOverviewRequest"),
        required_output_fields=("four_pillars", "day_master"),
        summary="八字综合命理：命盘、格局、调候、喜用神与司令分野；完整盘式用 bazi_birth_chart。",
        operation_label_zh="命理分析",
        family="bazi",
        tradition="bazi",
        intent=("natal",),
        rest_path="/api/bazi/overview",
        cpu_bound=True,
        reproducibility=ReproducibilityPolicy(implicit_current_time=True),
        output_validators=(_validate_bazi_anchors,),
        omit_views=_BAZI_COMMON_OMIT_VIEWS,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="bazi_birth_chart",
        bind=bind_person(calculate_bazi_birth),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziBirthRequest"),
        required_output_fields=(
            "four_pillars",
            "day_master",
            "three_origins",
            "timing_overview",
        ),
        summary="八字标准命盘：四柱、三垣/胎息、十神、神煞、空亡、司令、大运/小运概略。",
        operation_label_zh="八字命盘",
        family="bazi",
        tradition="bazi",
        intent=("natal",),
        rest_path="/api/bazi/birth-chart",
        cpu_bound=True,
        output_validators=(_validate_bazi_anchors,),
        omit_views={
            "calendar_basis": OmitView(
                paths=("calendar_context",),
                purpose="复核出生历法、节气来源及星历模型。",
            ),
            "analysis_calendar": OmitView(
                paths=("analysis_calendar_context",),
                purpose="复核分析日历法、节气来源及星历模型。",
            ),
            "patterns": _BAZI_COMMON_OMIT_VIEWS["patterns"],
            "shensha": OmitView(
                paths=("shensha", "shensha_triggered", "three_origins_shensha"),
                purpose="查看全部神煞条目、已触发神煞及三垣胎息神煞。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    _bazi_dimension_spec(
        "marriage", calculate_bazi_marriage, "BaziMarriageRequest", "八字婚姻分析"
    ),
    _bazi_dimension_spec(
        "career", calculate_bazi_career, "BaziCareerRequest", "八字事业分析"
    ),
    _bazi_dimension_spec(
        "wealth", calculate_bazi_wealth, "BaziWealthRequest", "八字财运分析"
    ),
    _bazi_dimension_spec(
        "health", calculate_bazi_health, "BaziHealthRequest", "八字健康分析"
    ),
    _bazi_dimension_spec(
        "children", calculate_bazi_children, "BaziChildrenRequest", "八字子女分析"
    ),
    _bazi_dimension_spec(
        "education", calculate_bazi_education, "BaziEducationRequest", "八字学业分析"
    ),
    _bazi_dimension_spec(
        "personality",
        calculate_bazi_personality,
        "BaziPersonalityRequest",
        "八字性格分析",
    ),
    _bazi_dimension_spec(
        "relatives", calculate_bazi_relatives, "BaziRelativesRequest", "八字六亲分析"
    ),
    _bazi_dimension_spec(
        "romance", calculate_bazi_romance, "BaziRomanceRequest", "八字正缘桃花分析"
    ),
    ToolSpec(
        name="compare_bazi_sources",
        bind=bind_kwargs(calculate_bazi_source_compare),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziSourceCompareRequest"),
        required_output_fields=(
            "analysis_context",
            "current_calculation",
            "four_pillars",
            "source_comparison",
        ),
        summary="按字面四柱计算旺衰并核对同柱原典编释，列出差异与未收录；不反推生日。",
        operation_label_zh="原典四柱核对",
        family="bazi",
        tradition="bazi",
        intent=("natal", "reference"),
        rest_path="/api/bazi/compare-sources",
        cpu_bound=True,
    ),
]
