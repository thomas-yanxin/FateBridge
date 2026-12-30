"""Xiangxue (physiognomy & palmistry) tool declarations."""

from __future__ import annotations

from functools import partial
from importlib import import_module
from typing import TYPE_CHECKING, cast

from fatebridge.application.bindings import bind_request, request_model_ref, service_ref
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel


def _load_xiangxue_model(attr_name: str) -> type[BaseModel]:
    model = getattr(import_module("fatebridge.core.xiangxue.models"), attr_name)
    return cast("type[BaseModel]", model)


def _requested_tables(request: BaseModel) -> bool:
    return getattr(request, "include_reference_tables", False) is True


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="face_reading",
        bind=bind_request(
            service_ref("fatebridge.services.xiangxue", "calculate_face_reading")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.xiangxue.models", "FaceReadingRequest"
        ),
        output_model_loader=partial(_load_xiangxue_model, "FaceReadingOutput"),
        summary=catalog_meta_fields("face_reading")[0],
        operation_label_zh=catalog_meta_fields("face_reading")[1],
        tradition="physiognomy",
        epistemic_class="symbolic_divination",
        intent=("natal", "reference"),
        input_modes=(
            "morphological_observation",
            "birth_date_only",
            "reference_lookup",
        ),
        keywords=catalog_meta_fields("face_reading")[2],
        rest_path="/api/xiangxue/face-reading",
        omit_views=catalog_omit_views(
            "face_reading", unomit_when={"reference_tables": _requested_tables}
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="palm_reading",
        bind=bind_request(
            service_ref("fatebridge.services.xiangxue", "calculate_palm_reading")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.xiangxue.models", "PalmReadingRequest"
        ),
        output_model_loader=partial(_load_xiangxue_model, "PalmReadingOutput"),
        summary=catalog_meta_fields("palm_reading")[0],
        operation_label_zh=catalog_meta_fields("palm_reading")[1],
        tradition="palmistry",
        epistemic_class="symbolic_divination",
        intent=("natal", "reference"),
        input_modes=(
            "morphological_observation",
            "birth_date_only",
            "reference_lookup",
        ),
        keywords=catalog_meta_fields("palm_reading")[2],
        rest_path="/api/xiangxue/palm-reading",
        omit_views=catalog_omit_views(
            "palm_reading", unomit_when={"reference_tables": _requested_tables}
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
]
