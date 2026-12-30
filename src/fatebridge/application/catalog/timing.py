"""Timing tool declarations."""

from __future__ import annotations

from collections.abc import Mapping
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
    OmitView,
    OutputContractError,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_TIMING_REQ = "fatebridge.core.requests.bazi_timing"
_CAL_REQ = "fatebridge.core.requests.calendar"
_CAL_OUT = "fatebridge.core.contracts.calendar"
_BAZI_OUT = "fatebridge.core.contracts.bazi"


def _lunar_to_solar_warnings(
    payload: Mapping[str, object], _req: BaseModel | None
) -> tuple[str, ...]:
    candidates = payload.get("candidates")
    if isinstance(candidates, list):
        for cand in candidates:
            if (
                isinstance(cand, dict)
                and isinstance(cand.get("timezone_advisory"), dict)
                and cand["timezone_advisory"].get("code") == "nonexistent_local_date"
            ):
                return ("nonexistent_local_date",)
    return ()


calculate_bazi_timing_unified = service_ref(
    "fatebridge.services.bazi_timing", "calculate_bazi_timing_unified"
)
calculate_jieqi_timeline_analysis = service_ref(
    "fatebridge.services.bazi_timing", "calculate_jieqi_timeline_analysis"
)
calculate_jieqi_year = service_ref(
    "fatebridge.services.calendar_tools", "calculate_jieqi_year"
)
calculate_nongli_time = service_ref(
    "fatebridge.services.calendar_tools", "calculate_nongli_time"
)
calculate_lunar_to_solar = service_ref(
    "fatebridge.services.calendar_tools", "calculate_lunar_to_solar"
)
calculate_almanac_window = service_ref(
    "fatebridge.services.calendar_tools", "calculate_almanac_window"
)
calculate_date_window_search = service_ref(
    "fatebridge.services.date_window_search", "calculate_date_window_search"
)
calculate_birth_time_rectification = service_ref(
    "fatebridge.services.rectification", "calculate_birth_time_rectification"
)
calculate_cross_tradition_timeline = service_ref(
    "fatebridge.services.timeline_alignment", "calculate_cross_tradition_timeline"
)
calculate_cross_tradition_profile = service_ref(
    "fatebridge.services.cross_tradition_bridge", "calculate_cross_tradition_profile"
)


def _validate_jieqi_year_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
) -> None:
    if "selected_jieqi" in result:
        raise OutputContractError(
            "节气年表统一使用 solar_terms，不得输出 selected_jieqi"
        )
    analysis_context = result.get("analysis_context")
    requested_jieqis = (
        getattr(request, "jieqis", None)
        if request is not None
        else (
            analysis_context.get("requested_jieqis")
            if isinstance(analysis_context, dict)
            else None
        )
    )
    solar_terms = result.get("solar_terms")
    if not isinstance(solar_terms, list) or (not requested_jieqis and not solar_terms):
        raise OutputContractError("全年节气输出缺少 solar_terms 列表")


_CALENDAR_BASIS_VIEW = OmitView(
    paths=("calendar_context",),
    purpose="复核同次出生历法与节气上下文。",
)

_ANALYSIS_CALENDAR_VIEW = OmitView(
    paths=("analysis_calendar",),
    purpose="展开分析日历法与节气上下文。",
)


def _validate_bazi_timing_scope_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    scope = getattr(request, "scope", None)
    if not isinstance(scope, str):
        return
    from pydantic import ValidationError

    from fatebridge.core.contracts.bazi import BAZI_TIMING_SCOPE_OUTPUT_MODELS

    model = BAZI_TIMING_SCOPE_OUTPUT_MODELS.get(scope)
    if model is None:
        return
    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(
            f"bazi_timing (scope={scope}) 输出未通过契约校验"
        ) from exc


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="bazi_timing",
        bind=bind_person(calculate_bazi_timing_unified),
        request_model_loader=request_model_ref(_TIMING_REQ, "TimingAnalysisRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "BaziTimingUnifiedOutput"),
        output_validators=(_validate_bazi_timing_scope_output,),
        summary=catalog_meta_fields("bazi_timing")[0],
        operation_label_zh=catalog_meta_fields("bazi_timing")[1],
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("timing",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=catalog_meta_fields("bazi_timing")[2],
        rest_path="/api/bazi/timing",
        cpu_bound=True,
        omit_views=catalog_omit_views(
            "bazi_timing",
            omit_when={
                "dayun_boundary_ranges": lambda req: getattr(
                    req, "scope", "comprehensive"
                )
                == "comprehensive"
            },
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="solar_term_timeline",
        bind=bind_person(calculate_jieqi_timeline_analysis),
        request_model_loader=request_model_ref(_TIMING_REQ, "JieqiTimelineRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "SolarTermTimelineOutput"),
        summary=catalog_meta_fields("solar_term_timeline")[0],
        operation_label_zh=catalog_meta_fields("solar_term_timeline")[1],
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("timing", "reference"),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("solar_term_timeline")[2],
        rest_path="/api/calendar/solar-term-timeline",
        cpu_bound=True,
        omit_views=catalog_omit_views("solar_term_timeline"),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="solar_terms_for_year",
        bind=bind_kwargs(calculate_jieqi_year),
        request_model_loader=request_model_ref(_CAL_REQ, "JieqiYearRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "SolarTermsForYearOutput"),
        required_output_validator=_validate_jieqi_year_output,
        summary=catalog_meta_fields("solar_terms_for_year")[0],
        operation_label_zh=catalog_meta_fields("solar_terms_for_year")[1],
        tradition="reference",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup", "event_clock"),
        keywords=catalog_meta_fields("solar_terms_for_year")[2],
        rest_path="/api/calendar/solar-terms",
    ),
    ToolSpec(
        name="lunar_calendar_time",
        bind=bind_kwargs(calculate_nongli_time),
        request_model_loader=request_model_ref(_CAL_REQ, "NongliTimeRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "LunarCalendarTimeOutput"),
        summary=catalog_meta_fields("lunar_calendar_time")[0],
        operation_label_zh=catalog_meta_fields("lunar_calendar_time")[1],
        tradition="reference",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup", "event_clock"),
        keywords=catalog_meta_fields("lunar_calendar_time")[2],
        rest_path="/api/calendar/lunar-time",
        batch_policy=BatchInputPolicy(true_solar_time_scope="analysis"),
        omit_views=catalog_omit_views("lunar_calendar_time"),
    ),
    ToolSpec(
        name="lunar_to_solar",
        bind=bind_kwargs(calculate_lunar_to_solar),
        request_model_loader=request_model_ref(_CAL_REQ, "LunarToSolarRequest"),
        output_model_loader=request_model_ref(_CAL_OUT, "LunarToSolarOutput"),
        summary=catalog_meta_fields("lunar_to_solar")[0],
        operation_label_zh=catalog_meta_fields("lunar_to_solar")[1],
        tradition="reference",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup",),
        keywords=catalog_meta_fields("lunar_to_solar")[2],
        rest_path="/api/calendar/lunar-to-solar",
        next_tools=("bazi_birth_chart", "ziwei_birth_chart"),
        metadata_warning_extractor=_lunar_to_solar_warnings,
    ),
    ToolSpec(
        name="almanac_window",
        bind=bind_kwargs(calculate_almanac_window),
        request_model_loader=request_model_ref(_CAL_REQ, "AlmanacWindowRequest"),
        output_model_loader=request_model_ref(_CAL_OUT, "AlmanacWindowOutput"),
        summary=catalog_meta_fields("almanac_window")[0],
        operation_label_zh=catalog_meta_fields("almanac_window")[1],
        tradition="reference",
        epistemic_class="symbolic_calendrical",
        intent=("reference", "timing"),
        input_modes=("reference_lookup",),
        keywords=catalog_meta_fields("almanac_window")[2],
        rest_path="/api/calendar/almanac-window",
        cpu_bound=True,
        batch_policy=BatchInputPolicy(context_timezone_field="timezone"),
        omit_views=catalog_omit_views("almanac_window"),
    ),
    ToolSpec(
        name="birth_time_rectification",
        bind=bind_kwargs(calculate_birth_time_rectification),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.rectification", "BirthTimeRectificationRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.rectification", "BirthTimeRectificationOutput"
        ),
        summary=catalog_meta_fields("birth_time_rectification")[0],
        operation_label_zh=catalog_meta_fields("birth_time_rectification")[1],
        tradition="reference",
        epistemic_class="cross_tradition_composite",
        intent=("natal", "timing"),
        input_modes=("birth_date_only",),
        keywords=catalog_meta_fields("birth_time_rectification")[2],
        rest_path="/api/timing/birth-time-rectification",
        cpu_bound=True,
        omit_views=catalog_omit_views(
            "birth_time_rectification",
            unomit_when={
                "event_hits": lambda req: bool(getattr(req, "life_events", None))
            },
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
        next_tools=("bazi_birth_chart", "ziwei_birth_chart", "astrology_chart"),
        is_birth_time_rectifier=True,
    ),
    ToolSpec(
        name="cross_tradition_timeline",
        bind=bind_kwargs(calculate_cross_tradition_timeline),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.timeline_alignment",
            "CrossTraditionTimelineRequest",
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.timeline_alignment",
            "CrossTraditionTimelineOutput",
        ),
        summary=catalog_meta_fields("cross_tradition_timeline")[0],
        operation_label_zh=catalog_meta_fields("cross_tradition_timeline")[1],
        tradition="reference",
        epistemic_class="cross_tradition_composite",
        intent=("timing",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=catalog_meta_fields("cross_tradition_timeline")[2],
        rest_path="/api/timing/cross-tradition-timeline",
        cpu_bound=True,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="cross_tradition_profile",
        bind=bind_kwargs(calculate_cross_tradition_profile),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.cross_tradition", "CrossTraditionProfileRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.cross_tradition", "CrossTraditionProfileOutput"
        ),
        summary=catalog_meta_fields("cross_tradition_profile")[0],
        operation_label_zh=catalog_meta_fields("cross_tradition_profile")[1],
        tradition="reference",
        epistemic_class="cross_tradition_composite",
        intent=("natal",),
        input_modes=("birth_timed", "birth_date_only", "questionnaire"),
        keywords=catalog_meta_fields("cross_tradition_profile")[2],
        rest_path="/api/profile/cross-tradition",
        cpu_bound=True,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
        next_tools=("cross_tradition_timeline", "cross_tradition_compatibility"),
    ),
    ToolSpec(
        name="date_window_search",
        bind=bind_kwargs(calculate_date_window_search),
        request_model_loader=request_model_ref(_CAL_REQ, "DateWindowSearchRequest"),
        output_model_loader=request_model_ref(_CAL_OUT, "DateWindowSearchOutput"),
        summary=catalog_meta_fields("date_window_search")[0],
        operation_label_zh=catalog_meta_fields("date_window_search")[1],
        tradition="reference",
        epistemic_class="symbolic_calendrical",
        intent=("reference", "timing"),
        input_modes=("reference_lookup",),
        keywords=catalog_meta_fields("date_window_search")[2],
        rest_path="/api/timing/date-window-search",
        cpu_bound=True,
        batch_policy=BatchInputPolicy(context_timezone_field="timezone"),
    ),
]
