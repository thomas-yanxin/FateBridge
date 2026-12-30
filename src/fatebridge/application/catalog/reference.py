"""Reference tool declarations and domain binding helpers."""

from __future__ import annotations

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.catalog._meta import catalog_meta_fields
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
        summary=catalog_meta_fields("place_lookup")[0],
        operation_label_zh=catalog_meta_fields("place_lookup")[1],
        tradition="reference",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup",),
        keywords=catalog_meta_fields("place_lookup")[2],
        rest_path="/api/places/lookup",
    ),
]
