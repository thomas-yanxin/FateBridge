"""Divination tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    OutputContractError,
    ServiceInput,
    ServiceResult,
    ToolSpec,
    has_time_window,
)
from fatebridge.core.reproducibility import ReproducibilityPolicy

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
            f"{prefix}历日宿已按所给钟时和时区计算。排星图及天文宿位需提供完整经纬度。"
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


_MEIHUA_SHARED_OMIT_VIEWS: dict[str, OmitView] = {
    "classical": OmitView(
        paths=("meihua.base_hexagram.classical", "meihua.changed_hexagram.classical"),
        purpose="查看本卦与变卦《周易》经文及传统典籍原文。",
    ),
    "line_oracles": OmitView(
        paths=(
            "interpretation.line_oracles",
            "interpretation.moving_line_oracle",
            "interpretation.traditional_stage_readings",
            "interpretation.traditional_judgement",
        ),
        purpose="查看各爻假想变卦、实际动爻经文参照与传统体用解读。",
    ),
}


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="gua_lookup",
        bind=bind_kwargs(calculate_gua_lookup),
        request_model_loader=request_model_ref(_DIV_REQ, "GuaLookupRequest"),
        required_output_fields=("results",),
        summary="卦象查询：按八卦或六十四卦名、卦码批量查结构，六十四卦附《周易》经文与出处。",
        operation_label_zh="卦象查询",
        family="divination",
        tradition="yijing",
        intent=("reference",),
        input_modes=("reference_lookup",),
        tier="specialized",
        keywords=(
            "卦象查询",
            "周易",
            "八卦",
            "六十四卦",
            "卦辞",
            "象辞",
            "经文",
            "易经",
            "gua",
            "hexagram",
            "yijing",
            "reference",
        ),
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
        tradition="yijing",
        intent=("event_divination",),
        input_modes=("event_clock",),
        tier="primary",
        keywords=(
            "梅花易数",
            "梅花起卦",
            "时间起卦",
            "体用生克",
            "问事",
            "决策",
            "占卜",
            "单事",
            "跳槽",
            "感情",
            "合作",
            "择时",
            "无需生辰",
            "meihua",
            "yijing",
            "decision",
            "divination",
        ),
        rest_path="/api/divination/meihua/time-cast",
        omit_views={
            **_MEIHUA_SHARED_OMIT_VIEWS,
            "rules_and_calendar": OmitView(
                paths=(
                    "calendar_context",
                    "meihua.calendar_policy.solar_term_date_reference",
                    "meihua.calendar_policy.civil_clock_resolution",
                    "meihua.calendar_policy.label_precision.matched_events",
                ),
                purpose="复核起卦历法上下文、节气日参照与钟时解析细节。",
            ),
        },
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
        tradition="yijing",
        intent=("event_divination",),
        input_modes=("explicit_casting",),
        tier="primary",
        keywords=(
            "梅花易数",
            "显式起卦",
            "物数起卦",
            "字数起卦",
            "体用生克",
            "问事",
            "决策",
            "占卜",
            "单事",
            "跳槽",
            "感情",
            "合作",
            "择时",
            "无需生辰",
            "meihua",
            "yijing",
            "decision",
            "divination",
        ),
        rest_path="/api/divination/meihua/cast",
        omit_views=_MEIHUA_SHARED_OMIT_VIEWS,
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
        tradition="yijing",
        intent=("event_divination",),
        input_modes=("explicit_casting",),
        tier="specialized",
        keywords=(
            "统摄法",
            "四卦组合",
            "周易",
            "易经",
            "卦象推演",
            "无需生辰",
            "tongshefa",
            "yijing",
            "hexagram",
        ),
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
        tradition="yijing",
        intent=("event_divination",),
        input_modes=("event_clock", "explicit_casting"),
        tier="primary",
        keywords=(
            "六爻",
            "纳甲",
            "摇钱起卦",
            "铜钱卦",
            "用神",
            "应期",
            "问事",
            "决策",
            "占卜",
            "单事",
            "跳槽",
            "感情",
            "合作",
            "择时",
            "无需生辰",
            "liuyao",
            "yijing",
            "decision",
            "divination",
        ),
        cpu_bound=True,
        rest_path="/api/divination/liuyao",
        omit_views={
            "lines": OmitView(
                paths=(
                    "liuyao_evidence.lines",
                    "liuyao_evidence.fanfu",
                    "liuyao_evidence.hidden_spirits",
                    "liuyao_evidence.three_harmony",
                ),
                purpose="展开六爻逐爻证据、反吟伏吟、伏神与三合局详情。",
            ),
            "timing_candidates": OmitView(
                paths=("liuyao_evidence.timing_candidates",),
                purpose="展开应期日级候选时间窗口。",
            ),
            "classical_and_calendar": OmitView(
                paths=(
                    "descriptions",
                    "calendar_context",
                    "current_hexagram.classical",
                    "changed_hexagram.classical",
                ),
                purpose="查看本变卦《周易》卦辞、象曰、完整经典卦象及起卦历法上下文。",
            ),
            "month_model_comparison": OmitView(
                paths=("liuyao_evidence.month_model_comparison",),
                purpose="查看节气交界日前后月建口径比较证据（仅跨节气窗口适用）。",
            ),
        },
        reproducibility=ReproducibilityPolicy(
            random_seed_field="seed",
            seed_condition="method=coin without coins/lines/binary hexagram codes",
        ),
        needs_random_seed=_sixyao_needs_seed,
        summary_builder=_liuyao_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
    ToolSpec(
        name="canping",
        bind=bind_kwargs(calculate_canping_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "CanpingRequest"),
        required_output_fields=("benming", "numerology_evidence", "canping_timing"),
        summary="邵子参评数：需明确性别，默认卷六日支起数并配子平大运，支持时刻分段查询。",
        operation_label_zh="邵子参评数",
        family="divination",
        tradition="yijing",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        tier="primary",
        keywords=(
            "邵子参评数",
            "参评数",
            "纳音",
            "子平大运",
            "命盘",
            "流年",
            "大运",
            "canping",
            "yijing",
            "natal",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/divination/canping",
        omit_views={
            "periods": OmitView(
                paths=("dayun",),
                purpose="展开全部大运分段与配运明细。",
                unomit_when=has_time_window,
            ),
            "annual_series": OmitView(
                paths=("liunian_series",),
                purpose="查看逐岁流年参评数序列（支持 window_start / window_end 区间过滤）。",
                unomit_when=has_time_window,
            ),
            "timing_policy": OmitView(
                paths=(
                    "numerology_evidence.birth_clock",
                    "numerology_evidence.pillar_links",
                    "canping_timing.schedule_basis",
                    "canping_timing.solar_year_context",
                ),
                purpose="复核出生钟面、起月起时链路、配运原句依据与立春年界上下文。",
            ),
        },
        summary_builder=_canping_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
    ToolSpec(
        name="heluo",
        bind=bind_kwargs(calculate_heluo_analysis),
        request_model_loader=request_model_ref(_DIV_REQ, "HeluoRequest"),
        required_output_fields=("chart", "numerology_evidence"),
        summary="河洛理数：须明确性别，生成天地数、元堂、先后天卦、大限与流年月日卦序。",
        operation_label_zh="河洛理数",
        family="divination",
        tradition="yijing",
        intent=("natal", "timing"),
        input_modes=("birth_timed",),
        tier="primary",
        keywords=(
            "河洛理数",
            "河洛",
            "先天卦",
            "后天卦",
            "元堂",
            "大限",
            "流年",
            "命盘",
            "heluo",
            "yijing",
            "natal",
            "timing",
        ),
        cpu_bound=True,
        rest_path="/api/divination/heluo",
        omit_views={
            "periods": OmitView(
                paths=("dayun",),
                purpose="展开河洛先后天大限全量序列。",
                unomit_when=has_time_window,
            ),
            "annual_timeline": OmitView(
                paths=("heluo_timing.annual_rows",),
                purpose="查看逐年流年卦序（支持 window_start / window_end 区间过滤）。",
                unomit_when=has_time_window,
            ),
            "najia": OmitView(
                paths=("judge.najia", "judge.line_conditions"),
                purpose="展开河洛纳甲配干支与逐爻条件明细。",
            ),
            "body_relations": OmitView(
                paths=(
                    "judge.month_affinity",
                    "judge.nayin_fortune",
                    "judge.de_ti",
                    "judge.qi_phases",
                    "judge.seasonal_numbers",
                    "judge.body_structure",
                    "judge.de_sheng",
                    "judge.de_time",
                ),
                purpose="展开卦属月、纳音、得体得生得时与气数节候评判明细。",
            ),
            "calendar_basis": OmitView(
                paths=(
                    "numerology_evidence.birth_clock",
                    "numerology_evidence.pillar_links",
                    "solar_term.boundary_context",
                    "jiehou_evidence",
                ),
                purpose="复核出生钟时、起月起时链路与节候边界证据。",
            ),
        },
        reproducibility=ReproducibilityPolicy(),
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
        tradition="sukuyo",
        intent=("natal", "event_divination"),
        input_modes=("birth_date_only", "event_clock"),
        tier="primary",
        keywords=(
            "宿占",
            "宿曜",
            "二十七宿",
            "七曜",
            "日宿",
            "择日",
            "今日运势",
            "日常宜忌",
            "未知时辰",
            "无需生时",
            "suzhan",
            "sukuyo",
        ),
        cpu_bound=True,
        rest_path="/api/divination/suzhan",
        omit_views={
            "diagram": OmitView(
                paths=("chart", "params"),
                purpose="展开宿占对应时刻的天象星图与星图参数。",
            ),
            "astronomy": OmitView(
                paths=("astronomy",),
                purpose="展开现代天文 28 宿与月相参考坐标。",
            ),
            "activity_and_doctrines": OmitView(
                paths=(
                    "sukuyo.activity_assessment",
                    "sukuyo.directional_travel",
                    "sukuyo.six_palace_reference",
                    "sukuyo.conjunction_doctrine",
                    "sukuyo.special_day_evidence",
                    "sukuyo.lower_methods",
                    "sukuyo.taibai_direction_reference",
                    "sukuyo.lower_mansion_day",
                ),
                purpose="展开T1299宜忌事项、出行方位、六宫及宿曜合宿杂法条文。",
            ),
            "calendar_basis": OmitView(
                paths=(
                    "sukuyo.calendar",
                    "sukuyo.calendar_day",
                    "sukuyo.palace_reference",
                ),
                purpose="复核公历转农历、历日候选与二十七宿宫位参考。",
            ),
        },
        output_validators=(_validate_suzhan_clock,),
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
        tradition="western",
        intent=("event_divination",),
        input_modes=("explicit_casting",),
        tier="primary",
        keywords=(
            "占星骰子",
            "骰子",
            "星骰",
            "占星",
            "问事",
            "决策",
            "占卜",
            "单事",
            "无需生辰",
            "astrodice",
            "western",
            "decision",
            "divination",
        ),
        rest_path="/api/divination/astrology-dice/interpret",
        omit_views={
            "astronomical_context": OmitView(
                paths=("chart",),
                purpose="展开可选起卦时刻与地点的独立天象背景盘。",
            ),
            "dice_diagram": OmitView(
                paths=("dice_chart", "symbolic_details.symbolic_house_ring"),
                purpose="查看星骰整宫示意盘与符号宫环（无真实度数与相位）。",
            ),
        },
        summary_builder=_astrodice_summary,
        batch_policy=BatchInputPolicy(subject_mode="date_clock"),
    ),
]
