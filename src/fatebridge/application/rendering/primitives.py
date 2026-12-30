"""Shared Markdown rendering primitives across all divination and astrology families."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.vocab import (
    ASPECT_ZH,
    BODY_ZH,
    ELEM_ZH,
    PILLAR_ZH,
    SIGN_ZH,
    STATUS_ZH,
    tr_aspect,
    tr_body,
    tr_sign,
)


def _escape_cell(value: str) -> str:
    return value.replace("\n", " ").replace("|", "\\|").strip()


def render_markdown_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    max_rows: int | None = None,
    overflow_hint: str | None = None,
) -> list[str]:
    """Render a compact Markdown pipe table with optional row truncation guard."""
    if not headers or not rows:
        return []
    lines = [
        "| " + " | ".join(_escape_cell(h) for h in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    limit = max_rows if max_rows is not None and max_rows > 0 else len(rows)
    shown = rows[:limit]
    for row in shown:
        lines.append("| " + " | ".join(_escape_cell(c) for c in row) + " |")
    if len(rows) > limit:
        hint = overflow_hint or "请收窄时间窗或使用 fields 投影"
        lines.append(f"> 已显示前 {limit} 条，共 {len(rows)} 条；{hint}")
    return lines


def render_epistemic_banner(
    payload: Mapping[str, object],
    ctx: RenderContext | None = None,
) -> list[str]:
    """Render mandatory top-level epistemic honesty warnings (never silently dropped)."""
    notes: list[str] = []
    status = payload.get("status")
    if isinstance(status, str) and status != "complete":
        label = STATUS_ZH.get(status, status)
        notes.append(f"状态: {label} ({status})")
        if ctx is not None:
            ctx.mark_consumed(payload, "status")
    unavailable = payload.get("unavailable_fields")
    if isinstance(unavailable, list) and unavailable:
        items = ", ".join(str(x) for x in unavailable[:12])
        if len(unavailable) > 12:
            items += f" 等共{len(unavailable)}项"
        notes.append(f"缺失字段: {items}")
        if ctx is not None:
            ctx.mark_consumed(payload, "unavailable_fields")
    conflicts = payload.get("conflicts")
    if isinstance(conflicts, list) and conflicts:
        parts: list[str] = []
        for c in conflicts[:8]:
            if isinstance(c, Mapping):
                desc = (
                    c.get("summary")
                    or c.get("message")
                    or c.get("field")
                    or c.get("topic")
                    or c.get("kind")
                    or str(dict(c))
                )
                parts.append(str(desc))
            else:
                parts.append(str(c))
        if len(conflicts) > 8:
            parts.append(f"等共{len(conflicts)}项")
        notes.append("流派冲突: " + "; ".join(parts))
        if ctx is not None:
            ctx.mark_consumed(payload, "conflicts")
    meta = payload.get("run_metadata")
    if isinstance(meta, Mapping):
        if meta.get("engine_is_approximate") is True:
            model = meta.get("ephemeris_model") or "approximate"
            notes.append(f"近似星历: {model} (未加载高精度星历)")
        warnings = meta.get("warnings")
        if isinstance(warnings, list) and warnings:
            notes.append("警告: " + ", ".join(str(w) for w in warnings))
        replay = meta.get("replay_overrides")
        if isinstance(replay, Mapping) and replay:
            kv = ", ".join(f"{k}={v}" for k, v in replay.items())
            notes.append(f"回放覆盖: {kv}")
        next_tools = meta.get("next_tools")
        if isinstance(next_tools, list) and next_tools:
            notes.append("建议后续工具: " + ", ".join(str(t) for t in next_tools))
        result_status = meta.get("result_status")
        if isinstance(result_status, str) and result_status != "complete":
            notes.append(f"结果状态: {STATUS_ZH.get(result_status, result_status)}")
        if meta.get("has_conflicts") is True and not conflicts:
            notes.append("存在流派冲突（请移除 fields 限制或查 conflicts 字段）")
    if not notes:
        return []
    return ["> 注意: " + " | ".join(notes)]


def render_omitted_footer(payload: Mapping[str, object]) -> str | None:
    """Render a single-line footer listing omitted expandable views and fields."""
    meta = payload.get("run_metadata")
    if not isinstance(meta, Mapping):
        return None
    parts: list[str] = []
    ov = meta.get("omitted_views")
    if isinstance(ov, Mapping) and ov:
        parts.append("可展开视图: " + ", ".join(str(k) for k in ov.keys()))
    elif isinstance(ov, list) and ov:
        parts.append("可展开视图: " + ", ".join(str(x) for x in ov))
    of = meta.get("omitted_fields")
    if isinstance(of, list) and of:
        parts.append("省略字段: " + ", ".join(str(x) for x in of[:10]))
    if not parts:
        return None
    return "> " + " | ".join(parts)


def render_four_pillars_table(
    four_pillars: Mapping[str, object],
    *,
    ten_gods: Mapping[str, object] | None = None,
) -> list[str]:
    """Render a concise 4-pillar table with optional ten-gods and hidden stems."""
    headers = (
        ["柱", "天干(十神)", "地支", "藏干(十神)"]
        if isinstance(ten_gods, Mapping)
        else ["柱", "天干", "地支"]
    )
    rows: list[list[str]] = []
    for col in ("year", "month", "day", "hour"):
        p = four_pillars.get(col)
        cn = PILLAR_ZH[col]
        if not isinstance(p, Mapping):
            rows.append([cn, "-", "-", "-"] if len(headers) == 4 else [cn, "-", "-"])
            continue
        stem = str(p.get("stem") or "-")
        branch = str(p.get("branch") or "-")
        if isinstance(ten_gods, Mapping):
            raw_items = ten_gods.get(col)
            stem_tg = "日主" if col == "day" else "-"
            hiddens: list[str] = []
            if isinstance(raw_items, list):
                for item in raw_items:
                    if not isinstance(item, Mapping):
                        continue
                    pos = str(item.get("position") or "")
                    tg_name = str(item.get("ten_god") or "")
                    ch = str(item.get("character") or "")
                    if pos.endswith("_stem") and tg_name:
                        stem_tg = tg_name
                    elif "hidden" in pos and ch:
                        hiddens.append(f"{ch}({tg_name})" if tg_name else ch)
            stem_cell = f"{stem}({stem_tg})" if stem != "-" else "-"
            rows.append([cn, stem_cell, branch, ", ".join(hiddens) or "-"])
        else:
            rows.append([cn, stem, branch])
    return render_markdown_table(headers, rows)


def format_element_dist(dist: Mapping[str, object]) -> str:
    parts: list[str] = []
    for k, v in dist.items():
        if v is None:
            continue
        lbl = ELEM_ZH.get(str(k).lower(), str(k))
        if isinstance(v, (int, float)):
            num = f"{v:.1f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
            parts.append(f"{lbl}{num}%" if isinstance(v, float) else f"{lbl}{num}")
        else:
            parts.append(f"{lbl}{v}")
    return " ".join(parts)


def render_planets_table(
    planets: Sequence[object],
    ctx: RenderContext,
    *,
    include_dignity: bool = False,
) -> list[str]:
    """Render a compact Western/Vedic planet positions table."""
    has_speed = any(
        isinstance(p, Mapping) and p.get("longitude_speed") is not None for p in planets
    )
    has_decl = any(
        isinstance(p, Mapping) and p.get("declination") is not None for p in planets
    )
    has_dig = include_dignity or any(
        isinstance(p, Mapping)
        and isinstance(p.get("dignity"), Mapping)
        and p["dignity"].get("state") not in (None, "other", "not_assigned")
        for p in planets
    )
    headers = ["星体", "星座度数", "宫位"]
    if has_speed:
        headers.append("速度")
    if has_decl:
        headers.append("赤纬")
    if has_dig:
        headers.append("尊贵")
    headers.append("状态")

    rows: list[list[str]] = []
    for item in planets:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("label_zh") or tr_body(item.get("id") or ""))
        sign = str(item.get("sign_zh") or tr_sign(item.get("sign") or ""))
        sign = sign.removesuffix("座")
        deg_raw = item.get("degree_in_sign")
        if isinstance(deg_raw, (int, float)) and not isinstance(deg_raw, bool):
            pos_str = f"{sign} {ctx.fmt_deg(float(deg_raw))}"
        elif isinstance(item.get("longitude"), (int, float)):
            pos_str = f"{sign} {ctx.fmt_deg(float(item['longitude']))}"
        else:
            pos_str = sign or "-"
        house_val = item.get("house")
        house_str = f"{house_val}宫" if house_val is not None else "-"
        row = [name, pos_str, house_str]
        if has_speed:
            sp = item.get("longitude_speed")
            row.append(
                f"{sp:+.2f}°/d"
                if isinstance(sp, (int, float)) and not isinstance(sp, bool)
                else "-"
            )
        if has_decl:
            dc = item.get("declination")
            row.append(
                f"{dc:+.2f}°"
                if isinstance(dc, (int, float)) and not isinstance(dc, bool)
                else "-"
            )
        if has_dig:
            dig = item.get("dignity")
            if isinstance(dig, Mapping):
                st = str(dig.get("state") or "")
                from fatebridge.application.rendering.vocab import DIGNITY_ZH

                row.append(DIGNITY_ZH.get(st, st) or "-")
            elif dig is not None:
                row.append(str(dig))
            else:
                row.append("-")
        flags: list[str] = []
        if item.get("retrograde") is True:
            flags.append("R逆行")
        if item.get("stationary") is True:
            flags.append("S停滞")
        if item.get("out_of_bounds") is True:
            flags.append("OOB越界")
        if item.get("combust") is True:
            flags.append("焦伤")
        row.append(" ".join(flags) or "-")
        rows.append(row)
    return render_markdown_table(headers, rows, max_rows=ctx.max_table_rows)


def render_aspects_inline(
    aspects: Sequence[object],
    ctx: RenderContext,
    *,
    max_items: int = 40,
) -> str:
    """Format an aspect list as a single dense, readable middle-dot line."""
    parts: list[str] = []
    for item in aspects[:max_items]:
        if not isinstance(item, Mapping):
            parts.append(str(item))
            continue
        src = str(
            item.get("source_label")
            or BODY_ZH.get(str(item.get("source") or ""), str(item.get("source") or ""))
        )
        tgt = str(
            item.get("target_label")
            or BODY_ZH.get(str(item.get("target") or ""), str(item.get("target") or ""))
        )
        asp = ASPECT_ZH.get(
            str(item.get("aspect") or "").lower(),
            tr_aspect(item.get("aspect") or ""),
        )
        orb = item.get("orb")
        orb_str = (
            f"({ctx.fmt_float(float(orb), 2)}°)"
            if isinstance(orb, (int, float)) and not isinstance(orb, bool)
            else ""
        )
        applying = item.get("applying")
        app_str = "入" if applying is True else ("出" if applying is False else "")
        parts.append(f"{src}{asp}{tgt}{orb_str}{app_str}")
    text = " · ".join(parts)
    if len(aspects) > max_items:
        text += f" …(共{len(aspects)}条)"
    return text


def render_matrix_table(
    row_labels: Sequence[str],
    col_labels: Sequence[str],
    matrix: Sequence[Sequence[object]],
    *,
    row_totals: Sequence[object] | None = None,
    corner: str = "",
) -> list[str]:
    """Render a compact 2D numeric matrix as a Markdown table."""
    headers = [corner, *col_labels]
    if row_totals is not None:
        headers.append("合计")
    rows: list[list[str]] = []
    for idx, (rlabel, rvals) in enumerate(zip(row_labels, matrix, strict=False)):
        row = [rlabel, *(str(v) if v is not None else "-" for v in rvals)]
        if row_totals is not None:
            tot = row_totals[idx] if idx < len(row_totals) else "-"
            row.append(str(tot) if tot is not None else "-")
        rows.append(row)
    return render_markdown_table(headers, rows)


def format_sign_degree(obj: Mapping[str, object], ctx: RenderContext) -> str:
    sign = str(
        obj.get("sign_zh") or SIGN_ZH.get(str(obj.get("sign") or "").lower(), "")
    ).removesuffix("座")
    deg = obj.get("degree_in_sign")
    if isinstance(deg, (int, float)) and not isinstance(deg, bool):
        return f"{sign}{ctx.fmt_deg(float(deg))}"
    lon = obj.get("longitude")
    if isinstance(lon, (int, float)) and not isinstance(lon, bool):
        return f"{sign}{ctx.fmt_deg(float(lon))}"
    return sign or "-"
