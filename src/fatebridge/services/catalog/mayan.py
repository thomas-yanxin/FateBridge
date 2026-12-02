"""Mayan Calendar tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    OutputContractError,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

calculate_mayan_calendar = service_ref(
    "fatebridge.services.mayan", "calculate_mayan_calendar"
)


def _load_mayan_output_model() -> type[BaseModel]:
    from fatebridge.core.contracts.mayan import MayanCalendarOutput

    return MayanCalendarOutput


def _validate_mayan_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
) -> None:
    if request is None:
        return
    has_timing_request = (
        getattr(request, "analysis_year", None) is not None
        or getattr(request, "analysis_datetime", None) is not None
    )
    if has_timing_request and not isinstance(result.get("timing"), dict):
        raise OutputContractError("玛雅历推运输出缺少 timing 结果")
    has_compat_request = getattr(request, "person2_birth_year", None) is not None
    if has_compat_request and not isinstance(result.get("compatibility"), dict):
        raise OutputContractError("玛雅历合盘输出缺少 compatibility 结果")


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="mayan_calendar",
        bind=bind_kwargs(calculate_mayan_calendar),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.mayan", "MayanCalendarRequest"
        ),
        output_model_loader=_load_mayan_output_model,
        required_output_fields=("natal", "destiny_cycle_52_years", "provenance"),
        required_output_validator=_validate_mayan_output,
        summary=(
            "玛雅历法确定性计算（Dreamspell 13月亮历星系印记 + 古典玛雅长历法/卓尔金/哈布历 GMT 584283）："
            "输出Kin、调性、图腾、五维力量神谕、波符、城堡、52个GAP门户、流年太阳回归与双人合盘。"
        ),
        operation_label_zh="玛雅历",
        tradition="mayan",
        intent=("natal", "timing", "compatibility"),
        input_modes=("birth_date_only", "pair_birth"),
        keywords=(
            "玛雅历",
            "玛雅图腾",
            "卓尔金历",
            "十三月亮历",
            "星系印记",
            "调性",
            "波符",
            "城堡",
            "五维力量",
            "神谕",
            "长历法",
            "哈布历",
            "太阳回归",
            "合盘",
            "无需生时",
            "未知时辰",
            "mayan",
            "dreamspell",
            "tzolkin",
            "haab",
            "long count",
            "kin",
            "galactic signature",
            "13 moon",
            "wavespell",
            "oracle",
        ),
        rest_path="/api/mayan/calendar",
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            optional_pair_prefix="person2_",
        ),
        omit_views={
            "destiny_cycle": OmitView(
                paths=("destiny_cycle_52_years",),
                purpose="展开52年玛雅太阳回归流年表（destiny_cycle_52_years）。",
            ),
        },
    )
]
