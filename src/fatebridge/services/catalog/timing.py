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
        summary="八字时运统一工具：scope=comprehensive|luck_cycles|yearly|monthly|daily|hourly，覆盖大运/流年/流月/流日/流时与时间窗口（支持未知时辰三柱）。",
        operation_label_zh="时运综合分析",
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("timing",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=(
            "八字",
            "流年",
            "大运",
            "起运",
            "交运",
            "童限",
            "流月",
            "流日",
            "流时",
            "小运",
            "太岁",
            "十二节",
            "未知时辰",
            "三柱",
            "bazi",
            "timing",
            "luck cycles",
            "dayun",
            "liunian",
            "liuyue",
            "liuri",
            "liushi",
        ),
        rest_path="/api/bazi/timing",
        cpu_bound=True,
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
                    "yearly_timeline.*.element_effects",
                    "monthly_timeline.*.element_effects",
                    "daily_timeline.*.element_effects",
                    "hourly_timeline.*.element_effects",
                ),
                purpose="展开各时运层及时间轴的五行占比变化细节。",
            ),
            "layer_details": OmitView(
                paths=(
                    "timing_context",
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
                    "monthly_timeline.*.solar_term_window",
                ),
                purpose="展开大运及流月/流日/流时各层的藏干、原局关系与神煞详情。",
            ),
            "birth_time_sensitivity": OmitView(
                paths=(
                    "birth_time_sensitivity.event_analysis",
                    "birth_time_sensitivity.dayun_event_analysis",
                    "birth_time_sensitivity.dayun_boundary_ranges",
                    "birth_time_sensitivity.sampling_policy",
                ),
                purpose="展开出生时间敏感性采样策略及跳变事件探针原始轨迹明细。",
            ),
            "dayun_boundary_ranges": OmitView(
                paths=("dayun_boundary_ranges",),
                purpose="展开未知生时下各步大运起止边界区间。",
                omit_when=lambda req: getattr(req, "scope", "comprehensive")
                == "comprehensive",
            ),
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "analysis_calendar": _ANALYSIS_CALENDAR_VIEW,
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="solar_term_timeline",
        bind=bind_person(calculate_jieqi_timeline_analysis),
        request_model_loader=request_model_ref(_TIMING_REQ, "JieqiTimelineRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "SolarTermTimelineOutput"),
        summary="节气时间轴分析。",
        operation_label_zh="节气时间轴分析",
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("timing", "reference"),
        input_modes=("birth_timed",),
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
        cpu_bound=True,
        omit_views={
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "solar_terms": OmitView(
                paths=("solar_terms",),
                purpose="展开目标年份二十四节气完整网格。",
            ),
            "timeline_details": OmitView(
                paths=(
                    "jieqi_timeline.*.jieqi.timezone",
                    "jieqi_timeline.*.jieqi.date_key",
                    "jieqi_timeline.*.liuyue.stem",
                    "jieqi_timeline.*.liuri.stem",
                    "jieqi_timeline.*.liuri.branch",
                ),
                purpose="展开节气时间轴各节点的时区日期键及流月流日干支细节。",
            ),
            "analysis_clock": OmitView(
                paths=("person_info.time_adjustment",),
                purpose="核对真太阳时与出生钟时修正明细。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="solar_terms_for_year",
        bind=bind_kwargs(calculate_jieqi_year),
        request_model_loader=request_model_ref(_CAL_REQ, "JieqiYearRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "SolarTermsForYearOutput"),
        required_output_validator=_validate_jieqi_year_output,
        summary="指定年份节气时刻表。",
        operation_label_zh="节气年表",
        tradition="reference",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup", "event_clock"),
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
    ),
    ToolSpec(
        name="lunar_calendar_time",
        bind=bind_kwargs(calculate_nongli_time),
        request_model_loader=request_model_ref(_CAL_REQ, "NongliTimeRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "LunarCalendarTimeOutput"),
        summary="由公历日期与时刻换算农历、节气及干支上下文。",
        operation_label_zh="农历时间",
        tradition="reference",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup", "event_clock"),
        keywords=(
            "农历",
            "阴历",
            "公历转农历",
            "干支历",
            "节气",
            "月相",
            "满月",
            "历法换算",
            "lunar",
            "nongli",
            "moon phase",
            "calendar",
            "reference",
        ),
        rest_path="/api/calendar/lunar-time",
        batch_policy=BatchInputPolicy(true_solar_time_scope="analysis"),
        omit_views={
            "calendar_basis": _CALENDAR_BASIS_VIEW,
            "meihua": OmitView(
                paths=("lunar_calendar.meihua",),
                purpose="展开同次农历时间关联的梅花数理信息。",
            ),
        },
    ),
    ToolSpec(
        name="lunar_to_solar",
        bind=bind_kwargs(calculate_lunar_to_solar),
        request_model_loader=request_model_ref(_CAL_REQ, "LunarToSolarRequest"),
        output_model_loader=request_model_ref(_CAL_OUT, "LunarToSolarOutput"),
        summary="由农历年月日换算公历日期（1899–2100），闰月未指定且当年存在对应闰月时返回双候选。",
        operation_label_zh="农历转公历",
        tradition="reference",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup",),
        keywords=(
            "农历转公历",
            "阴历转阳历",
            "闰月",
            "历法换算",
            "lunar",
            "solar",
            "calendar",
        ),
        rest_path="/api/calendar/lunar-to-solar",
        next_tools=("bazi_birth_chart", "ziwei_birth_chart"),
        metadata_warning_extractor=_lunar_to_solar_warnings,
    ),
    ToolSpec(
        name="almanac_window",
        bind=bind_kwargs(calculate_almanac_window),
        request_model_loader=request_model_ref(_CAL_REQ, "AlmanacWindowRequest"),
        output_model_loader=request_model_ref(_CAL_OUT, "AlmanacWindowOutput"),
        summary="传统黄历与择日区间扫描：逐日输出农历、四柱干支、节气交节、建除十二神、二十八宿、日紫白飞星及地支刑冲合害破。",
        operation_label_zh="黄历择日区间",
        tradition="reference",
        epistemic_class="symbolic_calendrical",
        intent=("reference", "timing"),
        input_modes=("reference_lookup",),
        keywords=(
            "黄历",
            "择日",
            "择吉",
            "吉日",
            "黄道吉日",
            "建除十二神",
            "二十八宿",
            "日紫白",
            "冲合",
            "almanac",
            "auspicious date",
            "zeji",
        ),
        rest_path="/api/calendar/almanac-window",
        cpu_bound=True,
        batch_policy=BatchInputPolicy(context_timezone_field="timezone"),
        omit_views={
            "flying_star_grid": OmitView(
                paths=("days.*.daily_flying_star.palace_stars",),
                purpose="展开每日九宫紫白飞星完整宫位分布。",
            ),
            "pillar_details": OmitView(
                paths=(
                    "days.*.day_pillar.nayin",
                    "days.*.day_pillar.xunkong",
                    "days.*.month_pillar.nayin",
                    "days.*.month_pillar.xunkong",
                    "days.*.year_pillar.nayin",
                    "days.*.year_pillar.xunkong",
                ),
                purpose="展开每日干支纳音与旬空明细。",
            ),
            "jie_transition_details": OmitView(
                paths=(
                    "days.*.intra_day_jie_transition.before_month_pillar",
                    "days.*.intra_day_jie_transition.after_month_pillar",
                    "days.*.intra_day_jie_transition.before_jianchu_12",
                    "days.*.intra_day_jie_transition.after_jianchu_12",
                    "days.*.intra_day_jie_transition.before_huangdao_12",
                    "days.*.intra_day_jie_transition.after_huangdao_12",
                ),
                purpose="展开交节日交节前后月柱、建除与黄黑道完整对照。",
            ),
        },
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
        summary="跨流派确定性生时校对与候选差分：按十二时辰槽位对比多体系结构差异，并计算人生大事确定性应期命中。",
        operation_label_zh="生时校对差分",
        tradition="reference",
        epistemic_class="cross_tradition_composite",
        intent=("natal", "timing"),
        input_modes=("birth_date_only",),
        keywords=(
            "生时校对",
            "生时校正",
            "校正生时",
            "定盘",
            "未知时辰",
            "时辰差分",
            "rectification",
            "birth time",
            "birth time rectification",
        ),
        rest_path="/api/timing/birth-time-rectification",
        cpu_bound=True,
        omit_views={
            "candidates": OmitView(
                paths=("candidates",),
                purpose="展开各候选时辰槽位在所选流派下的完整结构指标。",
            ),
            "event_hits": OmitView(
                paths=("event_hits",),
                purpose="展开候选时辰 × 人生大事的逐事件命中矩阵。",
                unomit_when=lambda req: bool(getattr(req, "life_events", None)),
            ),
        },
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
        summary="跨流派时间轴对齐（多体系最大10年窗）：按统一UTC事件流对齐各体系换运与精准交点，并分层标明缺失前提。",
        operation_label_zh="跨流派时间轴对齐",
        tradition="reference",
        epistemic_class="cross_tradition_composite",
        intent=("timing",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=(
            "跨流派",
            "时间轴",
            "大运",
            "流年",
            "法达",
            "达沙",
            "洞微",
            "timeline",
            "cross_tradition",
        ),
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
        summary="跨流派主体画像桥接（多体系命盘 + 心理测量与生命事件）：输出各体系事实坐标与结构化索引。",
        operation_label_zh="跨体系主体画像",
        tradition="reference",
        epistemic_class="cross_tradition_composite",
        intent=("natal",),
        input_modes=("birth_timed", "birth_date_only", "questionnaire"),
        keywords=(
            "跨体系",
            "跨流派",
            "主体画像",
            "综合档案",
            "心理测量",
            "profile",
            "cross_tradition",
        ),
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
        summary="跨流派确定性日期与窗口反查：组合黄历干支/建除/星宿/农历、热带行星宫位/逆行/相位/月相/空亡与Panchanga扫描窗口。",
        operation_label_zh="跨流派择日反查",
        tradition="reference",
        epistemic_class="symbolic_calendrical",
        intent=("reference", "timing"),
        input_modes=("reference_lookup",),
        keywords=(
            "择日反查",
            "择吉",
            "吉日",
            "黄道吉日",
            "水逆",
            "满月",
            "月相",
            "星历反查",
            "跨流派",
            "panchanga",
            "void_of_course",
            "mercury retrograde",
            "moon phase",
            "auspicious date",
            "date_window_search",
        ),
        rest_path="/api/timing/date-window-search",
        cpu_bound=True,
        batch_policy=BatchInputPolicy(context_timezone_field="timezone"),
    ),
]
