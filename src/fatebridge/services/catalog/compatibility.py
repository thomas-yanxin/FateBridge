"""Compatibility tool declarations."""

from __future__ import annotations

from fatebridge.application.bindings import (
    bind_kwargs,
    bind_pair,
    request_model_ref,
    service_ref,
)
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    ToolSpec,
)

calculate_compatibility_analysis = service_ref(
    "fatebridge.services.compatibility", "calculate_compatibility_analysis"
)
calculate_sukuyo_compatibility = service_ref(
    "fatebridge.services.sukuyo", "calculate_sukuyo_compatibility"
)


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="bazi_compatibility",
        bind=bind_pair(
            calculate_compatibility_analysis,
            extra_fields=("person1_zi_hour_policy", "person2_zi_hour_policy"),
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.compatibility", "TwoPersonCompatibilityRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.bazi", "BaziCompatibilityOutput"
        ),
        required_output_fields=(
            "natal_contexts",
            "cross_chart_relations",
            "directional_ten_gods",
        ),
        summary="双人八字合婚与关系分析（支持单方或双方未知时辰三柱合盘）：四柱、喜用互补、年命纳音、鸳鸯合、跨盘干支、双向十神及神煞互照。",
        operation_label_zh="双人八字合盘",
        tradition="bazi",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        keywords=(
            "八字合盘",
            "合盘",
            "双人八字",
            "未知时辰",
            "三柱",
            "感情",
            "婚姻",
            "恋爱",
            "配对",
            "合婚",
            "bazi",
            "compatibility",
        ),
        rest_path="/api/bazi/compatibility",
        cpu_bound=True,
        omit_views={
            "calendar_basis": OmitView(
                paths=("natal_contexts.*.calendar_context",),
                purpose="展开双方出生历法、节气与真太阳时上下文。",
            ),
            "natal_details": OmitView(
                paths=("natal_contexts.*.day_master",),
                purpose="展开双方完整日主强弱与十二长生细节。",
            ),
            "directional_punishments": OmitView(
                paths=("cross_chart_relations.directional_punishments",),
                purpose="展开跨盘三刑与子卯刑方向细节。",
            ),
            "directional_ten_gods": OmitView(
                paths=("directional_ten_gods",),
                purpose="展开双方双向透藏十神映射。",
            ),
        },
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
        ),
    ),
    ToolSpec(
        name="sukuyo_compatibility",
        bind=bind_kwargs(calculate_sukuyo_compatibility),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.compatibility", "SukuyoCompatibilityRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.sukuyo", "SukuyoCompatibilityOutput"
        ),
        required_output_fields=("person1", "person2", "status"),
        summary="宿曜双人相性：农历月日定二十七宿，T1299三九法双向关系；闰月保留候选。",
        operation_label_zh="宿曜合盘",
        tradition="sukuyo",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        keywords=(
            "宿曜",
            "二十七宿",
            "三九法",
            "合盘",
            "双向相性",
            "未知时辰",
            "无需生时",
            "sukuyo",
            "compatibility",
        ),
        rest_path="/api/compatibility/sukuyo",
        omit_views={
            "calendar": OmitView(
                paths=("person1.calendar", "person2.calendar"),
                purpose="核对双方公历转农历、闰月与本命宿口径。",
            ),
            "palace_reference": OmitView(
                paths=("person1.palace_reference", "person2.palace_reference"),
                purpose="展开双方二十七宿宫位参考。",
            ),
        },
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
        ),
    ),
]
