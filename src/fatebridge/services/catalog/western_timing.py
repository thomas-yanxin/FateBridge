"""Western timing tool declarations and domain binding helpers."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    InputMode,
    OmitView,
    ToolSpec,
    has_time_window,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_REQ_MODULE = "fatebridge.core.requests.western_timing"
_OUT_MODULE = "fatebridge.core.contracts.western_timing"

calculate_western_timing_analysis = service_ref(
    "fatebridge.services.western_timing", "calculate_western_timing_analysis"
)


calculate_timing_tool = service_ref(
    "fatebridge.services.western_timing", "calculate_timing_tool"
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


_NATAL_REFERENCE_VIEW = OmitView(
    paths=("natal_reference",),
    purpose="对照本命参照盘与四轴/行星坐标。",
)


def _western_module_spec(
    name: str,
    label: str,
    output_model_name: str,
    *,
    required_output_fields: tuple[str, ...],
    request_model_name: str = "WesternTimingBaseRequest",
    input_modes: tuple[InputMode, ...] = ("birth_timed",),
    keywords: tuple[str, ...] = (),
    omit_views: dict[str, OmitView] | None = None,
) -> ToolSpec:
    return ToolSpec(
        name=name,
        bind=bind_kwargs(calculate_timing_tool, fixed={"tool_name": name}),
        request_model_loader=request_model_ref(_REQ_MODULE, request_model_name),
        output_model_loader=request_model_ref(_OUT_MODULE, output_model_name),
        required_output_fields=required_output_fields,
        summary=f"{label}：单项西占行运。",
        operation_label_zh=label,
        tradition="western",
        intent=("timing",),
        input_modes=input_modes,
        keywords=keywords,
        cpu_bound=True,
        rest_path="/api/astrology/timing/" + name.replace("_", "-"),
        omit_views=omit_views or {},
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    )


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="western_timing",
        bind=bind_kwargs(calculate_western_timing_analysis),
        request_model_loader=request_model_ref(_REQ_MODULE, "WesternTimingRequest"),
        output_model_loader=request_model_ref(_OUT_MODULE, "WesternTimingOutput"),
        required_output_fields=("analysis_context", "natal_reference"),
        summary="西占时运聚合分析：整合返照、行运、太阳弧、小限与法达等时运技法。",
        operation_label_zh="西占时运",
        tradition="western",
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
            "事业",
            "运势",
            "感情",
            "财运",
            "western timing",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/timing",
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
            "career": OmitView(
                paths=(
                    "directions.solar_arc",
                    "directions.primary_directions",
                    "directions.given_year",
                ),
                purpose="展开事业/重大节点核对常用的太阳弧、主限与指定年盘。",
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
    _western_module_spec(
        "solar_return",
        "西占太阳返照",
        "SolarReturnOutput",
        required_output_fields=("analysis_context", "solver"),
        request_model_name="WesternReturnTimingRequest",
        keywords=(
            "太阳返照",
            "日返",
            "年返",
            "太阳返",
            "年返照",
            "西占",
            "推运",
            "流年",
            "solar return",
            "timing",
        ),
        omit_views={"natal_reference": _NATAL_REFERENCE_VIEW},
    ),
    _western_module_spec(
        "lunar_return",
        "西占月亮返照",
        "LunarReturnOutput",
        required_output_fields=("analysis_context", "solver"),
        request_model_name="WesternReturnTimingRequest",
        keywords=(
            "月亮返照",
            "月返",
            "西占",
            "推运",
            "月度周期",
            "lunar return",
            "timing",
        ),
        omit_views={"natal_reference": _NATAL_REFERENCE_VIEW},
    ),
    _western_module_spec(
        "transit_chart",
        "西占行运盘",
        "TransitChartOutput",
        required_output_fields=("analysis_context",),
        request_model_name="WesternTransitRequest",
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
    _western_module_spec(
        "solar_arc",
        "西占太阳弧",
        "SolarArcOutput",
        required_output_fields=("arc_degrees",),
        request_model_name="WesternAspectTimingRequest",
        keywords=(
            "太阳弧",
            "太阳弧推进",
            "西占",
            "推运",
            "solar arc",
            "timing",
        ),
        omit_views={"natal_reference": _NATAL_REFERENCE_VIEW},
    ),
    _western_module_spec(
        "chart_for_year",
        "西占指定年盘",
        "ChartForYearOutput",
        required_output_fields=("annual_profection",),
        request_model_name="WesternAspectTimingRequest",
        keywords=(
            "指定年盘",
            "年盘",
            "西占",
            "推运",
            "流年",
            "chart for year",
            "timing",
        ),
        omit_views={"natal_reference": _NATAL_REFERENCE_VIEW},
    ),
    _western_module_spec(
        "profection",
        "西占年小限",
        "ProfectionOutput",
        required_output_fields=("activated_house",),
        keywords=(
            "小限",
            "年小限",
            "年主星",
            "希腊占星",
            "西占",
            "推运",
            "profection",
            "annual profection",
            "timing",
        ),
        omit_views={"natal_reference": _NATAL_REFERENCE_VIEW},
    ),
    _western_module_spec(
        "primary_directions",
        "西占主限",
        "PrimaryDirectionsOutput",
        required_output_fields=("current_arc_degrees", "current_window"),
        request_model_name="WesternPrimaryDirectionsRequest",
        keywords=(
            "主限",
            "主限法",
            "赤道主限",
            "古典占星",
            "西占",
            "推运",
            "primary directions",
            "timing",
        ),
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
            "coordinates": OmitView(
                paths=(
                    "coordinate_diagnostics",
                    "coordinate_points",
                    "coordinate_lots",
                    "current_coordinate_points",
                    "current_coordinate_lots",
                ),
                purpose="展开主限球面赤道坐标明细。",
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
    ),
    _western_module_spec(
        "primary_directions_chart",
        "西占主限法盘",
        "PrimaryDirectionsChartOutput",
        required_output_fields=("current_arc_degrees", "directed_points"),
        request_model_name="WesternPrimaryDirectionsChartRequest",
        keywords=(
            "主限法盘",
            "主限",
            "界主星",
            "希腊签",
            "西占",
            "推运",
            "primary directions chart",
            "timing",
        ),
        omit_views={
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
                    "natal_coordinate_points",
                    "natal_coordinate_lots",
                    "directed_coordinate_points",
                    "directed_coordinate_lots",
                ),
                purpose="展开主限法盘球面坐标与命中明细。",
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
    ),
    _western_module_spec(
        "zodiacal_releasing",
        "西占黄道释放",
        "ZodiacalReleasingOutput",
        required_output_fields=("analysis_context",),
        request_model_name="WesternZodiacalReleasingRequest",
        keywords=(
            "黄道释放",
            "福点",
            "精神点",
            "爱神点",
            "希腊占星",
            "西占",
            "推运",
            "zodiacal releasing",
            "timing",
        ),
        omit_views={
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
    ),
    _western_module_spec(
        "firdaria",
        "西占法达星限",
        "FirdariaOutput",
        required_output_fields=("sect", "current_major"),
        request_model_name="WesternFirdariaRequest",
        keywords=(
            "法达",
            "法达星限",
            "大运",
            "小运",
            "古典占星",
            "西占",
            "推运",
            "firdaria",
            "timing",
        ),
        omit_views={
            "timeline": OmitView(
                paths=("timeline",),
                purpose="展开法达星限完整大运与子运时间线。",
                unomit_when=has_time_window,
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
    ),
    _western_module_spec(
        "decennials",
        "西占十年星限",
        "DecennialsOutput",
        required_output_fields=("resolved_start_planet", "current_level_1"),
        request_model_name="WesternDecennialsRequest",
        keywords=(
            "十年星限",
            "希腊占星",
            "西占",
            "推运",
            "分期",
            "decennials",
            "timing",
        ),
        omit_views={
            "timeline": OmitView(
                paths=("timeline",),
                purpose="展开十年星限 L1 时间线。",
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
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
    ),
]
