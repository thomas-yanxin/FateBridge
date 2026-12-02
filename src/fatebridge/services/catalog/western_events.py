"""Western events tool declarations and domain binding helpers."""

from __future__ import annotations

from fatebridge.application.bindings import (
    ServiceRef,
    bind_kwargs,
    request_model_ref,
    service_ref,
)
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    InputMode,
    Intent,
    OmitView,
    ToolSpec,
)

_REQ_MODULE = "fatebridge.core.requests.western_events"
_OUT_MODULE = "fatebridge.core.contracts.western_events"


calculate_election = service_ref(
    "fatebridge.services.western_election", "calculate_election"
)


calculate_extrareturns = service_ref(
    "fatebridge.services.western_events", "calculate_extrareturns"
)


calculate_mundane = service_ref(
    "fatebridge.services.western_events", "calculate_mundane"
)


calculate_horary = service_ref("fatebridge.services.western_horary", "calculate_horary")


def _western_event_spec(
    name: str,
    service: ServiceRef,
    model_name: str,
    output_model_name: str,
    label: str,
    *,
    intent: tuple[Intent, ...],
    required_output_fields: tuple[str, ...],
    input_modes: tuple[InputMode, ...] = ("event_clock",),
    keywords: tuple[str, ...] = (),
    batch_policy: BatchInputPolicy | None = None,
    omit_views: dict[str, OmitView] | None = None,
) -> ToolSpec:
    """Register a western ephemeris-event technique (ingress chart / planetary return)."""
    return ToolSpec(
        name=name,
        bind=bind_kwargs(service),
        request_model_loader=request_model_ref(_REQ_MODULE, model_name),
        output_model_loader=request_model_ref(_OUT_MODULE, output_model_name),
        required_output_fields=required_output_fields,
        summary=(
            "按明确提问时刻起盘，核算月亮出宫前黄经事件与原典条件。"
            if name == "horary_chart"
            else (
                "按明确候选时刻起盘评估用事候选条件（支持窗口搜索）。"
                if name == "election_chart"
                else f"生成{label}（求解天文时刻后起盘）。"
            )
        ),
        operation_label_zh=label,
        tradition="western",
        intent=intent,
        input_modes=input_modes,
        keywords=keywords,
        cpu_bound=True,
        rest_path="/api/astrology/events/" + name.replace("_", "-"),
        omit_views=omit_views or {},
        batch_policy=batch_policy or BatchInputPolicy(),
    )


SPECS: list[ToolSpec] = [
    _western_event_spec(
        "mundane_ingress_chart",
        calculate_mundane,
        "AstroMundaneRequest",
        "MundaneIngressChartOutput",
        "世俗入宫盘",
        intent=("timing", "event_divination"),
        required_output_fields=("system", "ingress_term", "points"),
        input_modes=("event_clock",),
        keywords=(
            "世俗入宫盘",
            "世俗占星",
            "春分盘",
            "二分二至",
            "节气入宫",
            "西占",
            "无需生辰",
            "mundane",
            "ingress chart",
            "event",
        ),
    ),
    _western_event_spec(
        "planetary_returns",
        calculate_extrareturns,
        "AstroExtraReturnsRequest",
        "PlanetaryReturnsOutput",
        "多重回归",
        intent=("timing",),
        required_output_fields=("system", "returns"),
        input_modes=("birth_timed",),
        keywords=(
            "多重回归",
            "行星返照",
            "土星回归",
            "木星回归",
            "交点回归",
            "西占",
            "推运",
            "生命周期",
            "planetary returns",
            "saturn return",
            "jupiter return",
            "timing",
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    _western_event_spec(
        "horary_chart",
        calculate_horary,
        "AstroHoraryRequest",
        "HoraryChartOutput",
        "卜卦证据",
        intent=("event_divination",),
        required_output_fields=("system", "significators", "perfection"),
        input_modes=("event_clock",),
        keywords=(
            "卜卦",
            "卜卦占星",
            "无需生辰",
            "西占",
            "horary",
            "divination",
        ),
        batch_policy=BatchInputPolicy(
            context_clock_basis_field="analysis_clock_basis",
            solar_clock_bases=("local_mean_solar", "local_apparent_solar"),
        ),
        omit_views={
            "planets": OmitView(
                paths=("planets",),
                purpose="展开卜卦盘全部星体坐标与落宫明细。",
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
            "clock_and_basis": OmitView(
                paths=(
                    "calendar_conversion",
                    "clock_conversion",
                ),
                purpose="复核提问历法与钟时换算明细。",
            ),
            "backend_convention": OmitView(
                paths=("backend_convention",),
                purpose="查看极区/未定上升卜卦盘保留的原始制宫数值参考树。",
            ),
        },
    ),
    _western_event_spec(
        "election_chart",
        calculate_election,
        "AstroElectionRequest",
        "EvaluateElectionTimeOutput",
        "择日",
        intent=("event_divination", "timing"),
        required_output_fields=("system", "topic_id", "moon"),
        input_modes=("event_clock",),
        keywords=(
            "择日",
            "择时",
            "择日占星",
            "候选时刻",
            "无需生辰",
            "西占",
            "electional",
            "timing",
        ),
        batch_policy=BatchInputPolicy(
            context_clock_basis_field="analysis_clock_basis",
            solar_clock_bases=("local_mean_solar", "local_apparent_solar"),
        ),
        omit_views={
            "planets": OmitView(
                paths=("planets",),
                purpose="展开择日候选盘全部星体坐标明细。",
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
                purpose="复核候选时刻历法与钟时换算明细。",
            ),
        },
    ),
]
