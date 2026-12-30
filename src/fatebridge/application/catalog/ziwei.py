"""Zi Wei Dou Shu tool declarations and domain binding helpers."""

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
    ToolSpec,
    has_time_window,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_ZIWEI_REQ = "fatebridge.core.requests.ziwei"
_ZIWEI_OUT = "fatebridge.core.contracts.ziwei"


def _window_span_months(request: BaseModel) -> int | None:
    window_start = getattr(request, "window_start", None)
    window_end = getattr(request, "window_end", None)
    if window_start is None and window_end is None:
        return None
    from fatebridge.core.time_window import TimeWindow

    tz_name = getattr(request, "analysis_timezone", None)
    policy = getattr(type(request), "window_policy", None)
    win = TimeWindow.from_bounds(
        window_start if isinstance(window_start, str) else None,
        window_end if isinstance(window_end, str) else None,
        policy=policy,
        tz_name=tz_name if isinstance(tz_name, str) and tz_name else "Asia/Shanghai",
    )
    return (
        (win.end_local.year - win.start_local.year) * 12
        + (win.end_local.month - win.start_local.month)
        + 1
    )


calculate_ziwei_birth = service_ref(
    "fatebridge.services.ziwei", "calculate_ziwei_birth"
)
calculate_ziwei_horoscope = service_ref(
    "fatebridge.services.ziwei", "calculate_ziwei_horoscope"
)
calculate_ziwei_rules = service_ref(
    "fatebridge.services.ziwei", "calculate_ziwei_rules"
)

SPECS: list[ToolSpec] = [
    ToolSpec(
        name="ziwei_birth_chart",
        bind=bind_person(calculate_ziwei_birth, also_pass=("birth_utc_offset",)),
        request_model_loader=request_model_ref(_ZIWEI_REQ, "ZiweiBirthRequest"),
        output_model_loader=request_model_ref(_ZIWEI_OUT, "ZiweiBirthChartOutput"),
        summary=catalog_meta_fields("ziwei_birth_chart")[0],
        operation_label_zh=catalog_meta_fields("ziwei_birth_chart")[1],
        tradition="ziwei",
        epistemic_class="symbolic_calendrical",
        intent=("natal",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=catalog_meta_fields("ziwei_birth_chart")[2],
        cpu_bound=True,
        rest_path="/api/ziwei/birth-chart",
        omit_views=catalog_omit_views("ziwei_birth_chart"),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
        next_tools=("ziwei_timing", "ziwei_compatibility"),
    ),
    ToolSpec(
        name="ziwei_timing",
        bind=bind_person(calculate_ziwei_horoscope, also_pass=("birth_utc_offset",)),
        request_model_loader=request_model_ref(_ZIWEI_REQ, "ZiweiHoroscopeRequest"),
        output_model_loader=request_model_ref(_ZIWEI_OUT, "ZiweiTimingOutput"),
        summary=catalog_meta_fields("ziwei_timing")[0],
        operation_label_zh=catalog_meta_fields("ziwei_timing")[1],
        tradition="ziwei",
        epistemic_class="symbolic_calendrical",
        intent=("timing",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=catalog_meta_fields("ziwei_timing")[2],
        cpu_bound=True,
        rest_path="/api/ziwei/timing",
        omit_views=catalog_omit_views(
            "ziwei_timing",
            unomit_when={
                "yearly_list": has_time_window,
                "monthly_list": lambda req: (
                    (span := _window_span_months(req)) is not None and span <= 60
                ),
                "decadal_list": lambda req: (
                    (span := _window_span_months(req)) is not None and span > 60
                ),
            },
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="ziwei_rules",
        bind=bind_kwargs(calculate_ziwei_rules),
        request_model_loader=request_model_ref(_ZIWEI_REQ, "ZiweiRulesRequest"),
        output_model_loader=request_model_ref(_ZIWEI_OUT, "ZiweiRulesOutput"),
        summary=catalog_meta_fields("ziwei_rules")[0],
        operation_label_zh=catalog_meta_fields("ziwei_rules")[1],
        tradition="ziwei",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup",),
        keywords=catalog_meta_fields("ziwei_rules")[2],
        rest_path="/api/ziwei/rules",
        omit_views=catalog_omit_views("ziwei_rules"),
    ),
]
