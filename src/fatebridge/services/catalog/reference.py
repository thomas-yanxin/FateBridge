"""Reference tool declarations and domain binding helpers."""

from __future__ import annotations

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import ToolSpec

calculate_place_lookup = service_ref("fatebridge.utils.places", "lookup_place")


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="place_lookup",
        bind=bind_kwargs(calculate_place_lookup),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.reference", "PlaceLookupRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.reference", "PlaceLookupOutput"
        ),
        required_output_fields=("query", "status", "candidates"),
        summary="查询内置地名坐标、时区与行政层级，同名地名返回消歧候选。",
        operation_label_zh="地名坐标查询",
        tradition="reference",
        intent=("reference",),
        input_modes=("reference_lookup",),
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
    ),
]
