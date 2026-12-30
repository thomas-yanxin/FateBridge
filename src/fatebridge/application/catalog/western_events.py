"""Western events tool declarations and domain binding helpers."""

from __future__ import annotations

from pydantic import BaseModel

from fatebridge.application.bindings import (
    bind_kwargs,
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

_REQ_MODULE = "fatebridge.core.requests.western_events"
_OUT_MODULE = "fatebridge.core.contracts.western_events"

calculate_western_event_chart = service_ref(
    "fatebridge.services.western_events", "calculate_western_event_chart"
)
calculate_sky_calendar = service_ref(
    "fatebridge.services.western_events", "calculate_sky_calendar"
)


def _validate_event_chart_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    event_kind = getattr(request, "event_kind", None)
    from pydantic import ValidationError

    from fatebridge.core.contracts.western_events import (
        EvaluateElectionTimeOutput,
        HoraryChartOutput,
        MundaneIngressChartOutput,
    )

    model_map: dict[str, type[BaseModel]] = {
        "horary": HoraryChartOutput,
        "election": EvaluateElectionTimeOutput,
        "mundane_ingress": MundaneIngressChartOutput,
    }
    model = model_map.get(str(event_kind))
    if model is None:
        return
    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(
            f"western_event_chart (event_kind={event_kind}) 输出未通过契约校验"
        ) from exc


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="western_event_chart",
        bind=bind_kwargs(calculate_western_event_chart),
        request_model_loader=request_model_ref(_REQ_MODULE, "WesternEventChartRequest"),
        output_model_loader=request_model_ref(_OUT_MODULE, "WesternEventChartOutput"),
        summary=catalog_meta_fields("western_event_chart")[0],
        operation_label_zh=catalog_meta_fields("western_event_chart")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("event_divination", "timing"),
        input_modes=("event_clock",),
        keywords=catalog_meta_fields("western_event_chart")[2],
        cpu_bound=True,
        rest_path="/api/astrology/events/chart",
        output_validators=(_validate_event_chart_output,),
        omit_views=catalog_omit_views("western_event_chart"),
        batch_policy=BatchInputPolicy(
            context_clock_basis_field="analysis_clock_basis",
            solar_clock_bases=("local_mean_solar", "local_apparent_solar"),
        ),
    ),
    ToolSpec(
        name="sky_calendar",
        bind=bind_kwargs(calculate_sky_calendar),
        request_model_loader=request_model_ref(_REQ_MODULE, "SkyCalendarRequest"),
        output_model_loader=request_model_ref(_OUT_MODULE, "SkyCalendarOutput"),
        summary=catalog_meta_fields("sky_calendar")[0],
        operation_label_zh=catalog_meta_fields("sky_calendar")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing", "reference"),
        input_modes=("reference_lookup", "event_clock"),
        keywords=catalog_meta_fields("sky_calendar")[2],
        cpu_bound=True,
        rest_path="/api/astrology/sky-calendar",
        batch_policy=BatchInputPolicy(context_timezone_field="timezone"),
    ),
]
