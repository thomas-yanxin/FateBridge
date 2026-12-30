"""Vedic astrology family Markdown renderers (including 12-column Ashtakavarga matrix)."""

from __future__ import annotations

from collections.abc import Mapping

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.generic import render_generic_value
from fatebridge.application.rendering.primitives import (
    format_sign_degree,
    render_epistemic_banner,
    render_markdown_table,
    render_matrix_table,
    render_omitted_footer,
    render_planets_table,
)
from fatebridge.application.rendering.vocab import tr_body, tr_sign, tr_tool


def _render_ashtakavarga(ak: Mapping[str, object], heading_level: int) -> list[str]:
    """Compress 62 KB Ashtakavarga tensor into compact 12-column sign matrices."""
    lines: list[str] = []
    sub_hdr = "#" * min(heading_level + 1, 4)
    sign_order = ak.get("sign_order")
    col_labels = (
        [tr_sign(s) for s in sign_order]
        if isinstance(sign_order, list) and len(sign_order) == 12
        else [
            tr_sign(s)
            for s in (
                "aries",
                "taurus",
                "gemini",
                "cancer",
                "leo",
                "virgo",
                "libra",
                "scorpio",
                "sagittarius",
                "capricorn",
                "aquarius",
                "pisces",
            )
        ]
    )
    charts = ak.get("charts")
    if not isinstance(charts, Mapping) or not charts:
        return []
    profile = ak.get("profile") or ""
    lines.append(f"{sub_hdr} Ashtakavarga ({profile})")

    # Detailed Bhinna + Samudaya matrix for D1
    d1 = charts.get("d1")
    if isinstance(d1, Mapping) and isinstance(d1.get("bhinna"), Mapping):
        bhinna = d1["bhinna"]
        btot = d1.get("bhinna_totals")
        rlabels: list[str] = []
        rmatrix: list[list[object]] = []
        rtotals: list[object] = []
        for pk, prow in bhinna.items():
            if isinstance(prow, list) and len(prow) == 12:
                rlabels.append(tr_body(pk))
                rmatrix.append(prow)
                rtotals.append(
                    btot.get(pk)
                    if isinstance(btot, Mapping)
                    else sum(int(x) for x in prow if isinstance(x, (int, float)))
                )
        sam = d1.get("samudaya")
        if isinstance(sam, list) and len(sam) == 12:
            rlabels.append("总合(SAV)")
            rmatrix.append(sam)
            rtotals.append(
                d1.get("samudaya_total")
                or sum(int(x) for x in sam if isinstance(x, (int, float)))
            )
        lines.extend(
            render_matrix_table(
                rlabels, col_labels, rmatrix, row_totals=rtotals, corner="D1"
            )
        )

    # Compact SAV matrix across all other divisional charts
    if len(charts) > 1:
        slabels: list[str] = []
        smatrix: list[list[object]] = []
        stotals: list[object] = []
        for cname, cdata in charts.items():
            if cname == "d1" or not isinstance(cdata, Mapping):
                continue
            sam = cdata.get("samudaya")
            if isinstance(sam, list) and len(sam) == 12:
                slabels.append(cname.upper())
                smatrix.append(sam)
                stotals.append(cdata.get("samudaya_total") or "")
        if slabels:
            lines.append("")
            lines.extend(
                render_matrix_table(
                    slabels, col_labels, smatrix, row_totals=stotals, corner="分盘SAV"
                )
            )
            lines.append(
                "> 注: prastara 8×8×12 细表与 pinda 明细可通过 format='json' 获取"
            )
    return lines


def render_vedic_chart(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('vedic_chart')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if payload.get("status") == "complete":
        ctx.mark_consumed(payload, "status")
    if ctx.in_batch and "person_info" in ctx.hoisted_subject_keys:
        ctx.mark_consumed(payload, "person_info")

    ayan = ctx.take(payload, "ayanamsa")
    ayan_d = ctx.take(payload, "ayanamsa_degrees")
    mn = ctx.take(payload, "moon_nakshatra")
    rn = ctx.take(payload, "rising_nakshatra")
    bits: list[str] = []
    if ayan:
        deg_s = f" {float(ayan_d):.2f}°" if isinstance(ayan_d, (int, float)) else ""
        bits.append(f"岁差: {ayan}{deg_s}")
    if mn:
        bits.append(f"月宿: {mn}")
    if rn:
        bits.append(f"上升宿: {rn}")
    if bits:
        lines.append("- " + " | ".join(bits))

    panch = ctx.take(payload, "panchanga")
    if isinstance(panch, Mapping):
        pparts: list[str] = []
        for pk in ("tithi", "vara", "nakshatra", "yoga", "karana"):
            pv = panch.get(pk)
            if isinstance(pv, Mapping):
                lbl = str(pv.get("label_zh") or pv.get("name") or "")
                extra = (
                    f"({pv['pada']}足)" if pk == "nakshatra" and pv.get("pada") else ""
                )
                if lbl:
                    pparts.append(f"{pk}:{lbl}{extra}")
        if pparts:
            lines.append("- 五支历(Panchanga): " + " | ".join(pparts))

    charts = ctx.take(payload, "charts")
    if isinstance(charts, Mapping):
        d1 = charts.get("d1")
        if isinstance(d1, Mapping):
            asc = d1.get("ascendant")
            if isinstance(asc, Mapping):
                lines.append(
                    f"- D1上升: {format_sign_degree(asc, ctx)} ({d1.get('method','')})"
                )
            planets = d1.get("planets")
            if isinstance(planets, list) and planets:
                lines.append("")
                lines.extend(render_planets_table(planets, ctx, include_dignity=True))
        # Compact summary table for additional divisional charts (D9, D10, etc.)
        other_charts = {
            k: v for k, v in charts.items() if k != "d1" and isinstance(v, Mapping)
        }
        if other_charts:
            body_cols: list[str] = []
            seen_b: set[str] = set()
            for cdata in other_charts.values():
                if isinstance(cdata.get("planets"), list):
                    for pl in cdata["planets"]:
                        if (
                            isinstance(pl, Mapping)
                            and pl.get("id")
                            and str(pl["id"]) not in seen_b
                        ):
                            seen_b.add(str(pl["id"]))
                            body_cols.append(str(pl["id"]))
            if body_cols:
                d_rows: list[list[str]] = []
                for ck, cdata in other_charts.items():
                    row = [ck.upper()]
                    asc = cdata.get("ascendant")
                    row.append(
                        f"{str(asc.get('sign_zh') or tr_sign(asc.get('sign') or '')).removesuffix('座')}"
                        if isinstance(asc, Mapping)
                        else "-"
                    )
                    pmap = {
                        str(p.get("id")): p
                        for p in (cdata.get("planets") or [])
                        if isinstance(p, Mapping)
                    }
                    for b in body_cols:
                        p = pmap.get(b)
                        if p:
                            s = str(
                                p.get("sign_zh") or tr_sign(p.get("sign") or "")
                            ).removesuffix("座")
                            h = p.get("house")
                            row.append(f"{s}({h})" if h is not None else s)
                        else:
                            row.append("-")
                    d_rows.append(row)
                lines.append("")
                lines.append(
                    f"{'#' * min(heading_level + 1, 4)} 分盘位置矩阵 (星座(宫))"
                )
                lines.extend(
                    render_markdown_table(
                        ["分盘", "上升", *(tr_body(b) for b in body_cols)],
                        d_rows,
                        max_rows=ctx.max_table_rows,
                    )
                )

    ak = ctx.take(payload, "ashtakavarga")
    if isinstance(ak, Mapping) and ak:
        lines.append("")
        lines.extend(_render_ashtakavarga(ak, heading_level))

    bc = ctx.take(payload, "bhava_chalit")
    if isinstance(bc, Mapping) and bc:
        lines.append("")
        sub_h = "#" * min(heading_level + 1, 4)
        lines.append(f"{sub_h} bhava_chalit")
        bc_bits: list[str] = []
        if bc.get("method"):
            bc_bits.append(f"方法: {bc['method']}")
        cusps = bc.get("cusps")
        if isinstance(cusps, list) and cusps:
            c_str = ", ".join(
                (
                    ctx.fmt_float(float(c), 1)
                    if isinstance(c, (int, float)) and not isinstance(c, bool)
                    else str(c)
                )
                for c in cusps
            )
            bc_bits.append(f"宫头: {c_str}")
        if bc_bits:
            lines.append("- " + " | ".join(bc_bits))
        shifted = bc.get("shifted_planets")
        if isinstance(shifted, list) and shifted:
            sh_parts = [
                f"{tr_body(s.get('planet',''))}{s.get('rasi_house','')}→{s.get('bhava_house','')}"
                for s in shifted
                if isinstance(s, Mapping)
            ]
            if sh_parts:
                lines.append("- 宫位偏移: " + " · ".join(sh_parts))
        bc_extra = {
            k: v
            for k, v in bc.items()
            if k not in {"method", "cusps", "shifted_planets"}
            and v not in (None, [], {})
        }
        if bc_extra:
            lines.extend(render_generic_value(bc_extra, ctx, level=heading_level + 2))

    upagrahas = ctx.take(payload, "upagrahas")
    if isinstance(upagrahas, Mapping) and upagrahas:
        urows: list[list[str]] = []
        for uk, uv in upagrahas.items():
            if not isinstance(uv, Mapping):
                continue
            sign = tr_sign(uv.get("sign") or "")
            deg_s = format_sign_degree(uv, ctx) if uv.get("sign") else "-"
            lon = uv.get("longitude")
            lon_s = (
                f"{ctx.fmt_float(float(lon), 2)}°"
                if isinstance(lon, (int, float)) and not isinstance(lon, bool)
                else "-"
            )
            urows.append([str(uk), deg_s if deg_s != "-" else sign, lon_s])
        if urows:
            lines.append("")
            sub_h = "#" * min(heading_level + 1, 4)
            lines.append(f"{sub_h} 副星与特殊点 (upagrahas)")
            lines.extend(render_markdown_table(["点位", "星座度数", "黄经"], urows))

    arudha = ctx.take(payload, "arudha_padas")
    if isinstance(arudha, Mapping) and arudha:
        arows: list[list[str]] = []
        for ak_k, av in arudha.items():
            if not isinstance(av, Mapping):
                continue
            arows.append(
                [
                    ak_k.upper(),
                    str(av.get("house") or "-"),
                    tr_sign(av.get("sign") or ""),
                    tr_body(av.get("lord") or ""),
                ]
            )
        if arows:
            lines.append("")
            sub_h = "#" * min(heading_level + 1, 4)
            lines.append(f"{sub_h} 映宫 (arudha_padas)")
            lines.extend(render_markdown_table(["映宫", "原宫", "星座", "宫主"], arows))

    rem = ctx.unconsumed_items(payload)
    if rem:
        extra_lines = render_generic_value(rem, ctx, level=heading_level + 1)
        if extra_lines:
            lines.append("")
            lines.extend(extra_lines)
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
    if tool_name == "vedic_chart" and (
        "charts" in payload or "ashtakavarga" in payload
    ):
        return render_vedic_chart(
            payload, ctx, title=title, heading_level=heading_level
        )
    return None
