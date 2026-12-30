"""Divination tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.catalog._meta import catalog_meta_fields, catalog_omit_views
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    OutputContractError,
    RandomSeedPolicy,
    ServiceResult,
    ToolSpec,
    has_time_window,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_DIV_REQ = "fatebridge.core.requests.divination"
_DIV_OUT = "fatebridge.core.contracts.divination"


def _validate_suzhan_clock(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    from fatebridge.core.requests.divination import SuZhanRequest
    from fatebridge.core.sukuyo.suzhan_clock_input import require_clock_input_binding

    assert request is None or isinstance(request, SuZhanRequest)
    try:
        require_clock_input_binding(result, request=request)
    except ValueError as exc:
        raise OutputContractError("宿占输出与钟时计算层不符") from exc


calculate_canping_analysis = service_ref(
    "fatebridge.services.numerology", "calculate_canping_analysis"
)


calculate_gua_lookup = service_ref("fatebridge.services.yijing", "calculate_gua_lookup")


calculate_heluo_analysis = service_ref(
    "fatebridge.services.numerology", "calculate_heluo_analysis"
)


calculate_meihua_unified = service_ref(
    "fatebridge.services.meihua", "calculate_meihua_unified"
)


calculate_otherbu_analysis = service_ref(
    "fatebridge.services.astrodice", "calculate_otherbu_analysis"
)


calculate_liuyao_analysis = service_ref(
    "fatebridge.services.yijing", "calculate_liuyao_analysis"
)


calculate_suzhan_analysis = service_ref(
    "fatebridge.services.sukuyo", "calculate_suzhan_analysis"
)


calculate_tongshefa_analysis = service_ref(
    "fatebridge.services.yijing", "calculate_tongshefa_analysis"
)


def _liuyao_needs_seed(request: BaseModel) -> bool:
    from fatebridge.core.liuyao.casting import needs_random_coin_cast

    return needs_random_coin_cast(request.model_dump())


_MEIHUA_SHARED_OMIT_VIEWS: dict[str, OmitView] = {
    "classical": OmitView(
        paths=(
            "base_hexagram.classical",
            "changed_hexagram.classical",
            "interpretation.classical_text_reference",
        ),
        purpose="查看本卦与变卦《周易》经文及实际动爻原文参照。",
    ),
    "line_oracles": OmitView(
        paths=(
            "interpretation.line_oracles",
            "interpretation.moving_line_oracle",
            "interpretation.traditional_stage_readings",
            "interpretation.casting_readings",
        ),
        purpose="查看各爻假想变卦、阶段体用说明与计数变体明细。",
    ),
}


def _validate_meihua_mode_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    mode = getattr(request, "mode", None)
    from pydantic import ValidationError

    if mode == "explicit":
        from fatebridge.core.contracts.meihua import MeihuaCastOutput

        model: type[BaseModel] = MeihuaCastOutput
    else:
        from fatebridge.core.contracts.divination import MeihuaTimeCastOutput

        model = MeihuaTimeCastOutput
    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(f"meihua (mode={mode}) 输出未通过契约校验") from exc


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="gua_lookup",
        bind=bind_kwargs(calculate_gua_lookup),
        request_model_loader=request_model_ref(_DIV_REQ, "GuaLookupRequest"),
        output_model_loader=request_model_ref(_DIV_OUT, "GuaLookupOutput"),
        summary=catalog_meta_fields("gua_lookup")[0],
        operation_label_zh=catalog_meta_fields("gua_lookup")[1],
        tradition="yijing",
        epistemic_class="reference_lookup",
        intent=("reference",),
        input_modes=("reference_lookup",),
        keywords=catalog_meta_fields("gua_lookup")[2],
        rest_path="/api/divination/gua",
    ),
    ToolSpec(
        name="meihua",
        bind=bind_kwargs(calculate_meihua_unified),
        request_model_loader=request_model_ref(_DIV_REQ, "MeihuaUnifiedRequest"),
        output_model_loader=request_model_ref(_DIV_OUT, "MeihuaUnifiedOutput"),
        output_validators=(_validate_meihua_mode_output,),
        required_output_fields=("base_hexagram", "changed_hexagram"),
        summary=catalog_meta_fields("meihua")[0],
        operation_label_zh=catalog_meta_fields("meihua")[1],
        tradition="yijing",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("event_clock", "explicit_casting"),
        keywords=catalog_meta_fields("meihua")[2],
        rest_path="/api/divination/meihua",
        batch_policy=BatchInputPolicy(true_solar_time_scope="analysis"),
        omit_views=catalog_omit_views("meihua"),
    ),
    ToolSpec(
        name="four_gua_combination",
        bind=bind_kwargs(calculate_tongshefa_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "TongSheFaRequest"),
        output_model_loader=request_model_ref(_DIV_OUT, "CombineFourGuaOutput"),
        summary=(catalog_meta_fields("four_gua_combination")[0]),
        operation_label_zh=catalog_meta_fields("four_gua_combination")[1],
        tradition="yijing",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("explicit_casting",),
        keywords=catalog_meta_fields("four_gua_combination")[2],
        rest_path="/api/divination/four-gua-combination",
    ),
    ToolSpec(
        name="liuyao",
        bind=bind_kwargs(calculate_liuyao_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "LiuyaoRequest"),
        output_model_loader=request_model_ref(_DIV_OUT, "LiuyaoOutput"),
        summary=catalog_meta_fields("liuyao")[0],
        operation_label_zh=catalog_meta_fields("liuyao")[1],
        tradition="yijing",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("event_clock", "explicit_casting"),
        keywords=catalog_meta_fields("liuyao")[2],
        cpu_bound=True,
        rest_path="/api/divination/liuyao",
        omit_views=catalog_omit_views("liuyao"),
        random_seed_policy=RandomSeedPolicy(
            field="seed", needs_seed=_liuyao_needs_seed
        ),
    ),
    ToolSpec(
        name="canping",
        bind=bind_kwargs(calculate_canping_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "CanpingRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.canping", "CanpingOutput"
        ),
        summary=catalog_meta_fields("canping")[0],
        operation_label_zh=catalog_meta_fields("canping")[1],
        tradition="yijing",
        epistemic_class="symbolic_calendrical",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("canping")[2],
        cpu_bound=True,
        rest_path="/api/divination/canping",
        omit_views=catalog_omit_views(
            "canping",
            unomit_when={"periods": has_time_window, "annual_series": has_time_window},
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="heluo",
        bind=bind_kwargs(calculate_heluo_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "HeluoRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.heluo", "HeluoOutput"
        ),
        summary=catalog_meta_fields("heluo")[0],
        operation_label_zh=catalog_meta_fields("heluo")[1],
        tradition="yijing",
        epistemic_class="symbolic_calendrical",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        keywords=catalog_meta_fields("heluo")[2],
        cpu_bound=True,
        rest_path="/api/divination/heluo",
        omit_views=catalog_omit_views(
            "heluo",
            unomit_when={
                "periods": has_time_window,
                "annual_timeline": has_time_window,
            },
        ),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="suzhan",
        bind=bind_kwargs(calculate_suzhan_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "SuZhanRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.sukuyo", "SuzhanOutput"
        ),
        summary=catalog_meta_fields("suzhan")[0],
        operation_label_zh=catalog_meta_fields("suzhan")[1],
        tradition="sukuyo",
        epistemic_class="symbolic_divination",
        intent=("natal", "event_divination"),
        input_modes=("birth_date_only", "event_clock"),
        keywords=catalog_meta_fields("suzhan")[2],
        cpu_bound=True,
        rest_path="/api/divination/suzhan",
        omit_views=catalog_omit_views("suzhan"),
        output_validators=(_validate_suzhan_clock,),
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
    ToolSpec(
        name="astrology_dice",
        bind=bind_kwargs(calculate_otherbu_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "OtherBuRequest"),
        output_model_loader=request_model_ref(
            "fatebridge.core.contracts.astrodice", "InterpretAstrologyDiceOutput"
        ),
        summary=catalog_meta_fields("astrology_dice")[0],
        operation_label_zh=catalog_meta_fields("astrology_dice")[1],
        tradition="western",
        epistemic_class="symbolic_divination",
        intent=("event_divination",),
        input_modes=("explicit_casting",),
        keywords=catalog_meta_fields("astrology_dice")[2],
        rest_path="/api/divination/astrology-dice",
        omit_views=catalog_omit_views("astrology_dice"),
    ),
]
