"""Psychometrics tool declarations and domain binding helpers."""

from __future__ import annotations

from functools import partial
from importlib import import_module
from typing import TYPE_CHECKING, cast

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    OutputContractError,
    RequiredOutputValidator,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

calculate_ipip_big_five = service_ref(
    "fatebridge.services.psychometrics", "calculate_ipip_big_five"
)
calculate_jungian_type = service_ref(
    "fatebridge.services.psychometrics", "calculate_jungian_type"
)
calculate_romantic_competence = service_ref(
    "fatebridge.services.psychometrics", "calculate_romantic_competence"
)
calculate_enneagram = service_ref(
    "fatebridge.services.psychometrics", "calculate_enneagram"
)
calculate_psychometrics_compare = service_ref(
    "fatebridge.services.psychometrics", "calculate_psychometrics_compare"
)


def _load_psychometrics_model(attr_name: str) -> type[BaseModel]:
    model = getattr(import_module("fatebridge.core.contracts.psychometrics"), attr_name)
    return cast("type[BaseModel]", model)


def _make_scale_validator(
    label: str,
    score_key: str,
    expected_count: int,
) -> RequiredOutputValidator:
    def _validate(
        _spec: ToolSpec,
        result: ServiceResult,
        _request: BaseModel | None,
    ) -> None:
        mode = result.get("mode")
        if mode == "list_items":
            items = result.get("items")
            if not isinstance(items, list) or not items:
                raise OutputContractError(f"{label} list_items 输出缺少题项列表")
            return
        if mode == "score":
            dims = result.get(score_key)
            if not isinstance(dims, dict) or len(dims) != expected_count:
                raise OutputContractError(
                    f"{label} score 输出缺少完整 {expected_count} 维度结果"
                )
            return
        raise OutputContractError(f"{label} 输出 mode 非法：{mode}")

    return _validate


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="ipip_big_five",
        bind=bind_kwargs(calculate_ipip_big_five),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "IpipBigFiveRequest"
        ),
        output_model_loader=partial(_load_psychometrics_model, "IpipBigFiveOutput"),
        required_output_validator=_make_scale_validator("IPIP-50", "domains", 5),
        summary="IPIP 50题大五人格量表（Goldberg 1992）：列题项或按1–5分确定性正反向计分，返回原始维度得分。",
        operation_label_zh="IPIP大五人格量表",
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("natal",),
        input_modes=("questionnaire",),
        keywords=(
            "性格",
            "人格",
            "大五人格",
            "心理测量",
            "自我评估",
            "量表",
            "问卷",
            "五因子",
            "外向性",
            "尽责性",
            "情绪稳定性",
            "开放性",
            "宜人性",
            "无需生辰",
            "personality",
            "big five",
            "ipip",
            "psychometrics",
            "assessment",
        ),
        rest_path="/api/psychometrics/ipip-big-five",
        omit_views={
            "item_breakdown": OmitView(
                paths=("item_breakdown",),
                purpose="展开 50 题逐项原始作答与正反向折算明细。",
            ),
        },
        batch_policy=BatchInputPolicy(
            subject_mode="psychometrics",
            psychometric_scale="ipip_big_five",
        ),
    ),
    ToolSpec(
        name="jungian_type",
        bind=bind_kwargs(calculate_jungian_type),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "JungianTypeRequest"
        ),
        output_model_loader=partial(_load_psychometrics_model, "JungianTypeOutput"),
        required_output_validator=_make_scale_validator("Jungian-32", "dichotomies", 4),
        summary="荣格心理类型32题双极量表（I人/E人及四维16型）：列题项或计算四维连续极性分、四字母类型、气质型与Grant八维认知功能栈。",
        operation_label_zh="荣格心理类型量表",
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("natal",),
        input_modes=("questionnaire",),
        keywords=(
            "I人",
            "E人",
            "i人e人",
            "16型人格",
            "mbti",
            "荣格心理类型",
            "荣格八维",
            "认知功能",
            "外倾",
            "内倾",
            "直觉",
            "实感",
            "性格",
            "人格",
            "心理测量",
            "量表",
            "问卷",
            "无需生辰",
            "jungian",
            "introversion",
            "extraversion",
            "cognitive functions",
            "temperament",
            "psychometrics",
        ),
        rest_path="/api/psychometrics/jungian-type",
        omit_views={
            "engineering_indices": OmitView(
                paths=("engineering_indices",),
                purpose="展开未常模标定的工程清晰度分级（clarity_bands）与切分规则。",
            ),
            "item_breakdown": OmitView(
                paths=("item_breakdown",),
                purpose="展开 32 题双极逐项原始作答与正反向折算明细。",
            ),
        },
        batch_policy=BatchInputPolicy(
            subject_mode="psychometrics",
            psychometric_scale="jungian_type",
        ),
    ),
    ToolSpec(
        name="romantic_competence",
        bind=bind_kwargs(calculate_romantic_competence),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "RomanticCompetenceRequest"
        ),
        output_model_loader=partial(
            _load_psychometrics_model, "RomanticCompetenceOutput"
        ),
        required_output_validator=_make_scale_validator(
            "RomanticCompetence-30", "dimensions", 5
        ),
        summary="恋爱能力30题五维评估量表：列题项或计算依恋安全、亲密开放、沟通修复、共情协调、边界自主与二维依恋象限。",
        operation_label_zh="恋爱能力五维量表",
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("natal",),
        input_modes=("questionnaire",),
        keywords=(
            "恋爱能力",
            "亲密关系",
            "依恋类型",
            "依恋安全",
            "安全型",
            "焦虑型",
            "回避型",
            "恐惧型",
            "共情能力",
            "冲突修复",
            "边界感",
            "情感评估",
            "心理测量",
            "量表",
            "问卷",
            "无需生辰",
            "romantic competence",
            "attachment",
            "bartholomew horowitz",
            "intimacy",
            "relationship",
            "empathy",
            "psychometrics",
        ),
        rest_path="/api/psychometrics/romantic-competence",
        omit_views={
            "engineering_indices": OmitView(
                paths=("engineering_indices",),
                purpose="展开未常模标定的工程综合指数（security_index_100、overall_mean 等）与公式。",
            ),
            "item_breakdown": OmitView(
                paths=("item_breakdown",),
                purpose="展开 30 题逐项原始作答与正反向折算明细。",
            ),
        },
        batch_policy=BatchInputPolicy(
            subject_mode="psychometrics",
            psychometric_scale="romantic_competence",
        ),
    ),
    ToolSpec(
        name="enneagram",
        bind=bind_kwargs(calculate_enneagram),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "EnneagramRequest"
        ),
        output_model_loader=partial(_load_psychometrics_model, "EnneagramOutput"),
        required_output_validator=_make_scale_validator("Enneagram-45", "types", 9),
        summary="九型人格45题自编量表：列题项或计算九型原始均值、自模份额、z分数、侧翼(Wing)、三元组(Tritype)与动态箭头。",
        operation_label_zh="九型人格量表",
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("natal",),
        input_modes=("questionnaire",),
        keywords=(
            "九型人格",
            "恩尼格玛",
            "侧翼",
            "翼型",
            "三元组",
            "腹心脑",
            "动态箭头",
            "整合",
            "解离",
            "性格",
            "人格",
            "心理测量",
            "量表",
            "问卷",
            "无需生辰",
            "enneagram",
            "wing",
            "tritype",
            "hornevian",
            "harmonic",
            "psychometrics",
        ),
        rest_path="/api/psychometrics/enneagram",
        omit_views={
            "tie_candidates": OmitView(
                paths=("tritype.tritype_candidates", "candidate_profiles"),
                purpose=(
                    "展开并列主导型候选侧翼/箭头档案与完整三元组候选组合"
                    "（非顺答并列时自动展开；顺答产生 >18 个退化候选时需显式 --include tie_candidates）。"
                ),
                unomit_when_payload=lambda res: (
                    not (
                        isinstance((_diag := res.get("response_diagnostics")), dict)
                        and _diag.get("is_straightlined")
                        and isinstance((_tr := res.get("tritype")), dict)
                        and len(_tr.get("tritype_candidates") or ()) > 18
                    )
                    and bool(
                        res.get("has_primary_tie")
                        or (
                            isinstance((_tr := res.get("tritype")), dict)
                            and _tr.get("has_tritype_tie")
                        )
                    )
                ),
            ),
            "item_breakdown": OmitView(
                paths=("item_breakdown",),
                purpose="展开 45 题逐项原始作答明细。",
            ),
        },
        batch_policy=BatchInputPolicy(
            subject_mode="psychometrics",
            psychometric_scale="enneagram",
        ),
    ),
    ToolSpec(
        name="psychometrics_compare",
        bind=bind_kwargs(calculate_psychometrics_compare),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "PsychometricsCompareRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.compatibility_extended",
            "PsychometricsCompareOutput",
        ),
        summary="心理测量双人维度对比（IPIP大五/荣格类型/恋爱能力/九型人格）：逐维分差与结构配对事实。",
        operation_label_zh="心理测量双人对比",
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("compatibility",),
        input_modes=("questionnaire",),
        keywords=(
            "心理对比",
            "双人量表",
            "性格差异",
            "依恋对比",
            "mbti",
            "enneagram",
            "ipip",
            "compare",
        ),
        rest_path="/api/psychometrics/compare",
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
            psychometric_scale_field="scale",
            psychometric_scale_max_items=(
                ("ipip_big_five", 50),
                ("jungian_type", 32),
                ("romantic_competence", 30),
                ("enneagram", 45),
            ),
        ),
    ),
]
