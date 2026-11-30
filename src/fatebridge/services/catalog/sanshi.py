"""SanShi (Liuren, Qimen, Taiyi) and Jinkou tool declarations."""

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

if TYPE_CHECKING:
    from pydantic import BaseModel

_SANSHI_REQ = "fatebridge.core.requests.sanshi"
_DIV_REQ = "fatebridge.core.requests.divination"


def validate_ren_anchors(
    spec: ToolSpec,
    result: ServiceResult,
    _request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    from fatebridge.core.contracts.sanshi import (
        require_complete_ren_anchors,
    )

    try:
        require_complete_ren_anchors(spec.name, result)
    except ValueError as exc:
        raise OutputContractError("完整六壬金口诀输出缺少计算依据") from exc


calculate_jinkou_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_jinkou_analysis"
)
calculate_liureng_gods = service_ref(
    "fatebridge.services.sanshi", "calculate_liureng_gods"
)
calculate_liureng_runyear = service_ref(
    "fatebridge.services.sanshi", "calculate_liureng_runyear"
)
calculate_qimen_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_qimen_analysis"
)
calculate_taiyi_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_taiyi_analysis"
)
calculate_sanshiunited_analysis = service_ref(
    "fatebridge.services.divination", "calculate_sanshiunited_analysis"
)


def _sanshi_summary(delivered: ServiceResult, _request: BaseModel | None) -> str:
    qimen = delivered.get("qimen")
    taiyi = delivered.get("taiyi")
    liuren = delivered.get("liuren")
    if not any(isinstance(section, dict) for section in (qimen, taiyi, liuren)):
        return "三式合参结果已按所选字段返回。"
    parts: list[str] = []
    if (
        isinstance(qimen, dict)
        and qimen.get("dun_type")
        and qimen.get("ju_number") is not None
    ):
        parts.append(f"奇门：{qimen['dun_type']}{qimen['ju_number']}局。")
    if isinstance(taiyi, dict):
        core_board = taiyi.get("core_board")
        main_calc = (
            core_board.get("main_calculation") if isinstance(core_board, dict) else None
        )
        if main_calc is not None:
            parts.append(f"太乙：{main_calc}。")
    if isinstance(liuren, dict):
        patterns = liuren.get("patterns")
        if isinstance(patterns, list):
            first_pattern = next(
                (
                    item.get("name")
                    for item in patterns
                    if isinstance(item, dict) and item.get("name")
                ),
                "无",
            )
            parts.append(f"六壬：{first_pattern}。")
    return "".join(parts) if parts else "三式合参结果已按所选字段返回。"


_LIUREN_OMIT_VIEWS: dict[str, OmitView] = {
    "board": OmitView(
        paths=(
            "liuren.twelve_board",
            "liuren.life_stages",
            "liuren.auxiliary_stars",
            "liuren.month_building_element",
        ),
        purpose="展开六壬十二神盘、十二长生、神煞与月建五行。",
    ),
    "relations": OmitView(
        paths=(
            "liuren.transmission_relations",
            "liuren.transmission_progression",
            "liuren.branch_relations",
            "liuren.emptiness_evidence",
            "liuren.god_yin",
            "liuren.seasonal_evidence",
            "liuren.day_placement_patterns",
            "liuren.cross_harmony",
        ),
        purpose="展开三传生克递进、支神合冲刑害、空亡、阴神与季候旺相证据。",
    ),
    "calendar_basis": OmitView(
        paths=(
            "calendar_context",
            "liuren.calendar_policy.solar_term_dependencies",
            "liuren.meta.diurnal_evidence",
        ),
        purpose="复核起课历法上下文、节气依赖与昼夜贵人判据。",
    ),
}


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="liuren_chart",
        bind=bind_kwargs(calculate_liureng_gods),
        request_model_loader=request_model_ref(_SANSHI_REQ, "LiuRengGodsRequest"),
        required_output_fields=("liuren",),
        summary="六壬起课：输出四课、九宗门三传、天将、旬遁与细课名；金口诀用 jinkou。",
        operation_label_zh="六壬课",
        family="metaphysics",
        tradition="sanshi",
        intent=("event_divination",),
        input_modes=("event_clock",),
        tier="primary",
        keywords=(
            "大六壬",
            "六壬",
            "四课",
            "三传",
            "天将",
            "问事",
            "决策",
            "占卜",
            "单事",
            "跳槽",
            "感情",
            "合作",
            "择时",
            "无需生辰",
            "liuren",
            "decision",
            "divination",
        ),
        cpu_bound=True,
        rest_path="/api/liuren/chart",
        omit_views=_LIUREN_OMIT_VIEWS,
        output_validators=(validate_ren_anchors,),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="liuren_yearly_timing",
        bind=bind_person(
            calculate_liureng_runyear,
            also_pass=("use_true_solar_time", "birth_utc_offset"),
        ),
        request_model_loader=request_model_ref(_SANSHI_REQ, "LiuRengRunyearRequest"),
        required_output_fields=("liuren", "runyear"),
        summary="六壬行年：按农历虚岁推男女行年并起课；问具体单事用 liuren_chart。",
        operation_label_zh="六壬流年",
        family="metaphysics",
        tradition="sanshi",
        intent=("timing",),
        input_modes=("birth_timed", "birth_date_only"),
        tier="primary",
        keywords=(
            "大六壬",
            "六壬",
            "行年",
            "流年",
            "大势",
            "运势",
            "今年运势",
            "未知时辰",
            "无需生时",
            "liuren",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/liuren/timing/yearly",
        omit_views=_LIUREN_OMIT_VIEWS,
        output_validators=(validate_ren_anchors,),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="qimen",
        bind=bind_kwargs(calculate_qimen_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "QimenAnalysisRequest"),
        required_output_fields=("qimen",),
        summary="奇门遁甲：方位选择、行动时机与谋略布局；单事成败用 liuyao，大势用 taiyi。",
        operation_label_zh="奇门遁甲",
        family="metaphysics",
        tradition="sanshi",
        intent=("event_divination", "spatial"),
        input_modes=("event_clock", "spatial"),
        tier="primary",
        keywords=(
            "奇门遁甲",
            "奇门",
            "问事",
            "决策",
            "占卜",
            "单事",
            "方位",
            "出行",
            "谈判",
            "谋略",
            "跳槽",
            "感情",
            "合作",
            "择时",
            "无需生辰",
            "qimen",
            "decision",
            "divination",
            "spatial",
        ),
        cpu_bound=True,
        rest_path="/api/qimen",
        omit_views={
            "hidden_stems": OmitView(
                paths=(
                    "qimen.hidden_stems_palace_map",
                    "qimen.ju_decision",
                    "qimen.fushi_hexagram",
                ),
                purpose="展开九宫暗干分布、定局依据与伏使卦象。",
            ),
            "assessment": OmitView(
                paths=("qimen.assessment",),
                purpose="展开奇门格局综合评估明细。",
            ),
            "palace_details": OmitView(
                paths=(
                    "qimen.palaces.*.door_hexagram",
                    "qimen.palaces.*.content_palace",
                    "qimen.palaces.*.content_trigram",
                    "qimen.palaces.*.heaven_origin_trigram",
                    "qimen.palaces.*.god_sequence_index",
                ),
                purpose="展开九宫门卦、寄宫八卦与八神序号扩展明细。",
            ),
            "calendar_basis": OmitView(
                paths=("calendar_context", "qimen.calendar_policy"),
                purpose="复核奇门起局历法上下文与拆补/置闰口径。",
            ),
        },
    ),
    ToolSpec(
        name="taiyi",
        bind=bind_kwargs(calculate_taiyi_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "TaiyiAnalysisRequest"),
        required_output_fields=("taiyi",),
        summary="太乙神数：年/月/日/时四计，返回二目、主客算、四将与规则路径；日计用金钥匙积日。",
        operation_label_zh="太乙",
        family="metaphysics",
        tradition="sanshi",
        intent=("event_divination", "timing"),
        input_modes=("event_clock",),
        tier="primary",
        keywords=(
            "太乙",
            "太乙神数",
            "年计",
            "大势",
            "流年",
            "运势",
            "今年运势",
            "行年",
            "无需生辰",
            "taiyi",
            "timing",
            "divination",
        ),
        cpu_bound=True,
        rest_path="/api/taiyi",
        omit_views={
            "gates_and_patterns": OmitView(
                paths=(
                    "taiyi.gates",
                    "taiyi.patterns",
                    "taiyi.condition_assessment",
                ),
                purpose="展开太乙八门、主客格局与攻守条件评估。",
            ),
            "cycles": OmitView(
                paths=(
                    "taiyi.long_cycles",
                    "taiyi.counter_cycles",
                    "taiyi.shiji_derivation",
                    "taiyi.determinate_calculation",
                ),
                purpose="展开积年长周期、反吟伏吟周期与时计推演细节。",
            ),
            "solar_anchors": OmitView(
                paths=(
                    "taiyi.solar_anchors",
                    "taiyi.solar_anchor_scope",
                ),
                purpose="复核太乙节气锚点、星历模型与节气口径范围。",
            ),
            "calendar_basis": OmitView(
                paths=(
                    "calendar_context",
                    "taiyi.calendar_rules",
                    "taiyi.interpretation_scope",
                ),
                purpose="复核太乙历法规则与解读边界。",
            ),
        },
    ),
    ToolSpec(
        name="jinkou",
        bind=bind_kwargs(calculate_jinkou_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "JinkouAnalysisRequest"),
        required_output_fields=("jinkou",),
        summary="金口诀：按日干、月将、占时与地分起四位，含五动三动、六十四课钤及本命另课。",
        operation_label_zh="金口诀",
        family="metaphysics",
        tradition="sanshi",
        intent=("event_divination",),
        input_modes=("event_clock",),
        tier="primary",
        keywords=(
            "金口诀",
            "大六壬金口诀",
            "四位",
            "问事",
            "决策",
            "占卜",
            "单事",
            "跳槽",
            "感情",
            "合作",
            "择时",
            "无需生辰",
            "jinkou",
            "decision",
            "divination",
        ),
        cpu_bound=True,
        rest_path="/api/jinkou",
        omit_views={
            "interactions": OmitView(
                paths=(
                    "jinkou.qi_evidence",
                    "jinkou.position_interactions",
                    "jinkou.branch_breaks",
                    "jinkou.stem_relations",
                    "jinkou.combinations",
                    "jinkou.relations",
                    "jinkou.branch_stars",
                    "jinkou.internal_strength.relations",
                    "jinkou.overview.power_basis",
                ),
                purpose="展开四位旺相气势、干支合冲刑破、神煞与旺衰依据。",
            ),
            "patterns": OmitView(
                paths=(
                    "jinkou.patterns.evaluations",
                    "jinkou.definition_evidence",
                ),
                purpose="展开六十四课钤判定依据与条文出处。",
            ),
            "natal_courses": OmitView(
                paths=(
                    "jinkou.natal_course.course",
                    "jinkou.year_fate.course",
                ),
                purpose="展开本命与行年另起四位课盘明细。",
            ),
            "calendar_basis": OmitView(
                paths=("calendar_context",),
                purpose="复核金口诀起课历法上下文。",
            ),
        },
        output_validators=(validate_ren_anchors,),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="sanshi_combined_chart",
        bind=bind_kwargs(calculate_sanshiunited_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "SanShiUnitedRequest"),
        required_output_fields=(
            "qimen",
            "taiyi",
            "liuren",
            "subresults",
            "synthesis",
        ),
        summary="三式合参：同盘排太乙、六壬与奇门并列五将星门神对应及异文范围；未作联合胜率或吉凶投票。",
        operation_label_zh="三式合参",
        family="metaphysics",
        tradition="sanshi",
        intent=("event_divination",),
        input_modes=("event_clock",),
        tier="specialized",
        keywords=(
            "三式合参",
            "奇门遁甲",
            "大六壬",
            "太乙神数",
            "同盘",
            "无需生辰",
            "sanshi",
            "qimen",
            "liuren",
            "taiyi",
            "divination",
        ),
        cpu_bound=True,
        rest_path="/api/divination/sanshi",
        omit_views={
            "qimen_board": OmitView(
                paths=(
                    "qimen.palaces",
                    "qimen.calendar_policy",
                    "qimen.assessment",
                    "qimen.structure",
                    "qimen.fushi_hexagram",
                    "qimen.hidden_stems_palace_map",
                    "qimen.ju_decision",
                ),
                purpose="展开奇门九宫盘、局数依据、结构格局与暗干映射。",
            ),
            "liuren_board": OmitView(
                paths=(
                    "liuren.twelve_board",
                    "liuren.four_lessons",
                    "liuren.life_stages",
                    "liuren.auxiliary_stars",
                    "liuren.month_building_element",
                    "liuren.transmission_relations",
                    "liuren.branch_relations",
                    "liuren.emptiness_evidence",
                    "liuren.god_yin",
                    "liuren.seasonal_evidence",
                    "liuren.day_placement_patterns",
                    "liuren.cross_harmony",
                    "liuren.transmission_progression",
                    "liuren.calendar_policy",
                    "liuren.meta",
                    "liuren.classification",
                    "liuren.overview",
                ),
                purpose="展开六壬十二神盘、四课、十二长生、神煞及历法与合冲证据。",
            ),
            "taiyi_gates": OmitView(
                paths=(
                    "taiyi.gates",
                    "taiyi.patterns",
                    "taiyi.condition_assessment",
                    "taiyi.long_cycles",
                    "taiyi.counter_cycles",
                    "taiyi.shiji_derivation",
                    "taiyi.determinate_calculation",
                    "taiyi.calendar_rules",
                ),
                purpose="展开太乙八门、格局周期、时计推演与历法规则。",
            ),
            "taiyi_palace_marks": OmitView(
                paths=(
                    "taiyi.palace_marks",
                    "taiyi.center_marks",
                    "taiyi.extra_palace_marks",
                ),
                purpose="展开太乙十六宫标记、中宫与额外宫位标记。",
            ),
            "synthesis_details": OmitView(
                paths=(
                    "synthesis.palace_correspondences",
                    "synthesis.noble_source_assessment",
                ),
                purpose="展开三式十六宫对应关系与贵神异文评估。",
            ),
            "subresults": OmitView(
                paths=("subresults",),
                purpose="展开奇门、大六壬与太乙原始子排盘结果载荷。",
            ),
        },
        output_validators=(validate_ren_anchors,),
        summary_builder=_sanshi_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
]
