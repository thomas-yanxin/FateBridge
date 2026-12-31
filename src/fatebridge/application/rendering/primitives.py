"""Shared Markdown rendering primitives across all divination and astrology families."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol, TypeGuard

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.vocab import (
    ASPECT_ZH,
    BODY_ZH,
    DIGNITY_ZH,
    ELEM_ZH,
    GENDER_ZH,
    PILLAR_ZH,
    SIGN_ZH,
    STATUS_ZH,
    ZI_HOUR_POLICY_ZH,
    tr_aspect,
    tr_body,
    tr_sign,
    tr_tool,
)
from fatebridge.utils.birth_input import XINJIANG_CLOCK_WARNING


def is_real_number(value: object) -> TypeGuard[int | float]:
    """Return True for int/float values excluding bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class _FallbackRenderer(Protocol):
    def __call__(
        self, value: object, ctx: RenderContext, *, level: int = 2
    ) -> list[str]: ...


def fmt_num_deg(value: object, ctx: RenderContext, ndigits: int = 2) -> str:
    """Format a numeric degree value with suffix or return '-'."""
    return f"{ctx.fmt_float(float(value), ndigits)}°" if is_real_number(value) else "-"


def render_tool_header(
    tool_name: str,
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
    consume_complete_status: bool = False,
    consume_hoisted: Sequence[str] = (),
) -> list[str]:
    """Render the tool heading, epistemic banner, and consume hoisted/complete keys."""
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool(tool_name)}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if consume_complete_status and payload.get("status") == "complete":
        ctx.mark_consumed(payload, "status")
    if ctx.in_batch and consume_hoisted:
        for key in consume_hoisted:
            if key in ctx.hoisted_subject_keys:
                ctx.mark_consumed(payload, key)
    return lines


def finish_tool_render(
    lines: list[str],
    payload: Mapping[str, object],
    ctx: RenderContext,
    heading_level: int,
    render_fallback: _FallbackRenderer,
) -> list[str]:
    """Append unconsumed keys via render_fallback and the omitted-view footer."""
    rem = ctx.unconsumed_items(payload)
    if rem:
        extra = render_fallback(rem, ctx, level=heading_level + 1)
        if extra:
            lines.append("")
            lines.extend(extra)
    footer = render_omitted_footer(payload)
    if footer:
        lines.append(footer)
    return lines


def render_kv_bullets(
    items: Sequence[str | tuple[str, object] | None],
    *,
    sep: str = " | ",
    prefix: str = "- ",
) -> list[str]:
    """Format non-empty text/key-value items into a single compact bullet line."""
    parts: list[str] = []
    for item in items:
        if isinstance(item, tuple):
            label, value = item
            if value not in (None, ""):
                parts.append(f"{label}: {value}")
        elif item:
            parts.append(item)
    return [prefix + sep.join(parts)] if parts else []


def render_table_section(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    title: str | None = None,
    heading_level: int = 2,
    max_rows: int | None = None,
    overflow_hint: str | None = None,
    leading_blank: bool = True,
) -> list[str]:
    """Render an optional titled Markdown table section."""
    if not headers or not rows:
        return []
    out: list[str] = [""] if leading_blank else []
    if title:
        out.append(f"{'#' * min(heading_level, 4)} {title}")
    out.extend(
        render_markdown_table(
            headers, rows, max_rows=max_rows, overflow_hint=overflow_hint
        )
    )
    return out


def render_person_summary(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    detailed: bool = False,
) -> str | None:
    """Consume person_info and format a summary bullet unless hoisted in a batch."""
    pi = ctx.take(payload, "person_info")
    if not isinstance(pi, Mapping):
        return None
    if ctx.in_batch and "person_info" in ctx.hoisted_subject_keys:
        return None
    if not detailed:
        bits = [
            str(pi.get(k))
            for k in ("birth_datetime", "birth_place", "birth_timezone")
            if pi.get(k)
        ]
        return "- " + " | ".join(bits) if bits else None
    parts: list[str] = []
    g = GENDER_ZH.get(str(pi.get("gender") or ""), "")
    if g:
        parts.append(g)
    bdt = pi.get("birth_datetime")
    if bdt:
        parts.append(f"出生 {bdt}")
    ndt = pi.get("normalized_birth_datetime")
    if ndt and ndt != bdt:
        parts.append(f"真太阳时 {ndt}")
    place = pi.get("birth_place")
    if place:
        parts.append(str(place))
    ta = pi.get("time_adjustment")
    if isinstance(ta, Mapping) and ta.get("applied") is True:
        total = ta.get("total_correction_minutes")
        if isinstance(total, (int, float)):
            parts.append(f"修正{total:+.2f}分")
    pol = pi.get("zi_hour_policy")
    if isinstance(pol, str) and pol in ZI_HOUR_POLICY_ZH:
        parts.append(ZI_HOUR_POLICY_ZH[pol])
    return "- " + " | ".join(parts) if parts else None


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
            for warning in warnings:
                if isinstance(warning, str) and warning.endswith(
                    XINJIANG_CLOCK_WARNING
                ):
                    field = (
                        warning.removesuffix(XINJIANG_CLOCK_WARNING) + "birth_timezone"
                    )
                    notes.append(
                        f"已按北京时间 Asia/Shanghai 计算。若原记录为新疆时间，请指定 {field}=Asia/Urumqi"
                    )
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
        if is_real_number(deg_raw):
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
            row.append(f"{sp:+.2f}°/d" if is_real_number(sp) else "-")
        if has_decl:
            dc = item.get("declination")
            row.append(f"{dc:+.2f}°" if is_real_number(dc) else "-")
        if has_dig:
            dig = item.get("dignity")
            if isinstance(dig, Mapping):
                st = str(dig.get("state") or "")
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
        orb_str = f"({ctx.fmt_float(float(orb), 2)}°)" if is_real_number(orb) else ""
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
    if is_real_number(deg):
        return f"{sign}{ctx.fmt_deg(float(deg))}"
    lon = obj.get("longitude")
    if is_real_number(lon):
        return f"{sign}{ctx.fmt_deg(float(lon))}"
    return sign or "-"
