"""Divination tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    OutputContractError,
    RandomSeedPolicy,
    ServiceResult,
    ToolSpec,
    has_time_window,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_DIV_REQ = "fatebridge.core.requests.divination"
_DIV_OUT = "fatebridge.core.contracts.divination"


def _validate_suzhan_clock(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    from fatebridge.core.requests.divination import SuZhanRequest
    from fatebridge.core.sukuyo.suzhan_clock_input import require_clock_input_binding

    assert request is None or isinstance(request, SuZhanRequest)
    try:
        require_clock_input_binding(result, request=request)
    except ValueError as exc:
        raise OutputContractError("宿占输出与钟时计算层不符") from exc


calculate_canping_analysis = service_ref(
    "fatebridge.services.numerology", "calculate_canping_analysis"
)


calculate_gua_lookup = service_ref("fatebridge.services.yijing", "calculate_gua_lookup")


calculate_heluo_analysis = service_ref(
    "fatebridge.services.numerology", "calculate_heluo_analysis"
)


calculate_meihua_unified = service_ref(
    "fatebridge.services.meihua", "calculate_meihua_unified"
)


calculate_otherbu_analysis = service_ref(
    "fatebridge.services.astrodice", "calculate_otherbu_analysis"
)


calculate_liuyao_analysis = service_ref(
    "fatebridge.services.yijing", "calculate_liuyao_analysis"
)


calculate_suzhan_analysis = service_ref(
    "fatebridge.services.sukuyo", "calculate_suzhan_analysis"
)


calculate_tongshefa_analysis = service_ref(
    "fatebridge.services.yijing", "calculate_tongshefa_analysis"
)


def _liuyao_needs_seed(request: BaseModel) -> bool:
    from fatebridge.core.liuyao.casting import needs_random_coin_cast

    return needs_random_coin_cast(request.model_dump())


_MEIHUA_SHARED_OMIT_VIEWS: dict[str, OmitView] = {
    "classical": OmitView(
        paths=(
            "base_hexagram.classical",
            "changed_hexagram.classical",
            "interpretation.classical_text_reference",
        ),
        purpose="查看本卦与变卦《周易》经文及实际动爻原文参照。",
    ),
    "line_oracles": OmitView(
        paths=(
            "interpretation.line_oracles",
            "interpretation.moving_line_oracle",
            "interpretation.traditional_stage_readings",
            "interpretation.casting_readings",
        ),
        purpose="查看各爻假想变卦、阶段体用说明与计数变体明细。",
    ),
}


def _validate_meihua_mode_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    mode = getattr(request, "mode", None)
    from pydantic import ValidationError

    if mode == "explicit":
        from fatebridge.core.contracts.meihua import MeihuaCastOutput

        model: type[BaseModel] = MeihuaCastOutput
    else:
        from fatebridge.core.contracts.divination import MeihuaTimeCastOutput

        model = MeihuaTimeCastOutput
    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(f"meihua (mode={mode}) 输出未通过契约校验") from exc


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="gua_lookup",
        bind=bind_kwargs(calculate_gua_lookup),
        request_model_loader=request_model_ref(_DIV_REQ, "GuaLookupRequest"),
        output_model_loader=request_model_ref(_DIV_OUT, "GuaLookupOutput"),
        summary="卦象查询：按八卦或六十四卦名、卦码批量查结构，六十四卦附《周易》经文与出处。",
        operation_label_zh="卦象查询",
        tradition="yijing",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup",),
        keywords=(
            "卦象查询",
            "周易",
            "八卦",
            "六十四卦",
            "卦辞",
            "象辞",
            "经文",
            "易经",
            "gua",
            "hexagram",
            "yijing",
            "reference",
        ),
        rest_path="/api/divination/gua",
    ),
    ToolSpec(
        name="meihua",
        bind=bind_kwargs(calculate_meihua_unified),
        request_model_loader=request_model_ref(_DIV_REQ, "MeihuaUnifiedRequest"),
        output_model_loader=request_model_ref(_DIV_OUT, "MeihuaUnifiedOutput"),
        output_validators=(_validate_meihua_mode_output,),
        required_output_fields=("base_hexagram", "changed_hexagram"),
        summary="梅花易数统一工具：mode=time（按公历时刻起卦）或 mode=explicit（物数/声音/笔画/已有卦码起卦）。",
        operation_label_zh="梅花易数",
        tradition="yijing",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("event_clock", "explicit_casting"),
        keywords=(
            "梅花易数",
            "梅花起卦",
            "时间起卦",
            "显式起卦",
            "物数起卦",
            "字数起卦",
            "体用生克",
            "占卜",
            "择时",
            "无需生辰",
            "meihua",
            "yijing",
            "divination",
        ),
        rest_path="/api/divination/meihua",
        batch_policy=BatchInputPolicy(true_solar_time_scope="analysis"),
        omit_views={
            **_MEIHUA_SHARED_OMIT_VIEWS,
            "calendar_basis": OmitView(
                paths=("calendar_context",),
                purpose="复核起卦历法上下文。",
            ),
        },
    ),
    ToolSpec(
        name="four_gua_combination",
        bind=bind_kwargs(calculate_tongshefa_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "TongSheFaRequest"),
        output_model_loader=request_model_ref(_DIV_OUT, "CombineFourGuaOutput"),
        summary=(
            "统摄四卦组合：按实际给定的 taiyin/taiyang/shaoyang/shaoyin "
            "组合左右卦、潜藏与亲和；不实现蓍草十八变或大衍随机起卦，固定默认不是用户起卦。"
        ),
        operation_label_zh="统摄法",
        tradition="yijing",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("explicit_casting",),
        keywords=(
            "统摄法",
            "四卦组合",
            "周易",
            "易经",
            "卦象推演",
            "无需生辰",
            "tongshefa",
            "yijing",
            "hexagram",
        ),
        rest_path="/api/divination/four-gua-combination",
    ),
    ToolSpec(
        name="liuyao",
        bind=bind_kwargs(calculate_liuyao_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "LiuyaoRequest"),
        output_model_loader=request_model_ref(_DIV_OUT, "LiuyaoOutput"),
        summary="六爻纳甲：支持摇钱(coin/coins/seed)、已有卦码(gua_code/lines)或时间起卦；可指定用神与日级候选。",
        operation_label_zh="六爻",
        tradition="yijing",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("event_clock", "explicit_casting"),
        keywords=(
            "六爻",
            "纳甲",
            "摇钱起卦",
            "铜钱卦",
            "用神",
            "应期",
            "占卜",
            "择时",
            "无需生辰",
            "liuyao",
            "yijing",
            "divination",
        ),
        cpu_bound=True,
        rest_path="/api/divination/liuyao",
        omit_views={
            "line_diagnostics": OmitView(
                paths=(
                    "liuyao_evidence.lines",
                    "liuyao_evidence.fanfu",
                    "liuyao_evidence.hidden_spirits",
                    "liuyao_evidence.three_harmony",
                ),
                purpose="展开六爻逐爻证据、反吟伏吟、伏神与三合局详情。",
            ),
            "timing_candidates": OmitView(
                paths=("liuyao_evidence.timing_candidates",),
                purpose="展开应期日级候选时间窗口。",
            ),
            "classical_and_calendar": OmitView(
                paths=(
                    "descriptions",
                    "calendar_context",
                    "current_hexagram.classical",
                    "changed_hexagram.classical",
                    "liuyao_evidence.moving_text",
                ),
                purpose="查看本变卦《周易》卦辞、象曰、动爻爻辞及起卦历法上下文。",
            ),
        },
        random_seed_policy=RandomSeedPolicy(
            field="seed", needs_seed=_liuyao_needs_seed
        ),
    ),
    ToolSpec(
        name="canping",
        bind=bind_kwargs(calculate_canping_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "CanpingRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.canping", "CanpingOutput"
        ),
        summary="邵子参评数：需明确性别，默认卷六日支起数并配子平大运，支持时刻分段查询。",
        operation_label_zh="邵子参评数",
        tradition="yijing",
        epistemic_class="symbolic_calendrical",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        keywords=(
            "邵子参评数",
            "参评数",
            "纳音",
            "子平大运",
            "命盘",
            "流年",
            "大运",
            "canping",
            "yijing",
            "natal",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/divination/canping",
        omit_views={
            "periods": OmitView(
                paths=("dayun",),
                purpose="展开全部大运分段与配运明细。",
                unomit_when=has_time_window,
            ),
            "annual_series": OmitView(
                paths=("liunian_series",),
                purpose="查看逐岁流年参评数序列（支持 window_start / window_end 区间过滤）。",
                unomit_when=has_time_window,
            ),
            "timing_policy": OmitView(
                paths=(
                    "numerology_evidence.birth_clock",
                    "numerology_evidence.pillar_links",
                    "canping_timing.schedule_basis",
                    "canping_timing.solar_year_context",
                ),
                purpose="复核出生钟面、起月起时链路、配运原句依据与立春年界上下文。",
            ),
            "classical_texts": OmitView(
                paths=(
                    "benming.verses",
                    "dayun.*.verses",
                    "canping_timing.selected.verses",
                    "numerology_evidence.selected_texts",
                ),
                purpose="展开邵子参评数本命与流年原典条文对照。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="heluo",
        bind=bind_kwargs(calculate_heluo_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "HeluoRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.heluo", "HeluoOutput"
        ),
        summary="河洛理数：须明确性别，生成天地数、元堂、先后天卦、大限与流年月日卦序。",
        operation_label_zh="河洛理数",
        tradition="yijing",
        epistemic_class="symbolic_calendrical",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        keywords=(
            "河洛理数",
            "河洛",
            "先天卦",
            "后天卦",
            "元堂",
            "大限",
            "流年",
            "命盘",
            "heluo",
            "yijing",
            "natal",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/divination/heluo",
        omit_views={
            "periods": OmitView(
                paths=("dayun",),
                purpose="展开河洛先后天大限全量序列。",
                unomit_when=has_time_window,
            ),
            "annual_timeline": OmitView(
                paths=("heluo_timing.annual_rows",),
                purpose="查看逐年流年卦序（支持 window_start / window_end 区间过滤）。",
                unomit_when=has_time_window,
            ),
            "najia": OmitView(
                paths=("judge.najia", "judge.line_conditions"),
                purpose="展开河洛纳甲配干支与逐爻条件明细。",
            ),
            "body_relations": OmitView(
                paths=(
                    "judge.month_affinity",
                    "judge.nayin_relation",
                    "judge.de_ti",
                    "judge.qi_phases",
                    "judge.seasonal_numbers",
                    "judge.body_structure",
                    "judge.de_sheng",
                    "judge.de_time",
                ),
                purpose="展开卦属月、纳音、得体得生得时与气数节候评判明细。",
            ),
            "calendar_basis": OmitView(
                paths=(
                    "numerology_evidence.birth_clock",
                    "numerology_evidence.pillar_links",
                    "solar_term.boundary_context",
                    "jiehou_evidence",
                ),
                purpose="复核出生钟时、起月起时链路与节候边界证据。",
            ),
            "classical_texts": OmitView(
                paths=(
                    "heluo_timing.selected_texts",
                    "numerology_evidence.selected_texts",
                ),
                purpose="展开河洛卦爻评注与《周易》经文对照。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="suzhan",
        bind=bind_kwargs(calculate_suzhan_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "SuZhanRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.sukuyo", "SuzhanOutput"
        ),
        summary="宿占：按日期定农历二十七宿、七曜与T1299事项条文；提供钟时和经纬度可排星图与现代天文28宿。",
        operation_label_zh="宿占",
        tradition="sukuyo",
        epistemic_class="symbolic_divination",
        intent=("natal", "event_divination"),
        input_modes=("birth_date_only", "event_clock"),
        keywords=(
            "宿占",
            "宿曜",
            "二十七宿",
            "七曜",
            "日宿",
            "择日",
            "未知时辰",
            "无需生时",
            "suzhan",
            "sukuyo",
        ),
        cpu_bound=True,
        rest_path="/api/divination/suzhan",
        omit_views={
            "diagram": OmitView(
                paths=("chart", "params"),
                purpose="展开宿占对应时刻的天象星图与星图参数。",
            ),
            "astronomy": OmitView(
                paths=("astronomy",),
                purpose="展开现代天文 28 宿与月相参考坐标。",
            ),
            "activity_and_doctrines": OmitView(
                paths=(
                    "sukuyo.activity_assessment",
                    "sukuyo.clothing_reference",
                    "sukuyo.directional_travel",
                    "sukuyo.six_palace_reference",
                    "sukuyo.conjunction_doctrine",
                    "sukuyo.special_day_evidence",
                    "sukuyo.lower_methods",
                    "sukuyo.taibai_direction_reference",
                    "sukuyo.lower_mansion_day",
                    "sukuyo.candidate_days.*.activity_assessment",
                    "sukuyo.candidate_days.*.clothing_reference",
                    "sukuyo.candidate_days.*.directional_travel",
                    "sukuyo.candidate_days.*.six_palace_reference",
                    "sukuyo.candidate_days.*.conjunction_doctrine",
                    "sukuyo.candidate_days.*.special_day_evidence",
                    "sukuyo.candidate_days.*.lower_methods",
                    "sukuyo.candidate_days.*.taibai_direction_reference",
                    "sukuyo.candidate_days.*.lower_mansion_day",
                ),
                purpose="展开T1299事项条文、裁衣条文、出行方位、六宫及宿曜合宿杂法条文。",
            ),
            "calendar_basis": OmitView(
                paths=(
                    "sukuyo.calendar",
                    "sukuyo.calendar_day",
                    "sukuyo.palace_reference",
                    "sukuyo.candidate_days.*.calendar",
                    "sukuyo.candidate_days.*.calendar_day",
                    "sukuyo.candidate_days.*.palace_reference",
                ),
                purpose="复核公历转农历、历日候选与二十七宿宫位参考。",
            ),
        },
        output_validators=(_validate_suzhan_clock,),
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
    ToolSpec(
        name="astrology_dice",
        bind=bind_kwargs(calculate_otherbu_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "OtherBuRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.astrodice", "InterpretAstrologyDiceOutput"
        ),
        summary="占星骰解读：解读已掷出的 planet/sign/house(1..12) 符号与喜乐关系；可选时间地点仅作独立天象背景。",
        operation_label_zh="占星骰解读",
        tradition="western",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("explicit_casting",),
        keywords=(
            "占星骰子",
            "骰子",
            "星骰",
            "占星",
            "占卜",
            "无需生辰",
            "astrodice",
            "western",
            "divination",
        ),
        rest_path="/api/divination/astrology-dice",
        omit_views={
            "astronomical_context": OmitView(
                paths=("chart",),
                purpose="展开可选起卦时刻与地点的独立天象背景盘。",
            ),
            "dice_diagram": OmitView(
                paths=("dice_chart", "symbolic_details.symbolic_house_ring"),
                purpose="查看星骰整宫示意盘与符号宫环（无真实度数与相位）。",
            ),
        },
    ),
]
