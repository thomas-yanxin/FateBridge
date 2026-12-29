"""Bazi tool declarations."""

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

_BAZI_REQ = "fatebridge.core.requests.bazi"
_BAZI_OUT = "fatebridge.core.contracts.bazi"


def _validate_bazi_anchors(
    spec: ToolSpec,
    result: ServiceResult,
    _request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    from fatebridge.core.contracts.bazi import (
        require_complete_bazi_anchors,
    )

    try:
        require_complete_bazi_anchors(spec.name, result)
    except ValueError as exc:
        raise OutputContractError("完整八字输出缺少计算依据") from exc


calculate_bazi_birth = service_ref("fatebridge.services.bazi", "calculate_bazi_birth")
calculate_chinese_zodiac = service_ref(
    "fatebridge.services.bazi", "calculate_chinese_zodiac"
)
calculate_bazi_source_compare = service_ref(
    "fatebridge.services.source_comparison", "calculate_bazi_source_compare"
)


def _has_analysis_date(request: BaseModel) -> bool:
    return any(
        getattr(request, field, None) is not None
        for field in ("analysis_year", "analysis_month", "analysis_day")
    )


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="bazi_birth_chart",
        bind=bind_person(calculate_bazi_birth),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziBirthRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "BaziBirthChartOutput"),
        summary="八字命盘与综合命理：四柱、十神、格局、调候、喜用神、三垣/胎息、神煞、空亡、司令与大运/小运概略。",
        operation_label_zh="八字命盘",
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("natal",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=(
            "八字",
            "八字命盘",
            "四柱",
            "综合命理",
            "格局",
            "喜用神",
            "调候",
            "未知时辰",
            "无需生时",
            "三柱",
            "三垣",
            "胎息",
            "十神",
            "神煞",
            "空亡",
            "司令",
            "bazi",
            "birth chart",
            "four pillars",
            "natal",
        ),
        rest_path="/api/bazi/birth-chart",
        cpu_bound=True,
        output_validators=(_validate_bazi_anchors,),
        omit_views={
            "calendar_basis": OmitView(
                paths=("calendar_context",),
                purpose="复核出生历法与节气上下文。",
            ),
            "analysis_calendar": OmitView(
                paths=("analysis_calendar",),
                purpose="复核分析日历法与节气上下文。",
            ),
            "patterns": OmitView(
                paths=(
                    "patterns",
                    "structure_profile.harmony_patterns",
                    "structure_profile.clash_patterns",
                ),
                purpose="查看三合、半合、拱合、六冲、六害、六破、暗合与天干关系。",
            ),
            "strength_model": OmitView(
                paths=(
                    "strength_model",
                    "day_master.strength",
                    "day_master.support_share",
                    "day_master.engineering_index",
                    "favorable_elements",
                    "favorable_elements_status",
                    "avoid_elements",
                    "structure_profile.dominant_structure.useful_elements",
                    "structure_profile.dominant_structure.avoid_elements",
                    "structure_profile.useful_elements",
                    "structure_profile.avoid_elements",
                    "structure_profile.neutral_elements",
                    "structure_profile.fuyi_elements",
                    "structure_profile.tiaohou_elements",
                    "structure_profile.tongguan_elements",
                    "structure_profile.useful_ten_gods",
                ),
                purpose="展开身强弱、格局喜用忌神、调候与通关裁定及工程加权参数。",
            ),
            "shensha": OmitView(
                paths=("shensha", "shensha_triggered", "three_origins_shensha"),
                purpose="查看全部神煞条目、已触发神煞及三垣胎息神煞。",
            ),
            "three_origins": OmitView(
                paths=("three_origins", "taixi", "kongwang"),
                purpose="查看三垣（胎元/命宫/身宫）、胎息与空亡明细。",
            ),
            "timing_overview": OmitView(
                paths=("timing_overview",),
                purpose="查看当前或指定分析日期的大运、流年、流月、流日、流时运势概略。",
                unomit_when=_has_analysis_date,
            ),
            "structure_details": OmitView(
                paths=(
                    "intra_month_duty",
                    "element_seasonal_phase",
                    "day_master.life_stages",
                    "day_master.changsheng_school",
                    "structure_profile.month_pattern",
                    "structure_profile.recognized_structures",
                    "structure_profile.seasonal_climate",
                ),
                purpose="展开人元司令分野、五行四时旺衰、十二长生及月令/调候明细。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
        next_tools=("bazi_timing", "bazi_compatibility"),
    ),
    ToolSpec(
        name="bazi_source_comparison",
        bind=bind_kwargs(calculate_bazi_source_compare),
        request_model_loader=request_model_ref(_BAZI_REQ, "BaziSourceCompareRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "CompareBaziSourcesOutput"),
        summary="按字面四柱计算旺衰并核对同柱原典编释，列出差异与未收录；不反推生日。",
        operation_label_zh="原典四柱核对",
        tradition="bazi",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup",),
        keywords=(
            "八字",
            "原典核对",
            "古籍对照",
            "字面四柱",
            "旺衰",
            "三命通会",
            "渊海子平",
            "bazi",
            "source comparison",
            "reference",
        ),
        rest_path="/api/bazi/source-comparison",
        cpu_bound=True,
    ),
    ToolSpec(
        name="chinese_zodiac",
        bind=bind_kwargs(calculate_chinese_zodiac),
        request_model_loader=request_model_ref(_BAZI_REQ, "ChineseZodiacRequest"),
        output_model_loader=request_model_ref(_BAZI_OUT, "ChineseZodiacOutput"),
        summary="十二生肖确定性计算：并行输出立春口径与农历正月初一口径生肖及冲突标注，支持值/冲/刑/害/破太岁与双人地支结构关系。",
        operation_label_zh="生肖查询",
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("natal", "timing", "compatibility"),
        input_modes=("birth_date_only", "birth_timed", "pair_birth"),
        keywords=(
            "生肖",
            "属相",
            "十二生肖",
            "年肖",
            "立春生肖",
            "农历生肖",
            "太岁",
            "犯太岁",
            "值太岁",
            "冲太岁",
            "生肖配对",
            "六合",
            "三合",
            "六冲",
            "无需生时",
            "未知时辰",
            "chinese zodiac",
            "zodiac",
            "taisui",
            "compatibility",
        ),
        rest_path="/api/bazi/zodiac",
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            optional_pair_prefix="person2_",
            pair_inherits_primary_timezone=True,
            preserve_lunar_calendar_when_clockless=True,
        ),
    ),
]
