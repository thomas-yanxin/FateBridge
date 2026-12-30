"""Human Design and cross-tradition timeline family Markdown renderers."""

from __future__ import annotations

from collections.abc import Mapping

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.generic import render_generic_value
from fatebridge.application.rendering.primitives import (
    render_epistemic_banner,
    render_markdown_table,
    render_omitted_footer,
)
from fatebridge.application.rendering.vocab import (
    HD_AUTHORITY_ZH,
    HD_TYPE_ZH,
    tr_tool,
)


def render_human_design(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('human_design')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if payload.get("status") == "complete":
        ctx.mark_consumed(payload, "status")

    bg = ctx.take(payload, "bodygraph")
    if isinstance(bg, Mapping):
        t = HD_TYPE_ZH.get(str(bg.get("type") or ""), str(bg.get("type") or ""))
        auth = HD_AUTHORITY_ZH.get(
            str(bg.get("authority") or ""), str(bg.get("authority") or "")
        )
        defn = bg.get("definition")
        def_s = str(defn.get("kind") or "") if isinstance(defn, Mapping) else ""
        lines.append(f"- 类型: {t} | 权威: {auth} | 定义: {def_s}")
        centers = bg.get("centers")
        if isinstance(centers, Mapping):
            defined = [
                k
                for k, v in centers.items()
                if isinstance(v, Mapping) and v.get("status") == "defined"
            ]
            undef = [
                k
                for k, v in centers.items()
                if isinstance(v, Mapping) and v.get("status") == "undefined"
            ]
            lines.append(
                f"- 已定义中心({len(defined)}): {', '.join(defined) or '无'} | 开放中心({len(undef)}): {', '.join(undef) or '无'}"
            )
        extra_bg = {
            k: v
            for k, v in bg.items()
            if k
            not in {
                "type",
                "subtype",
                "authority",
                "motor_to_throat",
                "definition",
                "centers",
            }
            and v not in (None, [], {})
        }
        if extra_bg:
            lines.extend(render_generic_value(extra_bg, ctx, level=heading_level + 1))

    ic = ctx.take(payload, "incarnation_cross")
    if isinstance(ic, Mapping):
        gates = ic.get("gates")
        g_s = "/".join(str(x) for x in gates) if isinstance(gates, list) else ""
        lines.append(f"- 轮回交叉: {ic.get('name','')} ({g_s})")

    vars_obj = ctx.take(payload, "variables")
    if isinstance(vars_obj, Mapping) and vars_obj.get("code"):
        lines.append(f"- 变量代码: {vars_obj['code']}")

    rem = ctx.unconsumed_items(payload)
    if rem:
        extra = render_generic_value(rem, ctx, level=heading_level + 1)
        if extra:
            lines.append("")
            lines.extend(extra)
    footer = render_omitted_footer(payload)
    if footer:
        lines.append(footer)
    return lines


def render_cross_tradition_timeline(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('cross_tradition_timeline')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if payload.get("status") == "complete":
        ctx.mark_consumed(payload, "status")
    events = ctx.take(payload, "events")
    if isinstance(events, list) and events:
        rows: list[list[str]] = []
        for ev in events:
            if not isinstance(ev, Mapping):
                continue
            start = ctx.fmt_timestamp(str(ev.get("at") or ""))[:10]
            end = (
                ctx.fmt_timestamp(str(ev.get("end_at") or ""))[:10]
                if ev.get("end_at")
                else ""
            )
            span = f"{start}~{end}" if end else start
            rows.append(
                [
                    span,
                    str(ev.get("tradition") or "-"),
                    str(ev.get("title_fact") or ev.get("event_kind") or "-"),
                ]
            )
        lines.append("")
        lines.extend(
            render_markdown_table(
                ["时间窗", "体系", "事件"],
                rows,
                max_rows=ctx.max_table_rows,
            )
        )
    rem = ctx.unconsumed_items(payload)
    if rem:
        extra = render_generic_value(rem, ctx, level=heading_level + 1)
        if extra:
            lines.append("")
            lines.extend(extra)
    footer = render_omitted_footer(payload)
    if footer:
        lines.append(footer)
    return lines


def render_sky_calendar(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('sky_calendar')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    ac = ctx.take(payload, "analysis_context")
    if isinstance(ac, Mapping):
        span = f"{ac.get('start_date','')} ~ {ac.get('end_date','')}"
        tz = str(ac.get("timezone") or "")
        lines.append(f"- 时间窗: {span} ({tz})")
    ar = ctx.take(payload, "active_retrogrades_at_start")
    if isinstance(ar, list) and ar:
        lines.append("- 期初逆行: " + ", ".join(str(x) for x in ar))
    ec = ctx.take(payload, "event_counts")
    if isinstance(ec, Mapping) and ec:
        lines.append("- 计数: " + " | ".join(f"{k}:{v}" for k, v in ec.items()))
    ctx.mark_consumed(payload, "events_total_count", "events_truncated")

    events = ctx.take(payload, "events")
    if isinstance(events, list) and events:
        rows: list[list[str]] = []
        for ev in events:
            if not isinstance(ev, Mapping):
                continue
            ts = ctx.fmt_timestamp(str(ev.get("at_local") or ev.get("at_utc") or ""))[
                :16
            ]
            etype = str(ev.get("event_type") or "-")
            body = str(ev.get("body") or ev.get("source") or "-")
            detail = ""
            if ev.get("to_sign") or ev.get("sign_zh"):
                detail = (
                    f"{ev.get('from_sign','')}→{ev.get('sign_zh') or ev.get('to_sign')}"
                )
            elif ev.get("target"):
                detail = f"{ev.get('aspect','')} {ev.get('target')}"
            elif ev.get("phase") or ev.get("kind"):
                detail = str(ev.get("phase") or ev.get("kind"))
            else:
                detail = str(ev.get("description") or ev.get("state") or "-")
            rows.append([ts, etype, body, detail])
        lines.append("")
        lines.extend(
            render_markdown_table(
                ["时刻", "类型", "星体", "详情"],
                rows,
                max_rows=ctx.max_table_rows,
            )
        )

    rem = ctx.unconsumed_items(payload)
    if rem:
        extra = render_generic_value(rem, ctx, level=heading_level + 1)
        if extra:
            lines.append("")
            lines.extend(extra)
    footer = render_omitted_footer(payload)
    if footer:
        lines.append(footer)
    return lines


def render_solar_term_timeline(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('solar_term_timeline')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if ctx.in_batch and "person_info" in ctx.hoisted_subject_keys:
        ctx.mark_consumed(payload, "person_info")
    if ctx.in_batch and "analysis_context" in ctx.hoisted_subject_keys:
        ctx.mark_consumed(payload, "analysis_context")
    jq_list = ctx.take(payload, "jieqi_timeline")
    if isinstance(jq_list, list) and jq_list:
        rows: list[list[str]] = []
        for item in jq_list:
            if not isinstance(item, Mapping):
                continue
            jq = item.get("jieqi")
            name = str(jq.get("name") or "-") if isinstance(jq, Mapping) else "-"
            dt = (
                ctx.fmt_timestamp(str(jq.get("datetime_with_offset") or ""))[:16]
                if isinstance(jq, Mapping)
                else str(item.get("analysis_anchor") or "-")
            )
            ly = item.get("liuyue")
            pillar = str(ly.get("pillar") or "-") if isinstance(ly, Mapping) else "-"
            dgz = str(jq.get("day_ganzhi") or "-") if isinstance(jq, Mapping) else "-"
            rows.append([str(item.get("order") or "-"), name, dt, pillar, dgz])
        lines.append("")
        lines.extend(
            render_markdown_table(
                ["序", "节气", "交节时刻", "流月柱", "日干支"],
                rows,
                max_rows=ctx.max_table_rows,
            )
        )
    rem = ctx.unconsumed_items(payload)
    if rem:
        extra = render_generic_value(rem, ctx, level=heading_level + 1)
        if extra:
            lines.append("")
            lines.extend(extra)
    footer = render_omitted_footer(payload)
    if footer:
        lines.append(footer)
    return lines


def render(
    tool_name: str,
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str] | None:
    if tool_name == "human_design" and "bodygraph" in payload:
        return render_human_design(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "cross_tradition_timeline" and "events" in payload:
        return render_cross_tradition_timeline(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "sky_calendar" and "events" in payload:
        return render_sky_calendar(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "solar_term_timeline" and "jieqi_timeline" in payload:
        return render_solar_term_timeline(
            payload, ctx, title=title, heading_level=heading_level
        )
    return None
