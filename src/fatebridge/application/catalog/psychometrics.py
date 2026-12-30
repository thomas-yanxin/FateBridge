"""Psychometrics tool declarations and domain binding helpers."""

from __future__ import annotations

from functools import partial
from importlib import import_module
from typing import TYPE_CHECKING, cast

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OutputContractError,
    RequiredOutputValidator,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

calculate_ipip_big_five = service_ref(
    "fatebridge.services.psychometrics", "calculate_ipip_big_five"
)
calculate_jungian_type = service_ref(
    "fatebridge.services.psychometrics", "calculate_jungian_type"
)
calculate_romantic_competence = service_ref(
    "fatebridge.services.psychometrics", "calculate_romantic_competence"
)
calculate_enneagram = service_ref(
    "fatebridge.services.psychometrics", "calculate_enneagram"
)
calculate_psychometrics_compare = service_ref(
    "fatebridge.services.psychometrics", "calculate_psychometrics_compare"
)


def _load_psychometrics_model(attr_name: str) -> type[BaseModel]:
    model = getattr(import_module("fatebridge.core.contracts.psychometrics"), attr_name)
    return cast("type[BaseModel]", model)


def _make_scale_validator(
    label: str,
    score_key: str,
    expected_count: int,
) -> RequiredOutputValidator:
    def _validate(
        _spec: ToolSpec,
        result: ServiceResult,
        _request: BaseModel | None,
    ) -> None:
        mode = result.get("mode")
        if mode == "list_items":
            items = result.get("items")
            if not isinstance(items, list) or not items:
                raise OutputContractError(f"{label} list_items 输出缺少题项列表")
            return
        if mode == "score":
            dims = result.get(score_key)
            if not isinstance(dims, dict) or len(dims) != expected_count:
                raise OutputContractError(
                    f"{label} score 输出缺少完整 {expected_count} 维度结果"
                )
            return
        raise OutputContractError(f"{label} 输出 mode 非法：{mode}")

    return _validate


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="ipip_big_five",
        bind=bind_kwargs(calculate_ipip_big_five),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "IpipBigFiveRequest"
        ),
        output_model_loader=partial(_load_psychometrics_model, "IpipBigFiveOutput"),
        required_output_validator=_make_scale_validator("IPIP-50", "domains", 5),
        summary=catalog_meta_fields("ipip_big_five")[0],
        operation_label_zh=catalog_meta_fields("ipip_big_five")[1],
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("natal",),
        input_modes=("questionnaire",),
        keywords=catalog_meta_fields("ipip_big_five")[2],
        rest_path="/api/psychometrics/ipip-big-five",
        omit_views=catalog_omit_views("ipip_big_five"),
        batch_policy=BatchInputPolicy(
            subject_mode="psychometrics",
            psychometric_scale="ipip_big_five",
        ),
    ),
    ToolSpec(
        name="jungian_type",
        bind=bind_kwargs(calculate_jungian_type),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "JungianTypeRequest"
        ),
        output_model_loader=partial(_load_psychometrics_model, "JungianTypeOutput"),
        required_output_validator=_make_scale_validator("Jungian-32", "dichotomies", 4),
        summary=catalog_meta_fields("jungian_type")[0],
        operation_label_zh=catalog_meta_fields("jungian_type")[1],
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("natal",),
        input_modes=("questionnaire",),
        keywords=catalog_meta_fields("jungian_type")[2],
        rest_path="/api/psychometrics/jungian-type",
        omit_views=catalog_omit_views("jungian_type"),
        batch_policy=BatchInputPolicy(
            subject_mode="psychometrics",
            psychometric_scale="jungian_type",
        ),
    ),
    ToolSpec(
        name="romantic_competence",
        bind=bind_kwargs(calculate_romantic_competence),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "RomanticCompetenceRequest"
        ),
        output_model_loader=partial(
            _load_psychometrics_model, "RomanticCompetenceOutput"
        ),
        required_output_validator=_make_scale_validator(
            "RomanticCompetence-30", "dimensions", 5
        ),
        summary=catalog_meta_fields("romantic_competence")[0],
        operation_label_zh=catalog_meta_fields("romantic_competence")[1],
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("natal",),
        input_modes=("questionnaire",),
        keywords=catalog_meta_fields("romantic_competence")[2],
        rest_path="/api/psychometrics/romantic-competence",
        omit_views=catalog_omit_views("romantic_competence"),
        batch_policy=BatchInputPolicy(
            subject_mode="psychometrics",
            psychometric_scale="romantic_competence",
        ),
    ),
    ToolSpec(
        name="enneagram",
        bind=bind_kwargs(calculate_enneagram),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "EnneagramRequest"
        ),
        output_model_loader=partial(_load_psychometrics_model, "EnneagramOutput"),
        required_output_validator=_make_scale_validator("Enneagram-45", "types", 9),
        summary=catalog_meta_fields("enneagram")[0],
        operation_label_zh=catalog_meta_fields("enneagram")[1],
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("natal",),
        input_modes=("questionnaire",),
        keywords=catalog_meta_fields("enneagram")[2],
        rest_path="/api/psychometrics/enneagram",
        omit_views=catalog_omit_views(
            "enneagram",
            unomit_when_payload={
                "tie_candidates": lambda res: (
                    not (
                        isinstance((_diag := res.get("response_diagnostics")), dict)
                        and _diag.get("is_straightlined")
                        and isinstance((_tr := res.get("tritype")), dict)
                        and len(_tr.get("tritype_candidates") or ()) > 18
                    )
                    and bool(
                        res.get("has_primary_tie")
                        or (
                            isinstance((_tr := res.get("tritype")), dict)
                            and _tr.get("has_tritype_tie")
                        )
                    )
                )
            },
        ),
        batch_policy=BatchInputPolicy(
            subject_mode="psychometrics",
            psychometric_scale="enneagram",
        ),
    ),
    ToolSpec(
        name="psychometrics_compare",
        bind=bind_kwargs(calculate_psychometrics_compare),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "PsychometricsCompareRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.compatibility_extended",
            "PsychometricsCompareOutput",
        ),
        summary=catalog_meta_fields("psychometrics_compare")[0],
        operation_label_zh=catalog_meta_fields("psychometrics_compare")[1],
        tradition="psychometrics",
        epistemic_class="empirical_psychometrics",
        intent=("compatibility",),
        input_modes=("questionnaire",),
        keywords=catalog_meta_fields("psychometrics_compare")[2],
        rest_path="/api/psychometrics/compare",
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("person1_", "person2_"),
            psychometric_scale_field="scale",
            psychometric_scale_max_items=(
                ("ipip_big_five", 50),
                ("jungian_type", 32),
                ("romantic_competence", 30),
                ("enneagram", 45),
            ),
        ),
    ),
]
