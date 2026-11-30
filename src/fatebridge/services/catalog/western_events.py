"""Western events tool declarations and domain binding helpers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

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
    ServiceResult,
    SummaryBuilder,
    ToolSpec,
    ToolTier,
)
from fatebridge.core.requests.base import CARDINAL_INGRESS_TO_ZH

if TYPE_CHECKING:
    from pydantic import BaseModel

_REQ_MODULE = "fatebridge.core.requests.western_events"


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


def _build_mundane_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("mundane_ingress_chart")
    ctx = delivered.get("analysis_context")
    year = ctx.get("year") if isinstance(ctx, Mapping) else None
    term_raw: object = None
    if isinstance(payload, Mapping):
        term_raw = payload.get("ingress_term")
    if term_raw is None and isinstance(ctx, Mapping):
        term_raw = ctx.get("ingress_term")
    term_map: dict[str, str] = {str(k): v for k, v in CARDINAL_INGRESS_TO_ZH.items()}
    term_zh = (
        term_map.get(term_raw, term_raw)
        if isinstance(term_raw, str) and term_raw
        else "节气"
    )
    year_prefix = f"{year} 年" if isinstance(year, int) else ""
    if not isinstance(payload, Mapping):
        return f"{year_prefix}{term_zh}入宫盘。"
    local_label = payload.get("ingress_datetime_local")
    utc_label = payload.get("ingress_datetime_utc")
    if isinstance(local_label, str) and len(local_label) >= 16:
        clock_summary = f"{local_label[:16].replace('T', ' ')}（当地）"
    elif isinstance(utc_label, str) and len(utc_label) >= 16:
        clock_summary = f"{utc_label[:16].replace('T', ' ')} UTC（当地钟时未定义）"
    else:
        clock_summary = "入宫时刻已解析"
    asc = payload.get("ascendant")
    asc_label = asc.get("sign_label") if isinstance(asc, Mapping) else None
    if isinstance(asc_label, str) and asc_label:
        return f"{year_prefix}{term_zh}入宫盘：入宫时刻 {clock_summary}，上升 {asc_label}。"
    return f"{year_prefix}{term_zh}入宫盘：入宫时刻 {clock_summary}。"


def _return_display_date(moment: object) -> str:
    if not isinstance(moment, Mapping):
        return "—"
    local_label = moment.get("datetime_local")
    if isinstance(local_label, str) and local_label:
        return local_label.partition("T")[0]
    utc_label = moment.get("datetime_utc")
    if isinstance(utc_label, str) and utc_label:
        return f"{utc_label.partition('T')[0]}（UTC）"
    return "UTC 钟面无唯一表示"


def _build_planetary_returns_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("planetary_returns")
    if not isinstance(payload, Mapping):
        return "多重回归。"
    returns = payload.get("returns")
    if not isinstance(returns, list):
        return "多重回归。"
    ws = payload.get("window_start")
    we = payload.get("window_end")
    if ws is not None or we is not None:
        win_label = f"{ws or '..'}..{we or '..'}"
        total_in_win = sum(
            len(item["returns_in_window"])
            for item in returns
            if isinstance(item, Mapping)
            and isinstance(item.get("returns_in_window"), list)
        )
        return f"多重回归（{win_label}）：窗口内共 {total_in_win} 次行星返照。"
    parts: list[str] = []
    for item in returns:
        if not isinstance(item, Mapping) or item.get("status") == "unavailable":
            continue
        body_label = item.get("body_label") or item.get("body")
        if not isinstance(body_label, str) or not body_label:
            continue
        parts.append(
            f"{body_label}下次返照 {_return_display_date(item.get('next_return'))}"
        )
    return "多重回归：" + "；".join(parts) if parts else "多重回归。"


def _build_horary_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("horary_chart")
    ctx = delivered.get("analysis_context")
    category_label = (
        payload.get("category_label")
        if isinstance(payload, Mapping)
        else (ctx.get("category_label") if isinstance(ctx, Mapping) else None)
    )
    cat_text = str(category_label) if category_label else "综合"
    if not isinstance(payload, Mapping):
        return f"卜卦（{cat_text}）。"
    house = payload.get("quesited_house")
    if isinstance(house, int):
        base = f"卜卦（{cat_text}），所问宫位为第{house}宫。"
    else:
        base = f"卜卦（{cat_text}）。"
    perfection = payload.get("perfection")
    if (
        isinstance(perfection, Mapping)
        and perfection.get("status") == "underdetermined_reference_geometry"
    ):
        return base.rstrip("。") + "（极区上升未定）。"
    return base


def _build_election_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("election")
    ctx = delivered.get("analysis_context")
    topic_label = (
        payload.get("topic_label")
        if isinstance(payload, Mapping)
        else (ctx.get("topic_label") if isinstance(ctx, Mapping) else None)
    )
    topic_text = str(topic_label) if topic_label else "择日"
    if not isinstance(payload, Mapping):
        return f"择日（{topic_text}）候选盘。"
    topic_house = payload.get("topic_house")
    head = (
        f"择日（{topic_text}，第{topic_house}宫）候选盘"
        if isinstance(topic_house, int)
        else f"择日（{topic_text}）候选盘"
    )
    clauses: list[str] = []
    if isinstance(payload.get("planets"), Mapping):
        clauses.append("已核对星体")
    moon = payload.get("moon")
    if isinstance(moon, Mapping) and moon.get("void_of_course") is not None:
        clauses.append("月亮空亡" if moon["void_of_course"] else "月亮非空亡")
    factors = payload.get("factors")
    if isinstance(factors, list):
        clauses.append(f"已评估 {len(factors)} 项条件")
    ms = payload.get("marriage_significators")
    if isinstance(ms, Mapping) and ms:
        clauses.append("已包含婚嫁主星")
    windows = payload.get("candidate_windows")
    if isinstance(windows, list):
        clauses.append(f"附 {len(windows)} 个候选窗口")
    if clauses:
        return f"{head}，{'，'.join(clauses)}。"
    return f"{head}。"


def _western_event_spec(
    name: str,
    service: ServiceRef,
    model_name: str,
    label: str,
    *,
    intent: tuple[Intent, ...],
    input_modes: tuple[InputMode, ...] = ("event_clock",),
    tier: ToolTier = "specialized",
    keywords: tuple[str, ...] = (),
    required_output_fields: tuple[str, ...] | None = None,
    batch_policy: BatchInputPolicy | None = None,
    omit_views: dict[str, OmitView] | None = None,
    summary_builder: SummaryBuilder | None = None,
) -> ToolSpec:
    """Register a western ephemeris-event technique (ingress chart / planetary return)."""
    return ToolSpec(
        name=name,
        bind=bind_kwargs(service),
        request_model_loader=request_model_ref(_REQ_MODULE, model_name),
        required_output_fields=required_output_fields or (name,),
        summary=(
            "按明确提问时刻起盘，核算月亮出宫前黄经事件与原典条件；禁生死/疾病/生育判断。"
            if name == "horary_chart"
            else (
                "按明确候选时刻起盘评估非医疗活动条件（支持窗口搜索）。"
                if name == "evaluate_election_time"
                else f"生成{label}（求解天文时刻后起盘）。"
            )
        ),
        operation_label_zh=label,
        family="western_event",
        tradition="western",
        intent=intent,
        input_modes=input_modes,
        tier=tier,
        keywords=keywords,
        cpu_bound=True,
        rest_path="/api/astrology/events/" + name.replace("_", "-"),
        cli_request_file=name == "horary_chart",
        omit_views=omit_views or {},
        summary_builder=summary_builder,
        batch_policy=batch_policy or BatchInputPolicy(),
    )


SPECS: list[ToolSpec] = [
    _western_event_spec(
        "mundane_ingress_chart",
        calculate_mundane,
        "AstroMundaneRequest",
        "世俗入宫盘",
        intent=("timing", "event_divination"),
        input_modes=("event_clock",),
        tier="specialized",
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
        omit_views={
            "ephemeris_source": OmitView(
                paths=(
                    "mundane_ingress_chart.calculation_basis.physical_ephemeris_source",
                ),
                purpose="查看世俗入宫盘太阳入宫计算星历源与文件指纹。",
            ),
        },
        summary_builder=_build_mundane_summary,
    ),
    _western_event_spec(
        "planetary_returns",
        calculate_extrareturns,
        "AstroExtraReturnsRequest",
        "多重回归",
        intent=("timing",),
        input_modes=("birth_timed",),
        tier="specialized",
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
        summary_builder=_build_planetary_returns_summary,
    ),
    _western_event_spec(
        "horary_chart",
        calculate_horary,
        "AstroHoraryRequest",
        "卜卦证据",
        intent=("event_divination",),
        input_modes=("event_clock",),
        tier="primary",
        keywords=(
            "卜卦",
            "卜卦占星",
            "问事",
            "决策",
            "单事",
            "跳槽",
            "复合",
            "感情",
            "失物",
            "无需生辰",
            "西占",
            "horary",
            "decision",
            "divination",
        ),
        batch_policy=BatchInputPolicy(
            context_prefixes=("question_",),
            context_clock_basis_field="question_clock_basis",
            solar_clock_bases=("local_mean_solar", "local_apparent_solar"),
        ),
        omit_views={
            "planets": OmitView(
                paths=("horary_chart.planets",),
                purpose="展开卜卦盘全部星体坐标与落宫明细。",
            ),
            "significators_detail": OmitView(
                paths=(
                    "horary_chart.significators.querent.house_assignment",
                    "horary_chart.significators.querent.house_condition",
                    "horary_chart.significators.querent.essential_condition",
                    "horary_chart.significators.quesited.house_assignment",
                    "horary_chart.significators.quesited.house_condition",
                    "horary_chart.significators.quesited.essential_condition",
                    "horary_chart.significators.moon_co_significator",
                    "horary_chart.fortitudes",
                    "horary_chart.fortune",
                ),
                purpose="展开问卦/所问象征星宫位与尊贵状态、月亮共征星与福点实力评分。",
            ),
            "perfection_and_lunar": OmitView(
                paths=(
                    "horary_chart.moon.motion_basis",
                    "horary_chart.perfection.event_history",
                    "horary_chart.perfection.lilly_conditions",
                ),
                purpose="展开月亮出宫前实测运动轨迹与 Lilly 成事/阻断事件史。",
            ),
            "radicality_detail": OmitView(
                paths=(
                    "analysis_context.radicality_context",
                    "horary_chart.radicality.clauses",
                    "horary_chart.radicality.hour_inputs",
                    "horary_chart.radicality.reported_context",
                ),
                purpose="展开起盘有效性条款、行星时输入与上下文明细。",
            ),
            "chart_almuten": OmitView(
                paths=(
                    "horary_chart.chart_almuten",
                    "horary_chart.ephemeris_source_identity",
                ),
                purpose="查看全盘三分主星积分 (Almuten Figuris) 与星历源标识。",
            ),
            "clock_and_basis": OmitView(
                paths=(
                    "calendar_conversion",
                    "clock_conversion",
                    "horary_chart.calculation_basis",
                    "horary_chart.rule_profile",
                ),
                purpose="复核提问钟时换算、力学时/UT1 求解依据与规则配置。",
            ),
            "backend_convention": OmitView(
                paths=("horary_chart.backend_convention",),
                purpose="查看极区/未定上升卜卦盘保留的原始制宫数值参考树。",
            ),
        },
        summary_builder=_build_horary_summary,
    ),
    _western_event_spec(
        "evaluate_election_time",
        calculate_election,
        "AstroElectionRequest",
        "择日",
        intent=("event_divination", "timing"),
        input_modes=("event_clock",),
        tier="primary",
        keywords=(
            "择日",
            "择时",
            "择日占星",
            "签约",
            "开业",
            "搬家",
            "候选时刻",
            "无需生辰",
            "西占",
            "electional",
            "moving",
            "timing",
        ),
        required_output_fields=("election",),
        batch_policy=BatchInputPolicy(
            context_prefixes=("candidate_",),
            context_clock_basis_field="candidate_clock_basis",
            solar_clock_bases=("local_mean_solar", "local_apparent_solar"),
        ),
        omit_views={
            "planets": OmitView(
                paths=("election.planets",),
                purpose="展开择日候选盘全部星体坐标明细。",
            ),
            "lunar_motion": OmitView(
                paths=("election.moon.motion_basis",),
                purpose="查看择日盘月亮出宫前实测接触轨迹。",
            ),
            "marriage_significators": OmitView(
                paths=("election.marriage_significators",),
                purpose="展开婚嫁择日专项主星评估明细。",
            ),
            "clock_and_basis": OmitView(
                paths=(
                    "calendar_conversion",
                    "clock_conversion",
                    "election.calculation_basis.physical_ephemeris_source",
                ),
                purpose="复核候选时刻钟时换算与物理星历源依据。",
            ),
        },
        summary_builder=_build_election_summary,
    ),
]
