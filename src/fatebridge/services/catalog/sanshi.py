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
    ConditionalSubjectFieldFilter,
    OmitView,
    OutputContractError,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_SANSHI_REQ = "fatebridge.core.requests.sanshi"
_SANSHI_OUT = "fatebridge.core.contracts.sanshi"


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
calculate_liuren_unified = service_ref(
    "fatebridge.services.sanshi", "calculate_liuren_unified"
)
calculate_qimen_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_qimen_analysis"
)
calculate_taiyi_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_taiyi_analysis"
)
calculate_sanshiunited_analysis = service_ref(
    "fatebridge.services.sanshi", "calculate_sanshiunited_analysis"
)


_LIUREN_CHART_OMIT_VIEWS: dict[str, OmitView] = {
    "board": OmitView(
        paths=(
            "twelve_board",
            "life_stages",
            "auxiliary_stars",
            "month_building_element",
        ),
        purpose="展开六壬十二神盘、十二长生、神煞与月建五行。",
    ),
    "relations": OmitView(
        paths=(
            "transmission_relations",
            "transmission_progression",
            "branch_relations",
            "emptiness_evidence",
            "god_yin",
            "seasonal_evidence",
            "day_placement_patterns",
            "cross_harmony",
        ),
        purpose="展开三传生克递进、支神合冲刑害、空亡、阴神与季候旺相证据。",
    ),
    "calendar_basis": OmitView(
        paths=("calendar_context",),
        purpose="复核起课历法上下文。",
    ),
}

_LIUREN_YEARLY_OMIT_VIEWS: dict[str, OmitView] = {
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
        paths=("calendar_context",),
        purpose="复核起课历法上下文。",
    ),
}


def _validate_liuren_mode_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    mode = getattr(request, "mode", None)
    from pydantic import ValidationError

    from fatebridge.core.contracts.sanshi import (
        LiurenChartOutput,
        LiurenYearlyTimingOutput,
    )

    model: type[BaseModel] = (
        LiurenYearlyTimingOutput if mode == "yearly_timing" else LiurenChartOutput
    )
    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(f"liuren (mode={mode}) 输出未通过契约校验") from exc


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="liuren",
        bind=bind_kwargs(calculate_liuren_unified),
        request_model_loader=request_model_ref(_SANSHI_REQ, "LiurenUnifiedRequest"),
        output_model_loader=request_model_ref(_SANSHI_OUT, "LiurenUnifiedOutput"),
        summary="大六壬统一工具：mode=chart（四课、九宗门三传、天将与细课名）或 mode=yearly_timing（男女行年与流年课）。",
        operation_label_zh="大六壬",
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination", "timing"),
        input_modes=("event_clock", "birth_timed", "birth_date_only"),
        keywords=(
            "大六壬",
            "六壬",
            "四课",
            "三传",
            "天将",
            "行年",
            "流年",
            "大势",
            "占卜",
            "择时",
            "未知时辰",
            "无需生辰",
            "liuren",
            "divination",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/liuren",
        omit_views={
            "board": OmitView(
                paths=(
                    *_LIUREN_CHART_OMIT_VIEWS["board"].paths,
                    *_LIUREN_YEARLY_OMIT_VIEWS["board"].paths,
                ),
                purpose=_LIUREN_CHART_OMIT_VIEWS["board"].purpose,
            ),
            "relations": OmitView(
                paths=(
                    *_LIUREN_CHART_OMIT_VIEWS["relations"].paths,
                    *_LIUREN_YEARLY_OMIT_VIEWS["relations"].paths,
                ),
                purpose=_LIUREN_CHART_OMIT_VIEWS["relations"].purpose,
            ),
            "calendar_basis": _LIUREN_CHART_OMIT_VIEWS["calendar_basis"],
        },
        output_validators=(validate_ren_anchors, _validate_liuren_mode_output),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            true_solar_time_scope="analysis",
            conditional_subject_fields=(
                ConditionalSubjectFieldFilter(
                    arg_name="mode",
                    default_value="chart",
                    when_not_equals="yearly_timing",
                    allowed_fields=frozenset(
                        {
                            "birth_year",
                            "birth_month",
                            "birth_day",
                            "birth_date",
                            "birth_calendar",
                            "birth_is_leap_month",
                            "name",
                            "gender",
                        }
                    ),
                ),
            ),
        ),
    ),
    ToolSpec(
        name="qimen",
        bind=bind_kwargs(calculate_qimen_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "QimenAnalysisRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.qimen", "QimenOutput"
        ),
        summary="奇门遁甲排盘：计算九宫地盘、天盘、八门、九星、八神、三奇六仪与古典格局。",
        operation_label_zh="奇门遁甲",
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination", "spatial"),
        input_modes=("event_clock", "spatial"),
        keywords=(
            "奇门遁甲",
            "奇门",
            "占卜",
            "方位",
            "择时",
            "无需生辰",
            "qimen",
            "divination",
            "spatial",
        ),
        cpu_bound=True,
        rest_path="/api/qimen",
        batch_policy=BatchInputPolicy(true_solar_time_scope="analysis"),
        omit_views={
            "hidden_stems": OmitView(
                paths=(
                    "hidden_stems_palace_map",
                    "ju_decision",
                    "fushi_hexagram",
                ),
                purpose="展开九宫暗干分布、定局依据与伏使卦象。",
            ),
            "assessment": OmitView(
                paths=("assessment",),
                purpose="展开奇门格局综合评估明细。",
            ),
            "palace_details": OmitView(
                paths=(
                    "palaces.*.door_hexagram",
                    "palaces.*.content_palace",
                    "palaces.*.content_trigram",
                    "palaces.*.heaven_origin_trigram",
                    "palaces.*.god_sequence_index",
                ),
                purpose="展开九宫门卦、寄宫八卦与八神序号扩展明细。",
            ),
            "calendar_basis": OmitView(
                paths=("calendar_context",),
                purpose="复核奇门起局历法上下文。",
            ),
        },
    ),
    ToolSpec(
        name="taiyi",
        bind=bind_kwargs(calculate_taiyi_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "TaiyiAnalysisRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.taiyi", "TaiyiOutput"
        ),
        summary="太乙神数：年/月/日/时四计，返回二目、主客算、四将与规则路径；日计用金钥匙积日。",
        operation_label_zh="太乙",
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination", "timing"),
        input_modes=("event_clock",),
        keywords=(
            "太乙",
            "太乙神数",
            "年计",
            "大势",
            "流年",
            "行年",
            "无需生辰",
            "taiyi",
            "timing",
            "divination",
        ),
        cpu_bound=True,
        rest_path="/api/taiyi",
        batch_policy=BatchInputPolicy(true_solar_time_scope="analysis"),
        omit_views={
            "gates_and_patterns": OmitView(
                paths=(
                    "gates",
                    "patterns",
                    "condition_assessment",
                ),
                purpose="展开太乙八门、主客格局与攻守条件评估。",
            ),
            "cycles": OmitView(
                paths=(
                    "long_cycles",
                    "counter_cycles",
                    "shiji_derivation",
                    "determinate_calculation",
                ),
                purpose="展开积年长周期、反吟伏吟周期与时计推演细节。",
            ),
            "solar_anchors": OmitView(
                paths=("solar_anchors",),
                purpose="复核太乙节气交界锚点时刻。",
            ),
            "calendar_basis": OmitView(
                paths=("calendar_context",),
                purpose="复核太乙历法上下文。",
            ),
        },
    ),
    ToolSpec(
        name="jinkou",
        bind=bind_kwargs(calculate_jinkou_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "JinkouAnalysisRequest"),
        output_model_loader=request_model_ref(_SANSHI_OUT, "JinkouOutput"),
        summary="金口诀：按日干、月将、占时与地分起四位，含五动三动、六十四课钤及本命另课。",
        operation_label_zh="金口诀",
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("event_clock",),
        keywords=(
            "金口诀",
            "大六壬金口诀",
            "四位",
            "占卜",
            "择时",
            "无需生辰",
            "jinkou",
            "divination",
        ),
        cpu_bound=True,
        rest_path="/api/jinkou",
        omit_views={
            "interactions": OmitView(
                paths=(
                    "qi_evidence",
                    "position_interactions",
                    "branch_breaks",
                    "stem_relations",
                    "combinations",
                    "relations",
                    "branch_stars",
                    "internal_strength.relations",
                    "overview.power_basis",
                ),
                purpose="展开四位旺相气势、干支合冲刑破、神煞与旺衰依据。",
            ),
            "patterns": OmitView(
                paths=(
                    "patterns.evaluations",
                    "definition_evidence",
                ),
                purpose="展开六十四课钤判定依据与条文出处。",
            ),
            "natal_courses": OmitView(
                paths=(
                    "natal_course.course",
                    "year_fate.course",
                ),
                purpose="展开本命与行年另起四位课盘明细。",
            ),
            "calendar_basis": OmitView(
                paths=("calendar_context",),
                purpose="复核金口诀起课历法上下文。",
            ),
        },
        output_validators=(validate_ren_anchors,),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            true_solar_time_scope="analysis",
        ),
    ),
    ToolSpec(
        name="sanshi_combined_chart",
        bind=bind_kwargs(calculate_sanshiunited_analysis),
        request_model_loader=request_model_ref(_SANSHI_REQ, "SanShiUnitedRequest"),
        output_model_loader=request_model_ref(_SANSHI_OUT, "SanshiCombinedChartOutput"),
        summary="三式合参：同盘排太乙、六壬与奇门并列五将星门神对应及异文范围；未作联合胜率或吉凶投票。",
        operation_label_zh="三式合参",
        tradition="sanshi",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("event_clock",),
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
                    "liuren.classification",
                ),
                purpose="展开六壬十二神盘、四课、十二长生、神煞与合冲证据。",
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
                ),
                purpose="展开太乙八门、格局周期与时计推演。",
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
        },
        output_validators=(validate_ren_anchors,),
        batch_policy=BatchInputPolicy(
            subject_mode="none",
            true_solar_time_scope="analysis",
        ),
    ),
]
