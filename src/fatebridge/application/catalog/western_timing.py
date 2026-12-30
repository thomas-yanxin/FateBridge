"""Western timing tool declarations and domain binding helpers."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    InputMode,
    OmitView,
    OutputContractError,
    ServiceResult,
    ToolSpec,
    has_time_window,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_REQ_MODULE = "fatebridge.core.requests.western_timing"
_OUT_MODULE = "fatebridge.core.contracts.western_timing"
_LIFESPAN_REQ_MODULE = "fatebridge.core.requests.western_lifespan"
_LIFESPAN_OUT_MODULE = "fatebridge.core.contracts.western_lifespan"

calculate_western_timing_analysis = service_ref(
    "fatebridge.services.western_timing", "calculate_western_timing_analysis"
)
calculate_timing_tool = service_ref(
    "fatebridge.services.western_timing", "calculate_timing_tool"
)
calculate_western_return = service_ref(
    "fatebridge.services.western_timing", "calculate_western_return"
)
calculate_hellenistic_timing = service_ref(
    "fatebridge.services.western_timing", "calculate_hellenistic_timing"
)
calculate_primary_directions = service_ref(
    "fatebridge.services.western_timing", "calculate_primary_directions"
)
calculate_western_progression = service_ref(
    "fatebridge.services.western_timing", "calculate_western_progression"
)
calculate_western_lifespan_technique = service_ref(
    "fatebridge.services.western_lifespan", "calculate_western_lifespan_technique"
)


def _technique_requested(*names: str) -> Callable[[BaseModel], bool]:
    wanted = frozenset(names)

    def _check(request: BaseModel) -> bool:
        techniques = getattr(request, "techniques", None)
        return bool(techniques and any(t in wanted for t in techniques))

    return _check


def _zr_effective_max_level(request: BaseModel) -> int:
    raw = getattr(request, "max_level", None)
    return raw if isinstance(raw, int) else 2


def _lifespan_aspects_omitted(request: BaseModel) -> bool:
    technique = getattr(request, "technique", None)
    if technique in {"planetary_arc_directions", "sidereal_progressions"}:
        return has_time_window(request)
    if technique in {"persian_directions", "age_point"}:
        return not has_time_window(request)
    return False


def _validate_by_model_map(
    tool_label: str,
    field_name: str,
    model_map: dict[str, tuple[str, str]],
    result: ServiceResult,
    request: BaseModel | None,
) -> None:
    if request is None:
        return
    from importlib import import_module

    from pydantic import ValidationError

    key = getattr(request, field_name, None)
    entry = model_map.get(str(key))
    if entry is None:
        return
    mod_name, cls_name = entry
    model: type[BaseModel] = getattr(import_module(mod_name), cls_name)
    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(
            f"{tool_label} ({field_name}={key}) 输出未通过契约校验"
        ) from exc


def _validate_western_return_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    _validate_by_model_map(
        "western_return",
        "return_type",
        {
            "solar": (_OUT_MODULE, "SolarReturnOutput"),
            "lunar": (_OUT_MODULE, "LunarReturnOutput"),
            "planetary": (
                "fatebridge.core.contracts.western_events",
                "PlanetaryReturnsOutput",
            ),
        },
        result,
        request,
    )
    if (
        request is not None
        and getattr(request, "return_type", None) in {"solar", "lunar"}
        and ("analysis_context" not in result or "solver" not in result)
    ):
        raise OutputContractError(
            "western_return (solar/lunar) 缺少 analysis_context 或 solver"
        )


def _validate_hellenistic_timing_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    _validate_by_model_map(
        "hellenistic_timing",
        "technique",
        {
            "profection": (_OUT_MODULE, "ProfectionOutput"),
            "zodiacal_releasing": (_OUT_MODULE, "ZodiacalReleasingOutput"),
            "firdaria": (_OUT_MODULE, "FirdariaOutput"),
            "decennials": (_OUT_MODULE, "DecennialsOutput"),
        },
        result,
        request,
    )


def _validate_primary_directions_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    _validate_by_model_map(
        "primary_directions",
        "mode",
        {
            "table": (_OUT_MODULE, "PrimaryDirectionsOutput"),
            "chart": (_OUT_MODULE, "PrimaryDirectionsChartOutput"),
        },
        result,
        request,
    )


def _validate_western_progression_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    _validate_by_model_map(
        "western_progression",
        "technique",
        {
            "solar_arc": (_OUT_MODULE, "SolarArcOutput"),
            "secondary_progression": (_OUT_MODULE, "SecondaryProgressionOutput"),
            "tertiary_progression": (_OUT_MODULE, "TertiaryProgressionOutput"),
            "given_year": (_OUT_MODULE, "ChartForYearOutput"),
        },
        result,
        request,
    )


def _validate_lifespan_technique_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    technique = getattr(request, "technique", None)
    from fatebridge.core.contracts.western_lifespan import (
        WESTERN_LIFESPAN_TECHNIQUE_OUTPUT_MODELS,
    )

    model = WESTERN_LIFESPAN_TECHNIQUE_OUTPUT_MODELS.get(str(technique))
    if model is None:
        return
    from pydantic import ValidationError

    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(
            f"western_lifespan_technique ({technique}) 输出未通过契约校验"
        ) from exc


_NATAL_REFERENCE_VIEW = OmitView(
    paths=("natal_reference",),
    purpose="对照本命参照盘与四轴/行星坐标。",
)


def _western_module_spec(
    name: str,
    label: str,
    output_model_name: str,
    *,
    request_model_name: str = "WesternTimingBaseRequest",
    input_modes: tuple[InputMode, ...] = ("birth_timed",),
    keywords: tuple[str, ...] = (),
    omit_views: dict[str, OmitView] | None = None,
    required_output_fields: tuple[str, ...] = (),
) -> ToolSpec:
    return ToolSpec(
        name=name,
        bind=bind_kwargs(calculate_timing_tool, fixed={"tool_name": name}),
        request_model_loader=request_model_ref(_REQ_MODULE, request_model_name),
        output_model_loader=request_model_ref(_OUT_MODULE, output_model_name),
        summary=f"{label}：单项西占行运。",
        operation_label_zh=label,
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=input_modes,
        keywords=keywords,
        cpu_bound=True,
        rest_path="/api/astrology/timing/" + name.replace("_", "-"),
        omit_views=omit_views or {},
        required_output_fields=required_output_fields,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    )


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="western_timing",
        bind=bind_kwargs(calculate_western_timing_analysis),
        request_model_loader=request_model_ref(_REQ_MODULE, "WesternTimingRequest"),
        output_model_loader=request_model_ref(_OUT_MODULE, "WesternTimingOutput"),
        summary=catalog_meta_fields("western_timing")[0],
        operation_label_zh=catalog_meta_fields("western_timing")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("western_timing")[2],
        cpu_bound=True,
        rest_path="/api/astrology/timing",
        metadata_warning_extractor=lambda _payload, req: (
            tuple(
                f"window_ignored_for_snapshot_techniques:{tech}"
                for tech in ("secondary_progression", "tertiary_progression")
                if getattr(req, "techniques", None) is None
                or tech in getattr(req, "techniques", ())
            )
            if req is not None
            and (
                getattr(req, "window_start", None) is not None
                or getattr(req, "window_end", None) is not None
            )
            else ()
        ),
        omit_views=catalog_omit_views(
            "western_timing",
            unomit_when={
                "solar_return_detail": _technique_requested("solar_return"),
                "lunar_return": _technique_requested("lunar_return"),
                "given_year": _technique_requested("given_year"),
                "secondary_progression": _technique_requested("secondary_progression"),
                "tertiary_progression": _technique_requested("tertiary_progression"),
                "solar_arc": _technique_requested("solar_arc"),
                "primary_directions": _technique_requested(
                    "primary_directions", "primary_direction_chart"
                ),
                "zodiacal_releasing": _technique_requested("zodiacal_releasing"),
                "decennials": _technique_requested("decennials"),
                "firdaria_timeline": has_time_window,
            },
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="western_return",
        bind=bind_kwargs(calculate_western_return),
        request_model_loader=request_model_ref(_REQ_MODULE, "WesternReturnRequest"),
        output_model_loader=request_model_ref(_OUT_MODULE, "WesternReturnOutput"),
        summary=catalog_meta_fields("western_return")[0],
        operation_label_zh=catalog_meta_fields("western_return")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("western_return")[2],
        cpu_bound=True,
        rest_path="/api/astrology/timing/return",
        omit_views=catalog_omit_views("western_return"),
        output_validators=(_validate_western_return_output,),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    _western_module_spec(
        "transit_chart",
        "西占行运盘",
        "TransitChartOutput",
        request_model_name="WesternTransitRequest",
        input_modes=("birth_timed", "birth_date_only"),
        keywords=(
            "行运",
            "行运盘",
            "流年",
            "区间扫描",
            "精确相位",
            "西占",
            "推运",
            "transit",
            "timing",
        ),
        omit_views={
            "transit_reference": OmitView(
                paths=("transit_reference",),
                purpose="展开行运星体全量落点。",
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
    ),
    ToolSpec(
        name="western_progression",
        bind=bind_kwargs(calculate_western_progression),
        request_model_loader=request_model_ref(
            _REQ_MODULE, "WesternProgressionRequest"
        ),
        output_model_loader=request_model_ref(_OUT_MODULE, "WesternProgressionOutput"),
        summary=catalog_meta_fields("western_progression")[0],
        operation_label_zh=catalog_meta_fields("western_progression")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("western_progression")[2],
        cpu_bound=True,
        rest_path="/api/astrology/timing/progression",
        omit_views=catalog_omit_views("western_progression"),
        output_validators=(_validate_western_progression_output,),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="hellenistic_timing",
        bind=bind_kwargs(calculate_hellenistic_timing),
        request_model_loader=request_model_ref(
            _REQ_MODULE, "WesternHellenisticTimingRequest"
        ),
        output_model_loader=request_model_ref(_OUT_MODULE, "HellenisticTimingOutput"),
        summary=catalog_meta_fields("hellenistic_timing")[0],
        operation_label_zh=catalog_meta_fields("hellenistic_timing")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("hellenistic_timing")[2],
        cpu_bound=True,
        rest_path="/api/astrology/timing/hellenistic",
        omit_views=catalog_omit_views(
            "hellenistic_timing",
            unomit_when={
                "timeline": has_time_window,
                "level_1_timeline": has_time_window,
                "level_2_timeline": lambda req: has_time_window(req)
                and _zr_effective_max_level(req) >= 2,
                "level_3_timeline": lambda req: has_time_window(req)
                and _zr_effective_max_level(req) >= 3,
                "level_4_timeline": lambda req: has_time_window(req)
                and _zr_effective_max_level(req) >= 4,
            },
        ),
        output_validators=(_validate_hellenistic_timing_output,),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="primary_directions",
        bind=bind_kwargs(calculate_primary_directions),
        request_model_loader=request_model_ref(
            _REQ_MODULE, "WesternPrimaryDirectionsRequest"
        ),
        output_model_loader=request_model_ref(
            _OUT_MODULE, "PrimaryDirectionsUnifiedOutput"
        ),
        summary=catalog_meta_fields("primary_directions")[0],
        operation_label_zh=catalog_meta_fields("primary_directions")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("primary_directions")[2],
        cpu_bound=True,
        rest_path="/api/astrology/timing/primary-directions",
        omit_views=catalog_omit_views(
            "primary_directions", unomit_when={"timeline": has_time_window}
        ),
        output_validators=(_validate_primary_directions_output,),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="western_lifespan_technique",
        bind=bind_kwargs(calculate_western_lifespan_technique),
        request_model_loader=request_model_ref(
            _LIFESPAN_REQ_MODULE, "WesternLifespanTechniqueRequest"
        ),
        output_model_loader=request_model_ref(
            _LIFESPAN_OUT_MODULE, "WesternLifespanTechniqueOutput"
        ),
        summary=(catalog_meta_fields("western_lifespan_technique")[0]),
        operation_label_zh=catalog_meta_fields("western_lifespan_technique")[1],
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("western_lifespan_technique")[2],
        cpu_bound=True,
        rest_path="/api/astrology/timing/lifespan-technique",
        output_validators=(_validate_lifespan_technique_output,),
        omit_views=catalog_omit_views(
            "western_lifespan_technique",
            unomit_when={
                "phase_ingresses": has_time_window,
                "subperiods": has_time_window,
                "activations": has_time_window,
                "points": has_time_window,
            },
            omit_when={
                "aspects": _lifespan_aspects_omitted,
                "parallels": has_time_window,
            },
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
]
