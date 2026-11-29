"""Compatibility tool declarations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import (
    bind_kwargs,
    bind_pair,
    request_model_ref,
    service_ref,
)
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    EvidenceViews,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

calculate_compatibility_analysis = service_ref(
    "fatebridge.services.compatibility", "calculate_compatibility_analysis"
)
calculate_sukuyo_compatibility = service_ref(
    "fatebridge.services.divination", "calculate_sukuyo_compatibility"
)


def _bazi_compatibility_evidence_views(views: EvidenceViews | None, /) -> EvidenceViews:
    merged: EvidenceViews = dict(views or {})
    merged.setdefault(
        "natal_details",
        {
            "purpose": "展开双方完整日主强弱与十二长生细节。",
            "fields": [
                "natal_contexts.person1.day_master",
                "natal_contexts.person2.day_master",
            ],
        },
    )
    merged.setdefault(
        "calendar_basis",
        {
            "purpose": "展开双方出生历法、节气与真太阳时上下文。",
            "fields": [
                "natal_contexts.person1.calendar_context",
                "natal_contexts.person2.calendar_context",
            ],
        },
    )
    merged.setdefault(
        "directional_ten_gods",
        {
            "purpose": "展开双方双向透藏十神映射。",
            "fields": ["directional_ten_gods"],
        },
    )
    merged.setdefault(
        "directional_punishments",
        {
            "purpose": "展开跨盘三刑与子卯刑方向细节。",
            "fields": ["cross_chart_relations.directional_punishments"],
        },
    )
    return merged


def _build_sukuyo_compatibility_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    p1 = delivered.get("person1")
    p2 = delivered.get("person2")
    forward = delivered.get("person1_to_person2")
    reverse = delivered.get("person2_to_person1")
    if (
        isinstance(p1, dict)
        and isinstance(p2, dict)
        and p1.get("natal_su27")
        and p2.get("natal_su27")
        and isinstance(forward, dict)
        and isinstance(reverse, dict)
        and forward.get("pair")
        and forward.get("relation")
        and reverse.get("relation")
    ):
        p1_name = p1.get("name") or "甲方"
        p2_name = p2.get("name") or "乙方"
        dist = f"（{forward['distance']}）" if forward.get("distance") else ""
        return (
            f"{p1_name}（{p1['natal_su27']}）与{p2_name}（{p2['natal_su27']}）"
            f"为{forward['pair']}{dist}：正{forward['relation']}、反{reverse['relation']}。"
        )
    if isinstance(delivered.get("candidate_relation_analysis"), dict):
        return "宿曜历日存在候选或次序未定，双向关系见 candidate_relation_analysis。"
    return "宿曜双人相性结果已按所选字段返回。"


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
        required_output_fields=(
            "natal_contexts",
            "cross_chart_relations",
            "directional_ten_gods",
        ),
        summary="双人八字合婚与关系分析：四柱、喜用互补、年命纳音、鸳鸯合、跨盘干支、双向十神及神煞互照。",
        operation_label_zh="双人八字合盘",
        family="compatibility",
        rest_path="/api/bazi/compatibility",
        cpu_bound=True,
        default_omit=(
            "natal_contexts.*.calendar_context",
            "natal_contexts.*.day_master",
            "cross_chart_relations.directional_punishments",
            "directional_ten_gods",
        ),
        evidence_views_builder=_bazi_compatibility_evidence_views,
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
            pair_style="birth_fields",
        ),
    ),
    ToolSpec(
        name="sukuyo_compatibility",
        bind=bind_kwargs(calculate_sukuyo_compatibility),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.compatibility", "SukuyoCompatibilityRequest"
        ),
        required_output_fields=("person1", "person2", "status"),
        summary="宿曜双人相性：农历月日定二十七宿，T1299三九法双向关系；闰月保留候选。",
        operation_label_zh="宿曜合盘",
        family="compatibility",
        rest_path="/api/compatibility/sukuyo",
        default_omit=(
            "person1.calendar",
            "person2.calendar",
            "person1.palace_reference",
            "person2.palace_reference",
        ),
        summary_builder=_build_sukuyo_compatibility_summary,
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
            pair_style="date_zone",
        ),
    ),
]
