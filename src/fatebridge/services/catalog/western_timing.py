"""Western timing tool declarations and domain binding helpers."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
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
        summary="西占时运聚合分析：整合返照、行运、太阳弧、小限与法达等时运技法。",
        operation_label_zh="西占时运",
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=(
            "西占推运",
            "西占时运",
            "推运",
            "流年",
            "行运",
            "法达",
            "返照",
            "太阳返照",
            "月亮返照",
            "太阳弧",
            "小限",
            "主限",
            "黄道释放",
            "western timing",
            "timing",
        ),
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
        omit_views={
            "natal_reference": _NATAL_REFERENCE_VIEW,
            "solar_return_detail": OmitView(
                paths=(
                    "returns.solar_return.planets",
                    "returns.solar_return.houses",
                    "returns.solar_return.aspects",
                ),
                purpose="展开当年太阳返照全部行星、十二宫宫头与返照对本命相位。",
                unomit_when=_technique_requested("solar_return"),
            ),
            "lunar_return": OmitView(
                paths=("returns.lunar_return",),
                purpose="展开当月月亮返照盘与相位。",
                unomit_when=_technique_requested("lunar_return"),
            ),
            "given_year": OmitView(
                paths=("directions.given_year",),
                purpose="展开指定年盘（Chart for Year）。",
                unomit_when=_technique_requested("given_year"),
            ),
            "secondary_progression": OmitView(
                paths=("directions.secondary_progression",),
                purpose="展开次限推进盘与相位。",
                unomit_when=_technique_requested("secondary_progression"),
            ),
            "tertiary_progression": OmitView(
                paths=("directions.tertiary_progression",),
                purpose="展开三限推进盘与相位。",
                unomit_when=_technique_requested("tertiary_progression"),
            ),
            "solar_arc": OmitView(
                paths=("directions.solar_arc",),
                purpose="展开太阳弧推进盘与相位。",
                unomit_when=_technique_requested("solar_arc"),
            ),
            "primary_directions": OmitView(
                paths=(
                    "directions.primary_directions",
                    "directions.primary_direction_chart",
                ),
                purpose="展开主限法与主限法盘。",
                unomit_when=_technique_requested(
                    "primary_directions", "primary_direction_chart"
                ),
            ),
            "zodiacal_releasing": OmitView(
                paths=("time_lords.zodiacal_releasing",),
                purpose="展开黄道释放主星周期。",
                unomit_when=_technique_requested("zodiacal_releasing"),
            ),
            "decennials": OmitView(
                paths=("time_lords.decennials",),
                purpose="展开十年星限主星与子限。",
                unomit_when=_technique_requested("decennials"),
            ),
            "firdaria_timeline": OmitView(
                paths=("time_lords.firdaria.timeline",),
                purpose="法达全周期完整时间线",
                unomit_when=has_time_window,
            ),
            "transit_reference": OmitView(
                paths=(
                    "transits.current_transit.transit_reference",
                    "transits.current_transit.location",
                ),
                purpose="展开当前行运星体参考坐标与地点。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="western_return",
        bind=bind_kwargs(calculate_western_return),
        request_model_loader=request_model_ref(_REQ_MODULE, "WesternReturnRequest"),
        output_model_loader=request_model_ref(_OUT_MODULE, "WesternReturnOutput"),
        summary="西占返照/回归统一入口：return_type='solar'（太阳返照）、'lunar'（月亮返照）或 'planetary'（土星/木星/月交点多重回归）。",
        operation_label_zh="西占返照",
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=(
            "太阳返照",
            "月亮返照",
            "多重回归",
            "行星返照",
            "土星回归",
            "木星回归",
            "交点回归",
            "日返",
            "月返",
            "西占",
            "推运",
            "流年",
            "solar return",
            "solar_return",
            "lunar return",
            "lunar_return",
            "planetary returns",
            "planetary_return",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/timing/return",
        omit_views={"natal_reference": _NATAL_REFERENCE_VIEW},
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
        summary="西占太阳弧推进、日换年次限盘、日换月三限盘与指定年盘（分析日盘及年、月小限）。",
        operation_label_zh="西占推进法",
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=(
            "太阳弧",
            "指定年盘",
            "次限",
            "三限",
            "三限盘",
            "年盘",
            "西占",
            "推运",
            "流年",
            "solar arc",
            "secondary progression",
            "tertiary progression",
            "chart for year",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/timing/progression",
        omit_views={"natal_reference": _NATAL_REFERENCE_VIEW},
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
        summary="古典/希腊主星分期统一入口：profection（年小限）、zodiacal_releasing（黄道释放）、firdaria（法达星限）或 decennials（十年星限）。",
        operation_label_zh="希腊分期",
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=(
            "小限",
            "年小限",
            "黄道释放",
            "法达",
            "法达星限",
            "十年星限",
            "福点",
            "精神点",
            "古典占星",
            "希腊占星",
            "西占",
            "推运",
            "profection",
            "profections",
            "zodiacal releasing",
            "zodiacal_releasing",
            "firdaria",
            "decennials",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/timing/hellenistic",
        omit_views={
            "timeline": OmitView(
                paths=("timeline",),
                purpose="展开法达或十年星限完整时间线。",
                unomit_when=has_time_window,
            ),
            "sublevels": OmitView(
                paths=(
                    "current_level_1.sublevel",
                    "current_level_2.sublevel",
                    "current_level_3.sublevel",
                ),
                purpose="展开十年星限当前层级子运。",
            ),
            "level_1_timeline": OmitView(
                paths=("*.level_1_timeline",),
                purpose="展开黄道释放 L1 大运时间线。",
                unomit_when=has_time_window,
            ),
            "level_2_timeline": OmitView(
                paths=("*.level_2_timeline",),
                purpose="展开黄道释放 L2 次运时间线。",
                unomit_when=lambda req: has_time_window(req)
                and _zr_effective_max_level(req) >= 2,
            ),
            "level_3_timeline": OmitView(
                paths=("*.level_3_timeline",),
                purpose="展开黄道释放 L3 子运时间线。",
                unomit_when=lambda req: has_time_window(req)
                and _zr_effective_max_level(req) >= 3,
            ),
            "level_4_timeline": OmitView(
                paths=("*.level_4_timeline",),
                purpose="展开黄道释放 L4 细运时间线。",
                unomit_when=lambda req: has_time_window(req)
                and _zr_effective_max_level(req) >= 4,
            ),
            "peak_signs": OmitView(
                paths=("*.peak_signs",),
                purpose="展开福点角宫高峰星座。",
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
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
        summary="西占主限统一入口：mode='table'（主限事件表与前后窗口）或 mode='chart'（主限推进法盘与界主星/希腊签）。",
        operation_label_zh="西占主限",
        tradition="western",
        epistemic_class="symbolic_astronomical",
        intent=("timing",),
        input_modes=("birth_timed",),
        keywords=(
            "主限",
            "主限法",
            "主限法盘",
            "赤道主限",
            "界主星",
            "希腊签",
            "古典占星",
            "西占",
            "推运",
            "primary directions",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/timing/primary-directions",
        omit_views={
            "timeline": OmitView(
                paths=("timeline",),
                purpose="展开主限法完整时间线。",
                unomit_when=has_time_window,
            ),
            "windows": OmitView(
                paths=(
                    "past_window",
                    "future_window",
                ),
                purpose="展开主限前后窗口事件。",
            ),
            "bounds_overlay": OmitView(
                paths=(
                    "bounds_overlay",
                    "sign_changes",
                    "directed_lots",
                ),
                purpose="展开主限推进界主星、换座与推进希腊签。",
            ),
            "coordinates": OmitView(
                paths=(
                    "coordinate_hits",
                    "coordinate_diagnostics",
                    "coordinate_points",
                    "coordinate_lots",
                    "current_coordinate_points",
                    "current_coordinate_lots",
                    "natal_coordinate_points",
                    "natal_coordinate_lots",
                    "directed_coordinate_points",
                    "directed_coordinate_lots",
                ),
                purpose="展开主限球面坐标与命中明细。",
            ),
            "significators": OmitView(
                paths=(
                    "promissors",
                    "significators",
                ),
                purpose="展开主限征象星与承诺星清单。",
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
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
        summary=(
            "西占全生命周期推运技法（统一参数化入口）：支持行星年龄、三分主星、次限月相、"
            "界推运、Balbillus、数字相位、129年系统、行星弧、波斯向运、Huber年龄点、"
            "恒星二次推运与赤纬平行推运。"
        ),
        operation_label_zh="西占生命周期技法",
        tradition="western",
        epistemic_class="symbolic_astronomical",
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
