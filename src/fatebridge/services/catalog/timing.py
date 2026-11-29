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
    EvidenceViews,
    EvidenceViewsBuilder,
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
    person_info = delivered.get("person_info")
    if isinstance(person_info, dict):
        dt = person_info.get("analysis_datetime")
        age = person_info.get("current_age")
        if dt and age is not None:
            parts.append(f"分析时刻 {dt}（{age}岁）")
        elif dt:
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


def _with_timing_views(extra: EvidenceViews) -> EvidenceViewsBuilder:
    def _build(views: EvidenceViews | None, /) -> EvidenceViews:
        merged: EvidenceViews = dict(views or {})
        for name, entry in extra.items():
            merged.setdefault(name, dict(entry))  # type: ignore[arg-type]
        return merged

    return _build


def _bazi_timing_evidence_views(views: EvidenceViews | None, /) -> EvidenceViews:
    merged: EvidenceViews = dict(views or {})
    if "interactions" in merged:
        inter = dict(merged["interactions"])
        raw_fields = inter.get("fields")
        fields = (
            [str(item) for item in raw_fields]
            if isinstance(raw_fields, (list, tuple))
            else []
        )
        for extra_field in ("liuri", "liushi"):
            if extra_field not in fields:
                fields.append(extra_field)
        inter["fields"] = fields
        merged["interactions"] = inter  # type: ignore[assignment]
    merged.setdefault(
        "calendar_basis",
        {
            "purpose": "复核同次出生历法、节气来源与实际星历模型。",
            "fields": ["calendar_context"],
        },
    )
    merged.setdefault(
        "element_effects",
        {
            "purpose": "展开各时运层叠加后的五行占比变化细节。",
            "fields": ["combined_effects", "dayun", "liunian"],
        },
    )
    return merged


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
        rest_path="/api/bazi/timing",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        summary_builder=build_bazi_timing_summary,
        evidence_views_builder=_bazi_timing_evidence_views,
        default_omit=(
            "calendar_context",
            "interaction_analysis",
            "combined_effects",
            "dayun.timing_context",
            "dayun.element_effects",
            "dayun.natal_relations",
            "dayun.shensha",
            "liunian.element_effects",
            "liuyue.hidden_stems",
            "liuyue.natal_relations",
            "liuyue.shensha",
            "liuri.hidden_stems",
            "liuri.natal_relations",
            "liuri.shensha",
            "liushi.hidden_stems",
            "liushi.natal_relations",
            "liushi.shensha",
            *_ANALYSIS_DATE_CONTEXT_OMIT,
            "analysis_calendar.analysis_year_jieqi.*.civil_point",
            "analysis_calendar.analysis_year_jieqi.*.comparison_policy",
            "analysis_calendar.liuyue_timeline.*.start_term.civil_point",
            "analysis_calendar.liuyue_timeline.*.start_term.comparison_policy",
            "analysis_calendar.liuyue_timeline.*.next_term.civil_point",
            "analysis_calendar.liuyue_timeline.*.next_term.comparison_policy",
            "analysis_calendar.jieqi_timeline.*.jieqi.civil_point",
            "analysis_calendar.jieqi_timeline.*.jieqi.comparison_policy",
        ),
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
        rest_path="/api/bazi/timing/luck-cycles",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        default_omit=("calendar_context", "timing_context"),
        evidence_views_builder=_with_timing_views(
            {
                "timing_context": {
                    "purpose": "展开完整大运起运交节、童限倒计时与时间轴边界。",
                    "fields": ["timing_context"],
                },
                "calendar_basis": {
                    "purpose": "复核同次出生历法、节气来源与实际星历模型。",
                    "fields": ["calendar_context"],
                },
            }
        ),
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
        rest_path="/api/bazi/timing/yearly",
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        cpu_bound=True,
        default_omit=("calendar_context", "yearly_timeline.*.element_effects"),
        evidence_views_builder=_with_timing_views(
            {
                "calendar_basis": {
                    "purpose": "复核同次出生历法、节气来源与实际星历模型。",
                    "fields": ["calendar_context"],
                },
            }
        ),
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
        rest_path="/api/bazi/timing/monthly",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        default_omit=(
            "calendar_context",
            *_ANALYSIS_DATE_CONTEXT_OMIT,
            "liuyue.solar_term_window.start_term.civil_point",
            "liuyue.solar_term_window.start_term.comparison_policy",
            "liuyue.solar_term_window.next_term.civil_point",
            "liuyue.solar_term_window.next_term.comparison_policy",
            "monthly_timeline.*.element_effects",
            "monthly_timeline.*.solar_term_window",
        ),
        evidence_views_builder=_with_timing_views(
            {
                "calendar_basis": {
                    "purpose": "复核同次出生历法、节气来源与实际星历模型。",
                    "fields": ["calendar_context"],
                },
                "analysis_calendar": {
                    "purpose": "展开分析日历法、节气主点与比较口径细节。",
                    "fields": ["analysis_calendar"],
                },
                "solar_term_precision": {
                    "purpose": "展开当月节气窗口主点与比较口径细节。",
                    "fields": ["liuyue.solar_term_window"],
                },
            }
        ),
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
        rest_path="/api/bazi/timing/daily",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        default_omit=(
            "calendar_context",
            *_ANALYSIS_DATE_CONTEXT_OMIT,
            "daily_timeline.*.element_effects",
        ),
        evidence_views_builder=_with_timing_views(
            {
                "calendar_basis": {
                    "purpose": "复核同次出生历法、节气来源与实际星历模型。",
                    "fields": ["calendar_context"],
                },
                "analysis_calendar": {
                    "purpose": "展开分析日历法、节气主点与比较口径细节。",
                    "fields": ["analysis_calendar"],
                },
            }
        ),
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
        rest_path="/api/bazi/timing/hourly",
        cpu_bound=True,
        resolve_time_defaults=resolve_bazi_analysis_time_defaults,
        default_omit=(
            "calendar_context",
            *_ANALYSIS_DATE_CONTEXT_OMIT,
            "hourly_timeline.*.element_effects",
        ),
        evidence_views_builder=_with_timing_views(
            {
                "calendar_basis": {
                    "purpose": "复核同次出生历法、节气来源与实际星历模型。",
                    "fields": ["calendar_context"],
                },
                "analysis_calendar": {
                    "purpose": "展开分析日历法、节气主点与比较口径细节。",
                    "fields": ["analysis_calendar"],
                },
            }
        ),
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
        rest_path="/api/calendar/solar-term-timeline",
        reproducibility=ReproducibilityPolicy(current_time_fields=("analysis_year",)),
        cpu_bound=True,
        default_omit=(
            "calendar_context",
            "target_year_jieqi",
            "person_info.time_adjustment",
            "analysis_context.scope",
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
        evidence_views_builder=_with_timing_views(
            {
                "calendar_basis": {
                    "purpose": "复核同次出生历法、节气来源与实际星历模型。",
                    "fields": ["calendar_context"],
                },
                "target_year_jieqi": {
                    "purpose": "展开目标年份二十四节气完整网格。",
                    "fields": ["target_year_jieqi"],
                },
                "solar_terms": {
                    "purpose": "展开节气时间轴中各节气主点与流月流日干支细节。",
                    "fields": ["jieqi_timeline"],
                },
                "analysis_clock": {
                    "purpose": "核对目标分析年份及执行时钟上下文。",
                    "fields": ["analysis_context"],
                },
            }
        ),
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
        rest_path="/api/calendar/solar-terms",
        default_omit=(
            "jieqi_year.*.civil_point",
            "jieqi_year.*.comparison_policy",
        ),
        summary_builder=_build_solar_terms_summary,
        evidence_views_builder=_with_timing_views(
            {
                "solar_term_precision": {
                    "purpose": "展开全年节气数值主点与比较口径细节。",
                    "fields": ["jieqi_year"],
                },
            }
        ),
    ),
    ToolSpec(
        name="lunar_calendar_time",
        bind=bind_kwargs(calculate_nongli_time),
        request_model_loader=request_model_ref(_CAL_REQ, "NongliTimeRequest"),
        required_output_fields=("nongli", "four_pillars"),
        summary="由公历日期与时刻换算农历、节气及干支上下文。",
        operation_label_zh="农历时间",
        family="timing",
        rest_path="/api/calendar/lunar-time",
        default_omit=(
            "calendar_context",
            "lunar_calendar.meihua",
            "lunar_calendar.previous_jieqi.civil_point",
            "lunar_calendar.previous_jieqi.comparison_policy",
            "lunar_calendar.next_jieqi.civil_point",
            "lunar_calendar.next_jieqi.comparison_policy",
        ),
        summary_builder=_build_lunar_calendar_time_summary,
        evidence_views_builder=_with_timing_views(
            {
                "calendar_basis": {
                    "purpose": "展开完整历法上下文与节气支撑详情。",
                    "fields": ["calendar_context"],
                },
                "meihua": {
                    "purpose": "展开同次农历时间关联的梅花数理信息。",
                    "fields": ["lunar_calendar.meihua"],
                },
                "solar_term_precision": {
                    "purpose": "展开前后节气数值主点与比较口径细节。",
                    "fields": [
                        "lunar_calendar.previous_jieqi",
                        "lunar_calendar.next_jieqi",
                    ],
                },
            }
        ),
        batch_policy=BatchInputPolicy(subject_mode="date_clock", context_prefixes=()),
    ),
]
