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
calculate_vedic_compatibility = service_ref(
    "fatebridge.services.compatibility", "calculate_vedic_compatibility"
)
calculate_ziwei_compatibility = service_ref(
    "fatebridge.services.compatibility", "calculate_ziwei_compatibility"
)
calculate_cross_tradition_compatibility = service_ref(
    "fatebridge.services.cross_tradition_bridge",
    "calculate_cross_tradition_compatibility",
)


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="bazi_compatibility",
        bind=bind_pair(
            calculate_compatibility_analysis,
            extra_fields=(
                "person1_zi_hour_policy",
                "person2_zi_hour_policy",
                "person1_birth_time_window",
                "person2_birth_time_window",
            ),
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.compatibility", "TwoPersonCompatibilityRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.bazi", "BaziCompatibilityOutput"
        ),
        summary="双人八字合婚与关系分析（支持单方或双方未知时辰三柱合盘）：四柱、喜用互补、年命纳音、鸳鸯合、跨盘干支、双向十神及神煞互照。",
        operation_label_zh="双人八字合盘",
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        keywords=(
            "八字合盘",
            "合盘",
            "双人八字",
            "未知时辰",
            "三柱",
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
                purpose="历法与真太阳时",
            ),
            "natal_details": OmitView(
                paths=("natal_contexts.*.day_master",),
                purpose="日主强弱与长生",
            ),
            "directional_punishments": OmitView(
                paths=("cross_chart_relations.directional_punishments",),
                purpose="跨盘三刑细节",
            ),
            "directional_ten_gods": OmitView(
                paths=("directional_ten_gods",),
                purpose="双向十神映射",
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
        summary="宿曜双人相性：农历月日定二十七宿，T1299三九法双向关系；闰月保留候选。",
        operation_label_zh="宿曜合盘",
        tradition="sukuyo",
        epistemic_class="symbolic_astronomical",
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
        rest_path="/api/sukuyo/compatibility",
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
    ToolSpec(
        name="vedic_compatibility",
        bind=bind_kwargs(calculate_vedic_compatibility),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.compatibility", "VedicCompatibilityRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.compatibility_extended",
            "VedicCompatibilityOutput",
        ),
        summary="印度占星八合（Ashtakoota 0–36分）、古典煞星（Nadi/Bhakoot/Manglik）与化解（Parihara）；支持未知生时。",
        operation_label_zh="印占八合配对",
        tradition="vedic",
        epistemic_class="symbolic_astronomical",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        keywords=(
            "印占合盘",
            "八合",
            "ashtakoota",
            "koota",
            "manglik",
            "vedic",
            "compatibility",
        ),
        rest_path="/api/jyotish/compatibility",
        cpu_bound=True,
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
        ),
    ),
    ToolSpec(
        name="ziwei_compatibility",
        bind=bind_kwargs(calculate_ziwei_compatibility),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.compatibility", "ZiweiCompatibilityRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.compatibility_extended",
            "ZiweiCompatibilityOutput",
        ),
        summary="紫微双人合盘：命宫/夫妻宫双向飞星四化互入、宫位重叠与主星地支关系事实（无主观评分）。",
        operation_label_zh="紫微双人合盘",
        tradition="ziwei",
        epistemic_class="symbolic_calendrical",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        cpu_bound=True,
        keywords=(
            "紫微合盘",
            "双向飞星",
            "四化",
            "夫妻宫",
            "宫位重叠",
            "ziwei",
            "compatibility",
        ),
        rest_path="/api/ziwei/compatibility",
        omit_views={
            "branch_palace_overlay": OmitView(
                paths=("palace_overlay.branch_palace_overlay",),
                purpose="展开十二地支逐宫双人宫名与主星完整对照。",
            ),
        },
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
        ),
    ),
    ToolSpec(
        name="cross_tradition_compatibility",
        bind=bind_kwargs(calculate_cross_tradition_compatibility),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.cross_tradition",
            "CrossTraditionCompatibilityRequest",
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.cross_tradition",
            "CrossTraditionCompatibilityOutput",
        ),
        summary="跨流派双人关系桥接（多体系合盘 + 心理测量对比）：输出各体系配对事实与结构化索引（无主观评分）。",
        operation_label_zh="跨体系双人关系",
        tradition="reference",
        epistemic_class="cross_tradition_composite",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only", "questionnaire"),
        keywords=(
            "跨体系",
            "跨流派",
            "关系索引",
            "双人合盘",
            "心理对比",
            "compatibility",
            "cross_tradition",
        ),
        rest_path="/api/compatibility/cross-tradition",
        cpu_bound=True,
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
        ),
    ),
]
