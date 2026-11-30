"""Western lifespan tool declarations and domain binding helpers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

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
    ServiceResult,
    SummaryBuilder,
    ToolSpec,
    ToolTier,
    has_time_window,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_REQ_MODULE = "fatebridge.core.requests.western_lifespan"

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


def _window_label(payload: Mapping[str, object]) -> str | None:
    ws = payload.get("window_start")
    we = payload.get("window_end")
    if ws is None and we is None:
        return None
    return f"{ws or '..'}..{we or '..'}"


_NATAL_REFERENCE_VIEW = OmitView(
    paths=("natal_reference",),
    purpose="查看本命参照盘与四轴/行星坐标。",
)


def _natal_omit_views(extra: dict[str, OmitView] | None = None) -> dict[str, OmitView]:
    views: dict[str, OmitView] = {"natal_reference": _NATAL_REFERENCE_VIEW}
    if extra:
        views.update(extra)
    return views


def _build_harmonic_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("harmonic_chart")
    if not isinstance(payload, Mapping):
        return "调波盘。"
    harmonic = payload.get("harmonic")
    orb = payload.get("orb")
    conjs = payload.get("resonant_conjunctions")
    h_text = f"{harmonic} " if isinstance(harmonic, int) else ""
    if isinstance(conjs, list):
        orb_text = f"（容许度 {orb}°）" if orb is not None else ""
        return f"{h_text}调波盘：检出 {len(conjs)} 组同频合相{orb_text}。"
    return f"{h_text}调波盘。"


def _build_planetary_ages_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("planetary_ages")
    if not isinstance(payload, Mapping):
        return "托勒密七年龄段。"
    status = payload.get("status")
    age = payload.get("current_age_years")
    if status == "reference_date_unspecified":
        return "托勒密七年龄段：未指定参照日期，仅列出全生命周期分段。"
    if status == "pre_birth":
        return (
            f"托勒密七年龄段：参照日期早于出生时刻（年龄 {age} 岁），"
            "尚未进入出生后行星年龄分段。"
        )
    active = payload.get("active_planet_label")
    if age is not None and active:
        return f"托勒密七年龄段：约 {age} 岁，当前由{active}主管。"
    return "托勒密七年龄段。"


def _build_triplicity_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("triplicity_ruler_periods")
    if not isinstance(payload, Mapping):
        return "三分主星推运。"
    sect_lbl = payload.get("sect_label") or ""
    light_lbl = payload.get("sect_light_label") or ""
    elem_lbl = payload.get("element_label") or ""
    stages = payload.get("stages")
    if isinstance(stages, list) and stages:
        rulers = "、".join(
            (s.get("ruler_label") or "未定") if isinstance(s, Mapping) else "未定"
            for s in stages
        )
        return f"{sect_lbl}以{light_lbl}为区间光体，{elem_lbl}三分主星依次为 {rulers}。"
    return f"{sect_lbl}三分主星推运。".strip()


def _build_lunation_phase_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("lunar_phase_progressions")
    if not isinstance(payload, Mapping):
        return "次限月相推运。"
    natal_phase = payload.get("natal_phase_label")
    elong = payload.get("natal_elongation_degree")
    head = (
        f"次限月相推运：本命{natal_phase}（日月相位差 {elong}°）"
        if natal_phase is not None and elong is not None
        else "次限月相推运"
    )
    ingresses = payload.get("phase_ingresses")
    if not isinstance(ingresses, list):
        return f"{head}。"
    win = _window_label(payload)
    if win is not None:
        return f"{head}，窗口（{win}）内共 {len(ingresses)} 次相位转换。"
    max_age = payload.get("max_age_years")
    if max_age is not None:
        return f"{head}，{max_age} 岁内共 {len(ingresses)} 次相位转换。"
    return f"{head}，共 {len(ingresses)} 次相位转换。"


def _build_bounds_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("bounds_directions")
    if not isinstance(payload, Mapping):
        return "界推运。"
    time_key = payload.get("time_key") or ""
    tk_clause = f"（{time_key} 时间钥匙）" if time_key else ""
    if payload.get("status") == "underdetermined_ascendant":
        return f"界推运{tk_clause}：本命上升未解析，无法推算上升历经埃及界限分配。"
    periods = payload.get("periods")
    if not isinstance(periods, list):
        return f"界推运{tk_clause}。"
    win = _window_label(payload)
    if win is not None:
        return f"界推运{tk_clause}：窗口（{win}）内上升历经 {len(periods)} 段界限分配。"
    max_age = payload.get("max_age_years")
    if max_age is not None:
        return f"界推运{tk_clause}：{max_age} 岁内上升历经 {len(periods)} 段界限分配。"
    return f"界推运{tk_clause}：上升历经 {len(periods)} 段界限分配。"


def _build_balbillus_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("balbillus")
    if not isinstance(payload, Mapping):
        return "Balbillus 129 年系统。"
    mode_lbl = payload.get("mode_label") or ""
    start_lbl = payload.get("start_planet_label") or ""
    head = f"Balbillus 129 年系统（{mode_lbl}）" if mode_lbl else "Balbillus 129 年系统"
    periods = payload.get("periods")
    if not isinstance(periods, list):
        return f"{head}。"
    win = _window_label(payload)
    if win is not None:
        return f"{head}：自{start_lbl}起，窗口（{win}）内共 {len(periods)} 段主限。"
    max_age = payload.get("max_age_years")
    return f"{head}：自{start_lbl}起，{max_age} 岁内共 {len(periods)} 段主限。"


def _build_keypoints_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("numeric_aspect_periods")
    if not isinstance(payload, Mapping):
        return "数字相位推运。"
    mode_lbl = payload.get("release_mode_label") or ""
    head = f"数字相位推运（释放点={mode_lbl}）" if mode_lbl else "数字相位推运"
    if payload.get("status") == "underdetermined_ascendant":
        return f"{head}：本命上升未解析，无法激活命（上升起）节点。"
    activations = payload.get("activations")
    if isinstance(activations, list):
        win = _window_label(payload)
        if win is not None:
            return f"{head}：窗口（{win}）内共 {len(activations)} 个激活年。"
        return f"{head}：共 {len(activations)} 个激活年。"
    positions = payload.get("positions")
    if isinstance(positions, list):
        return f"{head}：已核算 {len(positions)} 颗古典行星位置数与周期数。"
    return f"{head}。"


def _build_yearsystem129_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("planetary_periods_129_years")
    if not isinstance(payload, Mapping):
        return "129 年系统。"
    start_lbl = payload.get("start_planet_label") or ""
    seq_lbl = payload.get("sequence_model_label") or ""
    periods = payload.get("periods")
    if not isinstance(periods, list):
        return "129 年系统。"
    win = _window_label(payload)
    if win is not None:
        return f"129 年系统：自{start_lbl}起，窗口（{win}）内共 {len(periods)} 段小年轮值。"
    max_age = payload.get("max_age_years")
    return (
        f"129 年系统：自{start_lbl}起，{max_age} 岁内共 {len(periods)} 段小年轮值"
        f"（{seq_lbl}）。"
    )


def _build_planetary_arc_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("planetary_arc")
    if not isinstance(payload, Mapping):
        return "行星弧方向。"
    src_lbl = payload.get("arc_source_label") or ""
    arc_deg = payload.get("arc_degrees")
    ctx = delivered.get("analysis_context")
    age_years = ctx.get("age_years") if isinstance(ctx, Mapping) else None
    if arc_deg is None:
        return "行星弧方向。"
    age_text = (
        f"（约 {round(float(age_years), 1)} 岁）"
        if isinstance(age_years, (int, float))
        else ""
    )
    base = f"行星弧方向：以{src_lbl}次限弧 {arc_deg}° 推动全盘{age_text}"
    arc_events = payload.get("arc_events")
    if isinstance(arc_events, list):
        win = _window_label(payload) or ""
        return f"{base}，窗口（{win}）内检出 {len(arc_events)} 次精确弧角事件。"
    return f"{base}。"


def _build_persian_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("persian_directions")
    if not isinstance(payload, Mapping):
        return "波斯向运。"
    rate = payload.get("rate_deg_per_year", 1.0)
    max_age = payload.get("max_age_years")
    age_text = (
        f"0–{round(float(max_age))} 岁" if isinstance(max_age, (int, float)) else ""
    )
    hits = payload.get("hits")
    if not isinstance(hits, list):
        return f"波斯向运：7 政向运星每年 +{rate}° 推动（{age_text}）。"
    win = _window_label(payload)
    if win is not None:
        total = payload.get("hits_total_count")
        total_suffix = (
            f"（共 {total} 个）" if isinstance(total, int) and total > len(hits) else ""
        )
        return f"波斯向运：7 政向运星每年 +{rate}° 推动，窗口（{win}）内共 {len(hits)} 个应期{total_suffix}。"
    return f"波斯向运：7 政向运星每年 +{rate}° 推动，在 {age_text}内共 {len(hits)} 个应期。"


def _build_age_point_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("age_point")
    if not isinstance(payload, Mapping):
        return "年龄推进点。"
    max_age = payload.get("max_age_years")
    age_text = (
        f"0–{round(float(max_age))} 岁" if isinstance(max_age, (int, float)) else ""
    )
    contacts = payload.get("contacts")
    points = payload.get("points")
    win = _window_label(payload)
    if isinstance(points, list):
        contact_clause = (
            f"与 {len(contacts)} 次合本命" if isinstance(contacts, list) else ""
        )
        if win is not None:
            return f"年龄推进点（{win}）：窗口内覆盖 {len(points)} 个岁数节点{contact_clause}。"
        return f"年龄推进点：自上升点起沿 Koch 宫每宫 6 年推进，在 {age_text}内共 {len(points)} 个岁数节点{contact_clause}。"
    if isinstance(contacts, list):
        return f"年龄推进点：自上升点起沿 Koch 宫每宫 6 年推进，在 {age_text}内共 {len(contacts)} 次合本命。"
    return "年龄推进点：自上升点起沿 Koch 宫每宫 6 年推进。"


def _build_sidereal_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("sidereal_progressions")
    if not isinstance(payload, Mapping):
        return "恒星推运。"
    ctx = delivered.get("analysis_context")
    age_years = ctx.get("age_years") if isinstance(ctx, Mapping) else None
    age_text = (
        f"（约 {round(float(age_years), 1)} 岁）"
        if isinstance(age_years, (int, float))
        else ""
    )
    orb = payload.get("orb")
    hits = payload.get("hits")
    base = f"恒星推运：恒星黄道二次推运{age_text}"
    if isinstance(hits, list):
        base += f"，检出 {len(hits)} 个推运相位（容许度 {orb}°）"
    prog_events = payload.get("progression_events")
    if isinstance(prog_events, list):
        win = _window_label(payload) or ""
        base += f"，窗口（{win}）内共 {len(prog_events)} 次精确推运事件"
    return base + "。"


def _build_declination_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    payload = delivered.get("declination_progressions")
    if not isinstance(payload, Mapping):
        return "赤纬推运。"
    ctx = delivered.get("analysis_context")
    age_years = ctx.get("age_years") if isinstance(ctx, Mapping) else None
    age_text = (
        f"（约 {round(float(age_years), 1)} 岁）"
        if isinstance(age_years, (int, float))
        else ""
    )
    orb = payload.get("orb")
    parallels = payload.get("parallels")
    base = f"赤纬推运：二次推运{age_text}"
    if isinstance(parallels, list):
        base += f"后，检出 {len(parallels)} 组赤纬平行/反平行（容许度 {orb}°）"
    par_events = payload.get("parallel_events")
    if isinstance(par_events, list):
        win = _window_label(payload) or ""
        base += f"，窗口（{win}）内共 {len(par_events)} 次精确赤纬事件"
    return base + "。"


def _western_lifespan_spec(
    name: str,
    service: ServiceRef,
    model_name: str,
    label: str,
    *,
    required_output_fields: tuple[str, ...] | None = None,
    summary: str | None = None,
    rest_path: str | None = None,
    intent: tuple[Intent, ...] = ("timing",),
    input_modes: tuple[InputMode, ...] = ("birth_timed",),
    tier: ToolTier = "specialized",
    keywords: tuple[str, ...] = (),
    omit_views: dict[str, OmitView] | None = None,
    summary_builder: SummaryBuilder | None = None,
) -> ToolSpec:
    """Register a single-natal-chart western lifespan technique tool."""
    return ToolSpec(
        name=name,
        bind=bind_kwargs(service),
        request_model_loader=request_model_ref(_REQ_MODULE, model_name),
        required_output_fields=required_output_fields or (name,),
        summary=summary or f"{label}：古典全生命周期技法（不需目标时刻）。",
        operation_label_zh=label,
        family="western_lifespan",
        tradition="western",
        intent=intent,
        input_modes=input_modes,
        tier=tier,
        keywords=keywords,
        cpu_bound=True,
        rest_path=rest_path or "/api/astrology/timing/" + name.replace("_", "-"),
        omit_views=omit_views if omit_views is not None else _natal_omit_views(),
        summary_builder=summary_builder,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    )


SPECS: list[ToolSpec] = [
    # --- Western lifespan techniques (single natal chart, whole-life) ------
    _western_lifespan_spec(
        "harmonic_chart",
        calculate_harmonic_chart,
        "AstroHarmonicRequest",
        "调波盘",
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
        summary_builder=_build_harmonic_summary,
    ),
    _western_lifespan_spec(
        "planetary_ages",
        calculate_planetary_ages,
        "AstroPlanetaryAgesRequest",
        "行星年龄",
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
        summary_builder=_build_planetary_ages_summary,
    ),
    _western_lifespan_spec(
        "triplicity_ruler_periods",
        calculate_triplicity_rulers,
        "AstroTriplicityRulersRequest",
        "三分主星推运",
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
        summary_builder=_build_triplicity_summary,
    ),
    _western_lifespan_spec(
        "lunar_phase_progressions",
        calculate_lunation_phase,
        "AstroLunationPhaseRequest",
        "月相推运",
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
                    paths=("lunar_phase_progressions.phase_ingresses",),
                    purpose="展开全生命周期或窗口期次限月相转换时间轴。",
                    unomit_when=has_time_window,
                ),
                "ephemeris_source": OmitView(
                    paths=("lunar_phase_progressions.physical_ephemeris_source",),
                    purpose="查看次限月相求解的星历源与文件指纹。",
                ),
            }
        ),
        summary_builder=_build_lunation_phase_summary,
    ),
    _western_lifespan_spec(
        "bounds_directions",
        calculate_distributions,
        "AstroDistributionsRequest",
        "界推运",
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
        summary_builder=_build_bounds_summary,
    ),
    _western_lifespan_spec(
        "balbillus_periods",
        calculate_balbillus,
        "AstroBalbillusRequest",
        "Balbillus 129年系统",
        required_output_fields=("balbillus",),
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
                    paths=("balbillus.periods.*.subperiods",),
                    purpose="展开 Balbillus 主限下含子限的完整周期链。",
                    unomit_when=has_time_window,
                ),
                "reduction_model": OmitView(
                    paths=("balbillus.reduction_model",),
                    purpose="查看 Balbillus 旺距削减公式与文献校勘依据。",
                ),
            }
        ),
        summary_builder=_build_balbillus_summary,
    ),
    _western_lifespan_spec(
        "numeric_aspect_periods",
        calculate_keypoints,
        "AstroKeypointsRequest",
        "数字相位推运",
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
                    paths=("numeric_aspect_periods.activations",),
                    purpose="展开 120 年数字相位推运逐年激活明细。",
                    unomit_when=has_time_window,
                ),
            }
        ),
        summary_builder=_build_keypoints_summary,
    ),
    _western_lifespan_spec(
        "planetary_periods_129_years",
        calculate_yearsystem129,
        "AstroYearSystem129Request",
        "129年系统",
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
        summary_builder=_build_yearsystem129_summary,
    ),
    _western_lifespan_spec(
        "planetary_arc_directions",
        calculate_planetary_arc,
        "AstroPlanetaryArcRequest",
        "行星弧方向",
        required_output_fields=("planetary_arc",),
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
                    paths=("planetary_arc.positions",),
                    purpose="查看行星弧推进后的全部点位黄经坐标。",
                ),
                "hits": OmitView(
                    paths=("planetary_arc.hits",),
                    purpose="查看当前分析日期的行星弧对本命相位列表。",
                    omit_when=has_time_window,
                ),
            }
        ),
        summary_builder=_build_planetary_arc_summary,
    ),
    _western_lifespan_spec(
        "persian_directions",
        calculate_persian_directed,
        "AstroPersianDirectedRequest",
        "波斯向运",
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
                "hits": OmitView(
                    paths=("persian_directions.hits",),
                    purpose="展开波斯向运应期命中时间表。",
                    unomit_when=has_time_window,
                ),
            }
        ),
        summary_builder=_build_persian_summary,
    ),
    _western_lifespan_spec(
        "age_point",
        calculate_age_point,
        "AstroAgePointRequest",
        "年龄推进点",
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
                    paths=("age_point.points",),
                    purpose="展开 Huber 年龄推进点逐年宫位与度数轨迹。",
                    unomit_when=has_time_window,
                ),
            }
        ),
        summary_builder=_build_age_point_summary,
    ),
    _western_lifespan_spec(
        "sidereal_progressions",
        calculate_vedicprog,
        "AstroVedicProgRequest",
        "恒星推运",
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
                    paths=("sidereal_progressions.positions",),
                    purpose="查看恒星二次推运各星体黄道坐标。",
                ),
                "hits": OmitView(
                    paths=("sidereal_progressions.hits",),
                    purpose="查看当前分析日期的恒星推运对本命相位列表。",
                    omit_when=has_time_window,
                ),
            }
        ),
        summary_builder=_build_sidereal_summary,
    ),
    _western_lifespan_spec(
        "declination_progressions",
        calculate_jaynesprog,
        "AstroJaynesProgRequest",
        "赤纬推运",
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
                    paths=("declination_progressions.parallels",),
                    purpose="查看当前分析日期的赤纬平行与反平行列表。",
                    omit_when=has_time_window,
                ),
            }
        ),
        summary_builder=_build_declination_summary,
    ),
]
