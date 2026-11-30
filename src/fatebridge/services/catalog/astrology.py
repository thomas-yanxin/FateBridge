"""Astrology tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    InputMode,
    Intent,
    OmitView,
    ServiceResult,
    SummaryBuilder,
    ToolSpec,
    ToolTier,
    Tradition,
    has_time_window,
)
from fatebridge.core.jyotish.dasha import summarize_vimshottari_payload
from fatebridge.services.catalog.astro_bindings import (
    bind_astro_natal_chart,
    bind_relationship_chart,
    calculate_core_chart_analysis,
    calculate_germany_chart_analysis,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_ASTRO_REQ = "fatebridge.core.requests.astrology"

_RELATIVE_MODE_LABELS_ZH = {
    "compare": "比较盘",
    "composite": "组合盘",
    "influence": "影响盘",
    "timespace": "时空中点盘",
    "marks": "马克斯盘",
}


def _chart_profile_notes(delivered: ServiceResult) -> list[str]:
    profile = delivered.get("chart_profile")
    if not isinstance(profile, dict):
        return []
    notes: list[str] = []
    for field in (
        "ephemeris_reference_points",
        "angle_definition",
        "house_axis_convention",
        "house_position_projection",
        "orbital_fallback",
        "fixed_stars",
    ):
        qualification = profile.get(field)
        if not isinstance(qualification, dict):
            continue
        note = qualification.get("note_zh")
        if field == "orbital_fallback" and not note:
            fb = qualification.get("approximate_planets")
            if isinstance(fb, list) and fb:
                note = f"轨道近似天体：{'、'.join(str(x) for x in fb)}。"
        if isinstance(note, str) and note and note not in notes:
            notes.append(note)
    return notes


def _build_core_chart_summary(
    delivered: ServiceResult,
    _request: BaseModel | None,
    /,
    *,
    default_chart_type: str = "chart",
) -> str:
    profile = delivered.get("chart_profile")
    chart_type = (
        profile.get("chart_type")
        if isinstance(profile, dict) and isinstance(profile.get("chart_type"), str)
        else default_chart_type
    )
    parts: list[str] = []
    planets = delivered.get("planets")
    if isinstance(planets, list):
        parts.append(f"{len(planets)} 个星体与虚点")
    houses = delivered.get("houses")
    if isinstance(houses, list):
        parts.append(f"{len(houses)} 个宫位")
    aspects = delivered.get("aspects")
    if isinstance(aspects, list):
        parts.append(f"{len(aspects)} 条相位")
    sectors = delivered.get("thirteen_sectors")
    if isinstance(sectors, list):
        parts.append(f"{len(sectors)} 个扇区")
    hellenistic = delivered.get("hellenistic")
    if isinstance(hellenistic, dict) and hellenistic:
        sect = hellenistic.get("sect")
        parts.append(f"希腊昼夜盘（{sect}）" if sect else "希腊昼夜层")
    classical = delivered.get("classical")
    if isinstance(classical, dict) and classical:
        if isinstance(classical.get("planets"), dict) and classical["planets"]:
            parts.append("含古典星体层")
        elif "lots" in classical or "almuten_figuris" in classical:
            parts.append("含古典昼夜与希腊签层")
        else:
            parts.append("含古典基础层")
    apparent = delivered.get("apparent_model_positions")
    if isinstance(apparent, dict) and apparent:
        parts.append("含太阳偏折坐标层")
    header = f"{chart_type}：{'，'.join(parts)}。" if parts else f"{chart_type}。"
    notes = _chart_profile_notes(delivered)
    return " ".join([header, *notes]) if notes else header


def _core_chart_summary_builder(default_chart_type: str) -> SummaryBuilder:
    def _builder(delivered: ServiceResult, request: BaseModel | None, /) -> str:
        return _build_core_chart_summary(
            delivered, request, default_chart_type=default_chart_type
        )

    return _builder


def _build_relationship_chart_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    rel_profile = delivered.get("relationship_profile")
    mode = (
        rel_profile.get("relative_mode_normalized")
        if isinstance(rel_profile, dict)
        else None
    )
    mode_label = _RELATIVE_MODE_LABELS_ZH.get(str(mode or ""), "关系盘")
    parts: list[str] = [f"已生成 FateBridge {mode_label}分析。"]

    synastry = delivered.get("synastry_aspects")
    if isinstance(synastry, list):
        parts.append(f"合盘相位 {len(synastry)} 条。")
    in_to_out = delivered.get("in_to_out_aspects")
    if isinstance(in_to_out, list):
        parts.append(f"A对B相位主体 {len(in_to_out)} 个。")
    out_to_in = delivered.get("out_to_in_aspects")
    if isinstance(out_to_in, list):
        parts.append(f"B对A相位主体 {len(out_to_in)} 个。")

    chart = delivered.get("chart")
    if isinstance(chart, dict) and chart:
        chart_bits: list[str] = []
        if isinstance(chart.get("planets"), list):
            chart_bits.append(f"{len(chart['planets'])} 颗行星")
        if isinstance(chart.get("houses"), list):
            chart_bits.append(f"{len(chart['houses'])} 个宫位")
        if isinstance(chart.get("aspects"), list):
            chart_bits.append(f"{len(chart['aspects'])} 条相位")
        if chart_bits:
            parts.append(f"主盘包含 {'、'.join(chart_bits)}。")

    marks_charts = delivered.get("marks_charts")
    if isinstance(marks_charts, dict) and marks_charts:
        marks_bits = [
            f"{role} {len(mc['planets'])} 星"
            for role, mc in marks_charts.items()
            if isinstance(mc, dict) and isinstance(mc.get("planets"), list)
        ]
        if marks_bits:
            parts.append(f"马克斯个人盘：{'，'.join(marks_bits)}。")

    has_inner = isinstance(delivered.get("inner"), dict) and bool(
        delivered.get("inner")
    )
    has_outer = isinstance(delivered.get("outer"), dict) and bool(
        delivered.get("outer")
    )
    if has_inner and has_outer:
        parts.append("已包含双方影响图盘。")
    elif has_inner or has_outer:
        parts.append(f"已包含{'内方' if has_inner else '外方'}影响图盘。")

    in_mid = delivered.get("in_to_out_midpoint")
    if isinstance(in_mid, dict) and in_mid:
        hit_count = sum(len(v) for v in in_mid.values() if isinstance(v, list))
        parts.append(f"A对B中点相位命中 {hit_count} 条。")
    out_mid = delivered.get("out_to_in_midpoint")
    if isinstance(out_mid, dict) and out_mid:
        hit_count = sum(len(v) for v in out_mid.values() if isinstance(v, list))
        parts.append(f"B对A中点相位命中 {hit_count} 条。")

    in_ant = delivered.get("in_to_out_antiscia")
    if isinstance(in_ant, list):
        parts.append(f"A对B映点命中 {len(in_ant)} 条。")
    out_ant = delivered.get("out_to_in_antiscia")
    if isinstance(out_ant, list):
        parts.append(f"B对A映点命中 {len(out_ant)} 条。")

    comp_in = delivered.get("composite_to_inner_aspects")
    comp_out = delivered.get("composite_to_outer_aspects")
    if isinstance(comp_in, list) or isinstance(comp_out, list):
        parts.append("已包含组合盘对双方的比较相位。")

    return " ".join(parts)


def _build_hamburg_midpoint_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    parts: list[str] = []
    analysis = delivered.get("midpoint_analysis")
    if isinstance(analysis, dict):
        profile = analysis.get("profile")
        if isinstance(profile, dict) and isinstance(profile.get("factor_count"), int):
            parts.append(f"{profile['factor_count']} 个因素")
        status = analysis.get("status")
        if isinstance(status, str) and status:
            parts.append(f"计算状态 {status}")
        solar_arc = analysis.get("solar_arc_analysis")
        if isinstance(solar_arc, dict) and isinstance(solar_arc.get("status"), str):
            parts.append(f"太阳弧 {solar_arc['status']}")
    midpoints = delivered.get("midpoints")
    if isinstance(midpoints, list):
        parts.append(f"{len(midpoints)} 条七曜中点")
    midpoint_aspects = delivered.get("midpoint_aspects")
    if isinstance(midpoint_aspects, list):
        parts.append(f"{len(midpoint_aspects)} 条中点相位")
    planets = delivered.get("planets")
    if isinstance(planets, list):
        parts.append(f"{len(planets)} 个本命星体")
    return f"德国中点盘：{'，'.join(parts)}。" if parts else "德国中点盘。"


def _build_human_design_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    parts: list[str] = []
    bg = delivered.get("bodygraph")
    if isinstance(bg, dict):
        hd_type = bg.get("type")
        subtype = bg.get("subtype")
        authority = bg.get("authority")
        if isinstance(hd_type, str) and hd_type:
            type_str = f"{hd_type}（{subtype}）" if subtype else hd_type
            parts.append(type_str)
        if isinstance(authority, str) and authority:
            parts.append(f"内在权威 {authority}")
    profile = delivered.get("profile")
    if isinstance(profile, str) and profile:
        parts.append(f"人生角色 {profile}")
    cross = delivered.get("incarnation_cross")
    if isinstance(cross, dict) and isinstance(cross.get("name"), str):
        parts.append(cross["name"])
    variables = delivered.get("variables")
    if isinstance(variables, dict) and isinstance(variables.get("code"), str):
        parts.append(f"Variable {variables['code']}")
    return f"人类图：{'，'.join(parts)}。" if parts else "人类图。"


def _build_vedic_chart_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    vedic = delivered.get("vedic_chart")
    if not isinstance(vedic, dict):
        return "印占本命。"
    ayanamsa = vedic.get("ayanamsa")
    header = (
        f"印占本命（{ayanamsa}）"
        if isinstance(ayanamsa, str) and ayanamsa
        else "印占本命"
    )
    charts = vedic.get("charts")
    chart_codes = [str(k) for k in charts.keys()] if isinstance(charts, dict) else []
    d1 = charts.get("D1") if isinstance(charts, dict) else None
    asc = d1.get("ascendant") if isinstance(d1, dict) else None
    asc_sign = (
        (asc.get("sign_zh") or asc.get("sign")) if isinstance(asc, dict) else None
    )
    moon_nak = vedic.get("moon_nakshatra")

    info_bits: list[str] = []
    if isinstance(asc_sign, str) and asc_sign:
        info_bits.append(f"上升{asc_sign}")
    if isinstance(moon_nak, str) and moon_nak:
        info_bits.append(f"月宿{moon_nak}")

    clauses: list[str] = []
    if info_bits:
        clauses.append("，".join(info_bits))
    if chart_codes:
        clauses.append(f"已包含分盘 {', '.join(chart_codes)}")
    return f"{header}：{'；'.join(clauses)}。" if clauses else f"{header}。"


def _build_vimshottari_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    return summarize_vimshottari_payload(delivered)


def _vimshottari_needs_antardashas(request: BaseModel) -> bool:
    if has_time_window(request):
        return True
    depth = getattr(request, "dasha_depth", 2)
    return isinstance(depth, int) and depth > 2


def _vedic_division_requested(division: int) -> object:
    def _check(request: BaseModel) -> bool:
        divisions = getattr(request, "divisions", None)
        return bool(divisions and division in divisions)

    return _check


def _chart_spec(
    name: str,
    rest_path: str,
    variant: str,
    label: str,
    *,
    required_output_fields: tuple[str, ...],
    tradition: Tradition = "western",
    intent: tuple[Intent, ...] = ("natal",),
    input_modes: tuple[InputMode, ...] = ("birth_timed",),
    tier: ToolTier = "specialized",
    keywords: tuple[str, ...] = (),
    omit_views: dict[str, OmitView] | None = None,
    summary_builder: SummaryBuilder | None = None,
) -> ToolSpec:
    return ToolSpec(
        name=name,
        bind=bind_kwargs(
            calculate_core_chart_analysis, fixed={"chart_variant": variant}
        ),
        request_model_loader=request_model_ref(
            _ASTRO_REQ,
            "AstroSpecialtyRequest" if variant == "chart13" else "AstroChartRequest",
        ),
        required_output_fields=required_output_fields,
        summary=f"离线{label}（高精度星历或近似回退）。",
        operation_label_zh=label,
        family="astro",
        tradition=tradition,
        intent=intent,
        input_modes=input_modes,
        tier=tier,
        keywords=keywords,
        cpu_bound=True,
        rest_path=rest_path,
        omit_views=omit_views or {},
        summary_builder=summary_builder,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    )


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="human_design",
        bind=bind_kwargs(
            service_ref("fatebridge.services.human_design", "calculate_human_design")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.human_design", "HumanDesignRequest"
        ),
        required_output_fields=(
            "activations",
            "variables",
            "bodygraph",
            "profile",
            "incarnation_cross",
        ),
        summary="人类图：88°双时刻、26激活、通道与类型权威；区分已定义/未定义中心。",
        operation_label_zh="人类图",
        family="astro",
        tradition="human_design",
        intent=("natal", "timing", "compatibility"),
        input_modes=("birth_timed", "pair_birth"),
        tier="primary",
        keywords=(
            "人类图",
            "human design",
            "88度设计时刻",
            "bodygraph",
            "类型",
            "人生角色",
            "内在权威",
            "通道",
            "闸门",
            "定义中心",
            "性格",
            "人格",
            "合盘",
            "关系",
            "合作",
            "决策",
            "personality",
            "compatibility",
            "decision",
        ),
        cpu_bound=True,
        rest_path="/api/human-design/chart",
        omit_views={
            "activations": OmitView(
                paths=("activations",),
                purpose="展开人格与设计共 26 项星体闸门、爻、色、调、基激活明细。",
            ),
            "depth_evidence": OmitView(
                paths=("depth_evidence.line_fixings", "variables.personality_colors"),
                purpose="展开耀升/落陷定爻依据与人格四箭头色阶明细。",
            ),
            "bodygraph_details": OmitView(
                paths=(
                    "bodygraph.gate_sources",
                    "bodygraph.circuitry.circuits",
                    "definition_bridging",
                ),
                purpose="展开闸门来源、回路归属与定义桥接闸门详情。",
            ),
            "design_and_time": OmitView(
                paths=("time_scales", "design_solver"),
                purpose="复核88°设计时刻求解器与力学时/世界时标度回执。",
            ),
            "birth_time_sensitivity": OmitView(
                paths=("birth_time_sensitivity.activation_variants",),
                purpose="展开出生时间不确定窗口内的激活变体明细。",
            ),
            "cycle_context": OmitView(
                paths=("cycle_context",),
                purpose="展开流年/土星回归/天王星对冲等周期参考上下文。",
            ),
            "transit_activations": OmitView(
                paths=("transit_overlay.transit_activations",),
                purpose="展开流日星象叠加激活明细。",
                unomit_when=lambda req: getattr(req, "transit_datetime", None)
                is not None,
            ),
            "composite_bodygraph": OmitView(
                paths=("composite.composite_bodygraph",),
                purpose="展开双人合盘完整人体图通道与中心细节。",
                unomit_when=lambda req: getattr(req, "partner", None) is not None,
            ),
        },
        summary_builder=_build_human_design_summary,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="astrology_chart",
        bind=bind_astro_natal_chart,
        request_model_loader=request_model_ref(_ASTRO_REQ, "AstroNatalChartRequest"),
        required_output_fields=("planets", "chart_profile"),
        summary="离线西占本命盘（高精度星历或近似回退）；可选 opaque_solar 偏折层。",
        operation_label_zh="星盘",
        family="astro",
        tradition="western",
        intent=("natal",),
        input_modes=("birth_timed",),
        tier="primary",
        keywords=(
            "星盘",
            "本命盘",
            "西占",
            "占星",
            "回归黄道",
            "宫位",
            "相位",
            "性格",
            "感情",
            "事业",
            "natal",
            "western",
            "astrology",
            "personality",
            "career",
            "love",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/chart",
        omit_views={
            "houses_and_dignity": OmitView(
                paths=("houses", "planets.*.dignity"),
                purpose="展开十二宫宫头与行星本质尊贵（dignity）。",
            ),
            "classical_detail": OmitView(
                paths=("classical", "classical_patterns"),
                purpose="展开古典昼夜盘、定位星链、希腊签、Almuten Figuris、托勒密层与古典格局。",
            ),
            "aspect_evidence": OmitView(
                paths=(
                    "aspect_evidence",
                    "chart_profile.aspect_policy",
                    "balance_basis",
                    "context_geometry",
                ),
                purpose="展开相位容许度、入出相运动依据与元素模式统计明细。",
            ),
            "fixed_stars": OmitView(
                paths=("fixed_stars",),
                purpose="展开本命星体合相恒星明细。",
            ),
            "planetary_hours": OmitView(
                paths=("planetary_hours",),
                purpose="展开出生时刻行星日与行星时明细。",
            ),
            "apparent_model_positions": OmitView(
                paths=("apparent_model_positions",),
                purpose="展开 opaque_solar 太阳引力偏折对比坐标层。",
                unomit_when=lambda req: getattr(req, "apparent_model", "native")
                != "native",
            ),
        },
        summary_builder=_core_chart_summary_builder("chart"),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    _chart_spec(
        "thirteen_sector_chart",
        "/api/astrology/thirteen-sector-chart",
        "chart13",
        "13等分扇区盘",
        required_output_fields=("planets", "chart_profile", "thirteen_sectors"),
        input_modes=("birth_timed",),
        tier="specialized",
        keywords=(
            "星盘",
            "13等分扇区盘",
            "十三扇区",
            "西占",
            "占星",
            "等分扇区",
            "本命盘",
            "thirteen sector",
            "western",
            "astrology",
            "natal",
        ),
        omit_views={
            "houses_and_aspects": OmitView(
                paths=("houses", "aspects", "aspect_evidence", "planets.*.dignity"),
                purpose="展开十二宫、相位列表与行星尊贵明细。",
            ),
            "classical_detail": OmitView(
                paths=("classical", "classical_patterns"),
                purpose="展开古典占星昼夜、定位星、希腊签与托勒密层。",
            ),
            "fixed_stars": OmitView(
                paths=("fixed_stars",),
                purpose="展开恒星合相明细。",
            ),
            "planetary_hours": OmitView(
                paths=("planetary_hours",),
                purpose="展开行星日与行星时明细。",
            ),
            "balance_and_policy": OmitView(
                paths=(
                    "element_balance",
                    "modality_balance",
                    "balance_basis",
                    "chart_profile.aspect_policy",
                    "chart_profile.physical_ephemeris_source",
                ),
                purpose="展开元素模式分布、相位策略与星历源回执。",
            ),
            "sector_evidence": OmitView(
                paths=("planets.*.sector13_evidence",),
                purpose="展开各星体 13 等分扇区边界与落位依据。",
            ),
            "birth_time_sensitivity": OmitView(
                paths=(
                    "birth_time_sensitivity.factor_spans",
                    "birth_time_sensitivity.sector_assignments",
                    "birth_time_sensitivity.clock_policy",
                    "birth_time_sensitivity.scope",
                    "birth_time_sensitivity.samples",
                    "birth_time_sensitivity.physical_ephemeris_sources",
                ),
                purpose="展开出生时间不确定窗口内的 13 扇区漂移与采样明细。",
            ),
        },
        summary_builder=_core_chart_summary_builder("chart13"),
    ),
    _chart_spec(
        "hellenistic_chart",
        "/api/astrology/hellenistic-chart",
        "hellen_chart",
        "希腊盘",
        required_output_fields=("planets", "chart_profile", "hellenistic"),
        input_modes=("birth_timed",),
        tier="specialized",
        keywords=(
            "星盘",
            "希腊盘",
            "古典占星",
            "希腊占星",
            "昼夜盘",
            "整宫制",
            "希腊签",
            "定位星",
            "本命盘",
            "hellenistic",
            "classical astrology",
            "natal",
        ),
        omit_views={
            "classical_detail": OmitView(
                paths=(
                    "classical_patterns",
                    "classical.ptolemy",
                    "classical.planets",
                    "classical.dispositors",
                    "classical.topic_almutens",
                    "classical.solar_condition_policy",
                    "classical.orientality_policy",
                    "classical.syzygy",
                    "classical.almuten_figuris.method",
                    "classical.almuten_figuris.points",
                ),
                purpose="展开古典希腊星体详表、定位星链、Almuten Figuris 计分明细、托勒密层与孕前朔望。",
            ),
            "aspect_evidence": OmitView(
                paths=(
                    "aspect_evidence",
                    "balance_basis",
                    "chart_profile.aspect_policy",
                    "planets.*.dignity.scope",
                ),
                purpose="展开相位依据、元素统计与尊贵口径说明。",
            ),
            "fixed_stars": OmitView(
                paths=("fixed_stars",),
                purpose="展开恒星合相明细。",
            ),
            "planetary_hours": OmitView(
                paths=("planetary_hours",),
                purpose="展开行星日与行星时明细。",
            ),
        },
        summary_builder=_core_chart_summary_builder("hellen_chart"),
    ),
    ToolSpec(
        name="guolao_chart",
        bind=bind_kwargs(
            service_ref("fatebridge.services.guolao", "calculate_guolao_chart")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.guolao", "GuolaoChartRequest"
        ),
        required_output_fields=("guolao",),
        summary="果老研究盘：七政四余坐标、赤经宿界、宫度主、命度身宫、十干化曜、神煞与洞微大限。",
        operation_label_zh="果老星宗盘",
        family="astro",
        tradition="guolao",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        tier="primary",
        keywords=(
            "果老星宗",
            "七政四余",
            "二十八宿",
            "赤经宿度",
            "洞微大限",
            "命度",
            "身宫",
            "十干化曜",
            "命盘",
            "运势",
            "阶段",
            "guolao",
            "qizheng siyu",
            "natal",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/guolao-chart",
        omit_views={
            "dongwei": OmitView(
                paths=(
                    "guolao.dongwei_daxian.periods",
                    "guolao.timing.dongwei_daxian.periods",
                ),
                purpose="展开 106 年洞微大限起限童限与十二宫限段明细。",
                unomit_when=has_time_window,
            ),
            "reference_chart": OmitView(
                paths=("planets", "houses", "angles", "chart_profile"),
                purpose="展开参考西方黄道宫位、四角与行星坐标（非果老功能宫）。",
            ),
            "palaces_and_mansions": OmitView(
                paths=(
                    "guolao.palaces",
                    "guolao.planetary_mansions",
                    "guolao.mansion_boundaries",
                    "guolao.si_yu_sign_index",
                    "guolao.god_sign_index",
                ),
                purpose="展开十二功能宫、二十八宿赤经宿界与四余/神煞宫位索引。",
            ),
            "body_coordinates": OmitView(
                paths=(
                    "guolao.bodies.*.latitude",
                    "guolao.bodies.*.longitude_speed",
                    "guolao.bodies.*.right_ascension",
                    "guolao.bodies.*.declination",
                    "guolao.bodies.*.mansion.right_ascension",
                    "guolao.bodies.*.mansion.longitude",
                    "guolao.bodies.*.mansion.coordinate",
                    "guolao.bodies.*.mansion.degree_in_mansion",
                    "guolao.bodies.*.mansion.mansion_width",
                    "guolao.bodies.*.mansion.boundary_distance",
                    "guolao.bodies.*.mansion.determinative_star",
                    "guolao.bodies.*.mansion.coordinate_unit",
                    "guolao.bodies.*.mansion.placement_basis",
                ),
                purpose="展开七政四余赤道/黄道精细坐标与宿度距星依据。",
            ),
            "timing_details": OmitView(
                paths=(
                    "guolao.timing.transit_bodies",
                    "guolao.timing.mansion_boundaries",
                    "guolao.timing.profile",
                    "guolao.timing.small_limit.source_id",
                    "guolao.timing.small_limit.locator",
                    "guolao.timing.small_limit.method",
                    "guolao.timing.small_limit.year_boundary_basis",
                ),
                purpose="展开流年行运星体、宿界与小限规则出处。",
            ),
            "derivation_basis": OmitView(
                paths=(
                    "guolao.profile",
                    "guolao.validation",
                    "guolao.god_positions.branches",
                    "guolao.god_positions.aliases",
                    "guolao.god_positions.source_id",
                    "guolao.god_positions.locator",
                    "guolao.life_palace.mansion",
                    "guolao.life_palace.birth_clock",
                    "guolao.life_palace.clock_basis",
                    "guolao.life_palace.method",
                    "guolao.life_palace.sun_palace_basis",
                    "guolao.life_palace.seasonal_anchor_policy",
                    "guolao.body_palace.mansion",
                    "guolao.body_palace.basis",
                ),
                purpose="复核命宫/身宫起法依据、神煞来源定位与校勘档案。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="vedic_chart",
        bind=bind_kwargs(
            service_ref("fatebridge.services.jyotish", "calculate_vedic_chart")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.jyotish", "VedicChartRequest"
        ),
        required_output_fields=("vedic_chart",),
        summary="印占整宫与十六分盘，含 Shadbala、Bhava Bala、Yoga、Arudha 与 Ashtakavarga。",
        operation_label_zh="印度盘",
        family="astro",
        tradition="vedic",
        intent=("natal",),
        input_modes=("birth_timed",),
        tier="primary",
        keywords=(
            "印占",
            "印度占星",
            "印度盘",
            "恒星黄道",
            "十六分盘",
            "分盘",
            "六力",
            "八分表",
            "二十七宿",
            "婚姻",
            "配偶",
            "D9",
            "事业",
            "D10",
            "性格",
            "natal",
            "vedic",
            "jyotish",
            "shadbala",
            "ashtakavarga",
            "career",
            "marriage",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/vedic-chart",
        omit_views={
            "d9": OmitView(
                paths=("vedic_chart.charts.D9",),
                purpose="展开九分盘（D9 Navamsha）。",
                unomit_when=_vedic_division_requested(9),  # type: ignore[arg-type]
            ),
            "d10": OmitView(
                paths=("vedic_chart.charts.D10",),
                purpose="展开十分盘（D10 Dashamsha）。",
                unomit_when=_vedic_division_requested(10),  # type: ignore[arg-type]
            ),
            "divisions": OmitView(
                paths=(
                    "vedic_chart.charts.D2",
                    "vedic_chart.charts.D3",
                    "vedic_chart.charts.D4",
                    "vedic_chart.charts.D7",
                    "vedic_chart.charts.D9",
                    "vedic_chart.charts.D10",
                    "vedic_chart.charts.D12",
                    "vedic_chart.charts.D16",
                    "vedic_chart.charts.D20",
                    "vedic_chart.charts.D24",
                    "vedic_chart.charts.D27",
                    "vedic_chart.charts.D30",
                    "vedic_chart.charts.D40",
                    "vedic_chart.charts.D45",
                    "vedic_chart.charts.D60",
                ),
                purpose="展开全部已计算分盘（D2–D60）。",
                unomit_when=lambda req: bool(getattr(req, "divisions", None)),
            ),
            "houses": OmitView(
                paths=(
                    "vedic_chart.charts.D1.houses",
                    "vedic_chart.charts.D1.graha_aspects",
                    "vedic_chart.charts.D1.planets.*.dispositor_relationship",
                    "vedic_chart.charts.D1.planets.*.physical_state",
                ),
                purpose="展开 D1 十二宫宫主、行星相位与落点物理/定位星状态。",
            ),
            "strengths": OmitView(
                paths=(
                    "vedic_chart.strengths.sthana_bala",
                    "vedic_chart.strengths.dig_bala",
                    "vedic_chart.strengths.naisargika_bala",
                    "vedic_chart.strengths.drik_bala",
                    "vedic_chart.strengths.kala_bala",
                    "vedic_chart.strengths.cheshta_bala",
                    "vedic_chart.strengths.bhava_bala",
                    "vedic_chart.strengths.shadbala_assessment.ishta_kashta",
                ),
                purpose="展开六力与宫位力（Shadbala / Bhava Bala）明细。",
            ),
            "ashtakavarga": OmitView(
                paths=("vedic_chart.ashtakavarga",),
                purpose="展开八分表（Ashtakavarga 与 Pinda）。",
            ),
            "nakshatras": OmitView(
                paths=("vedic_chart.nakshatras",),
                purpose="展开全盘星体二十七宿（Nakshatra / Pada）。",
            ),
            "bhava_chalit": OmitView(
                paths=(
                    "vedic_chart.bhava_chalit.bhavas",
                    "vedic_chart.bhava_chalit.placements",
                ),
                purpose="展开宫位偏移盘（Bhava Chalit）。",
            ),
            "profile_and_sensitivity": OmitView(
                paths=("vedic_chart.profile", "vedic_chart.birth_time_sensitivity"),
                purpose="展开印占配置档案与出生时间敏感度。",
            ),
        },
        summary_builder=_build_vedic_chart_summary,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="vimshottari_dasha",
        bind=bind_kwargs(
            service_ref("fatebridge.services.jyotish", "calculate_vimshottari")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.jyotish", "VimshottariDashaRequest"
        ),
        required_output_fields=(
            "analysis_context",
            "person_info",
            "vimshottari",
            "summary",
        ),
        summary="印占 Vimshottari 分期（及可选 Yogini / Ashtottari / Chara）：2–6层大运子期与出生剩余运。",
        operation_label_zh="印占 Vimshottari 分期",
        family="astro",
        tradition="vedic",
        intent=("timing",),
        input_modes=("birth_timed",),
        tier="primary",
        keywords=(
            "印占",
            "印度占星",
            "vimshottari",
            "dasha",
            "yogini",
            "ashtottari",
            "chara",
            "分期",
            "大运",
            "运势",
            "今年运势",
            "阶段",
            "转折",
            "vedic",
            "jyotish",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/vimshottari-dasha",
        omit_views={
            "timeline": OmitView(
                paths=("vimshottari.timeline.*.antardashas",),
                purpose="展开各大运期下的二级子运（Antardasha）完整时间线。",
                unomit_when=_vimshottari_needs_antardashas,
            ),
            "subdivisions": OmitView(
                paths=("vimshottari.subdivisions.siblings_by_level",),
                purpose="展开 3–6 层递归运主链的同层九星分期。",
            ),
            "birth_time_sensitivity": OmitView(
                paths=("vimshottari.birth_time_sensitivity", "vimshottari.rule_ids"),
                purpose="展开月宿交界与出生时间敏感度摘要及规则编号。",
            ),
            "yogini_timeline": OmitView(
                paths=("yogini.timeline",),
                purpose="展开 Yogini 36年分期完整时间线。",
                unomit_when=lambda req: bool(getattr(req, "include_yogini", False)),
            ),
            "ashtottari_timeline": OmitView(
                paths=("ashtottari.timeline",),
                purpose="展开 Ashtottari 108年分期完整时间线。",
                unomit_when=lambda req: bool(getattr(req, "include_ashtottari", False)),
            ),
            "chara_timeline": OmitView(
                paths=("chara.timeline",),
                purpose="展开 Jaimini Chara 星座大运完整时间线。",
                unomit_when=lambda req: bool(getattr(req, "include_chara", False)),
            ),
        },
        summary_builder=_build_vimshottari_summary,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="hamburg_midpoint_chart",
        bind=bind_kwargs(calculate_germany_chart_analysis),
        request_model_loader=request_model_ref(_ASTRO_REQ, "AstroGermanyRequest"),
        required_output_fields=("base_chart", "midpoints", "chart_profile"),
        summary="德国中点盘：22因素、253中点轴、90/45/22.5度盘及可选真太阳弧。",
        operation_label_zh="德国盘",
        family="astro",
        tradition="western",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        tier="specialized",
        keywords=(
            "星盘",
            "德国盘",
            "德国中点盘",
            "汉堡学派",
            "中点盘",
            "中点轴",
            "太阳弧",
            "90度盘",
            "西占",
            "hamburg school",
            "uranian",
            "midpoint",
            "solar arc",
            "natal",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/hamburg-midpoint-chart",
        omit_views={
            "base_chart": OmitView(
                paths=(
                    "base_chart.chart_profile",
                    "base_chart.angles",
                    "base_chart.houses",
                    "base_chart.planets",
                    "base_chart.summary",
                    "planets",
                ),
                purpose="展开本命基础星盘（四轴、十二宫与行星位置）。",
            ),
            "midpoints": OmitView(
                paths=("midpoints", "midpoint_aspects"),
                purpose="展开七曜中点列表与中点相位。",
            ),
            "midpoint_axes": OmitView(
                paths=(
                    "midpoint_analysis.factors",
                    "midpoint_analysis.midpoint_axes",
                    "midpoint_analysis.profile.physical_ephemeris_source",
                ),
                purpose="展开 22 因素与 253 条完整中点轴明细。",
            ),
            "dials": OmitView(
                paths=(
                    "midpoint_analysis.dials",
                    "midpoint_analysis.solar_arc_analysis.dials",
                ),
                purpose="展开 90°/45°/22.5° 谐波刻度盘明细。",
            ),
            "solar_arc_details": OmitView(
                paths=(
                    "midpoint_analysis.solar_arc_analysis.directed_factors",
                    "midpoint_analysis.solar_arc_analysis.original_table_1925",
                    "midpoint_analysis.solar_arc_analysis.profile.key_source_comparison",
                    "midpoint_analysis.solar_arc_analysis.profile.sun_ephemeris_source",
                    "midpoint_analysis.solar_arc_analysis.daily_meridian",
                    "midpoint_analysis.solar_arc_analysis.mixed_pair_geometry",
                ),
                purpose="展开真太阳弧推进因素、1925 原表对照、日天顶与混合对几何。",
            ),
            "birth_time_sensitivity": OmitView(
                paths=(
                    "midpoint_analysis.birth_time_sensitivity.factor_spans",
                    "midpoint_analysis.birth_time_sensitivity.source_pattern",
                    "midpoint_analysis.birth_time_sensitivity.samples",
                    "midpoint_analysis.birth_time_sensitivity.physical_ephemeris_sources",
                    "midpoint_analysis.solar_arc_analysis.birth_time_sensitivity.samples",
                    "midpoint_analysis.solar_arc_analysis.birth_time_sensitivity.source_pattern",
                    "midpoint_analysis.comparative_geometry",
                ),
                purpose="展开出生时间不确定窗口内的因素漂移、采样与比较几何。",
            ),
        },
        summary_builder=_build_hamburg_midpoint_summary,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="relationship_chart",
        bind=bind_relationship_chart,
        request_model_loader=request_model_ref(_ASTRO_REQ, "AstroRelativeFlatRequest"),
        required_output_fields=("relationship_profile",),
        summary="关系/合盘：比较、影响、组合盘、Davison 变体及 Marks 个人盘。",
        operation_label_zh="关系星盘分析",
        family="astro",
        tradition="western",
        intent=("compatibility",),
        input_modes=("pair_birth",),
        tier="primary",
        keywords=(
            "合盘",
            "关系星盘",
            "比较盘",
            "组合盘",
            "影响盘",
            "时空中点盘",
            "马克思盘",
            "西占",
            "感情",
            "恋爱",
            "婚姻",
            "合作",
            "合伙",
            "关系",
            "synastry",
            "composite",
            "davison",
            "marks",
            "compatibility",
            "love",
            "partnership",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/relationship-chart",
        omit_views={
            "party_charts": OmitView(
                paths=("inner_chart", "outer_chart"),
                purpose="展开双人各自独立本命盘明细。",
            ),
            "influence_charts": OmitView(
                paths=("inner", "outer"),
                purpose="展开影响盘双方向单方图盘。",
            ),
            "midpoints": OmitView(
                paths=("in_to_out_midpoint", "out_to_in_midpoint"),
                purpose="展开比较盘双向中点相位命中。",
            ),
            "antiscia": OmitView(
                paths=(
                    "in_to_out_antiscia",
                    "out_to_in_antiscia",
                    "in_to_out_contra_antiscia",
                    "out_to_in_contra_antiscia",
                ),
                purpose="展开比较盘双向映点与反映点命中。",
            ),
            "composite_aspects": OmitView(
                paths=("composite_to_inner_aspects", "composite_to_outer_aspects"),
                purpose="展开组合盘对双方本命的比较相位。",
            ),
            "chart_details": OmitView(
                paths=(
                    "chart.aspect_evidence",
                    "chart.houses",
                    "chart.aspects",
                    "chart.planets.*.dignity",
                    "chart.balance_basis",
                    "chart.chart_profile.derivation_policy",
                    "chart.chart_profile.aspect_policy",
                    "chart.chart_profile.physical_ephemeris_source",
                ),
                purpose="展开合盘主盘宫位、相位详表、尊贵与推导口径。",
            ),
            "marks_details": OmitView(
                paths=(
                    "marks_charts.*.aspect_evidence",
                    "marks_charts.*.houses",
                    "marks_charts.*.aspects",
                    "marks_charts.*.planets.*.dignity",
                    "marks_charts.*.balance_basis",
                    "marks_charts.*.chart_profile.derivation_policy",
                    "marks_charts.*.chart_profile.aspect_policy",
                    "marks_charts.*.chart_profile.physical_ephemeris_source",
                ),
                purpose="展开 Marks 个人盘宫位、相位详表、尊贵与推导口径。",
            ),
        },
        summary_builder=_build_relationship_chart_summary,
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("inner_", "outer_"),
            pair_style="birth_fields",
        ),
    ),
]
