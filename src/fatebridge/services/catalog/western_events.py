"""Western events tool declarations and domain binding helpers."""

from __future__ import annotations

from pydantic import BaseModel

from fatebridge.application.bindings import (
    bind_kwargs,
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
        summary="西占事件/世俗占星统一入口：event_kind='horary'（卜卦盘）、'election'（择日盘与窗口搜索）或 'mundane_ingress'（二分二至世俗入宫盘）。",
        operation_label_zh="西占事件盘",
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("event_divination", "timing"),
        input_modes=("event_clock",),
        keywords=(
            "卜卦",
            "卜卦占星",
            "择日",
            "择时",
            "择日占星",
            "世俗入宫盘",
            "世俗占星",
            "春分盘",
            "二分二至",
            "节气入宫",
            "无需生辰",
            "西占",
            "horary",
            "electional",
            "mundane",
            "ingress chart",
            "divination",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/events/chart",
        output_validators=(_validate_event_chart_output,),
        omit_views={
            "planets": OmitView(
                paths=("planets",),
                purpose="展开卜卦盘或择日候选盘全部星体坐标与状态明细。",
            ),
            "significators_details": OmitView(
                paths=(
                    "significators.querent.house_assignment",
                    "significators.querent.house_condition",
                    "significators.querent.essential_condition",
                    "significators.quesited.house_assignment",
                    "significators.quesited.house_condition",
                    "significators.quesited.essential_condition",
                    "significators.moon_co_significator",
                    "fortitudes",
                    "fortune",
                ),
                purpose="展开问卦/所问象征星宫位与尊贵状态、月亮共征星与福点实力评分。",
            ),
            "perfection_and_lunar": OmitView(
                paths=(
                    "moon.motion_basis",
                    "perfection.event_history",
                    "perfection.lilly_conditions",
                ),
                purpose="展开月亮出宫前实测运动轨迹与 Lilly 成事/阻断事件史。",
            ),
            "radicality_details": OmitView(
                paths=(
                    "analysis_context.radicality_context",
                    "radicality.clauses",
                    "radicality.hour_inputs",
                    "radicality.reported_context",
                ),
                purpose="展开起盘有效性条款、行星时输入与上下文明细。",
            ),
            "chart_almuten": OmitView(
                paths=("chart_almuten",),
                purpose="查看全盘三分主星积分 (Almuten Figuris)。",
            ),
            "lunar_motion": OmitView(
                paths=("moon.motion_basis",),
                purpose="查看择日盘月亮出宫前实测接触轨迹。",
            ),
            "marriage_significators": OmitView(
                paths=("marriage_significators",),
                purpose="展开婚嫁择日专项主星评估明细。",
            ),
            "clock_and_basis": OmitView(
                paths=(
                    "calendar_conversion",
                    "clock_conversion",
                ),
                purpose="复核事件历法与钟时换算明细。",
            ),
            "backend_convention": OmitView(
                paths=("backend_convention",),
                purpose="查看极区/未定上升保留的原始制宫数值参考树。",
            ),
        },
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
        summary="西占星象日历（纯天象事件流，无需生辰）：按时间排序输出行星换座、逆行顺行停滞、新满月与上下弦、日月食及天象精准相位。",
        operation_label_zh="星象日历",
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing", "reference"),
        input_modes=("reference_lookup", "event_clock"),
        keywords=(
            "星象日历",
            "天象日历",
            "天象",
            "水逆",
            "行星逆行",
            "顺行",
            "停滞",
            "换座",
            "日食",
            "月食",
            "新月",
            "满月",
            "月相",
            "天象相位",
            "无需生辰",
            "sky calendar",
            "ephemeris",
            "retrograde",
            "station",
            "eclipse",
            "ingress",
            "lunation",
            "mundane aspect",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/sky-calendar",
        batch_policy=BatchInputPolicy(context_timezone_field="timezone"),
    ),
]
