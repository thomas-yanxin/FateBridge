"""Astrology tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    InputMode,
    Intent,
    OmitView,
    ToolSpec,
    Tradition,
    has_time_window,
)
from fatebridge.services.catalog.astro_bindings import (
    bind_astro_natal_chart,
    bind_relationship_chart,
    calculate_core_chart_analysis,
    calculate_germany_chart_analysis,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_ASTRO_REQ = "fatebridge.core.requests.astrology"
_ASTRO_OUT = "fatebridge.core.contracts.astro"


def _vimshottari_needs_antardashas(request: BaseModel) -> bool:
    if has_time_window(request):
        return True
    depth = getattr(request, "dasha_depth", 2)
    return isinstance(depth, int) and depth > 2


def _chart_spec(
    name: str,
    rest_path: str,
    variant: str,
    output_model_name: str,
    label: str,
    *,
    required_output_fields: tuple[str, ...],
    tradition: Tradition = "western",
    intent: tuple[Intent, ...] = ("natal",),
    input_modes: tuple[InputMode, ...] = ("birth_timed",),
    keywords: tuple[str, ...] = (),
    omit_views: dict[str, OmitView] | None = None,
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
        output_model_loader=request_model_ref(_ASTRO_OUT, output_model_name),
        required_output_fields=required_output_fields,
        summary=f"离线{label}（高精度星历或近似回退）。",
        operation_label_zh=label,
        tradition=tradition,
        intent=intent,
        input_modes=input_modes,
        keywords=keywords,
        cpu_bound=True,
        rest_path=rest_path,
        omit_views=omit_views or {},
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
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.human_design", "HumanDesignOutput"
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
        tradition="human_design",
        intent=("natal", "timing", "compatibility"),
        input_modes=("birth_timed", "pair_birth"),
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
            "合盘",
            "compatibility",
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
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            partner_field="partner",
        ),
    ),
    ToolSpec(
        name="astrology_chart",
        bind=bind_astro_natal_chart,
        request_model_loader=request_model_ref(_ASTRO_REQ, "AstroNatalChartRequest"),
        output_model_loader=request_model_ref(_ASTRO_OUT, "AstrologyChartOutput"),
        required_output_fields=("planets", "chart_profile"),
        summary="离线西占本命盘（高精度星历或近似回退）；可选 opaque_solar 偏折层。",
        operation_label_zh="星盘",
        tradition="western",
        intent=("natal",),
        input_modes=("birth_timed",),
        keywords=(
            "星盘",
            "本命盘",
            "西占",
            "占星",
            "回归黄道",
            "宫位",
            "相位",
            "事业",
            "感情",
            "财运",
            "natal",
            "western",
            "astrology",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/chart",
        omit_views={
            "houses_and_dignity": OmitView(
                paths=("houses", "planets.*.dignity"),
                purpose="展开十二宫宫头与行星本质尊贵（dignity）。",
            ),
            "classical_details": OmitView(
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
            "minor_aspects": OmitView(
                paths=("minor_aspects",),
                purpose="次要相位列表（30°/45°/72°/135°/144°/150°）",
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
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    _chart_spec(
        "thirteen_sector_chart",
        "/api/astrology/thirteen-sector-chart",
        "chart13",
        "ThirteenSectorChartOutput",
        "13等分扇区盘",
        required_output_fields=("planets", "chart_profile", "thirteen_sectors"),
        input_modes=("birth_timed",),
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
            "minor_aspects": OmitView(
                paths=("minor_aspects",),
                purpose="次要相位列表（30°/45°/72°/135°/144°/150°）",
            ),
            "classical_details": OmitView(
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
                ),
                purpose="展开元素模式分布与相位策略。",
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
                    "birth_time_sensitivity.samples",
                ),
                purpose="展开出生时间不确定窗口内的 13 扇区漂移与采样明细。",
            ),
        },
    ),
    _chart_spec(
        "hellenistic_chart",
        "/api/astrology/hellenistic-chart",
        "hellen_chart",
        "HellenisticChartOutput",
        "希腊盘",
        required_output_fields=("planets", "chart_profile", "hellenistic"),
        input_modes=("birth_timed",),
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
            "classical_details": OmitView(
                paths=(
                    "classical_patterns",
                    "classical.ptolemy",
                    "classical.planets",
                    "classical.dispositors",
                    "classical.topic_almutens",
                    "classical.lots",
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
                ),
                purpose="展开相位依据、元素统计与相位策略。",
            ),
            "minor_aspects": OmitView(
                paths=("minor_aspects",),
                purpose="次要相位列表（30°/45°/72°/135°/144°/150°）",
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
    ),
    ToolSpec(
        name="guolao_chart",
        bind=bind_kwargs(
            service_ref("fatebridge.services.guolao", "calculate_guolao_chart")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.guolao", "GuolaoChartRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.guolao", "GuolaoChartOutput"
        ),
        required_output_fields=("bodies", "life_palace", "palaces", "dongwei_daxian"),
        summary="果老研究盘：七政四余坐标、赤经宿界、宫度主、命度身宫、十干化曜、神煞与洞微大限。",
        operation_label_zh="果老星宗盘",
        tradition="guolao",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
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
            "guolao",
            "qizheng siyu",
            "natal",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/guolao-chart",
        omit_views={
            "dongwei": OmitView(
                paths=("dongwei_daxian.periods",),
                purpose="展开 106 年洞微大限起限童限与十二宫限段明细。",
                unomit_when=has_time_window,
            ),
            "reference_chart": OmitView(
                paths=("planets", "houses", "angles", "chart_profile"),
                purpose="展开参考西方黄道宫位、四角与行星坐标（非果老功能宫）。",
            ),
            "palaces_and_mansions": OmitView(
                paths=(
                    "palaces",
                    "planetary_mansions",
                    "mansion_boundaries",
                    "si_yu_sign_index",
                    "god_sign_index",
                ),
                purpose="展开十二功能宫、二十八宿赤经宿界与四余/神煞宫位索引。",
            ),
            "body_coordinates": OmitView(
                paths=(
                    "bodies.*.latitude",
                    "bodies.*.longitude_speed",
                    "bodies.*.right_ascension",
                    "bodies.*.declination",
                    "bodies.*.mansion.right_ascension",
                    "bodies.*.mansion.longitude",
                    "bodies.*.mansion.coordinate",
                    "bodies.*.mansion.degree_in_mansion",
                    "bodies.*.mansion.mansion_width",
                    "bodies.*.mansion.boundary_distance",
                    "bodies.*.mansion.determinative_star",
                    "bodies.*.mansion.coordinate_unit",
                    "bodies.*.mansion.placement_basis",
                ),
                purpose="展开七政四余赤道/黄道精细坐标与宿度距星依据。",
            ),
            "timing_details": OmitView(
                paths=(
                    "timing.transit_bodies",
                    "timing.mansion_boundaries",
                    "timing.profile",
                    "timing.small_limit.method",
                    "timing.small_limit.year_boundary_basis",
                ),
                purpose="展开流年行运星体、宿界与小限起法细节。",
            ),
            "derivation_basis": OmitView(
                paths=(
                    "profile",
                    "god_positions.branches",
                    "god_positions.aliases",
                    "life_palace.mansion",
                    "life_palace.birth_clock",
                    "life_palace.clock_basis",
                    "life_palace.method",
                    "life_palace.sun_palace_basis",
                    "life_palace.seasonal_anchor_policy",
                    "body_palace.mansion",
                    "body_palace.basis",
                ),
                purpose="复核命宫/身宫起法依据、神煞分支与配置档案。",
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
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.jyotish", "VedicChartOutput"
        ),
        required_output_fields=("charts", "ayanamsa", "person_info"),
        summary="印占整宫与十六分盘，含 Shadbala、Bhava Bala、Yoga、Arudha 与 Ashtakavarga。",
        operation_label_zh="印度盘",
        tradition="vedic",
        intent=("natal",),
        input_modes=("birth_timed",),
        keywords=(
            "印占",
            "印度占星",
            "吠陀占星",
            "印度盘",
            "恒星黄道",
            "十六分盘",
            "分盘",
            "六力",
            "八分表",
            "二十七宿",
            "D9",
            "D9婚姻盘",
            "D10",
            "D10事业盘",
            "事业",
            "婚姻",
            "财运",
            "natal",
            "vedic",
            "jyotish",
            "shadbala",
            "ashtakavarga",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/vedic-chart",
        omit_views={
            "d9": OmitView(
                paths=("charts.d9",),
                purpose="展开九分盘（D9 Navamsha）。",
            ),
            "d10": OmitView(
                paths=("charts.d10",),
                purpose="展开十分盘（D10 Dashamsha）。",
            ),
            "divisions": OmitView(
                paths=(
                    "charts.d2",
                    "charts.d3",
                    "charts.d4",
                    "charts.d7",
                    "charts.d9",
                    "charts.d10",
                    "charts.d12",
                    "charts.d16",
                    "charts.d20",
                    "charts.d24",
                    "charts.d27",
                    "charts.d30",
                    "charts.d40",
                    "charts.d45",
                    "charts.d60",
                ),
                purpose="展开全部已计算分盘（D2–D60）。",
            ),
            "houses": OmitView(
                paths=(
                    "charts.d1.houses",
                    "charts.d1.graha_aspects",
                    "charts.d1.planets.*.dispositor_relationship",
                    "charts.d1.planets.*.physical_state",
                ),
                purpose="展开 D1 十二宫宫主、行星相位与落点物理/定位星状态。",
            ),
            "strengths": OmitView(
                paths=(
                    "strengths.sthana_bala",
                    "strengths.dig_bala",
                    "strengths.naisargika_bala",
                    "strengths.drik_bala",
                    "strengths.kala_bala",
                    "strengths.cheshta_bala",
                    "strengths.bhava_bala",
                    "strengths.shadbala_assessment.ishta_kashta",
                ),
                purpose="展开六力与宫位力（Shadbala / Bhava Bala）明细。",
            ),
            "ashtakavarga": OmitView(
                paths=("ashtakavarga",),
                purpose="展开八分表（Ashtakavarga 与 Pinda）。",
            ),
            "nakshatras": OmitView(
                paths=("nakshatras",),
                purpose="展开全盘星体二十七宿（Nakshatra / Pada）。",
            ),
            "bhava_chalit": OmitView(
                paths=(
                    "bhava_chalit.bhavas",
                    "bhava_chalit.placements",
                ),
                purpose="展开宫位偏移盘（Bhava Chalit）。",
            ),
            "profile": OmitView(
                paths=("profile",),
                purpose="展开印占配置档案与时标细节。",
            ),
        },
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
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.jyotish", "VimshottariDashaOutput"
        ),
        required_output_fields=(
            "analysis_context",
            "person_info",
            "timeline",
        ),
        summary="印占 Vimshottari 分期（含 Yogini / Ashtottari / Chara 视图）：2–6层大运子期与出生剩余运。",
        operation_label_zh="印占 Vimshottari 分期",
        tradition="vedic",
        intent=("timing",),
        input_modes=("birth_timed",),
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
            "事业",
            "vedic",
            "jyotish",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/vimshottari-dasha",
        omit_views={
            "timeline": OmitView(
                paths=("timeline.*.antardashas",),
                purpose="展开各大运期下的二级子运（Antardasha）完整时间线。",
                unomit_when=_vimshottari_needs_antardashas,
            ),
            "subdivisions": OmitView(
                paths=("subdivisions.siblings_by_level",),
                purpose="展开 3–6 层递归运主链的同层九星分期。",
            ),
            "birth_time_sensitivity": OmitView(
                paths=("birth_time_sensitivity",),
                purpose="展开月宿交界与出生时间敏感度摘要。",
            ),
            "yogini": OmitView(
                paths=("yogini",),
                purpose="36年 Yogini Dasha 当前阶段与完整时间线",
            ),
            "ashtottari": OmitView(
                paths=("ashtottari",),
                purpose="108年 Ashtottari Dasha（含适用性判定与时间线）",
            ),
            "chara": OmitView(
                paths=("chara",),
                purpose="Jaimini Chara Dasha 星座分期与时间线",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="hamburg_midpoint_chart",
        bind=bind_kwargs(calculate_germany_chart_analysis),
        request_model_loader=request_model_ref(_ASTRO_REQ, "AstroGermanyRequest"),
        output_model_loader=request_model_ref(_ASTRO_OUT, "HamburgMidpointChartOutput"),
        required_output_fields=("base_chart", "midpoints", "chart_profile"),
        summary="德国中点盘：22因素、231中点轴、90/45/22.5度盘及可选真太阳弧。",
        operation_label_zh="德国盘",
        tradition="western",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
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
                ),
                purpose="展开 22 因素与 231 条完整中点轴明细。",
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
                    "midpoint_analysis.solar_arc_analysis.birth_time_sensitivity.samples",
                    "midpoint_analysis.solar_arc_analysis.birth_time_sensitivity.source_pattern",
                    "midpoint_analysis.comparative_geometry",
                ),
                purpose="展开出生时间不确定窗口内的因素漂移、采样与比较几何。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="relationship_chart",
        bind=bind_relationship_chart,
        request_model_loader=request_model_ref(_ASTRO_REQ, "AstroRelativeFlatRequest"),
        output_model_loader=request_model_ref(_ASTRO_OUT, "RelationshipChartOutput"),
        required_output_fields=("relationship_profile",),
        summary="关系/合盘：比较、影响、组合盘、Davison 变体及 Marks 个人盘。",
        operation_label_zh="关系星盘分析",
        tradition="western",
        intent=("compatibility",),
        input_modes=("pair_birth",),
        keywords=(
            "合盘",
            "关系星盘",
            "比较盘",
            "组合盘",
            "影响盘",
            "时空中点盘",
            "马克思盘",
            "西占",
            "synastry",
            "composite",
            "davison",
            "marks",
            "compatibility",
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
            "directional_synastry_groups": OmitView(
                paths=("in_to_out_aspects", "out_to_in_aspects"),
                purpose="展开按内/外盘星体分组的双向比较相位明细。",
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
                    "chart.minor_aspects",
                    "chart.planets.*.dignity",
                    "chart.balance_basis",
                    "chart.chart_profile.aspect_policy",
                ),
                purpose="展开合盘主盘宫位、相位详表、尊贵与相位策略。",
            ),
            "marks_details": OmitView(
                paths=(
                    "marks_charts.*.aspect_evidence",
                    "marks_charts.*.houses",
                    "marks_charts.*.aspects",
                    "marks_charts.*.minor_aspects",
                    "marks_charts.*.planets.*.dignity",
                    "marks_charts.*.balance_basis",
                    "marks_charts.*.chart_profile.aspect_policy",
                ),
                purpose="展开 Marks 个人盘宫位、相位详表、尊贵与相位策略。",
            ),
        },
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("inner_", "outer_"),
        ),
    ),
    ToolSpec(
        name="astrocartography",
        bind=bind_kwargs(
            service_ref(
                "fatebridge.services.astrocartography", "calculate_astrocartography"
            )
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.astrocartography", "AstrocartographyRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.astrocartography", "AstrocartographyOutput"
        ),
        required_output_fields=(
            "person_info",
            "chart_profile",
            "planetary_lines",
            "birth_location",
            "target_locations",
            "matched_cities",
            "total_matched_cities",
        ),
        summary=(
            "幸运地图（Astrocartography / ACG）：精确计算各星体 MC/IC/ASC/DSC 行星线、"
            "Parans 纬度交点、Local Space 方位角及全球城市/指定地点重置星盘。"
        ),
        operation_label_zh="幸运地图",
        tradition="western",
        intent=("natal", "spatial"),
        input_modes=("birth_timed", "spatial"),
        keywords=(
            "幸运地图",
            "占星地理",
            "行星线",
            "移居",
            "城市",
            "重置星盘",
            "换置星盘",
            "当地空间",
            "地平线",
            "中天线",
            "astrocartography",
            "ACG",
            "relocation",
            "parans",
            "local space",
            "spatial",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/astrocartography",
        omit_views={
            "line_samples": OmitView(
                paths=("planetary_lines.*.line_samples",),
                purpose="展开各星体按 2° 纬度步长采样的上升/下降地平线曲线坐标点（asc_curve / dsc_curve）。",
            ),
            "parans": OmitView(
                paths=("parans",),
                purpose="展开全盘两两星体在四轴交会的全解析纬度 Parans 列表。",
            ),
            "local_space": OmitView(
                paths=(
                    "birth_location.local_space",
                    "target_locations.*.local_space",
                    "matched_cities.*.local_space",
                ),
                purpose="展开出生地、目标地点及匹配城市的地平方位角与高度角（Local Space）。",
            ),
            "body_line_proximities": OmitView(
                paths=(
                    "birth_location.body_line_proximities",
                    "target_locations.*.body_line_proximities",
                ),
                purpose="展开出生地与目标地点对全部星体四轴线的逐星容许度、球面距离与经度差。",
            ),
            "relocated_details": OmitView(
                paths=(
                    "birth_location.angle_aspect_hits",
                    "birth_location.relocated_houses",
                    "birth_location.relocated_planets",
                    "target_locations.*.angle_aspect_hits",
                    "target_locations.*.relocated_houses",
                    "target_locations.*.relocated_planets",
                    "matched_cities.*.relocated_angles",
                ),
                purpose="展开出生地与目标地点的重置四角谐波相位（angle_aspect_hits）、完整十二宫宫头、星体落宫及匹配城市重置四角。",
            ),
            "zodiacal_comparison": OmitView(
                paths=(
                    "planetary_lines.*.zodiacal_mc_longitude",
                    "planetary_lines.*.zodiacal_ic_longitude",
                    "planetary_lines.*.in_mundo_mc_shift_deg",
                ),
                purpose="展开黄道投影 MC/IC 经度及与实测赤经 In-Mundo MC 线的经度偏移对照。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
]
