"""Bazi tool declarations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import (
    bind_kwargs,
    bind_person,
    request_model_ref,
    service_ref,
)
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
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
calculate_chinese_zodiac = service_ref(
    "fatebridge.services.bazi", "calculate_chinese_zodiac"
)
calculate_bazi_source_compare = service_ref(
    "fatebridge.services.source_comparison", "calculate_bazi_source_compare"
)


def _has_analysis_date(request: BaseModel) -> bool:
    return any(
        getattr(request, field, None) is not None
        for field in ("analysis_year", "analysis_month", "analysis_day")
    )


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="bazi_birth_chart",
        bind=bind_person(calculate_bazi_birth),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziBirthRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "BaziBirthChartOutput"),
        summary=catalog_meta_fields("bazi_birth_chart")[0],
        operation_label_zh=catalog_meta_fields("bazi_birth_chart")[1],
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("natal",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=catalog_meta_fields("bazi_birth_chart")[2],
        rest_path="/api/bazi/birth-chart",
        cpu_bound=True,
        output_validators=(_validate_bazi_anchors,),
        omit_views=catalog_omit_views(
            "bazi_birth_chart", unomit_when={"timing_overview": _has_analysis_date}
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
        next_tools=("bazi_timing", "bazi_compatibility"),
    ),
    ToolSpec(
        name="bazi_source_comparison",
        bind=bind_kwargs(calculate_bazi_source_compare),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziSourceCompareRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "CompareBaziSourcesOutput"),
        summary=catalog_meta_fields("bazi_source_comparison")[0],
        operation_label_zh=catalog_meta_fields("bazi_source_comparison")[1],
        tradition="bazi",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup",),
        keywords=catalog_meta_fields("bazi_source_comparison")[2],
        rest_path="/api/bazi/source-comparison",
        cpu_bound=True,
    ),
    ToolSpec(
        name="chinese_zodiac",
        bind=bind_kwargs(calculate_chinese_zodiac),
        request_model_loader=request_model_ref(_BAZI_REQ, "ChineseZodiacRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "ChineseZodiacOutput"),
        summary=catalog_meta_fields("chinese_zodiac")[0],
        operation_label_zh=catalog_meta_fields("chinese_zodiac")[1],
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("natal", "timing", "compatibility"),
        input_modes=("birth_date_only", "birth_timed", "pair_birth"),
        keywords=catalog_meta_fields("chinese_zodiac")[2],
        rest_path="/api/bazi/zodiac",
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            optional_pair_prefix="person2_",
            pair_inherits_primary_timezone=True,
            preserve_lunar_calendar_when_clockless=True,
        ),
    ),
]
