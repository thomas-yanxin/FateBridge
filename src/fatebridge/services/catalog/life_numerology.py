"""Western & Life Path Numerology tool declarations."""

from __future__ import annotations

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    ToolSpec,
)

calculate_numerology = service_ref(
    "fatebridge.services.life_numerology", "calculate_numerology"
)

SPECS: list[ToolSpec] = [
    ToolSpec(
        name="numerology",
        bind=bind_kwargs(calculate_numerology),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.life_numerology", "NumerologyRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.life_numerology", "NumerologyOutput"
        ),
        required_output_fields=(
            "birth_date",
            "life_path",
            "life_path_straight_sum",
            "natal_grid",
            "life_code_triangle",
            "provenance",
        ),
        summary=(
            "西方生命灵数与生命密码：毕达哥拉斯/迦勒底灵数（主命数、天赋数、九宫格与连线、"
            "五层倒三角生命密码、高峰/挑战/生命周期）、姓名数字、个人流年流月流日及双人合盘。"
        ),
        operation_label_zh="生命灵数",
        tradition="numerology",
        intent=("natal", "timing", "compatibility"),
        input_modes=("birth_date_only", "pair_birth"),
        keywords=(
            "生命灵数",
            "生命密码",
            "主命数",
            "天赋数",
            "九宫格",
            "毕达哥拉斯",
            "迦勒底",
            "姓名灵数",
            "流年数",
            "高峰期",
            "挑战数",
            "合盘",
            "无需生时",
            "numerology",
            "life path",
            "pythagorean",
            "chaldean",
            "life code",
            "natal grid",
            "compatibility",
        ),
        rest_path="/api/numerology/profile",
        omit_views={
            "letter_breakdown": OmitView(
                paths=(
                    "name_profile.letter_breakdown",
                    "compatibility.person2_name_profile.letter_breakdown",
                ),
                purpose="展开姓名逐字母转换值与元音/辅音判定明细。",
            ),
            "lifespan_cycles": OmitView(
                paths=(
                    "lifespan_cycles",
                    "compatibility.person2_core.lifespan_cycles",
                ),
                purpose="展开四期高峰、四期挑战与三大生命周期的精确起止年龄边界。",
            ),
        },
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            optional_pair_prefix="person2_",
        ),
    )
]
