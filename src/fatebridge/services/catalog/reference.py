"""Reference tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import EvidenceViews, ServiceResult, ToolSpec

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


def _knowledge_read_views(views: EvidenceViews | None, /) -> EvidenceViews | None:
    out: EvidenceViews = dict(views) if views else {}
    out["provenance"] = {
        "purpose": "查看当前条目完整来源与校勘依据（适用于所有知识域）。",
        "fields": ["domain", "category", "key", "provenance"],
    }
    return out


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
        rest_path="/api/knowledge/catalog",
        uses_astronomy_runtime=False,
        default_omit=("provenance",),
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
        rest_path="/api/knowledge/read",
        uses_astronomy_runtime=False,
        default_omit=("provenance", "reference_details"),
        evidence_views_builder=_knowledge_read_views,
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
        rest_path="/api/places/lookup",
        uses_astronomy_runtime=False,
        default_omit=(),
        summary_builder=_place_lookup_summary,
    ),
]
