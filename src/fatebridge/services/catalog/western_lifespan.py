"""Western lifespan tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import (
    bind_kwargs,
    request_model_ref,
    service_ref,
)
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    OutputContractError,
    ServiceResult,
    ToolSpec,
    has_time_window,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_REQ_MODULE = "fatebridge.core.requests.western_lifespan"
_OUT_MODULE = "fatebridge.core.contracts.western_lifespan"


calculate_harmonic_chart = service_ref(
    "fatebridge.services.western_lifespan", "calculate_harmonic_chart"
)
calculate_western_lifespan_technique = service_ref(
    "fatebridge.services.western_lifespan", "calculate_western_lifespan_technique"
)


_NATAL_REFERENCE_VIEW = OmitView(
    paths=("natal_reference",),
    purpose="查看本命参照盘与四轴/行星坐标。",
)


def _lifespan_aspects_omitted(request: BaseModel) -> bool:
    technique = getattr(request, "technique", None)
    if technique in {"planetary_arc_directions", "sidereal_progressions"}:
        return has_time_window(request)
    if technique in {"persian_directions", "age_point"}:
        return not has_time_window(request)
    return False


def _validate_lifespan_technique_output(
    _spec: ToolSpec,
    result: ServiceResult,
    request: BaseModel | None,
    _validated: BaseModel | None,
) -> None:
    if request is None:
        return
    technique = getattr(request, "technique", None)
    if not isinstance(technique, str):
        return
    from pydantic import ValidationError

    from fatebridge.core.contracts.western_lifespan import (
        WESTERN_LIFESPAN_TECHNIQUE_OUTPUT_MODELS,
    )

    model = WESTERN_LIFESPAN_TECHNIQUE_OUTPUT_MODELS.get(technique)
    if model is None:
        return
    try:
        model.model_validate(result, context={"full_result": True})
    except ValidationError as exc:
        raise OutputContractError(
            f"western_lifespan_technique ({technique}) 输出未通过契约校验"
        ) from exc


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="harmonic_chart",
        bind=bind_kwargs(calculate_harmonic_chart),
        request_model_loader=request_model_ref(_REQ_MODULE, "AstroHarmonicRequest"),
        output_model_loader=request_model_ref(_OUT_MODULE, "HarmonicChartOutput"),
        summary="调波盘：古典调波盘（本命黄经 × 调波数）与同频合相。",
        operation_label_zh="调波盘",
        tradition="western",
        intent=("natal",),
        input_modes=("birth_timed",),
        keywords=(
            "调波盘",
            "谐波盘",
            "同频合相",
            "星盘",
            "西占",
            "harmonic chart",
            "natal",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/harmonic-chart",
        omit_views={"natal_reference": _NATAL_REFERENCE_VIEW},
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="western_lifespan_technique",
        bind=bind_kwargs(calculate_western_lifespan_technique),
        request_model_loader=request_model_ref(
            _REQ_MODULE, "WesternLifespanTechniqueRequest"
        ),
        output_model_loader=request_model_ref(
            _OUT_MODULE, "WesternLifespanTechniqueOutput"
        ),
        summary=(
            "西占全生命周期推运技法（统一参数化入口）：支持行星年龄、三分主星、次限月相、"
            "界推运、Balbillus、数字相位、129年系统、行星弧、波斯向运、Huber年龄点、"
            "恒星二次推运与赤纬平行推运。"
        ),
        operation_label_zh="西占生命周期技法",
        tradition="western",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=(
            "生命周期",
            "古典占星",
            "推运",
            "西占",
            "行星年龄",
            "三分主星",
            "月相推运",
            "界推运",
            "Balbillus",
            "129年系统",
            "数字相位推运",
            "行星弧",
            "波斯向运",
            "年龄推进点",
            "Huber",
            "恒星推运",
            "赤纬推运",
            "western lifespan",
            "planetary ages",
            "triplicity rulers",
            "lunar phase progressions",
            "bounds directions",
            "balbillus periods",
            "numeric aspect periods",
            "planetary periods 129",
            "planetary arc",
            "persian directions",
            "age point",
            "sidereal progressions",
            "declination progressions",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/timing/lifespan-technique",
        output_validators=(_validate_lifespan_technique_output,),
        omit_views={
            "natal_reference": _NATAL_REFERENCE_VIEW,
            "phase_ingresses": OmitView(
                paths=("phase_ingresses",),
                purpose="展开 lunar_phase_progressions 全生命周期或窗口期次限月相转换时间轴。",
                unomit_when=has_time_window,
            ),
            "subperiods": OmitView(
                paths=("periods.*.subperiods",),
                purpose="展开 balbillus_periods 主限下含子限的完整周期链。",
                unomit_when=has_time_window,
            ),
            "activations": OmitView(
                paths=("activations",),
                purpose="展开 numeric_aspect_periods 120 年数字相位推运逐年激活明细。",
                unomit_when=has_time_window,
            ),
            "positions": OmitView(
                paths=("positions",),
                purpose="查看 planetary_arc_directions / sidereal_progressions 推进后的全部点位黄经坐标。",
            ),
            "points": OmitView(
                paths=("points",),
                purpose="展开 age_point 年龄推进点逐年宫位与度数轨迹。",
                unomit_when=has_time_window,
            ),
            "aspects": OmitView(
                paths=("aspects",),
                purpose="查看或展开推运对本命相位列表。",
                omit_when=_lifespan_aspects_omitted,
            ),
            "parallels": OmitView(
                paths=("parallels",),
                purpose="查看 declination_progressions 当前分析日期的赤纬平行与反平行列表。",
                omit_when=has_time_window,
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
]
