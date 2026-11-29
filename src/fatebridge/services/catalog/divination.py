"""Divination tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    EvidenceView,
    EvidenceViews,
    OutputContractError,
    ServiceInput,
    ServiceResult,
    ToolSpec,
)
from fatebridge.core.reproducibility import ReproducibilityPolicy
from fatebridge.services.catalog.sanshi import validate_ren_anchors

if TYPE_CHECKING:
    from pydantic import BaseModel

_DIV_REQ = "fatebridge.core.requests.divination"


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
    "fatebridge.services.divination", "calculate_canping_analysis"
)


calculate_gua_lookup = service_ref(
    "fatebridge.services.divination", "calculate_gua_lookup"
)


calculate_heluo_analysis = service_ref(
    "fatebridge.services.divination", "calculate_heluo_analysis"
)


calculate_meihua_analysis = service_ref(
    "fatebridge.services.divination", "calculate_meihua_analysis"
)
calculate_meihua_cast = service_ref(
    "fatebridge.services.meihua", "calculate_meihua_cast"
)


calculate_otherbu_analysis = service_ref(
    "fatebridge.services.divination", "calculate_otherbu_analysis"
)


calculate_sanshiunited_analysis = service_ref(
    "fatebridge.services.divination", "calculate_sanshiunited_analysis"
)


calculate_sixyao_analysis = service_ref(
    "fatebridge.services.divination", "calculate_sixyao_analysis"
)


calculate_suzhan_analysis = service_ref(
    "fatebridge.services.divination", "calculate_suzhan_analysis"
)


calculate_tongshefa_analysis = service_ref(
    "fatebridge.services.divination", "calculate_tongshefa_analysis"
)


def _sixyao_needs_seed(data: dict[str, ServiceInput]) -> bool:
    from fatebridge.core.liuyao.casting import needs_random_coin_cast

    return needs_random_coin_cast(data)


def _liuyao_summary(delivered: ServiceResult, _request: BaseModel | None) -> str:
    curr = delivered.get("current_hexagram")
    chgd = delivered.get("changed_hexagram")
    if not (isinstance(curr, dict) and isinstance(chgd, dict)):
        return "六爻纳甲结果已按所选字段返回。"
    curr_name = curr.get("name")
    chgd_name = chgd.get("name")
    if not (isinstance(curr_name, str) and isinstance(chgd_name, str)):
        return "六爻纳甲结果已按所选字段返回。"
    curr_code = delivered.get("current_code")
    chgd_code = delivered.get("changed_code")
    curr_code_text = (
        f"（{curr_code}）" if isinstance(curr_code, str) and curr_code else ""
    )
    chgd_code_text = (
        f"（{chgd_code}）" if isinstance(chgd_code, str) and chgd_code else ""
    )
    moving = delivered.get("moving_lines")
    moving_text = f"，动爻{moving or '无'}" if isinstance(moving, list) else ""
    parts = [
        f"本卦{curr_name}{curr_code_text}，"
        f"之卦{chgd_name}{chgd_code_text}"
        f"{moving_text}。"
    ]
    hex_info = delivered.get("hexagram_info")
    if isinstance(hex_info, dict):
        gua_shen = hex_info.get("gua_shen")
        if isinstance(gua_shen, dict):
            branch = gua_shen.get("branch")
            if isinstance(branch, str) and branch:
                parts.append(f"卦身{branch}。")
    ev = delivered.get("liuyao_evidence")
    if isinstance(ev, dict):
        hidden = ev.get("hidden_spirits")
        if isinstance(hidden, list):
            parts.append(f"伏神{len(hidden)}项。")
        timing = ev.get("timing_candidates")
        if isinstance(timing, dict):
            windows = timing.get("windows")
            if isinstance(windows, list):
                parts.append(f"日级候选{len(windows)}窗。")
    return "".join(parts)


def _meihua_summary(delivered: ServiceResult, _request: BaseModel | None) -> str:
    meihua = delivered.get("meihua")
    interp = delivered.get("interpretation")
    if not isinstance(meihua, dict) or not isinstance(interp, dict):
        return "梅花易数结果已按所选字段返回。"
    if interp.get("interpretation_topic") == "weather":
        weather = interp.get("weather")
        if isinstance(weather, dict) and weather:
            matched = weather.get("matched_rule_ids") or []
            pending = weather.get("pending_rule_ids") or []
            return (
                f"按卷二天时占，不以体用生克判断天气；"
                f"命中{len(matched)}条，待条件{len(pending)}条。"
            )
        return "按卷二天时占，不以体用生克判断天气。"
    parts: list[str] = []
    policy = meihua.get("calendar_policy")
    if isinstance(policy, dict) and isinstance(
        policy.get("civil_clock_resolution"), dict
    ):
        receipt = policy["civil_clock_resolution"].get("input_components")
        if (
            isinstance(receipt, dict)
            and receipt.get("omitted_components")
            and isinstance(receipt.get("statement"), str)
        ):
            parts.append(receipt["statement"])
    base = meihua.get("base_hexagram")
    changed = meihua.get("changed_hexagram")
    seed = meihua.get("seed")
    if (
        isinstance(base, dict)
        and isinstance(changed, dict)
        and isinstance(seed, dict)
        and seed.get("moving_line") is not None
    ):
        parts.append(
            f"本卦{base.get('name', '')}，动{seed['moving_line']}爻，变{changed.get('name', '')}。"
        )
    if isinstance(meihua.get("body_use_summary"), str) and meihua["body_use_summary"]:
        parts.append(meihua["body_use_summary"])
    moving_oracle = interp.get("moving_line_oracle")
    if isinstance(moving_oracle, dict) and isinstance(
        moving_oracle.get("judgement"), str
    ):
        parts.append(f"经文参照：{moving_oracle['judgement']}。")
    elif isinstance(interp.get("classical_text_reference"), dict):
        yaoci = interp["classical_text_reference"].get("moving_yaoci")
        if isinstance(yaoci, dict) and isinstance(yaoci.get("text"), str):
            parts.append(f"动爻经文：{yaoci.get('label', '')}：{yaoci['text']}。")
    if (
        isinstance(interp.get("traditional_judgement"), str)
        and interp["traditional_judgement"]
    ):
        parts.append(f"传统体用解读：{interp['traditional_judgement']}")
    topic_reading = interp.get("topic_reading")
    if isinstance(topic_reading, dict) and topic_reading.get("quote"):
        parts.append(
            f"主题条款（{topic_reading.get('section', '')}）："
            f"{topic_reading.get('reading', topic_reading['quote'])}。"
        )
    external_omens = interp.get("external_omens")
    if isinstance(external_omens, dict) and isinstance(
        external_omens.get("summary"), str
    ):
        parts.append(external_omens["summary"])
    if (
        isinstance(policy, dict)
        and isinstance(policy.get("label_precision"), dict)
        and policy["label_precision"].get("matched_events")
    ):
        parts.append("相关朔日位于软件复核范围。")
    if (
        isinstance(policy, dict)
        and isinstance(policy.get("solar_term_date_reference"), dict)
        and isinstance(interp.get("solar_term_date_reference_notice"), str)
    ):
        parts.append(interp["solar_term_date_reference_notice"])
    return " ".join(parts) if parts else "梅花易数结果已按所选字段返回。"


def _suzhan_summary(delivered: ServiceResult, request: BaseModel | None) -> str:
    sukuyo = delivered.get("sukuyo")
    if not isinstance(sukuyo, dict):
        return "宿占结果已按所选字段返回。"
    has_day_mansion = "day_mansion" in sukuyo
    day_mansion = sukuyo.get("day_mansion")
    chart = delivered.get("chart")
    if isinstance(chart, dict) and chart:
        mansion_part = (
            f"历日宿{day_mansion or '未定（见历法档案候选）'}；"
            if has_day_mansion
            else ""
        )
        msg = f"{mansion_part}已生成星图。"
        astronomy = delivered.get("astronomy")
        if isinstance(astronomy, dict) and astronomy:
            msg += "天文宿位采用现代距星不等宽研究口径。"
        elif request is not None and not getattr(request, "doubing_su28", True):
            msg += "按请求关闭了天文28宿标注。"
        params = delivered.get("params")
        if (
            isinstance(params, dict)
            and params.get("house_geometry_status") == "unavailable_selected_reference"
        ):
            msg += "所选参考宫位不可用，星体数据已保留。"
        return msg
    validation = delivered.get("validation")
    layers = (
        validation.get("calculation_layers") if isinstance(validation, dict) else None
    )
    chart_layer = layers.get("chart") if isinstance(layers, dict) else None
    if chart_layer == "computed":
        prefix = (
            f"历日宿{day_mansion or '未定（见历法档案候选）'}"
            if has_day_mansion
            else "宿占结果"
        )
        return f"{prefix}（星图与天文宿位默认省略，可按需 include 展开）。"
    if chart_layer == "not_computed_missing_coordinates":
        prefix = f"历日宿{day_mansion or '以候选为准'}。" if has_day_mansion else ""
        return (
            f"{prefix}"
            "历日宿已按所给钟时和时区计算。排星图及天文宿位需提供完整经纬度。"
        )
    if chart_layer == "not_computed_birth_time_unknown":
        prefix = f"历日宿{day_mansion or '以候选为准'}。" if has_day_mansion else ""
        return (
            f"{prefix}"
            "钟时未知，已交付历法与候选证据。排星图及天文宿位需确认钟时和经纬度。"
        )
    if isinstance(day_mansion, str) and day_mansion:
        return f"历日宿{day_mansion}。"
    return "宿占结果已按所选字段返回。"


def _gua_lookup_summary(delivered: ServiceResult, _request: BaseModel | None) -> str:
    results = delivered.get("results")
    if isinstance(results, list) and results:
        names = [
            f"{item['name']}（{item['code']}）"
            for item in results
            if isinstance(item, dict) and "name" in item and "code" in item
        ]
        if len(names) == 1:
            return names[0]
        if names:
            return f"共查询{len(names)}项卦象：{'、'.join(names)}。"
    return "卦象查询结果已按所选字段返回。"


def _combine_four_gua_summary(
    delivered: ServiceResult, _request: BaseModel | None
) -> str:
    tongshefa = delivered.get("tongshefa")
    if isinstance(tongshefa, dict):
        left = tongshefa.get("base_left")
        right = tongshefa.get("base_right")
        if (
            isinstance(left, dict)
            and isinstance(right, dict)
            and left.get("name")
            and right.get("name")
        ):
            rel = tongshefa.get("main_relation")
            rel_text = f"主关系：{rel}。" if isinstance(rel, str) and rel else ""
            return (
                f"已运行本地统摄法算法。本卦：左{left['name']}，右{right['name']}。"
                f"{rel_text}"
            )
    return "统摄法四卦组合结果已按所选字段返回。"


def _canping_summary(delivered: ServiceResult, _request: BaseModel | None) -> str:
    element = delivered.get("element")
    ctx = delivered.get("analysis_context")
    parts: list[str] = []
    if isinstance(element, str) and element:
        parts.append(f"年纳音：{element}部")
    if isinstance(ctx, dict):
        method = ctx.get("method")
        dayun_method = ctx.get("dayun_method")
        if isinstance(method, str) and method:
            method_label = "原典日支" if method == "gu" else "月支变法"
            parts.append(f"取法：{method_label}")
        if isinstance(dayun_method, str) and dayun_method:
            parts.append(f"配运：{dayun_method}")
    dayun = delivered.get("dayun")
    if isinstance(dayun, list):
        parts.append(f"大运{len(dayun)}段")
    liunian = delivered.get("liunian_series")
    if isinstance(liunian, dict) and isinstance(liunian.get("rows"), list):
        parts.append(f"流年{len(liunian['rows'])}条")
    if parts:
        return "，".join(parts) + "。"
    return "邵子参评数结果已按所选字段返回。"


def _heluo_summary(delivered: ServiceResult, _request: BaseModel | None) -> str:
    chart = delivered.get("chart")
    if (
        isinstance(chart, dict)
        and isinstance(chart.get("xian"), dict)
        and isinstance(chart.get("hou"), dict)
        and chart["xian"].get("name")
        and chart["hou"].get("name")
    ):
        parts = [
            f"已生成河洛理数输出。先天卦：{chart['xian']['name']}，"
            f"后天卦：{chart['hou']['name']}。"
        ]
        dayun = delivered.get("dayun")
        if isinstance(dayun, dict) and isinstance(dayun.get("all"), list):
            parts.append(f"大运{len(dayun['all'])}段。")
        timing = delivered.get("heluo_timing")
        if isinstance(timing, dict) and isinstance(timing.get("annual_rows"), list):
            parts.append(f"流年{len(timing['annual_rows'])}条。")
        return "".join(parts)
    return "河洛理数结果已按所选字段返回。"


def _astrodice_summary(delivered: ServiceResult, _request: BaseModel | None) -> str:
    planet = delivered.get("planet")
    sign = delivered.get("sign")
    house = delivered.get("house")
    if isinstance(planet, str) and isinstance(sign, str) and isinstance(house, int):
        parts = [f"星骰符号：{planet} / {sign} / 第{house + 1}宫。"]
        if isinstance(delivered.get("dice_chart"), dict) and delivered["dice_chart"]:
            parts.append("含整宫示意盘。")
        if isinstance(delivered.get("chart"), dict) and delivered["chart"]:
            parts.append("含独立天象背景盘。")
        return "".join(parts)
    return "占星骰解读结果已按所选字段返回。"


def _sanshi_summary(delivered: ServiceResult, _request: BaseModel | None) -> str:
    qimen = delivered.get("qimen")
    taiyi = delivered.get("taiyi")
    liuren = delivered.get("liuren")
    if not any(isinstance(section, dict) for section in (qimen, taiyi, liuren)):
        return "三式合参结果已按所选字段返回。"
    parts: list[str] = []
    if (
        isinstance(qimen, dict)
        and qimen.get("dun_type")
        and qimen.get("ju_number") is not None
    ):
        parts.append(f"奇门：{qimen['dun_type']}{qimen['ju_number']}局。")
    if isinstance(taiyi, dict):
        core_board = taiyi.get("core_board")
        main_calc = (
            core_board.get("main_calculation") if isinstance(core_board, dict) else None
        )
        if main_calc is not None:
            parts.append(f"太乙：{main_calc}。")
    if isinstance(liuren, dict):
        patterns = liuren.get("patterns")
        if isinstance(patterns, list):
            first_pattern = next(
                (
                    item.get("name")
                    for item in patterns
                    if isinstance(item, dict) and item.get("name")
                ),
                "无",
            )
            parts.append(f"六壬：{first_pattern}。")
    return "".join(parts) if parts else "三式合参结果已按所选字段返回。"


def _meihua_views_impl(
    views: EvidenceViews | None, *, include_calendar: bool
) -> EvidenceViews | None:
    out: EvidenceViews = dict(views) if views else {}
    if include_calendar and "rules_and_calendar" in out:
        fields = list(out["rules_and_calendar"]["fields"])
        if "calendar_context" not in fields:
            fields.append("calendar_context")
        out["rules_and_calendar"] = _copy_evidence_view(
            out["rules_and_calendar"],
            fields=fields,
        )
    out["line_oracles"] = {
        "purpose": "查看各爻假想变卦、实际动爻经文参照与传统体用解读。",
        "when": "interpretation_topic=general时查看各爻假想变卦、实际动爻经文参照与传统体用解读",
        "fields": [
            "meihua.base_hexagram.name",
            "meihua.changed_hexagram.name",
            "interpretation.line_oracles",
            "interpretation.moving_line_oracle",
            "interpretation.traditional_stage_readings",
            "interpretation.traditional_judgement",
            "summary",
        ],
    }
    return out


def _meihua_time_views(views: EvidenceViews | None, /) -> EvidenceViews | None:
    return _meihua_views_impl(views, include_calendar=True)


def _meihua_cast_views(views: EvidenceViews | None, /) -> EvidenceViews | None:
    return _meihua_views_impl(views, include_calendar=False)


def _liuyao_views(views: EvidenceViews | None, /) -> EvidenceViews | None:
    out: EvidenceViews = dict(views) if views else {}
    out["classical_and_calendar"] = {
        "purpose": "查看本变卦《周易》卦辞、象曰、完整经典卦象及起卦历法上下文。",
        "fields": [
            "descriptions",
            "calendar_context",
            "current_hexagram.classical",
            "changed_hexagram.classical",
            "summary",
        ],
    }
    out["month_model_comparison"] = {
        "purpose": "查看节气交界日前后月建口径比较证据（仅跨节气窗口适用）。",
        "when": "仅在起卦日临近节气月界、存在月建口径比较时",
        "fields": [
            "calendar_context",
            "liuyao_evidence.month_model_comparison",
            "summary",
        ],
    }
    return out


def _copy_evidence_view(
    view: EvidenceView, *, fields: list[str] | None = None, purpose: str | None = None
) -> EvidenceView:
    copied: EvidenceView = {
        "fields": list(view["fields"]) if fields is None else fields,
    }
    if purpose is not None:
        copied["purpose"] = purpose
    elif "purpose" in view:
        copied["purpose"] = view["purpose"]
    if "when" in view:
        copied["when"] = view["when"]
    if "description" in view:
        copied["description"] = view["description"]
    if "label" in view:
        copied["label"] = view["label"]
    if "relative_mode" in view:
        copied["relative_mode"] = view["relative_mode"]
    if "primary_layer" in view:
        copied["primary_layer"] = view["primary_layer"]
    return copied


def _canping_views(views: EvidenceViews | None, /) -> EvidenceViews | None:
    out: EvidenceViews = dict(views) if views else {}
    if "timing_policy" in out:
        out["timing_policy"] = _copy_evidence_view(
            out["timing_policy"],
            purpose=(
                "首轮配运取证：同次出生钟面、实际方法、具名原句／现代日期映射、首运及所查询段；全运或121个立春按需另取。"
            ),
        )
    out["annual_series"] = {
        "purpose": "查看逐岁流年参评数序列（支持 window_start / window_end 区间过滤）。",
        "fields": ["liunian_series", "summary"],
    }
    return out


_HELUO_FIELD_RENAMES = {
    "judge.yuanTang": "judge.yuan_tang",
    "judge.deTi": "judge.de_ti",
    "judge.deSheng": "judge.de_sheng",
    "judge.deTime": "judge.de_time",
    "chart.yangLing": "chart.yang_ling",
    "chart.yangLingBasis": "chart.yang_ling_basis",
}


def _heluo_views(views: EvidenceViews | None, /) -> EvidenceViews | None:
    out: EvidenceViews = {}
    for name, view in (views or {}).items():
        out[name] = _copy_evidence_view(
            view,
            fields=[
                _HELUO_FIELD_RENAMES.get(path, path) for path in view.get("fields", [])
            ],
        )
    out["annual_timeline"] = {
        "purpose": "查看逐年流年卦序（支持 window_start / window_end 区间过滤）。",
        "fields": ["heluo_timing.annual_rows", "summary"],
    }
    return out


def _suzhan_views(views: EvidenceViews | None, /) -> EvidenceViews | None:
    return dict(views) if views else {}


def _astrodice_views(views: EvidenceViews | None, /) -> EvidenceViews | None:
    out: EvidenceViews = dict(views) if views else {}
    out["dice_diagram"] = {
        "purpose": "查看星骰整宫示意盘（仅符号示意，无真实度数与相位）。",
        "fields": ["dice_chart", "summary"],
    }
    return out


def _sanshi_views(views: EvidenceViews | None, /) -> EvidenceViews | None:
    out: EvidenceViews = dict(views) if views else {}
    out["qimen_board"] = {
        "purpose": "查看奇门九宫盘、局数依据、结构格局与暗干映射。",
        "fields": [
            "qimen.ju_text",
            "qimen.ju_decision",
            "qimen.palaces",
            "qimen.structure",
            "qimen.assessment",
            "qimen.fushi_hexagram",
            "qimen.hidden_stems_palace_map",
            "qimen.calendar_policy",
        ],
    }
    out["liuren_board"] = {
        "purpose": "查看六壬十二神盘、四课、十二长生、神煞及历法与合冲证据。",
        "fields": [
            "liuren.overview",
            "liuren.classification",
            "liuren.four_lessons",
            "liuren.three_transmissions",
            "liuren.twelve_board",
            "liuren.life_stages",
            "liuren.auxiliary_stars",
            "liuren.month_building_element",
            "liuren.transmission_relations",
            "liuren.transmission_progression",
            "liuren.branch_relations",
            "liuren.emptiness_evidence",
            "liuren.god_yin",
            "liuren.seasonal_evidence",
            "liuren.calendar_policy",
        ],
    }
    out["taiyi_palace_marks"] = {
        "purpose": "查看太乙十六宫标记、中宫与额外宫位标记。",
        "fields": [
            "taiyi.palace_marks",
            "taiyi.center_marks",
            "taiyi.extra_palace_marks",
        ],
    }
    if "taiyi_gates" in out:
        gate_fields = list(out["taiyi_gates"]["fields"])
        if "taiyi.gates" not in gate_fields:
            gate_fields.append("taiyi.gates")
        out["taiyi_gates"] = _copy_evidence_view(out["taiyi_gates"], fields=gate_fields)
    out["subresults"] = {
        "purpose": "查看奇门、大六壬与太乙原始子排盘结果载荷。",
        "fields": ["subresults", "summary"],
    }
    return out


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="gua_lookup",
        bind=bind_kwargs(calculate_gua_lookup),
        request_model_loader=request_model_ref(_DIV_REQ, "GuaLookupRequest"),
        required_output_fields=("results",),
        summary="卦象查询：按八卦或六十四卦名、卦码批量查结构，六十四卦附《周易》经文与出处。",
        operation_label_zh="卦象查询",
        family="divination",
        rest_path="/api/divination/gua",
        uses_astronomy_runtime=False,
        summary_builder=_gua_lookup_summary,
    ),
    ToolSpec(
        name="meihua_time_cast",
        bind=bind_kwargs(calculate_meihua_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "MeihuaAnalysisRequest"),
        required_output_fields=("meihua",),
        summary="梅花时间起卦：按公历钟时与时区查农历取数，返回本变互卦、初中终生克与原文来源；weather选天时条款。",
        operation_label_zh="梅花易数",
        family="divination",
        rest_path="/api/divination/meihua/time-cast",
        default_omit=(
            "calendar_context",
            "meihua.base_hexagram.classical",
            "meihua.changed_hexagram.classical",
            "meihua.calendar_policy.solar_term_date_reference",
            "meihua.calendar_policy.civil_clock_resolution",
            "meihua.calendar_policy.label_precision.matched_events",
            "interpretation.line_oracles",
            "interpretation.traditional_stage_readings",
            "interpretation.traditional_judgement",
            "interpretation.moving_line_oracle",
        ),
        evidence_views_builder=_meihua_time_views,
        summary_builder=_meihua_summary,
        cli_request_file=True,
    ),
    ToolSpec(
        name="meihua_cast",
        bind=bind_kwargs(calculate_meihua_cast),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.meihua", "MeihuaCastRequest"
        ),
        required_output_fields=(
            "analysis_type",
            "analysis_context",
            "meihua",
            "interpretation",
            "summary",
        ),
        summary="梅花显式起卦与解卦：支持物数、声音、尺寸、字形笔画/字数、农历加数或已有卦码；公历换算用 meihua_time_cast。",
        operation_label_zh="梅花显式起卦",
        family="divination",
        rest_path="/api/divination/meihua/cast",
        default_omit=(
            "meihua.base_hexagram.classical",
            "meihua.changed_hexagram.classical",
            "interpretation.line_oracles",
            "interpretation.traditional_stage_readings",
            "interpretation.traditional_judgement",
            "interpretation.moving_line_oracle",
        ),
        evidence_views_builder=_meihua_cast_views,
        summary_builder=_meihua_summary,
        cli_request_file=True,
    ),
    ToolSpec(
        name="combine_four_gua",
        bind=bind_kwargs(calculate_tongshefa_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "TongSheFaRequest"),
        required_output_fields=("tongshefa",),
        summary=(
            "统摄四卦组合：按实际给定的 taiyin/taiyang/shaoyang/shaoyin "
            "组合左右卦、潜藏与亲和；不实现蓍草十八变或大衍随机起卦，固定默认不是用户起卦。"
        ),
        operation_label_zh="统摄法",
        family="divination",
        rest_path="/api/divination/combine-four-gua",
        uses_astronomy_runtime=False,
        summary_builder=_combine_four_gua_summary,
    ),
    ToolSpec(
        name="liuyao",
        bind=bind_kwargs(calculate_sixyao_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "SixYaoRequest"),
        required_output_fields=("cast", "current_code", "current_hexagram"),
        summary="六爻纳甲：支持摇钱(coin/coins/seed)、已有卦码(gua_code/lines)或时间起卦；可指定用神与日级候选。",
        operation_label_zh="六爻",
        family="divination",
        cpu_bound=True,
        rest_path="/api/divination/liuyao",
        default_omit=(
            "calendar_context",
            "descriptions",
            "current_hexagram.classical",
            "changed_hexagram.classical",
            "liuyao_evidence.lines",
            "liuyao_evidence.fanfu",
            "liuyao_evidence.hidden_spirits",
            "liuyao_evidence.three_harmony",
            "liuyao_evidence.month_model_comparison",
            "liuyao_evidence.timing_candidates",
        ),
        reproducibility=ReproducibilityPolicy(
            random_seed_field="seed",
            seed_condition="method=coin without coins/lines/binary hexagram codes",
        ),
        needs_random_seed=_sixyao_needs_seed,
        evidence_views_builder=_liuyao_views,
        summary_builder=_liuyao_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
    ToolSpec(
        name="canping",
        bind=bind_kwargs(calculate_canping_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "CanpingRequest"),
        required_output_fields=("benming", "numerology_evidence", "canping_timing"),
        summary="邵子参评数：需明确性别，默认卷六日支起数并配子平大运，支持时刻分段查询；日常命格用 bazi_overview。",
        operation_label_zh="邵子参评数",
        family="divination",
        cpu_bound=True,
        rest_path="/api/divination/canping",
        default_omit=(
            "dayun",
            "liunian_series",
            "numerology_evidence.birth_clock",
            "numerology_evidence.pillar_links",
            "canping_timing.schedule_basis",
            "canping_timing.solar_year_context",
        ),
        evidence_views_builder=_canping_views,
        summary_builder=_canping_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
    ToolSpec(
        name="heluo",
        bind=bind_kwargs(calculate_heluo_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "HeluoRequest"),
        required_output_fields=("chart", "numerology_evidence"),
        summary="河洛理数：须明确性别，生成天地数、元堂、先后天卦、大限与流年月日卦序；日常命格用 bazi_overview。",
        operation_label_zh="河洛理数",
        family="divination",
        cpu_bound=True,
        rest_path="/api/divination/heluo",
        default_omit=(
            "dayun",
            "heluo_timing.annual_rows",
            "numerology_evidence.birth_clock",
            "numerology_evidence.pillar_links",
            "solar_term.boundary_context",
            "jiehou_evidence",
            "judge.month_affinity",
            "judge.najia",
            "judge.line_conditions",
            "judge.nayin_fortune",
            "judge.de_ti",
            "judge.qi_phases",
            "judge.seasonal_numbers",
            "judge.body_structure",
            "judge.de_sheng",
            "judge.de_time",
        ),
        reproducibility=ReproducibilityPolicy(),
        evidence_views_builder=_heluo_views,
        summary_builder=_heluo_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
    ToolSpec(
        name="suzhan",
        bind=bind_kwargs(calculate_suzhan_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "SuZhanRequest"),
        required_output_fields=(
            "analysis_context",
            "analysis_type",
            "params",
            "sukuyo",
            "summary",
            "validation",
        ),
        summary="宿占：按日期定农历二十七宿、七曜与T1299事项条文；提供钟时和经纬度可排星图与现代天文28宿。",
        operation_label_zh="宿占",
        family="divination",
        cpu_bound=True,
        rest_path="/api/divination/suzhan",
        default_omit=(
            "chart",
            "astronomy",
            "params",
            "sukuyo.activity_assessment",
            "sukuyo.calendar",
            "sukuyo.palace_reference",
            "sukuyo.directional_travel",
            "sukuyo.six_palace_reference",
            "sukuyo.conjunction_doctrine",
            "sukuyo.special_day_evidence",
            "sukuyo.lower_methods",
            "sukuyo.taibai_direction_reference",
            "sukuyo.lower_mansion_day",
            "sukuyo.calendar_day",
        ),
        output_validators=(_validate_suzhan_clock,),
        evidence_views_builder=_suzhan_views,
        summary_builder=_suzhan_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
    ToolSpec(
        name="interpret_astrology_dice",
        bind=bind_kwargs(calculate_otherbu_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "OtherBuRequest"),
        required_output_fields=("planet", "sign", "house"),
        summary="占星骰解读：解读已掷出的 planet/sign/house(0..11) 符号与喜乐关系；可选时间地点仅作独立天象背景。",
        operation_label_zh="占星骰解读",
        family="divination",
        rest_path="/api/divination/astrology-dice/interpret",
        default_omit=(
            "chart",
            "dice_chart",
            "symbolic_details.symbolic_house_ring",
        ),
        evidence_views_builder=_astrodice_views,
        summary_builder=_astrodice_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
    ToolSpec(
        name="sanshi_combined_chart",
        bind=bind_kwargs(calculate_sanshiunited_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "SanShiUnitedRequest"),
        required_output_fields=(
            "qimen",
            "taiyi",
            "liuren",
            "subresults",
            "synthesis",
        ),
        summary="三式合参：同盘排太乙、六壬与奇门并列五将星门神对应及异文范围；未作联合胜率或吉凶投票。",
        operation_label_zh="三式合参",
        family="divination",
        cpu_bound=True,
        rest_path="/api/divination/sanshi",
        default_omit=(
            "subresults",
            "taiyi.calendar_rules",
            "taiyi.gates",
            "taiyi.long_cycles",
            "taiyi.condition_assessment",
            "taiyi.patterns",
            "taiyi.counter_cycles",
            "taiyi.shiji_derivation",
            "taiyi.determinate_calculation",
            "taiyi.palace_marks",
            "taiyi.center_marks",
            "taiyi.extra_palace_marks",
            "qimen.palaces",
            "qimen.calendar_policy",
            "qimen.assessment",
            "qimen.structure",
            "qimen.fushi_hexagram",
            "qimen.hidden_stems_palace_map",
            "qimen.ju_decision",
            "liuren.twelve_board",
            "liuren.four_lessons",
            "liuren.life_stages",
            "liuren.auxiliary_stars",
            "liuren.month_building_element",
            "liuren.transmission_relations",
            "liuren.branch_relations",
            "liuren.emptiness_evidence",
            "liuren.god_yin",
            "liuren.seasonal_evidence",
            "liuren.day_placement_patterns",
            "liuren.cross_harmony",
            "liuren.transmission_progression",
            "liuren.calendar_policy",
            "liuren.meta",
            "liuren.classification",
            "liuren.overview",
            "synthesis.palace_correspondences",
            "synthesis.noble_source_assessment",
        ),
        output_validators=(validate_ren_anchors,),
        evidence_views_builder=_sanshi_views,
        summary_builder=_sanshi_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
]
