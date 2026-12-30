"""Mayan Calendar tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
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
        required_output_validator=_validate_mayan_output,
        summary=(catalog_meta_fields("mayan_calendar")[0]),
        operation_label_zh=catalog_meta_fields("mayan_calendar")[1],
        tradition="mayan",
        epistemic_class="symbolic_calendrical",
        intent=("natal", "timing", "compatibility"),
        input_modes=("birth_date_only", "pair_birth"),
        keywords=catalog_meta_fields("mayan_calendar")[2],
        rest_path="/api/mayan/calendar",
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            optional_pair_prefix="person2_",
        ),
        omit_views=catalog_omit_views("mayan_calendar"),
    )
]
