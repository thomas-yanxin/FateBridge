"""Western lifespan tool declarations and domain binding helpers."""

from __future__ import annotations

from fatebridge.application.bindings import (
    ServiceRef,
    bind_kwargs,
    request_model_ref,
    service_ref,
)
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    InputMode,
    Intent,
    OmitView,
    ToolSpec,
    has_time_window,
)

_REQ_MODULE = "fatebridge.core.requests.western_lifespan"
_OUT_MODULE = "fatebridge.core.contracts.western_lifespan"


calculate_age_point = service_ref(
    "fatebridge.services.western_lifespan", "calculate_age_point"
)


calculate_balbillus = service_ref(
    "fatebridge.services.western_lifespan", "calculate_balbillus"
)


calculate_distributions = service_ref(
    "fatebridge.services.western_lifespan", "calculate_distributions"
)


calculate_harmonic_chart = service_ref(
    "fatebridge.services.western_lifespan", "calculate_harmonic_chart"
)


calculate_jaynesprog = service_ref(
    "fatebridge.services.western_lifespan", "calculate_jaynesprog"
)


calculate_keypoints = service_ref(
    "fatebridge.services.western_lifespan", "calculate_keypoints"
)


calculate_lunation_phase = service_ref(
    "fatebridge.services.western_lifespan", "calculate_lunation_phase"
)


calculate_persian_directed = service_ref(
    "fatebridge.services.western_lifespan", "calculate_persian_directed"
)


calculate_planetary_ages = service_ref(
    "fatebridge.services.western_lifespan", "calculate_planetary_ages"
)


calculate_planetary_arc = service_ref(
    "fatebridge.services.western_lifespan", "calculate_planetary_arc"
)


calculate_triplicity_rulers = service_ref(
    "fatebridge.services.western_lifespan", "calculate_triplicity_rulers"
)


calculate_vedicprog = service_ref(
    "fatebridge.services.western_lifespan", "calculate_vedicprog"
)


calculate_yearsystem129 = service_ref(
    "fatebridge.services.western_lifespan", "calculate_yearsystem129"
)


_NATAL_REFERENCE_VIEW = OmitView(
    paths=("natal_reference",),
    purpose="查看本命参照盘与四轴/行星坐标。",
)


def _natal_omit_views(extra: dict[str, OmitView] | None = None) -> dict[str, OmitView]:
    views: dict[str, OmitView] = {"natal_reference": _NATAL_REFERENCE_VIEW}
    if extra:
        views.update(extra)
    return views


def _western_lifespan_spec(
    name: str,
    service: ServiceRef,
    model_name: str,
    output_model_name: str,
    label: str,
    *,
    required_output_fields: tuple[str, ...],
    summary: str | None = None,
    rest_path: str | None = None,
    intent: tuple[Intent, ...] = ("timing",),
    input_modes: tuple[InputMode, ...] = ("birth_timed",),
    keywords: tuple[str, ...] = (),
    omit_views: dict[str, OmitView] | None = None,
) -> ToolSpec:
    """Register a single-natal-chart western lifespan technique tool."""
    return ToolSpec(
        name=name,
        bind=bind_kwargs(service),
        request_model_loader=request_model_ref(_REQ_MODULE, model_name),
        output_model_loader=request_model_ref(_OUT_MODULE, output_model_name),
        required_output_fields=required_output_fields,
        summary=summary or f"{label}：古典全生命周期技法（不需目标时刻）。",
        operation_label_zh=label,
        tradition="western",
        intent=intent,
        input_modes=input_modes,
        keywords=keywords,
        cpu_bound=True,
        rest_path=rest_path or "/api/astrology/timing/" + name.replace("_", "-"),
        omit_views=omit_views if omit_views is not None else _natal_omit_views(),
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    )


SPECS: list[ToolSpec] = [
    # --- Western lifespan techniques (single natal chart, whole-life) ------
    _western_lifespan_spec(
        "harmonic_chart",
        calculate_harmonic_chart,
        "AstroHarmonicRequest",
        "HarmonicChartOutput",
        "调波盘",
        required_output_fields=("harmonic", "positions", "resonant_conjunctions"),
        rest_path="/api/astrology/harmonic-chart",
        intent=("natal",),
        keywords=(
            "调波盘",
            "谐波盘",
            "同频合相",
            "星盘",
            "西占",
            "harmonic chart",
            "natal",
        ),
    ),
    _western_lifespan_spec(
        "planetary_ages",
        calculate_planetary_ages,
        "AstroPlanetaryAgesRequest",
        "PlanetaryAgesOutput",
        "行星年龄",
        required_output_fields=("system", "bands"),
        keywords=(
            "行星年龄",
            "托勒密七年龄段",
            "生命周期",
            "推运",
            "西占",
            "planetary ages",
            "lifespan",
            "timing",
        ),
    ),
    _western_lifespan_spec(
        "triplicity_ruler_periods",
        calculate_triplicity_rulers,
        "AstroTriplicityRulersRequest",
        "TriplicityRulerPeriodsOutput",
        "三分主星推运",
        required_output_fields=("system", "stages"),
        keywords=(
            "三分主星推运",
            "三分主星",
            "生命周期",
            "古典占星",
            "推运",
            "西占",
            "triplicity rulers",
            "lifespan",
            "timing",
        ),
    ),
    _western_lifespan_spec(
        "lunar_phase_progressions",
        calculate_lunation_phase,
        "AstroLunationPhaseRequest",
        "LunarPhaseProgressionsOutput",
        "月相推运",
        required_output_fields=("system", "natal_phase"),
        summary="月相推运：按出生后实际日月八相交点推演象征年龄阶段。",
        keywords=(
            "月相推运",
            "次限月相",
            "日月八相",
            "生命周期",
            "推运",
            "西占",
            "lunar phase progressions",
            "lunation",
            "timing",
        ),
        omit_views=_natal_omit_views(
            {
                "phase_ingresses": OmitView(
                    paths=("phase_ingresses",),
                    purpose="展开全生命周期或窗口期次限月相转换时间轴。",
                    unomit_when=has_time_window,
                ),
            }
        ),
    ),
    _western_lifespan_spec(
        "bounds_directions",
        calculate_distributions,
        "AstroDistributionsRequest",
        "BoundsDirectionsOutput",
        "界推运",
        required_output_fields=("system", "periods"),
        keywords=(
            "界推运",
            "埃及界",
            "上升界限",
            "生命周期",
            "古典占星",
            "推运",
            "西占",
            "bounds directions",
            "distributions",
            "timing",
        ),
    ),
    _western_lifespan_spec(
        "balbillus_periods",
        calculate_balbillus,
        "AstroBalbillusRequest",
        "BalbillusPeriodsOutput",
        "Balbillus 129年系统",
        required_output_fields=("system", "periods"),
        keywords=(
            "Balbillus",
            "129年系统",
            "主限",
            "生命周期",
            "希腊占星",
            "推运",
            "西占",
            "balbillus periods",
            "timing",
        ),
        omit_views=_natal_omit_views(
            {
                "subperiods": OmitView(
                    paths=("periods.*.subperiods",),
                    purpose="展开 Balbillus 主限下含子限的完整周期链。",
                    unomit_when=has_time_window,
                ),
            }
        ),
    ),
    _western_lifespan_spec(
        "numeric_aspect_periods",
        calculate_keypoints,
        "AstroKeypointsRequest",
        "NumericAspectPeriodsOutput",
        "数字相位推运",
        required_output_fields=("system", "positions"),
        keywords=(
            "数字相位推运",
            "行星年数",
            "生命周期",
            "推运",
            "西占",
            "numeric aspect periods",
            "timing",
        ),
        omit_views=_natal_omit_views(
            {
                "activations": OmitView(
                    paths=("activations",),
                    purpose="展开 120 年数字相位推运逐年激活明细。",
                    unomit_when=has_time_window,
                ),
            }
        ),
    ),
    _western_lifespan_spec(
        "planetary_periods_129_years",
        calculate_yearsystem129,
        "AstroYearSystem129Request",
        "PlanetaryPeriods129YearsOutput",
        "129年系统",
        required_output_fields=("system", "periods"),
        keywords=(
            "129年系统",
            "行星小年",
            "生命周期",
            "希腊占星",
            "推运",
            "西占",
            "planetary periods 129",
            "year system",
            "timing",
        ),
    ),
    _western_lifespan_spec(
        "planetary_arc_directions",
        calculate_planetary_arc,
        "AstroPlanetaryArcRequest",
        "PlanetaryArcDirectionsOutput",
        "行星弧方向",
        required_output_fields=("system", "arc_degrees"),
        keywords=(
            "行星弧方向",
            "行星弧",
            "次限弧",
            "生命周期",
            "推运",
            "西占",
            "planetary arc",
            "timing",
        ),
        omit_views=_natal_omit_views(
            {
                "positions": OmitView(
                    paths=("positions",),
                    purpose="查看行星弧推进后的全部点位黄经坐标。",
                ),
                "aspects": OmitView(
                    paths=("aspects",),
                    purpose="查看当前分析日期的行星弧对本命相位列表。",
                    omit_when=has_time_window,
                ),
            }
        ),
    ),
    _western_lifespan_spec(
        "persian_directions",
        calculate_persian_directed,
        "AstroPersianDirectedRequest",
        "PersianDirectionsOutput",
        "波斯向运",
        required_output_fields=("system", "rate_deg_per_year"),
        keywords=(
            "波斯向运",
            "七政向运",
            "生命周期",
            "古典占星",
            "推运",
            "西占",
            "persian directions",
            "timing",
        ),
        omit_views=_natal_omit_views(
            {
                "aspects": OmitView(
                    paths=("aspects",),
                    purpose="展开波斯向运应期命中时间表。",
                    unomit_when=has_time_window,
                ),
            }
        ),
    ),
    _western_lifespan_spec(
        "age_point",
        calculate_age_point,
        "AstroAgePointRequest",
        "AgePointOutput",
        "年龄推进点",
        required_output_fields=("system", "contacts"),
        keywords=(
            "年龄推进点",
            "Huber年龄点",
            "科赫宫",
            "生命周期",
            "推运",
            "西占",
            "age point",
            "huber",
            "timing",
        ),
        omit_views=_natal_omit_views(
            {
                "points": OmitView(
                    paths=("points",),
                    purpose="展开 Huber 年龄推进点逐年宫位与度数轨迹。",
                    unomit_when=has_time_window,
                ),
                "aspects": OmitView(
                    paths=("aspects",),
                    purpose="展开 Huber 年龄推进点全部七类相位（0/30/60/90/120/150/180°）命中列表。",
                    unomit_when=has_time_window,
                ),
            }
        ),
    ),
    _western_lifespan_spec(
        "sidereal_progressions",
        calculate_vedicprog,
        "AstroVedicProgRequest",
        "SiderealProgressionsOutput",
        "恒星推运",
        required_output_fields=("system", "zodiac"),
        keywords=(
            "恒星推运",
            "恒星黄道二次推运",
            "生命周期",
            "推运",
            "西占",
            "sidereal progressions",
            "timing",
        ),
        omit_views=_natal_omit_views(
            {
                "positions": OmitView(
                    paths=("positions",),
                    purpose="查看恒星二次推运各星体黄道坐标。",
                ),
                "aspects": OmitView(
                    paths=("aspects",),
                    purpose="查看当前分析日期的恒星推运对本命相位列表。",
                    omit_when=has_time_window,
                ),
            }
        ),
    ),
    _western_lifespan_spec(
        "declination_progressions",
        calculate_jaynesprog,
        "AstroJaynesProgRequest",
        "DeclinationProgressionsOutput",
        "赤纬推运",
        required_output_fields=("system", "orb_limit"),
        keywords=(
            "赤纬推运",
            "平行",
            "反平行",
            "二次推运",
            "生命周期",
            "推运",
            "西占",
            "declination progressions",
            "parallel",
            "timing",
        ),
        omit_views=_natal_omit_views(
            {
                "parallels": OmitView(
                    paths=("parallels",),
                    purpose="查看当前分析日期的赤纬平行与反平行列表。",
                    omit_when=has_time_window,
                ),
            }
        ),
    ),
]
