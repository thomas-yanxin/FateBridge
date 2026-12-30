"""Astrology tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.catalog.astro_bindings import (
    bind_astro_natal_chart,
    bind_relationship_chart,
)
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OutputContractError,
    ServiceResult,
    ToolSpec,
    has_time_window,
)

calculate_western_specialized_chart = service_ref(
    "fatebridge.services.astrology", "calculate_western_specialized_chart"
)


def _validate_specialized_chart_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    chart_kind = getattr(request, "chart_kind", None)
    from importlib import import_module

    from pydantic import ValidationError

    model_map: dict[str, tuple[str, str]] = {
        "thirteen_sector": (_ASTRO_OUT, "ThirteenSectorChartOutput"),
        "hellenistic": (_ASTRO_OUT, "HellenisticChartOutput"),
        "hamburg_midpoint": (_ASTRO_OUT, "HamburgMidpointChartOutput"),
        "harmonic": (
            "fatebridge.core.contracts.western_lifespan",
            "HarmonicChartOutput",
        ),
    }
    entry = model_map.get(str(chart_kind))
    if entry is None:
        return
    mod_name, cls_name = entry
    model: type[BaseModel] = getattr(import_module(mod_name), cls_name)
    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(
            f"western_specialized_chart (chart_kind={chart_kind}) 输出未通过契约校验"
        ) from exc


if TYPE_CHECKING:
    from pydantic import BaseModel

_ASTRO_REQ = "fatebridge.core.requests.astrology"
_ASTRO_OUT = "fatebridge.core.contracts.astro"


def _vimshottari_needs_antardashas(request: BaseModel) -> bool:
    if has_time_window(request):
        return True
    depth = getattr(request, "dasha_depth", 2)
    return isinstance(depth, int) and depth > 2


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="human_design",
        bind=bind_kwargs(
            service_ref("fatebridge.services.human_design", "calculate_human_design")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.human_design", "HumanDesignRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.human_design", "HumanDesignOutput"
        ),
        summary=catalog_meta_fields("human_design")[0],
        operation_label_zh=catalog_meta_fields("human_design")[1],
        tradition="human_design",
        epistemic_class="symbolic_astronomical",
        intent=("natal", "timing", "compatibility"),
        input_modes=("birth_timed", "birth_date_only", "pair_birth"),
        keywords=catalog_meta_fields("human_design")[2],
        cpu_bound=True,
        rest_path="/api/human-design/chart",
        omit_views=catalog_omit_views(
            "human_design",
            unomit_when={
                "transit_activations": lambda req: getattr(
                    req, "analysis_datetime", None
                )
                is not None,
                "composite_bodygraph": lambda req: getattr(req, "partner", None)
                is not None,
            },
        ),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            partner_field="partner",
        ),
    ),
    ToolSpec(
        name="astrology_chart",
        bind=bind_astro_natal_chart,
        request_model_loader=request_model_ref(_ASTRO_REQ, "AstroNatalChartRequest"),
        output_model_loader=request_model_ref(_ASTRO_OUT, "AstrologyChartOutput"),
        summary=catalog_meta_fields("astrology_chart")[0],
        operation_label_zh=catalog_meta_fields("astrology_chart")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("natal",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=catalog_meta_fields("astrology_chart")[2],
        cpu_bound=True,
        rest_path="/api/astrology/chart",
        omit_views=catalog_omit_views(
            "astrology_chart",
            unomit_when={
                "apparent_model_positions": lambda req: getattr(
                    req, "apparent_model", "native"
                )
                != "native"
            },
        ),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            reject_unsupported_birth_second=True,
        ),
        next_tools=("transit_chart", "western_timing", "relationship_chart"),
    ),
    ToolSpec(
        name="western_specialized_chart",
        bind=bind_kwargs(calculate_western_specialized_chart),
        request_model_loader=request_model_ref(
            _ASTRO_REQ, "WesternSpecializedChartRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.western_lifespan",
            "WesternSpecializedChartOutput",
        ),
        summary=catalog_meta_fields("western_specialized_chart")[0],
        operation_label_zh=catalog_meta_fields("western_specialized_chart")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("western_specialized_chart")[2],
        cpu_bound=True,
        rest_path="/api/astrology/specialized-chart",
        output_validators=(_validate_specialized_chart_output,),
        omit_views=catalog_omit_views(
            "western_specialized_chart",
            omit_when={
                "houses_and_aspects": lambda req: getattr(req, "chart_kind", None)
                == "thirteen_sector",
                "classical_summary": lambda req: getattr(req, "chart_kind", None)
                == "thirteen_sector",
                "hamburg_planets": lambda req: getattr(req, "chart_kind", None)
                == "hamburg_midpoint",
            },
        ),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            reject_unsupported_birth_second=True,
        ),
    ),
    ToolSpec(
        name="guolao_chart",
        bind=bind_kwargs(
            service_ref("fatebridge.services.guolao", "calculate_guolao_chart")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.guolao", "GuolaoChartRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.guolao", "GuolaoChartOutput"
        ),
        summary=catalog_meta_fields("guolao_chart")[0],
        operation_label_zh=catalog_meta_fields("guolao_chart")[1],
        tradition="guolao",
        epistemic_class="symbolic_astronomical",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("guolao_chart")[2],
        cpu_bound=True,
        rest_path="/api/astrology/guolao-chart",
        omit_views=catalog_omit_views(
            "guolao_chart", unomit_when={"dongwei": has_time_window}
        ),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            reject_unsupported_birth_second=True,
        ),
    ),
    ToolSpec(
        name="vedic_chart",
        bind=bind_kwargs(
            service_ref("fatebridge.services.jyotish", "calculate_vedic_chart")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.jyotish", "VedicChartRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.jyotish", "VedicChartOutput"
        ),
        summary=catalog_meta_fields("vedic_chart")[0],
        operation_label_zh=catalog_meta_fields("vedic_chart")[1],
        tradition="vedic",
        epistemic_class="symbolic_astronomical",
        intent=("natal",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=catalog_meta_fields("vedic_chart")[2],
        cpu_bound=True,
        rest_path="/api/astrology/vedic-chart",
        omit_views=catalog_omit_views("vedic_chart"),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            reject_unsupported_birth_second=True,
        ),
        next_tools=("vimshottari_dasha", "vedic_compatibility"),
    ),
    ToolSpec(
        name="vimshottari_dasha",
        bind=bind_kwargs(
            service_ref("fatebridge.services.jyotish", "calculate_vimshottari")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.jyotish", "VimshottariDashaRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.jyotish", "VimshottariDashaOutput"
        ),
        summary=catalog_meta_fields("vimshottari_dasha")[0],
        operation_label_zh=catalog_meta_fields("vimshottari_dasha")[1],
        tradition="vedic",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed", "birth_date_only"),
        keywords=catalog_meta_fields("vimshottari_dasha")[2],
        cpu_bound=True,
        rest_path="/api/astrology/vimshottari-dasha",
        omit_views=catalog_omit_views(
            "vimshottari_dasha",
            unomit_when={
                "timeline": _vimshottari_needs_antardashas,
                "birth_time_sensitivity": lambda req: bool(
                    getattr(req, "birth_time_unknown", False)
                    or getattr(req, "birth_time_window", None)
                ),
            },
        ),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            reject_unsupported_birth_second=True,
        ),
    ),
    ToolSpec(
        name="relationship_chart",
        bind=bind_relationship_chart,
        request_model_loader=request_model_ref(_ASTRO_REQ, "AstroRelativeFlatRequest"),
        output_model_loader=request_model_ref(_ASTRO_OUT, "RelationshipChartOutput"),
        summary=catalog_meta_fields("relationship_chart")[0],
        operation_label_zh=catalog_meta_fields("relationship_chart")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("compatibility",),
        input_modes=("pair_birth", "birth_date_only"),
        keywords=catalog_meta_fields("relationship_chart")[2],
        cpu_bound=True,
        rest_path="/api/astrology/relationship-chart",
        omit_views=catalog_omit_views("relationship_chart"),
        batch_policy=BatchInputPolicy(
            subject_mode="pair",
            pair_prefixes=("inner_", "outer_"),
            reject_unsupported_birth_second=True,
        ),
    ),
    ToolSpec(
        name="astrocartography",
        bind=bind_kwargs(
            service_ref(
                "fatebridge.services.astrocartography", "calculate_astrocartography"
            )
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.astrocartography", "AstrocartographyRequest"
        ),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.astrocartography", "AstrocartographyOutput"
        ),
        summary=(catalog_meta_fields("astrocartography")[0]),
        operation_label_zh=catalog_meta_fields("astrocartography")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("natal", "spatial"),
        input_modes=("birth_timed", "spatial"),
        keywords=catalog_meta_fields("astrocartography")[2],
        cpu_bound=True,
        rest_path="/api/astrology/astrocartography",
        omit_views=catalog_omit_views("astrocartography"),
        batch_policy=BatchInputPolicy(
            subject_mode="birth_fields",
            reject_unsupported_birth_second=True,
        ),
    ),
]
