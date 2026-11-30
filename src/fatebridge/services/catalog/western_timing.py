"""Western timing tool declarations and domain binding helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    InputMode,
    OmitView,
    ServiceResult,
    SummaryBuilder,
    ToolSpec,
    ToolTier,
    has_time_window,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

_REQ_MODULE = "fatebridge.core.requests.western_timing"

calculate_western_timing_analysis = service_ref(
    "fatebridge.services.western_timing", "calculate_western_timing_analysis"
)


calculate_timing_tool = service_ref(
    "fatebridge.services.western_timing", "calculate_timing_tool"
)


def _date_prefix(delivered: Mapping[str, object]) -> str:
    ctx = delivered.get("analysis_context")
    if isinstance(ctx, Mapping):
        dt = ctx.get("analysis_datetime")
        if isinstance(dt, str) and len(dt) >= 10:
            return dt[:10]
    return ""


def _return_label(payload: Mapping[str, object]) -> str:
    ret_dt = payload.get("return_datetime")
    if isinstance(ret_dt, str) and ret_dt:
        return ret_dt
    ret_utc = payload.get("return_datetime_utc")
    if isinstance(ret_utc, str) and ret_utc:
        return ret_utc
    solver = payload.get("solver")
    if isinstance(solver, Mapping) and solver.get("julian_day_tt") is not None:
        return f"TT JD {solver['julian_day_tt']}"
    return "未知"


def _int_count(container: Mapping[str, object], count_key: str, list_key: str) -> int:
    raw = container.get(count_key)
    if isinstance(raw, int):
        return raw
    items = container.get(list_key)
    return len(items) if isinstance(items, list) else 0


def _float_val(value: object, default: float = 0.0) -> float:
    return float(value) if isinstance(value, (int, float)) else default


def _zr_summary_clause(zr: Mapping[str, object]) -> str:
    if zr.get("status") == "underdetermined_ascendant":
        return "黄道释放 未解析(ASC未定)"
    lot_labels = {"spirit": "Spirit", "fortune": "Fortune", "eros": "Eros"}
    for lot_key in ("spirit", "fortune", "eros"):
        track = zr.get(lot_key)
        if not isinstance(track, Mapping):
            continue
        l1 = track.get("current_level_1")
        if isinstance(l1, Mapping) and l1.get("sign_label"):
            return f"{lot_labels[lot_key]} 黄道释放 L1 {l1['sign_label']}"
        tl = track.get("level_1_timeline")
        if isinstance(tl, list):
            return f"{lot_labels[lot_key]} 黄道释放 L1 {len(tl)} 段"
        return f"{lot_labels[lot_key]} 黄道释放 L1 未知"
    return "黄道释放"


def _build_western_timing_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    prefix = _date_prefix(delivered)
    parts: list[str] = []

    returns = delivered.get("returns")
    if isinstance(returns, Mapping):
        sr = returns.get("solar_return")
        if isinstance(sr, Mapping):
            parts.append(f"太阳返照 {_return_label(sr)}")
        lr = returns.get("lunar_return")
        if isinstance(lr, Mapping):
            parts.append(f"月返 {_return_label(lr)}")

    directions = delivered.get("directions")
    if isinstance(directions, Mapping):
        pd = directions.get("primary_directions")
        if isinstance(pd, Mapping):
            parts.append(
                f"主限 {pd.get('direction_mode_label', '')} "
                f"{pd.get('time_key_label', '')} "
                f"{pd.get('coordinate_label', '')} "
                f"{_float_val(pd.get('current_arc_degrees')):.2f}°"
            )
        pdc = directions.get("primary_direction_chart")
        if isinstance(pdc, Mapping) and not isinstance(pd, Mapping):
            parts.append(
                f"主限法盘 {pdc.get('direction_mode_label', '')} "
                f"{pdc.get('time_key_label', '')} "
                f"{pdc.get('coordinate_label', '')} "
                f"{_float_val(pdc.get('current_arc_degrees')):.2f}°"
            )
        gy = directions.get("given_year")
        if isinstance(gy, Mapping):
            if "ascendant" in gy:
                asc = gy.get("ascendant")
                asc_lbl = (
                    asc.get("sign_label") if isinstance(asc, Mapping) else None
                ) or "未解析"
                parts.append(f"指定年盘上升 {asc_lbl}")
            elif gy.get("year_start") and gy.get("year_end"):
                parts.append(
                    f"指定年 {str(gy['year_start'])[:10]}..{str(gy['year_end'])[:10]}"
                )
        sp = directions.get("secondary_progression")
        if isinstance(sp, Mapping):
            sun = sp.get("sun")
            if isinstance(sun, Mapping) and sun.get("sign_label"):
                parts.append(f"次限太阳 {sun['sign_label']}")
        sa = directions.get("solar_arc")
        if isinstance(sa, Mapping) and sa.get("arc_degrees") is not None:
            parts.append(f"太阳弧 {_float_val(sa.get('arc_degrees')):.2f}°")

    time_lords = delivered.get("time_lords")
    if isinstance(time_lords, Mapping):
        prof = time_lords.get("annual_profection")
        if isinstance(prof, Mapping) and prof.get("activated_house") is not None:
            sign_lbl = prof.get("activated_sign_label") or "（ASC未定）"
            parts.append(f"年小限落第{prof['activated_house']}宫{sign_lbl}")
        fird = time_lords.get("firdaria")
        if isinstance(fird, Mapping):
            cm = fird.get("current_major")
            cs = fird.get("current_sub")
            cm_lbl = (
                cm.get("planet_label", "未知") if isinstance(cm, Mapping) else "未知"
            )
            cs_lbl = (
                cs.get("planet_label", "无小运")
                if isinstance(cs, Mapping)
                else "无小运"
            )
            parts.append(f"法达 {cm_lbl}/{cs_lbl}")
        dec = time_lords.get("decennials")
        if isinstance(dec, Mapping):
            l1 = dec.get("current_level_1")
            l1_lbl = (
                l1.get("planet_label", "未知") if isinstance(l1, Mapping) else "未知"
            )
            parts.append(f"十年星限 L1 {l1_lbl}")
        zr = time_lords.get("zodiacal_releasing")
        if isinstance(zr, Mapping):
            parts.append(_zr_summary_clause(zr))

    transits = delivered.get("transits")
    if isinstance(transits, Mapping):
        ct = transits.get("current_transit")
        if isinstance(ct, Mapping):
            if "ingresses" in ct or "aspect_events" in ct:
                ing_count = _int_count(ct, "ingresses_total_count", "ingresses")
                ev_count = _int_count(ct, "aspect_events_total_count", "aspect_events")
                parts.append(
                    f"行运区间扫描 换座/换宫 {ing_count} 次，精确相位 {ev_count} 次"
                )
            else:
                sun = ct.get("sun")
                if isinstance(sun, Mapping) and sun.get("sign_label"):
                    text = f"行运太阳 {sun['sign_label']}"
                    hits = ct.get("hits")
                    if isinstance(hits, list) and hits and isinstance(hits[0], Mapping):
                        top = hits[0]
                        text += (
                            f"，最紧密命中 {top.get('source_label', '')}"
                            f"{top.get('aspect_label', '')}{top.get('target_label', '')}"
                        )
                    parts.append(text)

    if not parts:
        return f"{prefix} 西占时运分析。" if prefix else "西占时运分析。"
    head = f"{prefix} 西占时运：" if prefix else "西占时运："
    return head + "，".join(parts) + "。"


def _build_return_summary(tool_key: str, body_label: str) -> SummaryBuilder:
    def _builder(delivered: ServiceResult, _request: BaseModel | None) -> str:
        prefix = _date_prefix(delivered)
        head = f"{prefix} 西占{body_label}返照" if prefix else f"西占{body_label}返照"
        payload = delivered.get(tool_key)
        if not isinstance(payload, Mapping):
            return f"{head}。"
        event_label = _return_label(payload)
        in_win = payload.get("returns_in_window")
        if isinstance(in_win, list):
            return f"{head}：返照发生于 {event_label}，窗口内共 {len(in_win)} 次返照。"
        return f"{head}：返照发生于 {event_label}。"

    return _builder


def _build_transit_chart_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    prefix = _date_prefix(delivered)
    head = f"{prefix} 西占行运" if prefix else "西占行运"
    payload = delivered.get("transit_chart")
    if not isinstance(payload, Mapping):
        return f"{head}。"
    if "ingresses" in payload or "aspect_events" in payload:
        ing_count = _int_count(payload, "ingresses_total_count", "ingresses")
        ev_count = _int_count(payload, "aspect_events_total_count", "aspect_events")
        ws = payload.get("window_start", "")
        we = payload.get("window_end", "")
        return (
            f"{head}区间扫描（{ws}..{we}）："
            f"换座/换宫 {ing_count} 次，精确相位事件 {ev_count} 次。"
        )
    sun = payload.get("sun")
    if not isinstance(sun, Mapping) or not sun.get("sign_label"):
        return f"{head}。"
    summary = f"{head}：行运太阳 {sun['sign_label']}"
    hits = payload.get("hits")
    if isinstance(hits, list) and hits and isinstance(hits[0], Mapping):
        top = hits[0]
        summary += (
            f"，最紧密命中 {top.get('source_label', '')}"
            f"{top.get('aspect_label', '')}{top.get('target_label', '')}"
        )
    return summary + "。"


def _build_solar_arc_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    prefix = _date_prefix(delivered)
    head = f"{prefix} 西占太阳弧" if prefix else "西占太阳弧"
    payload = delivered.get("solar_arc")
    if not isinstance(payload, Mapping) or payload.get("arc_degrees") is None:
        return f"{head}。"
    return f"{head}：当前太阳弧 {_float_val(payload.get('arc_degrees')):.2f}°。"


def _build_chart_for_year_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    prefix = _date_prefix(delivered)
    head = f"{prefix} 西占指定年盘" if prefix else "西占指定年盘"
    payload = delivered.get("chart_for_year")
    if not isinstance(payload, Mapping):
        return f"{head}。"
    annual_profection = payload.get("annual_profection")
    if not isinstance(annual_profection, Mapping):
        return f"{head}。"
    asc_clause = ""
    if "ascendant" in payload:
        asc = payload.get("ascendant")
        asc_label = (
            asc.get("sign_label") if isinstance(asc, Mapping) else None
        ) or "未解析"
        asc_clause = f"上升 {asc_label}，"
    activated_sign_label = annual_profection.get("activated_sign_label")
    if activated_sign_label:
        return (
            f"{head}：{asc_clause}"
            f"年小限落第{annual_profection.get('activated_house')}宫"
            f"{activated_sign_label}。"
        )
    return (
        f"{head}：{asc_clause}"
        f"年小限落第{annual_profection.get('activated_house')}宫"
        "（本命上升未解析，落座与主星待定）。"
    )


def _build_profection_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    prefix = _date_prefix(delivered)
    head = f"{prefix} 西占年小限" if prefix else "西占年小限"
    payload = delivered.get("profection")
    if not isinstance(payload, Mapping) or payload.get("activated_house") is None:
        return f"{head}。"
    if (
        payload.get("status") == "underdetermined_ascendant"
        or payload.get("activated_sign_label") is None
    ):
        return (
            f"{head}：落第{payload['activated_house']}宫"
            "（本命上升未解析，落座与主星待定）。"
        )
    return (
        f"{head}：落第{payload['activated_house']}宫"
        f"{payload['activated_sign_label']}，主星 {payload.get('lord_label', '未知')}。"
    )


def _build_pd_summary(tool_key: str, label: str) -> SummaryBuilder:
    def _builder(delivered: ServiceResult, _request: BaseModel | None) -> str:
        prefix = _date_prefix(delivered)
        head = f"{prefix} {label}" if prefix else label
        payload = delivered.get(tool_key)
        if (
            not isinstance(payload, Mapping)
            or payload.get("current_arc_degrees") is None
        ):
            return f"{head}。"
        return (
            f"{head}：{payload.get('direction_mode_label', '')} "
            f"{payload.get('time_key_label', '')} {payload.get('coordinate_label', '')} "
            f"{_float_val(payload.get('current_arc_degrees')):.2f}°。"
        )

    return _builder


def _build_zodiacal_releasing_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    prefix = _date_prefix(delivered)
    head = f"{prefix} 西占黄道释放" if prefix else "西占黄道释放"
    payload = delivered.get("zodiacal_releasing")
    if not isinstance(payload, Mapping):
        return f"{head}。"
    if payload.get("status") == "underdetermined_ascendant":
        return f"{head}：本命上升未解析，无法计算福点与精神点释放。"
    lot_labels = {"spirit": "Spirit", "fortune": "Fortune", "eros": "Eros"}
    for lot_key in ("spirit", "fortune", "eros"):
        track = payload.get(lot_key)
        if not isinstance(track, Mapping):
            continue
        l1 = track.get("current_level_1")
        if isinstance(l1, Mapping):
            return f"{head}：{lot_labels[lot_key]} L1 {l1.get('sign_label', '未知')}。"
        tl = track.get("level_1_timeline")
        if isinstance(tl, list):
            return f"{head}：{lot_labels[lot_key]} L1 {len(tl)} 段。"
        return f"{head}：{lot_labels[lot_key]} L1 未知。"
    return f"{head}。"


def _build_firdaria_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    prefix = _date_prefix(delivered)
    head = f"{prefix} 西占法达星限" if prefix else "西占法达星限"
    payload = delivered.get("firdaria")
    if not isinstance(payload, Mapping):
        return f"{head}。"
    cm = payload.get("current_major")
    cs = payload.get("current_sub")
    if not isinstance(cm, Mapping) and not isinstance(cs, Mapping):
        return f"{head}。"
    cm_lbl = cm.get("planet_label", "未知") if isinstance(cm, Mapping) else "未知"
    cs_lbl = cs.get("planet_label", "未知") if isinstance(cs, Mapping) else "未知"
    return f"{head}：{cm_lbl}/{cs_lbl}。"


def _build_decennials_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    prefix = _date_prefix(delivered)
    head = f"{prefix} 西占十年星限" if prefix else "西占十年星限"
    payload = delivered.get("decennials")
    if not isinstance(payload, Mapping):
        return f"{head}。"
    l1 = payload.get("current_level_1")
    l2 = payload.get("current_level_2")
    if not isinstance(l1, Mapping):
        return f"{head}。"
    summary = f"{head}：L1 {l1.get('planet_label', '未知')}"
    if isinstance(l2, Mapping) and l2:
        summary += f"，L2 {l2.get('planet_label', '未知')}"
    return summary + "。"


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
    *,
    request_model_name: str = "WesternTimingBaseRequest",
    input_modes: tuple[InputMode, ...] = ("birth_timed",),
    tier: ToolTier = "specialized",
    keywords: tuple[str, ...] = (),
    omit_views: dict[str, OmitView] | None = None,
    summary_builder: SummaryBuilder | None = None,
) -> ToolSpec:
    return ToolSpec(
        name=name,
        bind=bind_kwargs(calculate_timing_tool, fixed={"tool_name": name}),
        request_model_loader=request_model_ref(_REQ_MODULE, request_model_name),
        required_output_fields=(name,),
        summary=f"{label}：单项西占行运（整合用 western_timing）。",
        operation_label_zh=label,
        family="western_timing",
        tradition="western",
        intent=("timing",),
        input_modes=input_modes,
        tier=tier,
        keywords=keywords,
        cpu_bound=True,
        rest_path="/api/astrology/timing/" + name.replace("_", "-"),
        omit_views=omit_views or {},
        summary_builder=summary_builder,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    )


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="western_timing",
        bind=bind_kwargs(calculate_western_timing_analysis),
        request_model_loader=request_model_ref(_REQ_MODULE, "WesternTimingRequest"),
        required_output_fields=("analysis_context", "natal_reference", "summary"),
        summary="西占时运聚合分析：整合返照/行运/太阳弧/小限/法达；单项用对应工具。",
        operation_label_zh="西占时运",
        family="western_timing",
        tradition="western",
        intent=("timing",),
        input_modes=("birth_timed",),
        tier="primary",
        keywords=(
            "西占推运",
            "西占时运",
            "推运",
            "运势",
            "今年运势",
            "阶段",
            "转折",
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
            "感情",
            "western timing",
            "timing",
            "career",
        ),
        cpu_bound=True,
        rest_path="/api/astrology/timing",
        omit_views={
            "natal_reference": _NATAL_REFERENCE_VIEW,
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
            "career": OmitView(
                paths=(
                    "directions.solar_arc",
                    "directions.primary_directions",
                    "directions.given_year",
                ),
                purpose="展开事业/重大节点核对常用的太阳弧、主限与指定年盘。",
            ),
            "calculation_basis": OmitView(
                paths=(
                    "returns.solar_return.calculation_basis",
                    "transits.current_transit.calculation_basis",
                    "transits.current_transit.transit_reference",
                    "transits.current_transit.location",
                ),
                purpose="展开太阳返照与行运历表求解明细及行运参考坐标。",
            ),
        },
        summary_builder=_build_western_timing_summary,
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    _western_module_spec(
        "solar_return",
        "西占太阳返照",
        request_model_name="WesternReturnTimingRequest",
        keywords=(
            "太阳返照",
            "年返照",
            "西占",
            "推运",
            "流年",
            "运势",
            "今年运势",
            "solar return",
            "timing",
        ),
        omit_views={
            "natal_reference": _NATAL_REFERENCE_VIEW,
            "calculation_basis": OmitView(
                paths=("solar_return.calculation_basis.physical_ephemeris_source",),
                purpose="查看太阳返照历表求解星历源明细。",
            ),
        },
        summary_builder=_build_return_summary("solar_return", "太阳"),
    ),
    _western_module_spec(
        "lunar_return",
        "西占月亮返照",
        request_model_name="WesternReturnTimingRequest",
        keywords=(
            "月亮返照",
            "月返",
            "西占",
            "推运",
            "月运",
            "月度周期",
            "lunar return",
            "timing",
        ),
        omit_views={
            "natal_reference": _NATAL_REFERENCE_VIEW,
            "calculation_basis": OmitView(
                paths=("lunar_return.calculation_basis.physical_ephemeris_source",),
                purpose="查看月亮返照历表求解星历源明细。",
            ),
        },
        summary_builder=_build_return_summary("lunar_return", "月亮"),
    ),
    _western_module_spec(
        "transit_chart",
        "西占行运盘",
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
                paths=("transit_chart.transit_reference",),
                purpose="展开行运星体全量落点。",
            ),
            "natal_reference": OmitView(
                paths=("natal_reference", "transit_chart.natal_reference"),
                purpose="展开本命星体参考落点。",
            ),
            "calculation_basis": OmitView(
                paths=("transit_chart.calculation_basis.physical_ephemeris_source",),
                purpose="查看行运盘星历源与求解依据。",
            ),
        },
        summary_builder=_build_transit_chart_summary,
    ),
    _western_module_spec(
        "solar_arc",
        "西占太阳弧",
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
        summary_builder=_build_solar_arc_summary,
    ),
    _western_module_spec(
        "chart_for_year",
        "西占指定年盘",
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
        summary_builder=_build_chart_for_year_summary,
    ),
    _western_module_spec(
        "profection",
        "西占年小限",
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
        summary_builder=_build_profection_summary,
    ),
    _western_module_spec(
        "primary_directions",
        "西占主限",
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
                paths=("primary_directions.timeline",),
                purpose="展开主限法完整时间线。",
                unomit_when=has_time_window,
            ),
            "windows": OmitView(
                paths=(
                    "primary_directions.past_window",
                    "primary_directions.future_window",
                ),
                purpose="展开主限前后窗口事件。",
            ),
            "coordinates": OmitView(
                paths=(
                    "primary_directions.coordinate_diagnostics",
                    "primary_directions.coordinate_points",
                    "primary_directions.coordinate_lots",
                    "primary_directions.current_coordinate_points",
                    "primary_directions.current_coordinate_lots",
                ),
                purpose="展开主限球面赤道坐标明细。",
            ),
            "significators": OmitView(
                paths=(
                    "primary_directions.promissors",
                    "primary_directions.significators",
                ),
                purpose="展开主限征象星与承诺星清单。",
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
        summary_builder=_build_pd_summary("primary_directions", "西占主限"),
    ),
    _western_module_spec(
        "primary_directions_chart",
        "西占主限法盘",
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
                    "primary_directions_chart.bounds_overlay",
                    "primary_directions_chart.sign_changes",
                    "primary_directions_chart.directed_lots",
                ),
                purpose="展开主限推进界主星、换座与推进希腊签。",
            ),
            "coordinates": OmitView(
                paths=(
                    "primary_directions_chart.coordinate_hits",
                    "primary_directions_chart.coordinate_diagnostics",
                    "primary_directions_chart.natal_coordinate_points",
                    "primary_directions_chart.natal_coordinate_lots",
                    "primary_directions_chart.directed_coordinate_points",
                    "primary_directions_chart.directed_coordinate_lots",
                ),
                purpose="展开主限法盘球面坐标与命中明细。",
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
        summary_builder=_build_pd_summary("primary_directions_chart", "西占主限法盘"),
    ),
    _western_module_spec(
        "zodiacal_releasing",
        "西占黄道释放",
        request_model_name="WesternZodiacalReleasingRequest",
        keywords=(
            "黄道释放",
            "福点",
            "精神点",
            "爱神点",
            "希腊占星",
            "西占",
            "推运",
            "阶段",
            "转折",
            "zodiacal releasing",
            "timing",
        ),
        omit_views={
            "level_1_timeline": OmitView(
                paths=("zodiacal_releasing.*.level_1_timeline",),
                purpose="展开黄道释放 L1 大运时间线。",
                unomit_when=has_time_window,
            ),
            "level_2_timeline": OmitView(
                paths=("zodiacal_releasing.*.level_2_timeline",),
                purpose="展开黄道释放 L2 次运时间线。",
                unomit_when=lambda req: has_time_window(req)
                and _zr_effective_max_level(req) >= 2,
            ),
            "level_3_timeline": OmitView(
                paths=("zodiacal_releasing.*.level_3_timeline",),
                purpose="展开黄道释放 L3 子运时间线。",
                unomit_when=lambda req: has_time_window(req)
                and _zr_effective_max_level(req) >= 3,
            ),
            "level_4_timeline": OmitView(
                paths=("zodiacal_releasing.*.level_4_timeline",),
                purpose="展开黄道释放 L4 细运时间线。",
                unomit_when=lambda req: has_time_window(req)
                and _zr_effective_max_level(req) >= 4,
            ),
            "peak_signs": OmitView(
                paths=("zodiacal_releasing.*.peak_signs",),
                purpose="展开福点角宫高峰星座。",
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
        summary_builder=_build_zodiacal_releasing_summary,
    ),
    _western_module_spec(
        "firdaria",
        "西占法达星限",
        request_model_name="WesternFirdariaRequest",
        keywords=(
            "法达",
            "法达星限",
            "大运",
            "小运",
            "古典占星",
            "西占",
            "推运",
            "阶段",
            "firdaria",
            "timing",
        ),
        omit_views={
            "timeline": OmitView(
                paths=("firdaria.timeline",),
                purpose="展开法达星限完整大运与子运时间线。",
                unomit_when=has_time_window,
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
        summary_builder=_build_firdaria_summary,
    ),
    _western_module_spec(
        "decennials",
        "西占十年星限",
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
                paths=("decennials.timeline",),
                purpose="展开十年星限 L1 时间线。",
                unomit_when=has_time_window,
            ),
            "sublevels": OmitView(
                paths=(
                    "decennials.current_level_1.sublevel",
                    "decennials.current_level_2.sublevel",
                    "decennials.current_level_3.sublevel",
                ),
                purpose="展开十年星限当前层级子运。",
            ),
            "natal_reference": _NATAL_REFERENCE_VIEW,
        },
        summary_builder=_build_decennials_summary,
    ),
]
