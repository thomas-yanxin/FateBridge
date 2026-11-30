"""Timing tool declarations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import (
    bind_kwargs,
    bind_person,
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
from fatebridge.core.reproducibility import ReproducibilityPolicy

if TYPE_CHECKING:
    from pydantic import BaseModel

_TIMING_REQ = "fatebridge.core.requests.timing"
_CAL_REQ = "fatebridge.core.requests.calendar"

calculate_comprehensive_timing = service_ref(
    "fatebridge.services.timing", "calculate_comprehensive_timing"
)
calculate_dayun_analysis = service_ref(
    "fatebridge.services.timing", "calculate_dayun_analysis"
)
calculate_jieqi_timeline_analysis = service_ref(
    "fatebridge.services.timing", "calculate_jieqi_timeline_analysis"
)
calculate_jieqi_year = service_ref(
    "fatebridge.services.calendar_tools", "calculate_jieqi_year"
)
calculate_liunian_analysis = service_ref(
    "fatebridge.services.timing", "calculate_liunian_analysis"
)
calculate_liuri_analysis = service_ref(
    "fatebridge.services.timing", "calculate_liuri_analysis"
)
calculate_liushi_analysis = service_ref(
    "fatebridge.services.timing", "calculate_liushi_analysis"
)
calculate_liuyue_analysis = service_ref(
    "fatebridge.services.timing", "calculate_liuyue_analysis"
)
calculate_nongli_time = service_ref(
    "fatebridge.services.calendar_tools", "calculate_nongli_time"
)


def resolve_bazi_analysis_time_defaults(
    result: ServiceResult, current: list[str]
) -> list[str]:
    reference = result.get("analysis_context")
    if isinstance(reference, dict):
        return list(reference["defaulted_from_clock"])
    return current


def _validate_jieqi_year_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
) -> None:
    if "selected_jieqi" in result:
        raise OutputContractError(
            "节气年表统一使用 jieqi_year，不得输出 selected_jieqi"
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
    jieqi_year = result.get("jieqi_year")
    if not isinstance(jieqi_year, list) or (not requested_jieqis and not jieqi_year):
        raise OutputContractError("全年节气输出缺少 jieqi_year 列表")


def build_bazi_timing_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    """Synthesize a truthful post-pruning summary for bazi_timing."""
    parts: list[str] = []
    ctx = delivered.get("analysis_context")
    if isinstance(ctx, dict):
        dt = ctx.get("analysis_datetime")
        if dt:
            parts.append(f"分析时刻 {dt}")

    pillars: list[str] = []
    dayun = delivered.get("dayun")
    if isinstance(dayun, dict):
        if dayun.get("current_dayun"):
            pillars.append(f"大运{dayun['current_dayun']}")
        elif dayun.get("status") == "before_dayun":
            xy = dayun.get("xiaoyun")
            if isinstance(xy, dict) and xy.get("pillar"):
                pillars.append(f"小运{xy['pillar']}")
    for label, key in (
        ("流年", "liunian"),
        ("流月", "liuyue"),
        ("流日", "liuri"),
        ("流时", "liushi"),
    ):
        layer = delivered.get(key)
        if isinstance(layer, dict) and layer.get("pillar"):
            pillars.append(f"{label}{layer['pillar']}")
    if pillars:
        parts.append("，".join(pillars))

    combined = delivered.get("combined_effects")
    if isinstance(combined, dict) and combined.get("overall_effect"):
        parts.append(f"五行效应={combined['overall_effect']}")

    interactions = delivered.get("interaction_analysis")
    if isinstance(interactions, dict) and isinstance(
        interactions.get("relations"), list
    ):
        parts.append(f"干支交互{len(interactions['relations'])}项")

    return "；".join(parts) + "。" if parts else "八字时运综合计算结果。"


def _build_solar_terms_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    year = delivered.get("year")
    terms = delivered.get("jieqi_year")
    if isinstance(year, int) and isinstance(terms, list):
        return f"{year}年节气时刻表，当前返回{len(terms)}个节气节点。"
    if isinstance(year, int):
        return f"{year}年节气时刻表结果已按所选字段返回。"
    return "节气年表结果已按所选字段返回。"


def _build_lunar_calendar_time_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    ctx = delivered.get("analysis_context")
    dt = ctx.get("corrected_datetime") if isinstance(ctx, dict) else None
    lunar = delivered.get("lunar_calendar")
    cal_ctx = delivered.get("calendar_context")
    nongli = delivered.get("nongli") or (
        lunar.get("display") if isinstance(lunar, dict) else None
    )
    jieqi = delivered.get("jieqi") or (
        lunar.get("jieqi") if isinstance(lunar, dict) else None
    )
    if not jieqi and isinstance(cal_ctx, dict):
        cur_term = cal_ctx.get("current_solar_term")
        if isinstance(cur_term, dict):
            jieqi = cur_term.get("name")
    parts: list[str] = []
    if isinstance(dt, str) and dt and isinstance(nongli, str) and nongli:
        parts.append(f"{dt} 对应农历{nongli}")
    elif isinstance(nongli, str) and nongli:
        parts.append(f"对应农历{nongli}")
    if isinstance(jieqi, str) and jieqi:
        parts.append(f"当前节气为{jieqi}")
    if parts:
        return "，".join(parts) + "。"
    return "农历时间换算结果已按所选字段返回。"


_ANALYSIS_DATE_CONTEXT_OMIT: tuple[str, ...] = (
    "analysis_calendar.analysis_date_context.current_solar_term.civil_point",
    "analysis_calendar.analysis_date_context.current_solar_term.comparison_policy",
    "analysis_calendar.analysis_date_context.next_solar_term.civil_point",
    "analysis_calendar.analysis_date_context.next_solar_term.comparison_policy",
    "analysis_calendar.analysis_date_context.bazi_month_boundary.start_term.civil_point",
    "analysis_calendar.analysis_date_context.bazi_month_boundary.start_term.comparison_policy",
    "analysis_calendar.analysis_date_context.bazi_month_boundary.next_term.civil_point",
    "analysis_calendar.analysis_date_context.bazi_month_boundary.next_term.comparison_policy",
    "analysis_calendar.analysis_date_context.lunar_calendar.previous_jieqi",
    "analysis_calendar.analysis_date_context.lunar_calendar.next_jieqi",
)

_CALENDAR_BASIS_VIEW = OmitView(
    paths=("calendar_context",),
    purpose="复核同次出生历法、节气来源与实际星历模型。",
)

_ANALYSIS_CALENDAR_VIEW = OmitView(
    paths=_ANALYSIS_DATE_CONTEXT_OMIT,
    purpose="展开分析日历法、节气主点与比较口径细节。",
)

SPECS: list[ToolSpec] = [
    ToolSpec(
        name="bazi_timing",
        bind=bind_person(calculate_comprehensive_timing),
        request_model_loader=request_model_ref(_TIMING_REQ, "TimingAnalysisRequest"),
        required_output_fields=(
            "four_pillars",
            "dayun",
            "liunian",
            "interaction_analysis",
        ),
        summary="时运综合：整合大运（含起运前小运/童限）/流年/流月/流日/流时及全量干支交互。",
        operation_label_zh="时运综合分析",
        family="timing",
        tradition="bazi",
        intent=("timing",),
        input_modes=("birth_timed", "birth_date_only"),
        tier="primary",
        keywords=(
            "八字",
            "时运",
            "运势",
            "今年运势",
            "流年",
            "大运",
            "流月",
            "流日",
            "流时",
            "小运",
            "转折",
            "未知时辰",
            "三柱",
            "事业",
            "感情",
            "财运",
            "bazi",
            "timing",
            "luck cycles",
        ),
        rest_path="/api/bazi/timing",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        summary_builder=build_bazi_timing_summary,
        omit_views={
            "interactions": OmitView(
                paths=("interaction_analysis",),
                purpose="展开大运、流年、流月、流日、流时与原局的全量干支交互明细。",
            ),
            "element_effects": OmitView(
                paths=(
                    "combined_effects",
                    "dayun.element_effects",
                    "liunian.element_effects",
                ),
                purpose="展开各时运层叠加后的五行占比变化细节。",
            ),
            "layer_details": OmitView(
                paths=(
                    "dayun.timing_context",
                    "dayun.natal_relations",
                    "dayun.shensha",
                    "liuyue.hidden_stems",
                    "liuyue.natal_relations",
                    "liuyue.shensha",
                    "liuri.hidden_stems",
                    "liuri.natal_relations",
                    "liuri.shensha",
                    "liushi.hidden_stems",
                    "liushi.natal_relations",
                    "liushi.shensha",
                ),
                purpose="展开大运及流月/流日/流时各层的藏干、原局关系与神煞详情。",
            ),
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "analysis_calendar": _ANALYSIS_CALENDAR_VIEW,
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="bazi_luck_cycles",
        bind=bind_person(calculate_dayun_analysis),
        request_model_loader=request_model_ref(_TIMING_REQ, "DayunAnalysisRequest"),
        required_output_fields=("dayun",),
        summary="大运时间轴、童限倒计时(X年Y月Z日)与起运前小运；省略日期按 as_of。",
        operation_label_zh="大运分析",
        family="timing",
        tradition="bazi",
        intent=("timing",),
        input_modes=("birth_timed",),
        tier="specialized",
        keywords=(
            "八字",
            "大运",
            "起运",
            "交运",
            "童限",
            "小运",
            "阶段",
            "转折",
            "运势",
            "bazi",
            "dayun",
            "luck cycles",
            "timing",
        ),
        rest_path="/api/bazi/timing/luck-cycles",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        omit_views={
            "timing_context": OmitView(
                paths=("timing_context",),
                purpose="展开完整大运起运交节、童限倒计时与时间轴边界。",
            ),
            "calendar_basis": _CALENDAR_BASIS_VIEW,
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="bazi_yearly_timing",
        bind=bind_person(calculate_liunian_analysis),
        request_model_loader=request_model_ref(_TIMING_REQ, "LiunianAnalysisRequest"),
        required_output_fields=("liunian",),
        summary="流年分析（含十神、刑冲合害破暗合及流年神煞）；多粒度整合用 bazi_timing。",
        operation_label_zh="流年分析",
        family="timing",
        tradition="bazi",
        intent=("timing",),
        input_modes=("birth_timed",),
        tier="specialized",
        keywords=(
            "八字",
            "流年",
            "今年运势",
            "明年运势",
            "太岁",
            "运势",
            "年度",
            "bazi",
            "liunian",
            "yearly",
            "timing",
        ),
        rest_path="/api/bazi/timing/yearly",
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        cpu_bound=True,
        omit_views={
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "element_effects": OmitView(
                paths=("yearly_timeline.*.element_effects",),
                purpose="展开流年时间轴各年份的五行占比变化细节。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="bazi_monthly_timing",
        bind=bind_person(calculate_liuyue_analysis),
        request_model_loader=request_model_ref(_TIMING_REQ, "LiuyueAnalysisRequest"),
        required_output_fields=("liuyue",),
        summary="十二节换月流月分析（含完整干支交互与神煞）；省略日期按 as_of。",
        operation_label_zh="流月分析",
        family="timing",
        tradition="bazi",
        intent=("timing",),
        input_modes=("birth_timed",),
        tier="specialized",
        keywords=(
            "八字",
            "流月",
            "月运",
            "十二节",
            "运势",
            "bazi",
            "liuyue",
            "monthly",
            "timing",
        ),
        rest_path="/api/bazi/timing/monthly",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        omit_views={
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "analysis_calendar": _ANALYSIS_CALENDAR_VIEW,
            "solar_term_precision": OmitView(
                paths=(
                    "liuyue.solar_term_window.start_term.civil_point",
                    "liuyue.solar_term_window.start_term.comparison_policy",
                    "liuyue.solar_term_window.next_term.civil_point",
                    "liuyue.solar_term_window.next_term.comparison_policy",
                    "monthly_timeline.*.solar_term_window",
                ),
                purpose="展开当月及流月时间轴节气窗口主点与比较口径细节。",
            ),
            "element_effects": OmitView(
                paths=("monthly_timeline.*.element_effects",),
                purpose="展开流月时间轴各月份的五行占比变化细节。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="bazi_daily_timing",
        bind=bind_person(calculate_liuri_analysis),
        request_model_loader=request_model_ref(_TIMING_REQ, "LiuriAnalysisRequest"),
        required_output_fields=("liuri",),
        summary="流日分析（含早晚子时政策、完整干支交互与神煞）；省略日期按 as_of。",
        operation_label_zh="流日分析",
        family="timing",
        tradition="bazi",
        intent=("timing",),
        input_modes=("birth_timed",),
        tier="specialized",
        keywords=(
            "八字",
            "流日",
            "日运",
            "早晚子时",
            "运势",
            "bazi",
            "liuri",
            "daily",
            "timing",
        ),
        rest_path="/api/bazi/timing/daily",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        omit_views={
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "analysis_calendar": _ANALYSIS_CALENDAR_VIEW,
            "element_effects": OmitView(
                paths=("daily_timeline.*.element_effects",),
                purpose="展开流日时间轴各日的五行占比变化细节。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="bazi_hourly_timing",
        bind=bind_person(calculate_liushi_analysis),
        request_model_loader=request_model_ref(_TIMING_REQ, "LiushiAnalysisRequest"),
        required_output_fields=("liushi",),
        summary="流时（时辰）分析（含早晚子时政策与完整干支交互）；省略日期按 as_of。",
        operation_label_zh="流时分析",
        family="timing",
        tradition="bazi",
        intent=("timing",),
        input_modes=("birth_timed",),
        tier="specialized",
        keywords=(
            "八字",
            "流时",
            "时运",
            "时辰",
            "bazi",
            "liushi",
            "hourly",
            "timing",
        ),
        rest_path="/api/bazi/timing/hourly",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        omit_views={
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "analysis_calendar": _ANALYSIS_CALENDAR_VIEW,
            "element_effects": OmitView(
                paths=("hourly_timeline.*.element_effects",),
                purpose="展开流时时间轴各时辰的五行占比变化细节。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="solar_term_timeline",
        bind=bind_person(calculate_jieqi_timeline_analysis),
        request_model_loader=request_model_ref(_TIMING_REQ, "JieqiTimelineRequest"),
        required_output_fields=("jieqi_timeline",),
        summary="节气时间轴分析。",
        operation_label_zh="节气时间轴分析",
        family="timing",
        tradition="bazi",
        intent=("timing", "reference"),
        input_modes=("birth_timed",),
        tier="specialized",
        keywords=(
            "八字",
            "节气时间轴",
            "二十四节气",
            "流月",
            "流日",
            "换月",
            "solar terms",
            "timeline",
            "timing",
        ),
        rest_path="/api/calendar/solar-term-timeline",
        reproducibility=ReproducibilityPolicy(current_time_fields=("analysis_year",)),
        cpu_bound=True,
        omit_views={
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "target_year_jieqi": OmitView(
                paths=("target_year_jieqi",),
                purpose="展开目标年份二十四节气完整网格。",
            ),
            "solar_terms": OmitView(
                paths=(
                    "jieqi_timeline.*.jieqi.civil_point",
                    "jieqi_timeline.*.jieqi.comparison_policy",
                    "jieqi_timeline.*.jieqi.resolution_provider",
                    "jieqi_timeline.*.jieqi.timezone",
                    "jieqi_timeline.*.jieqi.datetime",
                    "jieqi_timeline.*.jieqi.date_key",
                    "jieqi_timeline.*.jieqi.utc_offset_seconds",
                    "jieqi_timeline.*.jieqi.fold",
                    "jieqi_timeline.*.liuyue.stem",
                    "jieqi_timeline.*.liuri.stem",
                    "jieqi_timeline.*.liuri.branch",
                ),
                purpose="展开节气时间轴中各节气主点与流月流日干支细节。",
            ),
            "analysis_clock": OmitView(
                paths=("person_info.time_adjustment", "analysis_context.scope"),
                purpose="核对目标分析年份及执行时钟上下文。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="solar_terms_for_year",
        bind=bind_kwargs(calculate_jieqi_year),
        request_model_loader=request_model_ref(_CAL_REQ, "JieqiYearRequest"),
        required_output_fields=("analysis_context", "year"),
        required_output_validator=_validate_jieqi_year_output,
        summary="指定年份节气时刻表。",
        operation_label_zh="节气年表",
        family="timing",
        tradition="reference",
        intent=("reference",),
        input_modes=("reference_lookup", "event_clock"),
        tier="specialized",
        keywords=(
            "节气",
            "二十四节气",
            "节气年表",
            "交节时刻",
            "立春",
            "冬至",
            "历法",
            "solar terms",
            "calendar",
            "reference",
        ),
        rest_path="/api/calendar/solar-terms",
        omit_views={
            "solar_term_precision": OmitView(
                paths=(
                    "jieqi_year.*.civil_point",
                    "jieqi_year.*.comparison_policy",
                ),
                purpose="展开全年节气数值主点与比较口径细节。",
            ),
        },
        summary_builder=_build_solar_terms_summary,
    ),
    ToolSpec(
        name="lunar_calendar_time",
        bind=bind_kwargs(calculate_nongli_time),
        request_model_loader=request_model_ref(_CAL_REQ, "NongliTimeRequest"),
        required_output_fields=("nongli", "four_pillars"),
        summary="由公历日期与时刻换算农历、节气及干支上下文。",
        operation_label_zh="农历时间",
        family="timing",
        tradition="reference",
        intent=("reference",),
        input_modes=("reference_lookup", "event_clock"),
        tier="specialized",
        keywords=(
            "农历",
            "阴历",
            "公历转农历",
            "干支历",
            "节气",
            "月相",
            "历法换算",
            "lunar",
            "nongli",
            "calendar",
            "reference",
        ),
        rest_path="/api/calendar/lunar-time",
        omit_views={
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "meihua": OmitView(
                paths=("lunar_calendar.meihua",),
                purpose="展开同次农历时间关联的梅花数理信息。",
            ),
            "solar_term_precision": OmitView(
                paths=(
                    "lunar_calendar.previous_jieqi.civil_point",
                    "lunar_calendar.previous_jieqi.comparison_policy",
                    "lunar_calendar.next_jieqi.civil_point",
                    "lunar_calendar.next_jieqi.comparison_policy",
                ),
                purpose="展开前后节气数值主点与比较口径细节。",
            ),
        },
        summary_builder=_build_lunar_calendar_time_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock", context_prefixes=()),
    ),
]
