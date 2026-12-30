"""Compatibility tool declarations."""

from __future__ import annotations

from fatebridge.application.bindings import (
    bind_kwargs,
    bind_pair,
    request_model_ref,
    service_ref,
)
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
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
        summary=catalog_meta_fields("bazi_compatibility")[0],
        operation_label_zh=catalog_meta_fields("bazi_compatibility")[1],
        tradition="bazi",
        epistemic_class="symbolic_calendrical",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        keywords=catalog_meta_fields("bazi_compatibility")[2],
        rest_path="/api/bazi/compatibility",
        cpu_bound=True,
        omit_views=catalog_omit_views("bazi_compatibility"),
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
        summary=catalog_meta_fields("sukuyo_compatibility")[0],
        operation_label_zh=catalog_meta_fields("sukuyo_compatibility")[1],
        tradition="sukuyo",
        epistemic_class="symbolic_astronomical",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        keywords=catalog_meta_fields("sukuyo_compatibility")[2],
        rest_path="/api/sukuyo/compatibility",
        omit_views=catalog_omit_views("sukuyo_compatibility"),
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
        summary=catalog_meta_fields("vedic_compatibility")[0],
        operation_label_zh=catalog_meta_fields("vedic_compatibility")[1],
        tradition="vedic",
        epistemic_class="symbolic_astronomical",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        keywords=catalog_meta_fields("vedic_compatibility")[2],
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
        summary=catalog_meta_fields("ziwei_compatibility")[0],
        operation_label_zh=catalog_meta_fields("ziwei_compatibility")[1],
        tradition="ziwei",
        epistemic_class="symbolic_calendrical",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        cpu_bound=True,
        keywords=catalog_meta_fields("ziwei_compatibility")[2],
        rest_path="/api/ziwei/compatibility",
        omit_views=catalog_omit_views("ziwei_compatibility"),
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
        summary=catalog_meta_fields("cross_tradition_compatibility")[0],
        operation_label_zh=catalog_meta_fields("cross_tradition_compatibility")[1],
        tradition="reference",
        epistemic_class="cross_tradition_composite",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only", "questionnaire"),
        keywords=catalog_meta_fields("cross_tradition_compatibility")[2],
        rest_path="/api/compatibility/cross-tradition",
        cpu_bound=True,
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
        ),
    ),
]
