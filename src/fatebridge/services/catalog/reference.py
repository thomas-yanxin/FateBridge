"""Reference tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import OmitView, ServiceResult, ToolSpec

if TYPE_CHECKING:
    from pydantic import BaseModel


def _place_lookup_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    status = delivered.get("status")
    query = delivered.get("query")
    resolved = delivered.get("resolved")
    candidates = delivered.get("candidates")
    if (
        status == "resolved"
        and isinstance(resolved, dict)
        and isinstance(resolved.get("admin_path"), list)
        and isinstance(query, str)
    ):
        prefix = (
            "已按常用地名解析"
            if resolved.get("match_source") == "preferred_alias"
            else "已解析"
        )
        return (
            f"{prefix}「{query}」为 {' / '.join(str(x) for x in resolved['admin_path'])}"
            f"（经度 {resolved.get('longitude')}，纬度 {resolved.get('latitude')}，"
            f"时区 {resolved.get('timezone')}，精度 {resolved.get('precision')}）。"
        )
    if (
        status == "ambiguous"
        and isinstance(candidates, list)
        and isinstance(query, str)
    ):
        preview = "、".join(
            " / ".join(str(x) for x in c["admin_path"])
            for c in candidates[:3]
            if isinstance(c, dict) and isinstance(c.get("admin_path"), list)
        )
        return f"地名「{query}」存在 {len(candidates)} 个候选地点（{preview}）；请补充省/市/国家前缀消歧。"
    if status == "not_found" and isinstance(query, str):
        return f"离线地名库未收录「{query}」；请改用省/市级名称或直接提供经纬度与时区。"
    return "地名查询结果已按所选字段返回。"


calculate_knowledge_read = service_ref(
    "fatebridge.services.knowledge", "calculate_knowledge_read"
)


calculate_knowledge_registry = service_ref(
    "fatebridge.services.knowledge", "calculate_knowledge_registry"
)

calculate_place_lookup = service_ref("fatebridge.utils.places", "lookup_place")


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="knowledge_catalog",
        bind=bind_kwargs(calculate_knowledge_registry),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.reference", "KnowledgeRegistryRequest"
        ),
        required_output_fields=("domains", "provenance"),
        summary="列出内置知识域与分类。",
        operation_label_zh="知识目录",
        family="knowledge",
        tradition="reference",
        intent=("reference",),
        input_modes=("reference_lookup",),
        tier="primary",
        keywords=(
            "知识目录",
            "术语目录",
            "规则目录",
            "原典词条",
            "查表",
            "reference",
            "catalog",
            "knowledge",
        ),
        rest_path="/api/knowledge/catalog",
        uses_astronomy_runtime=False,
        omit_views={
            "provenance": OmitView(
                paths=("provenance",),
                purpose="查看内置知识域来源与版本清单。",
            ),
        },
    ),
    ToolSpec(
        name="knowledge_read",
        bind=bind_kwargs(calculate_knowledge_read),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.reference", "KnowledgeReadRequest"
        ),
        required_output_fields=("lines", "provenance"),
        summary="读取单条内置知识与出处依据。",
        operation_label_zh="知识读取",
        family="knowledge",
        tradition="reference",
        intent=("reference",),
        input_modes=("reference_lookup",),
        tier="primary",
        keywords=(
            "知识读取",
            "原典",
            "词条",
            "条文",
            "神煞",
            "星曜",
            "门迫",
            "休门",
            "十神",
            "闸门",
            "reference",
            "knowledge",
            "lookup",
        ),
        rest_path="/api/knowledge/read",
        uses_astronomy_runtime=False,
        omit_views={
            "provenance": OmitView(
                paths=("provenance", "reference_details"),
                purpose="查看当前条目完整来源与校勘依据。",
            ),
        },
    ),
    ToolSpec(
        name="place_lookup",
        bind=bind_kwargs(calculate_place_lookup),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.reference", "PlaceLookupRequest"
        ),
        required_output_fields=("query", "status", "candidates", "summary"),
        summary="查询内置地名坐标、时区与行政层级，同名地名返回消歧候选。",
        operation_label_zh="地名坐标查询",
        family="knowledge",
        tradition="reference",
        intent=("reference",),
        input_modes=("reference_lookup",),
        tier="primary",
        keywords=(
            "地名查询",
            "经纬度",
            "时区",
            "坐标",
            "行政区划",
            "真太阳时",
            "离线地名",
            "place",
            "location",
            "timezone",
            "coordinates",
            "lookup",
            "reference",
        ),
        rest_path="/api/places/lookup",
        uses_astronomy_runtime=False,
        summary_builder=_place_lookup_summary,
    ),
]
