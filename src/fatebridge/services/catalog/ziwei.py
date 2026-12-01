"""Zi Wei Dou Shu tool declarations and domain binding helpers."""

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
    ToolSpec,
    has_time_window,
)
from fatebridge.core.reproducibility import ReproducibilityPolicy
from fatebridge.core.time_window import TimeWindow

if TYPE_CHECKING:
    from pydantic import BaseModel

_ZIWEI_REQ = "fatebridge.core.requests.ziwei"


def _window_span_months(request: BaseModel) -> int | None:
    window_start = getattr(request, "window_start", None)
    window_end = getattr(request, "window_end", None)
    if window_start is None and window_end is None:
        return None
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
        required_output_fields=("palaces", "ming_gong", "shen_gong", "wuxing_ju"),
        summary="紫微斗数本命盘（支持三合/中州/全书/飞星流派、天地人三盘、12宫飞星四化矩阵、来因宫、子斗及36项古典格局）。",
        operation_label_zh="紫微命盘",
        family="metaphysics",
        tradition="ziwei",
        intent=("natal",),
        input_modes=("birth_timed",),
        tier="primary",
        keywords=(
            "紫微斗数",
            "紫微",
            "命盘",
            "本命",
            "十二宫",
            "四化",
            "飞星",
            "三合",
            "格局",
            "性格",
            "事业",
            "感情",
            "婚姻",
            "财运",
            "ziwei",
            "natal",
            "career",
            "love",
        ),
        cpu_bound=True,
        rest_path="/api/ziwei/birth-chart",
        omit_views={
            "palaces": OmitView(
                paths=("palaces",),
                purpose="展开十二宫星曜、庙旺亮度与三方四正明细。",
            ),
            "flying_sihua": OmitView(
                paths=("flying_sihua",),
                purpose="展开飞星四化矩阵、离心/向心自化与禄转忌/忌转忌。",
            ),
            "void_systems": OmitView(
                paths=("void_systems",),
                purpose="展开截空、旬空、天空等空亡系统。",
            ),
            "calendar_basis": OmitView(
                paths=(
                    "person_info",
                    "calendar_basis",
                    "calendar_cycles.year_branch_cycles",
                ),
                purpose="展开出生历法口径、节气依据与年支神煞周期。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="ziwei_timing",
        bind=bind_person(calculate_ziwei_horoscope, also_pass=("birth_utc_offset",)),
        request_model_loader=request_model_ref(_ZIWEI_REQ, "ZiweiHoroscopeRequest"),
        required_output_fields=("scopes", "nominal_age"),
        summary="紫微斗数运限（大限/童限/小限/流年/流月/流日/流时、流年斗君、及可选大限/流年/流月批量列表）。",
        operation_label_zh="紫微运限",
        family="metaphysics",
        tradition="ziwei",
        intent=("timing",),
        input_modes=("birth_timed",),
        tier="primary",
        keywords=(
            "紫微斗数",
            "紫微",
            "运限",
            "运势",
            "今年运势",
            "流年",
            "大限",
            "小限",
            "流月",
            "流日",
            "转折",
            "事业",
            "感情",
            "财运",
            "ziwei",
            "timing",
            "career",
            "love",
        ),
        cpu_bound=True,
        rest_path="/api/ziwei/timing",
        omit_views={
            "palace_map": OmitView(
                paths=(
                    "scopes.*.palace_map",
                    "childhood_limit.palace_map",
                ),
                purpose="展开各层运限（大限/小限/流年/流月/流日/流时）与童限的十二宫飞星宫位映射。",
            ),
            "flowing_stars": OmitView(
                paths=(
                    "scopes.*.flowing_stars",
                    "scopes.*.flowing_star_basis",
                ),
                purpose="展开各层流禄、流羊、流陀、流魁、流钺、流昌、流曲、流马等流曜详情。",
            ),
            "mutagen_links": OmitView(
                paths=("scopes.*.mutagen_natal_links",),
                purpose="展开各层四化落回本命盘的宫位与星曜连线。",
            ),
            "scope_details": OmitView(
                paths=(
                    "birth_context",
                    "interpretation_scope",
                    "scopes.*.scope_palace_role",
                    "scopes.*.branch_index",
                    "scopes.*.stem_origin",
                    "scopes.*.palace_map",
                    "scopes.*.flowing_stars",
                    "scopes.*.flowing_star_basis",
                    "scopes.*.mutagen_natal_links",
                    "childhood_limit.palace_map",
                ),
                purpose="展开出生上下文、作用域说明及六层完整四化连线、流曜与宫位映射。",
            ),
            "calendar_basis": OmitView(
                paths=(
                    "person_info",
                    "annual_cycles",
                    "natal_prerequisites",
                    "nominal_age_calendar",
                    "calendar_basis",
                ),
                purpose="展开运限虚岁历法与本命前置依据。",
            ),
            "yearly_list": OmitView(
                paths=("yearly_list",),
                purpose="展开窗口或批量流年运限列表。",
                unomit_when=has_time_window,
            ),
            "monthly_list": OmitView(
                paths=("monthly_list",),
                purpose="展开窗口或批量流月运限列表。",
                unomit_when=lambda req: (
                    (span := _window_span_months(req)) is not None and span <= 60
                ),
            ),
            "decadal_list": OmitView(
                paths=("decadal_list",),
                purpose="展开窗口或批量大限列表。",
                unomit_when=lambda req: (
                    (span := _window_span_months(req)) is not None and span > 60
                ),
            ),
        },
        reproducibility=ReproducibilityPolicy(
            current_time_fields=(
                "analysis_year",
                "analysis_month",
                "analysis_day",
                "analysis_hour",
                "analysis_minute",
            )
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="ziwei_rules",
        bind=bind_kwargs(calculate_ziwei_rules),
        request_model_loader=request_model_ref(_ZIWEI_REQ, "ZiweiRulesRequest"),
        required_output_fields=("rule_catalogue",),
        summary="紫微斗数规则查表：按年干与流派返回四化及格局目录。",
        operation_label_zh="紫微规则",
        family="metaphysics",
        tradition="ziwei",
        intent=("reference",),
        input_modes=("reference_lookup",),
        tier="specialized",
        keywords=(
            "紫微斗数",
            "紫微规则",
            "四化表",
            "古典格局",
            "规则查表",
            "流派",
            "ziwei",
            "rules",
            "reference",
        ),
        rest_path="/api/ziwei/rules",
        omit_views={
            "named_patterns": OmitView(
                paths=("rule_catalogue.named_patterns",),
                purpose="展开紫微古典格局完整规则目录。",
            ),
        },
    ),
]
