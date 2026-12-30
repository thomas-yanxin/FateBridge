"""Western & Life Path Numerology tool declarations."""

from __future__ import annotations

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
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
        summary=(catalog_meta_fields("numerology")[0]),
        operation_label_zh=catalog_meta_fields("numerology")[1],
        tradition="numerology",
        epistemic_class="symbolic_calendrical",
        intent=("natal", "timing", "compatibility"),
        input_modes=("birth_date_only", "pair_birth"),
        keywords=catalog_meta_fields("numerology")[2],
        rest_path="/api/numerology/profile",
        omit_views=catalog_omit_views("numerology"),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            optional_pair_prefix="person2_",
        ),
    )
]
