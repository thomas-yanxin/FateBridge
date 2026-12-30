"""SanShi (Liuren, Qimen, Taiyi) and Jinkou tool declarations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import (
    bind_kwargs,
    request_model_ref,
    service_ref,
)
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    ConditionalSubjectFieldFilter,
    OmitView,
    OutputContractError,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_SANSHI_REQ = "fatebridge.core.requests.sanshi"
_SANSHI_OUT = "fatebridge.core.contracts.sanshi"


def validate_ren_anchors(
    spec: ToolSpec,
    result: ServiceResult,
    _request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    from fatebridge.core.contracts.sanshi import (
        require_complete_ren_anchors,
    )

    try:
        require_complete_ren_anchors(spec.name, result)
    except ValueError as exc:
        raise OutputContractError("完整六壬金口诀输出缺少计算依据") from exc


calculate_jinkou_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_jinkou_analysis"
)
calculate_liuren_unified = service_ref(
    "fatebridge.services.sanshi", "calculate_liuren_unified"
)
calculate_qimen_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_qimen_analysis"
)
calculate_taiyi_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_taiyi_analysis"
)
calculate_sanshiunited_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_sanshiunited_analysis"
)


_LIUREN_CHART_OMIT_VIEWS: dict[str, OmitView] = {
    "board": OmitView(
        paths=(
            "twelve_board",
            "life_stages",
            "auxiliary_stars",
            "month_building_element",
        ),
        purpose="展开六壬十二神盘、十二长生、神煞与月建五行。",
    ),
    "relations": OmitView(
        paths=(
            "transmission_relations",
            "transmission_progression",
            "branch_relations",
            "emptiness_evidence",
            "god_yin",
            "seasonal_evidence",
            "day_placement_patterns",
            "cross_harmony",
        ),
        purpose="展开三传生克递进、支神合冲刑害、空亡、阴神与季候旺相证据。",
    ),
    "calendar_basis": OmitView(
        paths=("calendar_context",),
        purpose="复核起课历法上下文。",
    ),
}

_LIUREN_YEARLY_OMIT_VIEWS: dict[str, OmitView] = {
    "board": OmitView(
        paths=(
            "liuren.twelve_board",
            "liuren.life_stages",
            "liuren.auxiliary_stars",
            "liuren.month_building_element",
        ),
        purpose="展开六壬十二神盘、十二长生、神煞与月建五行。",
    ),
    "relations": OmitView(
        paths=(
            "liuren.transmission_relations",
            "liuren.transmission_progression",
            "liuren.branch_relations",
            "liuren.emptiness_evidence",
            "liuren.god_yin",
            "liuren.seasonal_evidence",
            "liuren.day_placement_patterns",
            "liuren.cross_harmony",
        ),
        purpose="展开三传生克递进、支神合冲刑害、空亡、阴神与季候旺相证据。",
    ),
    "calendar_basis": OmitView(
        paths=("calendar_context",),
        purpose="复核起课历法上下文。",
    ),
}


def _validate_liuren_mode_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    mode = getattr(request, "mode", None)
    from pydantic import ValidationError

    from fatebridge.core.contracts.sanshi import (
        LiurenChartOutput,
        LiurenYearlyTimingOutput,
    )

    model: type[BaseModel] = (
        LiurenYearlyTimingOutput if mode == "yearly_timing" else LiurenChartOutput
    )
    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(f"liuren (mode={mode}) 输出未通过契约校验") from exc


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="liuren",
        bind=bind_kwargs(calculate_liuren_unified),
        request_model_loader=request_model_ref(_SANSHI_REQ, "LiurenUnifiedRequest"),
        output_model_loader=request_model_ref(_SANSHI_OUT, "LiurenUnifiedOutput"),
        summary=catalog_meta_fields("liuren")[0],
        operation_label_zh=catalog_meta_fields("liuren")[1],
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination", "timing"),
        input_modes=("event_clock", "birth_timed", "birth_date_only"),
        keywords=catalog_meta_fields("liuren")[2],
        cpu_bound=True,
        rest_path="/api/liuren",
        omit_views=catalog_omit_views("liuren"),
        output_validators=(validate_ren_anchors, _validate_liuren_mode_output),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            true_solar_time_scope="analysis",
            conditional_subject_fields=(
                ConditionalSubjectFieldFilter(
                    arg_name="mode",
                    default_value="chart",
                    when_not_equals="yearly_timing",
                    allowed_fields=frozenset(
                        {
                            "birth_year",
                            "birth_month",
                            "birth_day",
                            "birth_date",
                            "birth_calendar",
                            "birth_is_leap_month",
                            "name",
                            "gender",
                        }
                    ),
                ),
            ),
        ),
    ),
    ToolSpec(
        name="qimen",
        bind=bind_kwargs(calculate_qimen_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "QimenAnalysisRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.qimen", "QimenOutput"
        ),
        summary=catalog_meta_fields("qimen")[0],
        operation_label_zh=catalog_meta_fields("qimen")[1],
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination", "spatial"),
        input_modes=("event_clock", "spatial"),
        keywords=catalog_meta_fields("qimen")[2],
        cpu_bound=True,
        rest_path="/api/qimen",
        batch_policy=BatchInputPolicy(true_solar_time_scope="analysis"),
        omit_views=catalog_omit_views("qimen"),
    ),
    ToolSpec(
        name="taiyi",
        bind=bind_kwargs(calculate_taiyi_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "TaiyiAnalysisRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.taiyi", "TaiyiOutput"
        ),
        summary=catalog_meta_fields("taiyi")[0],
        operation_label_zh=catalog_meta_fields("taiyi")[1],
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination", "timing"),
        input_modes=("event_clock",),
        keywords=catalog_meta_fields("taiyi")[2],
        cpu_bound=True,
        rest_path="/api/taiyi",
        batch_policy=BatchInputPolicy(true_solar_time_scope="analysis"),
        omit_views=catalog_omit_views("taiyi"),
    ),
    ToolSpec(
        name="jinkou",
        bind=bind_kwargs(calculate_jinkou_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "JinkouAnalysisRequest"),
        output_model_loader=request_model_ref(_SANSHI_OUT, "JinkouOutput"),
        summary=catalog_meta_fields("jinkou")[0],
        operation_label_zh=catalog_meta_fields("jinkou")[1],
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("event_clock",),
        keywords=catalog_meta_fields("jinkou")[2],
        cpu_bound=True,
        rest_path="/api/jinkou",
        omit_views=catalog_omit_views("jinkou"),
        output_validators=(validate_ren_anchors,),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            true_solar_time_scope="analysis",
        ),
    ),
    ToolSpec(
        name="sanshi_combined_chart",
        bind=bind_kwargs(calculate_sanshiunited_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "SanShiUnitedRequest"),
        output_model_loader=request_model_ref(_SANSHI_OUT, "SanshiCombinedChartOutput"),
        summary=catalog_meta_fields("sanshi_combined_chart")[0],
        operation_label_zh=catalog_meta_fields("sanshi_combined_chart")[1],
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("event_clock",),
        keywords=catalog_meta_fields("sanshi_combined_chart")[2],
        cpu_bound=True,
        rest_path="/api/divination/sanshi",
        omit_views=catalog_omit_views("sanshi_combined_chart"),
        output_validators=(validate_ren_anchors,),
        batch_policy=BatchInputPolicy(
            subject_mode="none",
            true_solar_time_scope="analysis",
        ),
    ),
]
