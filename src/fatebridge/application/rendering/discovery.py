"""Compact Markdown rendering for discover_tools / fatebridge discover / GET /api/tools."""

from __future__ import annotations

from collections.abc import Mapping

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.generic import render_generic_value
from fatebridge.application.rendering.primitives import render_markdown_table


def _fmt_input_modes(item: Mapping[str, object]) -> str:
    raw = item.get("input_modes")
    if isinstance(raw, list) and raw:
        return ", ".join(str(x) for x in raw)
    single = item.get("input_mode")
    return str(single) if single else "-"


def _fmt_schema_type(prop: Mapping[str, object]) -> str:
    raw_type = prop.get("type")
    if isinstance(raw_type, list):
        non_null = [str(t) for t in raw_type if t != "null"]
        has_null = "null" in raw_type
        base = "|".join(non_null) if non_null else "any"
        return f"{base}?" if has_null else base
    if isinstance(raw_type, str) and raw_type:
        return raw_type
    any_of = prop.get("anyOf")
    if isinstance(any_of, list) and any_of:
        parts: list[str] = []
        has_null = False
        for entry in any_of:
            if not isinstance(entry, Mapping):
                continue
            t = entry.get("type")
            if t == "null":
                has_null = True
                continue
            if isinstance(t, str) and t:
                if t not in parts:
                    parts.append(t)
            elif "$ref" in entry:
                ref = str(entry["$ref"]).rsplit("/", 1)[-1]
                if ref not in parts:
                    parts.append(ref)
        base = "|".join(parts) if parts else "any"
        return f"{base}?" if has_null else base
    if "$ref" in prop:
        return str(prop["$ref"]).rsplit("/", 1)[-1]
    return "-"


def _fmt_tradition_profile(text: str) -> tuple[str, str]:
    """Split '简介 [mode1,mode2]' into (简介, 'mode1, mode2')."""
    if text.endswith("]") and " [" in text:
        desc, modes_raw = text.rsplit(" [", 1)
        modes = modes_raw[:-1].replace(",", ", ")
        return desc.strip(), modes
    return text, "-"


def _render_brief_card(item: Mapping[str, object]) -> list[str]:
    name = str(item.get("tool") or item.get("name") or "")
    summary = str(item.get("summary") or item.get("description") or "")
    lines = [f"## {name}"]
    if summary:
        lines.append(summary)
    meta: list[str] = []
    for k in ("family", "tradition", "epistemic_class", "batch_binding"):
        v = item.get(k)
        if v:
            meta.append(f"{k}: {v}")
    im = _fmt_input_modes(item)
    if im != "-":
        meta.append(f"input_modes: {im}")
    intent = item.get("intent")
    if isinstance(intent, list) and intent:
        meta.append("intent: " + ", ".join(str(x) for x in intent))
    if meta:
        lines.append("- " + " | ".join(meta))

    inp = item.get("input")
    if isinstance(inp, Mapping) and inp:
        parts = [f"{k}: {v}" for k, v in inp.items() if v not in (None, "", [], {})]
        if parts:
            lines.append("- 入参: " + " | ".join(parts))

    out_shape = item.get("output_shape")
    if isinstance(out_shape, Mapping) and out_shape:
        lines.append("- 输出字段: " + ", ".join(str(k) for k in out_shape.keys()))
    elif isinstance(out_shape, list) and out_shape:
        lines.append("- 输出字段: " + ", ".join(str(x) for x in out_shape))

    ev = item.get("evidence_views")
    if isinstance(ev, Mapping) and ev:
        lines.append("- 可展开视图: " + ", ".join(str(k) for k in ev.keys()))
    elif isinstance(ev, list) and ev:
        lines.append("- 可展开视图: " + ", ".join(str(x) for x in ev))

    nt = item.get("next_tools")
    if isinstance(nt, list) and nt:
        lines.append("- 建议后续: " + ", ".join(str(x) for x in nt))
    return lines


def render_discovery_output(payload: Mapping[str, object]) -> str:
    """Render a capability discovery manifest into concise Markdown."""
    ctx = RenderContext(max_table_rows=100)
    lines: list[str] = ["# FateBridge 工具目录"]

    total = payload.get("total_tools") or payload.get("count")
    detail = payload.get("detail")
    header_parts: list[str] = []
    if total is not None:
        header_parts.append(f"工具数: {total}")
    if detail is not None:
        header_parts.append(f"详细度: {detail}")
    families = payload.get("families")
    if isinstance(families, Mapping):
        fam_str = ", ".join(f"{k}({v})" for k, v in families.items())
        header_parts.append(f"分类: {fam_str}")
    if header_parts:
        lines.append("- " + " | ".join(header_parts))

    tools = payload.get("tools")
    if isinstance(tools, list) and tools:
        if detail == "brief" and len(tools) <= 6:
            for item in tools:
                if isinstance(item, Mapping):
                    lines.append("")
                    lines.extend(_render_brief_card(item))
            return "\n".join(lines).strip()

        if detail in (None, "brief", "summary") and len(tools) > 1:
            rows: list[list[str]] = []
            for item in tools:
                if not isinstance(item, Mapping):
                    continue
                name = str(item.get("tool") or item.get("name") or "")
                fam = str(item.get("family") or "-")
                im = _fmt_input_modes(item)
                summary = str(item.get("summary") or item.get("description") or "")
                if len(summary) > 48:
                    summary = summary[:47] + "…"
                if detail == "brief":
                    ev = item.get("evidence_views")
                    ev_s = (
                        ", ".join(str(k) for k in ev.keys())
                        if isinstance(ev, Mapping) and ev
                        else (
                            ", ".join(str(x) for x in ev)
                            if isinstance(ev, list) and ev
                            else "-"
                        )
                    )
                    rows.append(
                        [
                            name,
                            fam,
                            im,
                            f"{summary} [视图: {ev_s}]" if ev_s != "-" else summary,
                        ]
                    )
                else:
                    rows.append([name, fam, im, summary])
            lines.append("")
            lines.extend(
                render_markdown_table(
                    [
                        "工具",
                        "分类",
                        "输入模式",
                        "视图/摘要" if detail == "brief" else "摘要",
                    ],
                    rows,
                    max_rows=100,
                )
            )
            return "\n".join(lines).strip()

        # Detailed per-tool cards (full or single brief/summary)
        for item in tools:
            if not isinstance(item, Mapping):
                continue
            if detail == "brief":
                lines.append("")
                lines.extend(_render_brief_card(item))
                continue
            name = str(item.get("tool") or item.get("name") or "")
            summary = str(item.get("summary") or item.get("description") or "")
            lines.append("")
            lines.append(f"## {name}")
            if summary:
                lines.append(summary)
            meta_parts: list[str] = []
            for k in ("family", "tradition", "epistemic_class", "rest_path"):
                v = item.get(k)
                if v:
                    meta_parts.append(f"{k}: {v}")
            im = _fmt_input_modes(item)
            if im != "-":
                meta_parts.append(f"input_modes: {im}")
            if isinstance(item.get("intent"), list) and item["intent"]:
                meta_parts.append(
                    "intent: " + ", ".join(str(x) for x in item["intent"])
                )
            if meta_parts:
                lines.append("- " + " | ".join(meta_parts))
            req_fields = item.get("required") or item.get("required_fields")
            if isinstance(req_fields, list) and req_fields:
                lines.append("- 必填参数: " + ", ".join(str(x) for x in req_fields))
            ev = item.get("evidence_views") or item.get("omit_views")
            if isinstance(ev, Mapping) and ev:
                lines.append("- 可展开视图: " + ", ".join(str(k) for k in ev.keys()))
            elif isinstance(ev, list) and ev:
                lines.append("- 可展开视图: " + ", ".join(str(x) for x in ev))
            out_shape = item.get("output_shape")
            if isinstance(out_shape, Mapping) and out_shape:
                lines.append(
                    "- 输出字段: " + ", ".join(str(k) for k in out_shape.keys())
                )
            out_fields = item.get("output_fields")
            if isinstance(out_fields, list) and out_fields:
                lines.append(
                    "- 顶层输出: " + ", ".join(str(x) for x in out_fields[:25])
                )
            ex = item.get("example_input")
            if isinstance(ex, Mapping) and ex:
                ex_bits = [f"{k}={v}" for k, v in list(ex.items())[:10]]
                if len(ex) > 10:
                    ex_bits.append(f"等{len(ex)}项")
                lines.append("- 示例入参: " + ", ".join(ex_bits))
            params = item.get("parameters") or item.get("input_schema")
            if isinstance(params, Mapping):
                props = params.get("properties")
                req_set = (
                    set(params["required"])
                    if isinstance(params.get("required"), list)
                    else set()
                )
                if isinstance(props, Mapping) and props:
                    prows: list[list[str]] = []
                    for pk, pv in props.items():
                        if not isinstance(pv, Mapping):
                            continue
                        ptype = _fmt_schema_type(pv)
                        desc = str(pv.get("description") or "").replace("\n", " ")
                        enum_vals = pv.get("enum")
                        if isinstance(enum_vals, list) and enum_vals:
                            enum_s = "/".join(str(e) for e in enum_vals[:8])
                            if len(enum_vals) > 8:
                                enum_s += "/…"
                            desc = f"{desc} [{enum_s}]" if desc else f"[{enum_s}]"
                        if len(desc) > 64:
                            desc = desc[:63] + "…"
                        prows.append(
                            [
                                str(pk),
                                "是" if pk in req_set else "-",
                                ptype,
                                desc or "-",
                            ]
                        )
                    lines.extend(
                        render_markdown_table(
                            ["参数", "必填", "类型", "说明"],
                            prows,
                            max_rows=80,
                        )
                    )
        return "\n".join(lines).strip()

    # Compact overview with merged traditions table
    by_intent = payload.get("by_intent")
    if isinstance(by_intent, Mapping) and by_intent:
        counts = payload.get("counts")
        if isinstance(counts, Mapping) and counts:
            lines.append("- 计数: " + " | ".join(f"{k}:{v}" for k, v in counts.items()))
        lines.append("")
        lines.append("## 路由索引 (intent -> tradition)")
        for intent, trads in by_intent.items():
            if not isinstance(trads, Mapping):
                continue
            parts: list[str] = []
            for trad, names in trads.items():
                if isinstance(names, list) and names:
                    parts.append(f"{trad}[{', '.join(str(n) for n in names)}]")
            if parts:
                lines.append(f"- **{intent}**: " + " · ".join(parts))

        traditions = payload.get("traditions")
        profiles = payload.get("tradition_profiles")
        if isinstance(traditions, Mapping) or isinstance(profiles, Mapping):
            t_map = traditions if isinstance(traditions, Mapping) else {}
            p_map = profiles if isinstance(profiles, Mapping) else {}
            ordered_keys = list(dict.fromkeys([*t_map.keys(), *p_map.keys()]))
            trows: list[list[str]] = []
            for tk in ordered_keys:
                cnt = str(t_map.get(tk, "-"))
                raw_prof = str(p_map.get(tk) or "")
                desc, modes = (
                    _fmt_tradition_profile(raw_prof) if raw_prof else ("-", "-")
                )
                trows.append([str(tk), cnt, desc, modes])
            if trows:
                lines.append("")
                lines.append("## 体系概览")
                lines.extend(
                    render_markdown_table(["体系", "工具数", "简介", "输入模式"], trows)
                )

        input_modes = payload.get("input_modes")
        if isinstance(input_modes, Mapping) and input_modes:
            lines.append("")
            lines.append(
                "- 输入模式统计: "
                + ", ".join(f"{k}({v})" for k, v in input_modes.items())
            )

        rest = {
            k: v
            for k, v in payload.items()
            if k
            not in {
                "total_tools",
                "count",
                "counts",
                "detail",
                "families",
                "by_intent",
                "traditions",
                "tradition_profiles",
                "input_modes",
                "matched_count",
            }
        }
        if rest:
            lines.extend(render_generic_value(rest, ctx, level=2))
        return "\n".join(lines).strip()

    lines.append("")
    lines.extend(render_generic_value(payload, ctx, level=2))
    return "\n".join(lines).strip()
