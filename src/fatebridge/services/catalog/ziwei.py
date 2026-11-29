"""Zi Wei Dou Shu tool declarations and domain binding helpers."""

from __future__ import annotations

from fatebridge.application.bindings import (
    bind_kwargs,
    bind_person,
    request_model_ref,
    service_ref,
)
from fatebridge.application.tool_spec import BatchInputPolicy, EvidenceViews, ToolSpec
from fatebridge.core.reproducibility import ReproducibilityPolicy

_ZIWEI_REQ = "fatebridge.core.requests.ziwei"

calculate_ziwei_birth = service_ref(
    "fatebridge.services.ziwei", "calculate_ziwei_birth"
)
calculate_ziwei_horoscope = service_ref(
    "fatebridge.services.ziwei", "calculate_ziwei_horoscope"
)
calculate_ziwei_rules = service_ref(
    "fatebridge.services.ziwei", "calculate_ziwei_rules"
)


def _ziwei_birth_evidence_views(views: EvidenceViews | None) -> EvidenceViews | None:
    merged: EvidenceViews = dict(views) if views else {}
    if "flying_sihua" not in merged:
        merged["flying_sihua"] = {
            "purpose": "展开飞星四化矩阵、来因宫、离心/向心自化与禄转忌/忌转忌。",
            "fields": [
                "analysis_context",
                "ziwei_birth.sihua",
                "ziwei_birth.flying_sihua",
            ],
        }
    return merged


def _ziwei_timing_evidence_views(views: EvidenceViews | None) -> EvidenceViews | None:
    existing = dict(views) if views else {}
    merged: EvidenceViews = {
        "scope_details": {
            "purpose": "展开出生上下文、规则配置、运限作用域说明及六层完整四化连线、流曜与宫位映射。",
            "fields": [
                "birth_context",
                "ziwei_horoscope.ruleset",
                "ziwei_horoscope.interpretation_scope",
                "ziwei_horoscope.scopes",
            ],
        },
        "palace_map": {
            "purpose": "展开各层运限（大限、小限、流年、流月、流日、流时）与童限的十二宫飞星宫位映射。",
            "fields": [
                "ziwei_horoscope.scopes.decadal.palace_map",
                "ziwei_horoscope.scopes.minor_limit.palace_map",
                "ziwei_horoscope.scopes.yearly.palace_map",
                "ziwei_horoscope.scopes.monthly.palace_map",
                "ziwei_horoscope.scopes.daily.palace_map",
                "ziwei_horoscope.scopes.hourly.palace_map",
                "ziwei_horoscope.childhood_limit",
            ],
        },
    }
    for key, value in existing.items():
        if key not in merged:
            merged[key] = value
    return merged


def _ziwei_rules_evidence_views(views: EvidenceViews | None) -> EvidenceViews | None:
    merged: EvidenceViews = dict(views) if views else {}
    if "named_patterns" not in merged:
        merged["named_patterns"] = {
            "purpose": "展开紫微古典格局完整规则目录。",
            "fields": ["rule_catalogue.named_patterns"],
        }
    return merged


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="ziwei_birth_chart",
        bind=bind_person(calculate_ziwei_birth, also_pass=("birth_utc_offset",)),
        request_model_loader=request_model_ref(_ZIWEI_REQ, "ZiweiBirthRequest"),
        required_output_fields=("ziwei_birth",),
        summary="紫微斗数本命盘（支持三合/中州/全书/飞星流派、天地人三盘、12宫飞星四化矩阵、来因宫、子斗及36项古典格局）。",
        operation_label_zh="紫微命盘",
        family="metaphysics",
        cpu_bound=True,
        rest_path="/api/ziwei/birth-chart",
        default_omit=(
            "person_info",
            "ziwei_birth.palaces",
            "ziwei_birth.flying_sihua",
            "ziwei_birth.void_systems",
            "ziwei_birth.calendar_basis",
            "ziwei_birth.calendar_cycles.year_branch_cycles",
        ),
        evidence_views_builder=_ziwei_birth_evidence_views,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="ziwei_timing",
        bind=bind_person(calculate_ziwei_horoscope, also_pass=("birth_utc_offset",)),
        request_model_loader=request_model_ref(_ZIWEI_REQ, "ZiweiHoroscopeRequest"),
        required_output_fields=("ziwei_horoscope",),
        summary="紫微斗数运限（大限/童限/小限/流年/流月/流日/流时、流年斗君、及可选大限/流年/流月批量列表）。",
        operation_label_zh="紫微运限",
        family="metaphysics",
        cpu_bound=True,
        rest_path="/api/ziwei/timing",
        default_omit=(
            "person_info",
            "birth_context",
            "ziwei_horoscope.annual_cycles",
            "ziwei_horoscope.natal_prerequisites",
            "ziwei_horoscope.nominal_age_calendar",
            "ziwei_horoscope.calendar_basis",
            "ziwei_horoscope.interpretation_scope",
            "ziwei_horoscope.calendar_rules",
            "ziwei_horoscope.ruleset",
            "ziwei_horoscope.childhood_limit.palace_map",
            "ziwei_horoscope.scopes.*.scope_palace_role",
            "ziwei_horoscope.scopes.*.branch_index",
            "ziwei_horoscope.scopes.*.stem_origin",
            "ziwei_horoscope.scopes.*.palace_map",
            "ziwei_horoscope.scopes.*.flowing_star_basis",
            "ziwei_horoscope.scopes.*.flowing_stars",
            "ziwei_horoscope.scopes.*.mutagen_natal_links",
        ),
        evidence_views_builder=_ziwei_timing_evidence_views,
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
        rest_path="/api/ziwei/rules",
        default_omit=("rule_catalogue.named_patterns",),
        evidence_views_builder=_ziwei_rules_evidence_views,
    ),
]
