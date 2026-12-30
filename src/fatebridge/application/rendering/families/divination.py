"""Divination (Liuyao, Meihua, etc.) family Markdown renderers."""

from __future__ import annotations

from collections.abc import Mapping

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.generic import render_generic_value
from fatebridge.application.rendering.primitives import (
    render_epistemic_banner,
    render_markdown_table,
    render_omitted_footer,
)
from fatebridge.application.rendering.vocab import tr_tool


def render_liuyao(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('liuyao')}"]
    lines.extend(render_epistemic_banner(payload, ctx))

    cast = ctx.take(payload, "cast")
    if isinstance(cast, Mapping):
        bits = [str(cast.get("method") or ""), str(cast.get("source") or "")]
        lines.append("- " + " | ".join(b for b in bits if b))

    hi = ctx.take(payload, "hexagram_info")
    if isinstance(hi, Mapping):
        gs = hi.get("gua_shen")
        gs_s = (
            f" | 卦身: {gs.get('branch','')}{gs.get('element','')}({gs.get('liuqin','')})"
            if isinstance(gs, Mapping)
            else ""
        )
        lines.append(
            f"- 本宫: {hi.get('current_palace','')}{hi.get('current_palace_element','')}({hi.get('current_position','')}) | "
            f"世{hi.get('shi_line','')}应{hi.get('ying_line','')} | "
            f"变宫: {hi.get('changed_palace','')}{hi.get('changed_palace_element','')}({hi.get('changed_position','')}){gs_s}"
        )

    raw_lines = ctx.take(payload, "lines")
    if isinstance(raw_lines, list) and raw_lines:
        rows: list[list[str]] = []
        for ln in reversed(raw_lines):
            if not isinstance(ln, Mapping):
                continue
            sym = "▅▅▅▅▅" if ln.get("value") == 1 else "▅▅　▅▅"
            chg = "动" if ln.get("change") is True else "-"
            rows.append(
                [
                    str(ln.get("name") or ln.get("position") or "-"),
                    sym,
                    str(ln.get("god") or "-"),
                    str(ln.get("liuqin") or "-"),
                    f"{ln.get('stem','')}{ln.get('branch','')}{ln.get('element','')}",
                    str(ln.get("shi_ying") or "-"),
                    chg,
                ]
            )
        lines.append("")
        lines.extend(
            render_markdown_table(
                ["爻位", "阴阳", "六神", "六亲", "干支五行", "世应", "动静"], rows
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
    if tool_name == "liuyao" and "lines" in payload:
        return render_liuyao(payload, ctx, title=title, heading_level=heading_level)
    return None
