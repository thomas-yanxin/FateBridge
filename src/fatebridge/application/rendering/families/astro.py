"""Western astrology, transit, timing, and Guolao family Markdown renderers."""

from __future__ import annotations

from collections.abc import Mapping

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.generic import render_generic_value
from fatebridge.application.rendering.primitives import (
    finish_tool_render,
    fmt_num_deg,
    format_sign_degree,
    is_real_number,
    render_aspects_inline,
    render_kv_bullets,
    render_omitted_footer,
    render_person_summary,
    render_planets_table,
    render_table_section,
    render_tool_header,
)
from fatebridge.application.rendering.vocab import (
    ASPECT_ZH,
    DIRECTION_ZH,
    ELEM_ZH,
    MODALITY_ZH,
    tr_body,
    tr_sign,
)


def _render_houses_inline(houses: list[object], ctx: RenderContext) -> str | None:
    hparts: list[str] = []
    for h in houses:
        if not isinstance(h, Mapping):
            continue
        hn = h.get("house")
        s = str(h.get("sign_zh") or tr_sign(h.get("sign") or "")).removesuffix("座")
        lon = h.get("cusp_longitude")
        if is_real_number(lon):
            hparts.append(f"{hn}宫:{s}{ctx.fmt_deg(float(lon))}")
        else:
            hparts.append(f"{hn}宫:{s}")
    return "- 宫头: " + " · ".join(hparts) if hparts else None


def _format_balance(mapping: Mapping[str, object], vocab: Mapping[str, str]) -> str:
    return " ".join(
        f"{vocab.get(str(k).lower(), str(k))}{v}" for k, v in mapping.items() if v
    )


def _format_aspect_patterns(ap: Mapping[str, object]) -> list[str]:
    out: list[str] = []
    for pname, items in ap.items():
        if not isinstance(items, list) or not items:
            continue
        for item in items:
            if not isinstance(item, Mapping):
                out.append(f"{pname}:{item}")
                continue
            if "apex" in item and "opposition" in item:
                opp = item.get("opposition")
                opp_s = (
                    "-".join(tr_body(x) for x in opp)
                    if isinstance(opp, list)
                    else str(opp)
                )
                out.append(f"T三角(顶点{tr_body(item['apex'])}, 对冲{opp_s})")
            elif pname == "stelliums" and "sign" in item:
                bodies = item.get("bodies")
                b_s = (
                    "/".join(tr_body(x) for x in bodies)
                    if isinstance(bodies, list)
                    else str(bodies)
                )
                span = item.get("span_degrees")
                sp_s = (
                    f", 跨度{float(span):.2f}°"
                    if isinstance(span, (int, float))
                    else ""
                )
                out.append(f"群星{tr_sign(item['sign'])}({b_s}{sp_s})")
            elif "bodies" in item and isinstance(item["bodies"], list):
                b_s = "/".join(tr_body(x) for x in item["bodies"])
                out.append(f"{pname}({b_s})")
            else:
                out.append(f"{pname}:{dict(item)}")
    return out


def render_natal_like(
    tool_name: str,
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    lines = render_tool_header(
        tool_name,
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
        consume_complete_status=True,
    )
    pline = render_person_summary(payload, ctx)
    if pline:
        lines.append(pline)

    cp = ctx.take(payload, "chart_profile")
    lp = ctx.take(payload, "lunar_phase")
    top_bits: list[str] = []
    if isinstance(cp, Mapping):
        zod = str(cp.get("zodiac_label_zh") or cp.get("zodiac") or "")
        hsys = str(cp.get("house_system_label_zh") or cp.get("house_system") or "")
        if zod or hsys:
            top_bits.append(f"盘制: {' / '.join(x for x in (zod, hsys) if x)}")
    if isinstance(lp, Mapping) and lp.get("phase_label_zh"):
        illum = lp.get("illumination_fraction")
        il_s = (
            f"(照度{float(illum) * 100:.0f}%)"
            if isinstance(illum, (int, float))
            else ""
        )
        top_bits.append(f"月相: {lp['phase_label_zh']}{il_s}")
    if top_bits:
        lines.append("- " + " | ".join(top_bits))

    angles = ctx.take(payload, "angles")
    if isinstance(angles, Mapping) and angles:
        ang_parts = [
            f"{tr_body(k)} {format_sign_degree(v, ctx)}"
            for k, v in angles.items()
            if isinstance(v, Mapping)
        ]
        if ang_parts:
            lines.append("- 四轴: " + " | ".join(ang_parts))

    eb = ctx.take(payload, "element_balance")
    mb = ctx.take(payload, "modality_balance")
    bal_parts: list[str] = []
    if isinstance(eb, Mapping) and eb:
        bal_parts.append(_format_balance(eb, ELEM_ZH))
    if isinstance(mb, Mapping) and mb:
        bal_parts.append(_format_balance(mb, MODALITY_ZH))
    if bal_parts:
        lines.append("- 元素与模式: " + " | ".join(bal_parts))

    planets = ctx.take(payload, "planets")
    if isinstance(planets, list) and planets:
        lines.append("")
        lines.extend(render_planets_table(planets, ctx))

    houses = ctx.take(payload, "houses")
    if isinstance(houses, list) and houses:
        hline = _render_houses_inline(houses, ctx)
        if hline:
            lines.extend(["", hline])

    aspects = ctx.take(payload, "aspects")
    if isinstance(aspects, list) and aspects:
        lines.append("")
        lines.append(
            f"- 主要相位({len(aspects)}): "
            + render_aspects_inline(aspects, ctx, max_items=40)
        )

    ap = ctx.take(payload, "aspect_patterns")
    if isinstance(ap, Mapping):
        ap_list = _format_aspect_patterns(ap)
        if ap_list:
            lines.append("- 相位格局: " + "; ".join(ap_list))

    dec = ctx.take(payload, "declination_aspects")
    if isinstance(dec, list) and dec:
        lines.append("- 赤纬相位: " + render_aspects_inline(dec, ctx, max_items=20))

    ant = ctx.take(payload, "antiscia_contacts")
    if isinstance(ant, list) and ant:
        lines.append("- 映点接触: " + render_aspects_inline(ant, ctx, max_items=20))

    return finish_tool_render(lines, payload, ctx, heading_level, render_generic_value)


def render_transit_chart(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    lines = render_tool_header(
        "transit_chart",
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
        consume_hoisted=("analysis_context",),
    )
    ad = ctx.take(payload, "analysis_datetime")
    hsys = ctx.take(payload, "house_system_label_zh")
    ctx.mark_consumed(payload, "house_system")
    orb = ctx.take(payload, "orb_limit")
    eorb = ctx.take(payload, "exact_orb_limit")
    lines.extend(
        render_kv_bullets(
            [
                ("行运时刻", ctx.fmt_timestamp(str(ad)) if ad else None),
                ("宫制", hsys),
                ("容许度", f"{orb}°(精确{eorb}°)" if orb is not None else None),
            ]
        )
    )

    key_pts: list[str] = []
    for k in ("sun", "moon", "ascendant", "midheaven"):
        v = ctx.take(payload, k)
        if isinstance(v, Mapping):
            key_pts.append(f"{tr_body(k)} {format_sign_degree(v, ctx)}")
    lines.extend(render_kv_bullets(key_pts, prefix="- 关键点: "))

    aspects = ctx.take(payload, "aspects")
    ctx.mark_consumed(payload, "aspects_total_count")
    if isinstance(aspects, list) and aspects:
        lines.append(
            f"- 行运相位({len(aspects)}): "
            + render_aspects_inline(aspects, ctx, max_items=40)
        )

    exact = ctx.take(payload, "exact_aspects")
    ctx.mark_consumed(payload, "exact_aspects_total_count")
    if isinstance(exact, list) and exact:
        lines.append(
            f"- 精确相位({len(exact)}): "
            + render_aspects_inline(exact, ctx, max_items=20)
        )

    return finish_tool_render(lines, payload, ctx, heading_level, render_generic_value)


def render_western_timing(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    lines = render_tool_header(
        "western_timing",
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
        consume_hoisted=("analysis_context",),
    )

    returns = ctx.take(payload, "returns")
    if isinstance(returns, Mapping):
        for rname, rdata in returns.items():
            if not isinstance(rdata, Mapping):
                continue
            dt = ctx.fmt_timestamp(str(rdata.get("return_datetime") or ""))
            sun = rdata.get("sun")
            asc = rdata.get("ascendant")
            parts = [f"返照时刻 {dt}" if dt else ""]
            if isinstance(sun, Mapping):
                parts.append(f"太阳 {format_sign_degree(sun, ctx)}")
            if isinstance(asc, Mapping):
                parts.append(f"上升 {format_sign_degree(asc, ctx)}")
            lines.append(f"- {rname}: " + " | ".join(p for p in parts if p))
            r_asps = rdata.get("aspects")
            if isinstance(r_asps, list) and r_asps:
                lines.append(
                    "  相位: " + render_aspects_inline(r_asps, ctx, max_items=20)
                )

    transits = ctx.take(payload, "transits")
    if isinstance(transits, Mapping):
        ct = transits.get("current_transit")
        if isinstance(ct, Mapping):
            t_asps = ct.get("aspects")
            if isinstance(t_asps, list) and t_asps:
                lines.append(
                    f"- 当前行运相位({len(t_asps)}): "
                    + render_aspects_inline(t_asps, ctx, max_items=30)
                )
        else:
            lines.extend(
                render_generic_value(
                    {"transits": transits}, ctx, level=heading_level + 1
                )
            )

    tl = ctx.take(payload, "time_lords")
    if isinstance(tl, Mapping):
        ap = tl.get("annual_profection")
        if isinstance(ap, Mapping):
            sign = str(
                ap.get("activated_sign_label")
                or tr_sign(ap.get("activated_sign") or "")
            )
            lord = str(ap.get("lord_label") or tr_body(ap.get("lord") or ""))
            lines.append(
                f"- 年限法(Profection): {ap.get('age_years')}岁 | "
                f"年主星 {lord} | 激活{ap.get('activated_house')}宫({sign})"
            )
        rest_tl = {k: v for k, v in tl.items() if k != "annual_profection"}
        if rest_tl:
            lines.extend(render_generic_value(rest_tl, ctx, level=heading_level + 1))

    rem = ctx.unconsumed_items(payload)
    if rem:
        # Summarize giant directions tensors concisely instead of dumping 190 KB
        raw_dirs = rem.pop("directions", None)
        if isinstance(raw_dirs, Mapping):
            sub_hdr = "#" * min(heading_level + 1, 4)
            lines.append("")
            lines.append(f"{sub_hdr} 主限推运摘要 (directions)")
            for dk, dv in raw_dirs.items():
                if isinstance(dv, Mapping):
                    summary = dv.get("summary") or dv.get("hits") or dv.get("timeline")
                    if isinstance(summary, list):
                        lines.append(
                            f"- {dk}: 共 {len(summary)} 条事件（已折叠前 {min(len(summary), 20)} 条）"
                        )
                        lines.extend(
                            render_generic_value(
                                summary[:20], ctx, level=heading_level + 2
                            )
                        )
                    else:
                        lines.append(
                            f"- {dk}: 含 {len(dv)} 项明细；完整坐标与事件表请用 format='json' 或 fields 投影读取"
                        )
        if rem:
            extra = render_generic_value(rem, ctx, level=heading_level + 1)
            if extra:
                lines.append("")
                lines.extend(extra)
    footer = render_omitted_footer(payload)
    if footer:
        lines.append(footer)
    return lines


def render_relationship_chart(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    lines = render_tool_header(
        "relationship_chart",
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
    )

    rp = ctx.take(payload, "relationship_profile")
    if isinstance(rp, Mapping):
        lines.extend(
            render_kv_bullets(
                [
                    str(
                        rp.get("relative_mode_label_zh")
                        or rp.get("relative_mode_normalized")
                        or ""
                    ),
                    str(rp.get("zodiac_label_zh") or ""),
                    str(rp.get("house_system_label_zh") or ""),
                ]
            )
        )

    syn = ctx.take(payload, "synastry_aspects")
    if isinstance(syn, list) and syn:
        lines.append("")
        lines.append(
            f"- 比较相位({len(syn)}): " + render_aspects_inline(syn, ctx, max_items=60)
        )

    chart = ctx.take(payload, "chart")
    if isinstance(chart, Mapping):
        sub_ctx = ctx.child(hoisted_subject_keys=frozenset({"person_info"}))
        lines.append("")
        lines.extend(
            render_natal_like(
                "astrology_chart",
                chart,
                sub_ctx,
                title="组合/中点盘",
                heading_level=heading_level + 1,
            )
        )

    return finish_tool_render(lines, payload, ctx, heading_level, render_generic_value)


def render_guolao_chart(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    lines = render_tool_header(
        "guolao_chart",
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
    )
    pline = render_person_summary(payload, ctx)
    if pline:
        lines.append(pline)

    meta_bits: list[str] = []
    for k, lbl in (
        ("lunar_mansion_system", "宿制"),
        ("mansion_frame", "坐标系"),
        ("weekday_ruler", "曜主"),
        ("moon_mansion", "月宿"),
    ):
        v = ctx.take(payload, k)
        if v is not None and v != "":
            meta_bits.append(f"{lbl}:{v}")
    lines.extend(render_kv_bullets(meta_bits))

    bodies = ctx.take(payload, "bodies")
    if isinstance(bodies, list) and bodies:
        rows: list[list[str]] = []
        for b in bodies:
            if not isinstance(b, Mapping):
                continue
            man = b.get("mansion")
            man_s = (
                f"{man.get('su28','')}({man.get('degree_lord','')})"
                if isinstance(man, Mapping)
                else "-"
            )
            flags: list[str] = []
            if b.get("retrograde") is True:
                flags.append("逆")
            if b.get("in_own_palace") is True:
                flags.append("垣")
            rows.append(
                [
                    str(b.get("label_zh") or b.get("id") or "-"),
                    fmt_num_deg(b.get("longitude"), ctx),
                    f"{b.get('palace_branch','')}({b.get('palace_lord','')})",
                    man_s,
                    " ".join(flags) or "-",
                ]
            )
        lines.extend(
            render_table_section(["星体", "黄经", "宫位(主)", "宿度(主)", "状态"], rows)
        )

    hy = ctx.take(payload, "hua_yao")
    if isinstance(hy, Mapping) and isinstance(hy.get("by_transformation"), Mapping):
        bt = hy["by_transformation"]
        pairs = " · ".join(f"{k}:{tr_body(v)}" for k, v in bt.items() if v)
        if pairs:
            lines.append(f"- 化曜({hy.get('year_stem','')}年): {pairs}")

    mp = ctx.take(payload, "moira_patterns")
    if isinstance(mp, list) and mp:
        pnames = [
            f"{x.get('name','')}({x.get('level','')})"
            for x in mp
            if isinstance(x, Mapping) and x.get("name")
        ]
        if pnames:
            lines.append("- 格局: " + ", ".join(pnames))

    return finish_tool_render(lines, payload, ctx, heading_level, render_generic_value)


def render_western_return(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    lines = render_tool_header(
        "western_return",
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
        consume_complete_status=True,
    )

    ac = ctx.take(payload, "analysis_context")
    if isinstance(ac, Mapping) and not (
        ctx.in_batch and "analysis_context" in ctx.hoisted_subject_keys
    ):
        zod = ac.get("zodiac_type")
        hsys = ac.get("house_system_label_zh") or ac.get("house_system")
        lines.extend(
            render_kv_bullets(
                [
                    (
                        f"时刻 {ctx.fmt_timestamp(str(ac['analysis_datetime']))}"
                        if ac.get("analysis_datetime")
                        else None
                    ),
                    str(ac["birth_place"]) if ac.get("birth_place") else None,
                    (
                        " / ".join(str(x) for x in (zod, hsys) if x)
                        if (zod or hsys)
                        else None
                    ),
                    (
                        f"{ctx.fmt_float(float(ac['age_years']), 2)}岁"
                        if isinstance(ac.get("age_years"), (int, float))
                        else None
                    ),
                ]
            )
        )

    asc = ctx.take(payload, "ascendant")
    mc = ctx.take(payload, "midheaven")
    lines.extend(
        render_kv_bullets(
            [
                (
                    f"上升 {format_sign_degree(asc, ctx)}"
                    if isinstance(asc, Mapping)
                    else None
                ),
                (
                    f"中天 {format_sign_degree(mc, ctx)}"
                    if isinstance(mc, Mapping)
                    else None
                ),
            ],
            prefix="- 四轴: ",
        )
    )

    planets_raw = ctx.take(payload, "planets")
    planet_list: list[object] = (
        [v for v in planets_raw.values() if isinstance(v, Mapping)]
        if isinstance(planets_raw, Mapping)
        else (planets_raw if isinstance(planets_raw, list) else [])
    )
    if planet_list:
        lines.append("")
        lines.extend(render_planets_table(planet_list, ctx))

    houses = ctx.take(payload, "houses")
    if isinstance(houses, list) and houses:
        hline = _render_houses_inline(houses, ctx)
        if hline:
            lines.extend(["", hline])

    aspects = ctx.take(payload, "aspects")
    if isinstance(aspects, list) and aspects:
        lines.append("")
        lines.append(
            f"- 主要相位({len(aspects)}): "
            + render_aspects_inline(aspects, ctx, max_items=40)
        )

    return finish_tool_render(lines, payload, ctx, heading_level, render_generic_value)


def render_primary_directions(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    lines = render_tool_header(
        "primary_directions",
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
        consume_complete_status=True,
    )
    lines.extend(
        render_kv_bullets(
            [
                (lbl, ctx.take(payload, k))
                for k, lbl in (
                    ("method_label", "方法"),
                    ("coordinate_backend", "坐标"),
                    ("approximation", "近似"),
                )
            ]
        )
    )

    cw = ctx.take(payload, "current_window")
    if isinstance(cw, list) and cw:
        rows: list[list[str]] = []
        for item in cw:
            if not isinstance(item, Mapping):
                continue
            prom = str(
                item.get("promissor_label") or tr_body(item.get("promissor") or "")
            )
            sig = str(
                item.get("significator_label")
                or tr_body(item.get("significator") or "")
            )
            asp = str(
                item.get("aspect_label")
                or ASPECT_ZH.get(
                    str(item.get("aspect") or "").lower(), item.get("aspect") or "-"
                )
            )
            age = item.get("event_age_years")
            age_s = ctx.fmt_float(float(age), 2) if is_real_number(age) else "-"
            dt = ctx.fmt_timestamp(str(item.get("event_datetime") or ""))[:16] or "-"
            dire = str(
                item.get("direction_mode_label")
                or DIRECTION_ZH.get(
                    str(item.get("direction_mode") or ""),
                    item.get("direction_mode") or "-",
                )
            )
            phase = str(
                item.get("timing_phase_label") or item.get("timing_phase") or "-"
            )
            rows.append(
                [
                    prom,
                    sig,
                    asp,
                    fmt_num_deg(item.get("arc_degrees"), ctx),
                    age_s,
                    dt,
                    dire,
                    phase,
                ]
            )
        lines.extend(
            render_table_section(
                ["推进星", "象征星", "相位", "弧度", "年龄", "时刻", "方向", "阶段"],
                rows,
                max_rows=ctx.max_table_rows,
            )
        )

    return finish_tool_render(lines, payload, ctx, heading_level, render_generic_value)


def render_astrocartography(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    lines = render_tool_header(
        "astrocartography",
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
        consume_complete_status=True,
    )
    pline = render_person_summary(payload, ctx)
    if pline:
        lines.append(pline)

    cp = ctx.take(payload, "chart_profile")
    if isinstance(cp, Mapping):
        zod = str(cp.get("zodiac_label_zh") or cp.get("zodiac") or "")
        hsys = str(cp.get("house_system_label_zh") or cp.get("house_system") or "")
        orb = cp.get("orb_degrees")
        lines.extend(
            render_kv_bullets(
                [
                    f"{zod}/{hsys}".strip("/"),
                    f"容许度{orb}°" if orb is not None else "",
                ]
            )
        )

    plines = ctx.take(payload, "planetary_lines")
    if isinstance(plines, list) and plines:
        rows: list[list[str]] = []
        for item in plines:
            if not isinstance(item, Mapping):
                continue
            body = tr_body(item.get("id") or "")
            if item.get("retrograde") is True:
                body += "(R)"
            rows.append(
                [
                    body,
                    format_sign_degree(item, ctx),
                    fmt_num_deg(item.get("mc_longitude"), ctx),
                    fmt_num_deg(item.get("ic_longitude"), ctx),
                    fmt_num_deg(item.get("zenith_latitude"), ctx),
                    fmt_num_deg(item.get("horizon_max_latitude"), ctx),
                ]
            )
        lines.extend(
            render_table_section(
                ["星体", "星座度数", "MC经", "IC经", "天顶纬", "极纬"],
                rows,
                max_rows=ctx.max_table_rows,
            )
        )

    targets = ctx.take(payload, "target_locations")
    if isinstance(targets, list) and targets:
        trows: list[list[str]] = []
        for loc in targets:
            if not isinstance(loc, Mapping):
                continue
            name = str(
                loc.get("label") or loc.get("canonical_name") or loc.get("query") or "-"
            )
            coord = (
                f"{ctx.fmt_float(float(loc['latitude']), 2)}, {ctx.fmt_float(float(loc['longitude']), 2)}"
                if isinstance(loc.get("latitude"), (int, float))
                and isinstance(loc.get("longitude"), (int, float))
                else "-"
            )
            hits = loc.get("line_hits")
            hit_s = (
                " · ".join(
                    f"{tr_body(h.get('body',''))}-{str(h.get('angle','')).upper()}({ctx.fmt_float(float(h['angular_orb_deg']), 2)}°)"
                    for h in hits[:6]
                    if isinstance(h, Mapping)
                    and isinstance(h.get("angular_orb_deg"), (int, float))
                )
                if isinstance(hits, list) and hits
                else "-"
            )
            trows.append([name, coord, hit_s])
        lines.extend(
            render_table_section(
                ["地点", "经纬", "命中星线"],
                trows,
                title="目标地点命中",
                heading_level=heading_level + 1,
            )
        )

    return finish_tool_render(lines, payload, ctx, heading_level, render_generic_value)


def render_western_event_chart(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    lines = render_tool_header(
        "western_event_chart",
        payload,
        ctx,
        title=title,
        heading_level=heading_level,
        consume_complete_status=True,
    )

    sys_lbl = ctx.take(payload, "system_label")
    ctx.mark_consumed(payload, "system") if sys_lbl else None
    cat_lbl = ctx.take(payload, "category_label")
    ctx.mark_consumed(payload, "category") if cat_lbl else None
    qh = ctx.take(payload, "quesited_house")
    asc = ctx.take(payload, "ascendant")
    lines.extend(
        render_kv_bullets(
            [
                str(sys_lbl) if sys_lbl else None,
                str(cat_lbl) if cat_lbl else None,
                ("问事宫", f"{qh}宫" if qh is not None else None),
                (
                    "上升",
                    format_sign_degree(asc, ctx) if isinstance(asc, Mapping) else None,
                ),
            ]
        )
    )

    sigs = ctx.take(payload, "significators")
    if isinstance(sigs, Mapping) and sigs:
        srows: list[list[str]] = []
        extra_sig: dict[str, object] = {}
        for role, sdata in sigs.items():
            if not isinstance(sdata, Mapping):
                extra_sig[role] = sdata
                continue
            if "sign" in sdata or "degree_in_sign" in sdata or "longitude" in sdata:
                role_zh = {"querent": "问卜方", "quesited": "所问方"}.get(
                    role, str(role)
                )
                body = str(sdata.get("label_zh") or tr_body(sdata.get("id") or ""))
                pos = format_sign_degree(sdata, ctx)
                rh = (
                    f"{sdata['ruled_house']}宫"
                    if sdata.get("ruled_house") is not None
                    else "-"
                )
                h = f"{sdata['house']}宫" if sdata.get("house") is not None else "-"
                digs = sdata.get("dignities")
                dig_s = (
                    ", ".join(str(x) for x in digs)
                    if isinstance(digs, list) and digs
                    else "-"
                )
                srows.append([role_zh, body, rh, h, pos, dig_s])
            else:
                extra_sig[role] = sdata
        lines.extend(
            render_table_section(
                ["角色", "象征星", "主宫", "落宫", "星座度数", "尊贵"], srows
            )
        )
        if extra_sig:
            lines.extend(render_generic_value(extra_sig, ctx, level=heading_level + 1))

    moon = ctx.take(payload, "moon")
    if isinstance(moon, Mapping) and moon:
        mbits = [f"星座: {str(moon.get('sign_zh') or tr_sign(moon.get('sign') or ''))}"]
        if isinstance(moon.get("degrees_left_in_sign"), (int, float)):
            mbits.append(
                f"余度: {ctx.fmt_float(float(moon['degrees_left_in_sign']), 2)}°"
            )
        if moon.get("void_of_course") is True:
            mbits.append("空亡(VOC)")
        elif moon.get("void_of_course") is False:
            mbits.append("非空亡")
        na = moon.get("next_aspect")
        if isinstance(na, Mapping) and na.get("other"):
            after = na.get("after_days")
            after_s = (
                f" ({ctx.fmt_float(float(after), 2)}天后)"
                if isinstance(after, (int, float))
                else ""
            )
            mbits.append(f"下一相位: {tr_body(na['other'])}{after_s}")
        lines.append("- 月亮: " + " | ".join(mbits))

    rad = ctx.take(payload, "radicality")
    if isinstance(rad, Mapping) and rad:
        lines.append("")
        lines.append(f"{'#' * min(heading_level + 1, 4)} 有效盘判定 (radicality)")
        lines.extend(render_generic_value(rad, ctx, level=heading_level + 2))

    perf = ctx.take(payload, "perfection")
    if isinstance(perf, Mapping) and perf:
        lines.append("")
        lines.append(f"{'#' * min(heading_level + 1, 4)} 成事路径 (perfection)")
        lines.extend(render_generic_value(perf, ctx, level=heading_level + 2))

    return finish_tool_render(lines, payload, ctx, heading_level, render_generic_value)


def render(
    tool_name: str,
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str] | None:
    if tool_name in {"astrology_chart", "western_specialized_chart"} and (
        "planets" in payload or "angles" in payload
    ):
        return render_natal_like(
            tool_name, payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "relationship_chart" and (
        "synastry_aspects" in payload or "chart" in payload
    ):
        return render_relationship_chart(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "guolao_chart" and "bodies" in payload:
        return render_guolao_chart(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "transit_chart" and (
        "aspects" in payload or "exact_aspects" in payload
    ):
        return render_transit_chart(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "western_timing" and (
        "returns" in payload or "transits" in payload or "time_lords" in payload
    ):
        return render_western_timing(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "western_return" and ("planets" in payload or "houses" in payload):
        return render_western_return(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "primary_directions" and "current_window" in payload:
        return render_primary_directions(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "astrocartography" and "planetary_lines" in payload:
        return render_astrocartography(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "western_event_chart" and (
        "significators" in payload or "perfection" in payload or "radicality" in payload
    ):
        return render_western_event_chart(
            payload, ctx, title=title, heading_level=heading_level
        )
    return None
