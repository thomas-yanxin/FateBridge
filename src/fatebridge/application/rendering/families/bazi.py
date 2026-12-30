"""BaZi family Markdown renderers."""

from __future__ import annotations

from collections.abc import Mapping

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.generic import render_generic_value
from fatebridge.application.rendering.primitives import (
    format_element_dist,
    render_epistemic_banner,
    render_four_pillars_table,
    render_markdown_table,
    render_omitted_footer,
)
from fatebridge.application.rendering.vocab import (
    BAZI_LEVEL_ZH,
    BAZI_RELATION_KIND_ZH,
    DIRECTION_ZH,
    ELEM_ZH,
    GENDER_ZH,
    MONTH_PHASE_ZH,
    PILLAR_ZH,
    POLARITY_ZH,
    STATUS_ZH,
    TIME_ALGO_ZH,
    WEEKDAY_ZH,
    ZI_HOUR_POLICY_ZH,
    tr_tool,
)


def _fmt_compat_pos(raw: str) -> str:
    if "." in raw:
        who, pillar = raw.split(".", 1)
        who_zh = {"person1": "甲", "person2": "乙"}.get(who, who)
        pil_zh = PILLAR_ZH.get(pillar, pillar)
        return f"{who_zh}{pil_zh}"
    return raw


def _render_person_line(pi: Mapping[str, object], ctx: RenderContext) -> str | None:
    if "person_info" in ctx.hoisted_subject_keys and ctx.in_batch:
        return None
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


def _finish(
    lines: list[str],
    payload: Mapping[str, object],
    ctx: RenderContext,
    heading_level: int,
) -> list[str]:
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


def render_bazi_birth_chart(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('bazi_birth_chart')}"]
    lines.extend(render_epistemic_banner(payload, ctx))

    # Consume hoisted/redundant metadata cleanly
    if "status" in payload and payload.get("status") == "complete":
        ctx.mark_consumed(payload, "status")

    pi = ctx.take(payload, "person_info")
    if isinstance(pi, Mapping):
        pline = _render_person_line(pi, ctx)
        if pline:
            lines.append(pline)

    algo = ctx.take(payload, "time_algorithm")
    adate = ctx.take(payload, "analysis_date")
    dm = ctx.take(payload, "day_master")
    sp = ctx.take(payload, "structure_profile")
    summary_bits: list[str] = []
    if isinstance(dm, Mapping):
        stem = str(dm.get("stem") or "")
        pol = POLARITY_ZH.get(str(dm.get("polarity") or ""), "")
        el = ELEM_ZH.get(str(dm.get("element") or ""), "")
        phase = MONTH_PHASE_ZH.get(
            str(dm.get("month_phase") or ""), str(dm.get("month_phase") or "")
        )
        season = "得令" if dm.get("in_season") is True else "失令"
        raw_roots = dm.get("vigorous_roots")
        roots = (
            "/".join(PILLAR_ZH.get(str(r), str(r)) for r in raw_roots)
            if isinstance(raw_roots, list) and raw_roots
            else "无"
        )
        summary_bits.append(f"日主: {stem}({pol}{el})")
        if phase:
            summary_bits.append(f"月令{phase}({season})")
        summary_bits.append(f"通根: {roots}")
    if isinstance(sp, Mapping):
        dom = sp.get("dominant_structure")
        if isinstance(dom, Mapping) and dom.get("label"):
            form = STATUS_ZH.get(
                str(dom.get("formation_status") or ""),
                str(dom.get("formation_status") or ""),
            )
            form_s = f"({form})" if form else ""
            summary_bits.append(f"格局: {dom['label']}{form_s}")
    if summary_bits:
        lines.append("- " + " | ".join(summary_bits))

    ed = ctx.take(payload, "element_distribution")
    ed_bits: list[str] = []
    if isinstance(ed, Mapping) and ed:
        if "element_distribution" in ctx.prior_refs:
            ed_bits.append(f"五行同 [{ctx.prior_refs['element_distribution']}]")
        else:
            ed_bits.append("五行分布: " + format_element_dist(ed))
    if isinstance(algo, str) and not (
        ctx.in_batch and "person_info" in ctx.hoisted_subject_keys
    ):
        ed_bits.append("口径: " + TIME_ALGO_ZH.get(algo, algo))
    if isinstance(adate, str) and not (
        ctx.in_batch and "analysis_context" in ctx.hoisted_subject_keys
    ):
        ed_bits.append(f"分析日期: {adate}")
    if ed_bits:
        lines.append("- " + " | ".join(ed_bits))

    fp = ctx.take(payload, "four_pillars")
    tg = ctx.take(payload, "ten_gods")
    if isinstance(fp, Mapping):
        if "four_pillars" in ctx.prior_refs and not isinstance(tg, Mapping):
            lines.append(f"- 四柱同 [{ctx.prior_refs['four_pillars']}]")
        else:
            lines.append("")
            lines.extend(
                render_four_pillars_table(
                    fp, ten_gods=tg if isinstance(tg, Mapping) else None
                )
            )
    elif isinstance(tg, Mapping):
        lines.extend(
            render_generic_value({"ten_gods": tg}, ctx, level=heading_level + 1)
        )

    # Preserve extra structure_profile details if expanded
    if isinstance(sp, Mapping):
        sp_extra = {
            k: v
            for k, v in sp.items()
            if k not in {"assessment_status", "dominant_structure"}
            and v not in (None, [], {})
        }
        if sp_extra:
            lines.extend(render_generic_value(sp_extra, ctx, level=heading_level + 1))

    return _finish(lines, payload, ctx, heading_level)


def render_bazi_timing(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('bazi_timing')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if payload.get("status") == "complete":
        ctx.mark_consumed(payload, "status")

    pi = ctx.take(payload, "person_info")
    if isinstance(pi, Mapping):
        pline = _render_person_line(pi, ctx)
        if pline:
            lines.append(pline)

    ac = ctx.take(payload, "analysis_context")
    if isinstance(ac, Mapping) and not (
        ctx.in_batch and "analysis_context" in ctx.hoisted_subject_keys
    ):
        dt = ac.get("analysis_datetime")
        if dt:
            lines.append(f"- 分析时刻: {ctx.fmt_timestamp(str(dt))}")

    # Fold repeated four_pillars / element_distribution in batch
    fp = ctx.take(payload, "four_pillars")
    ed = ctx.take(payload, "element_distribution")
    ref_parts: list[str] = []
    if isinstance(fp, Mapping):
        if "four_pillars" in ctx.prior_refs:
            ref_parts.append(f"四柱同 [{ctx.prior_refs['four_pillars']}]")
        else:
            lines.append("")
            lines.extend(render_four_pillars_table(fp))
    if isinstance(ed, Mapping):
        if "element_distribution" in ctx.prior_refs:
            ref_parts.append(f"五行同 [{ctx.prior_refs['element_distribution']}]")
        else:
            ref_parts.append("五行: " + format_element_dist(ed))
    if ref_parts:
        lines.append("- " + " | ".join(ref_parts))

    dy = ctx.take(payload, "dayun")
    ln = ctx.take(payload, "liunian")
    ly = ctx.take(payload, "liuyue")
    lr = ctx.take(payload, "liuri")
    ls = ctx.take(payload, "liushi")

    if isinstance(dy, Mapping) and dy.get("start_age") is not None:
        d_dir = DIRECTION_ZH.get(
            str(dy.get("direction") or ""), str(dy.get("direction") or "")
        )
        prec = (
            f"(精确{dy['start_age_precise']}岁)"
            if dy.get("start_age_precise") is not None
            else ""
        )
        age_info = ""
        if dy.get("dayun_age") is not None:
            age_info = f" | 当前运龄 {dy['dayun_age']}年"
            if dy.get("years_in_period") is not None:
                age_info += f"(本运第{dy['years_in_period']}年)"
        lines.append(f"- 起运: {dy['start_age']}岁{prec} {d_dir}{age_info}")

    rows: list[list[str]] = []
    if isinstance(dy, Mapping):
        rows.append(
            [
                "大运",
                str(
                    dy.get("current_dayun")
                    or f"{dy.get('stem','')}{dy.get('branch','')}"
                    or "-"
                ),
                str(dy.get("stem_ten_god") or "-"),
                str(dy.get("nayin") or "-"),
                STATUS_ZH.get(
                    str(dy.get("status") or ""), str(dy.get("status") or "-")
                ),
            ]
        )
    if isinstance(ln, Mapping):
        year_lbl = f"流年({ln['year']})" if ln.get("year") else "流年"
        note = (
            "立春交节"
            if ln.get("year_boundary_policy") == "lichun"
            else str(ln.get("year_boundary_policy") or "-")
        )
        rows.append(
            [
                year_lbl,
                str(ln.get("pillar") or "-"),
                str(ln.get("stem_ten_god") or "-"),
                str(ln.get("nayin") or "-"),
                note,
            ]
        )
    if isinstance(ly, Mapping):
        rows.append(
            [
                "流月",
                str(ly.get("pillar") or "-"),
                str(ly.get("stem_ten_god") or "-"),
                str(ly.get("nayin") or "-"),
                "-",
            ]
        )
    if isinstance(lr, Mapping):
        wk = WEEKDAY_ZH.get(
            str(lr.get("weekday") or "").lower(), str(lr.get("weekday") or "-")
        )
        rows.append(
            [
                "流日",
                str(lr.get("pillar") or "-"),
                str(lr.get("stem_ten_god") or "-"),
                str(lr.get("nayin") or "-"),
                wk,
            ]
        )
    if isinstance(ls, Mapping):
        note = (
            f"{ls['hour']}时({ls['shichen']}时)"
            if ls.get("hour") is not None and ls.get("shichen")
            else "-"
        )
        rows.append(
            [
                "流时",
                str(ls.get("pillar") or "-"),
                str(ls.get("stem_ten_god") or "-"),
                str(ls.get("nayin") or "-"),
                note,
            ]
        )
    if rows:
        lines.append("")
        lines.extend(
            render_markdown_table(["层次", "干支", "天干十神", "纳音", "备注"], rows)
        )

    return _finish(lines, payload, ctx, heading_level)


def render_bazi_compatibility(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('bazi_compatibility')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    rel = ctx.take(payload, "relationship_type")
    er = ctx.take(payload, "element_relationship")
    bits: list[str] = []
    if rel:
        bits.append(f"关系类型: {rel}")
    if isinstance(er, Mapping):
        p1e = ELEM_ZH.get(
            str(er.get("person1_element") or ""), str(er.get("person1_element") or "")
        )
        p2e = ELEM_ZH.get(
            str(er.get("person2_element") or ""), str(er.get("person2_element") or "")
        )
        rt = str(er.get("relationship_type") or "")
        bits.append(f"日主五行: {p1e} vs {p2e} ({rt})")
    if bits:
        lines.append("- " + " | ".join(bits))

    nc = ctx.take(payload, "natal_contexts")
    if isinstance(nc, Mapping):
        lines.append("")
        prows: list[list[str]] = []
        for pk in ("person1", "person2"):
            pdata = nc.get(pk)
            if not isinstance(pdata, Mapping):
                continue
            fp = pdata.get("four_pillars")
            fp_s = "-"
            if isinstance(fp, Mapping):
                fp_s = " ".join(
                    f"{fp[c].get('stem','')}{fp[c].get('branch','')}"
                    for c in ("year", "month", "day", "hour")
                    if isinstance(fp.get(c), Mapping)
                )
            ed = pdata.get("element_distribution")
            ed_s = format_element_dist(ed) if isinstance(ed, Mapping) else "-"
            prows.append([pk, fp_s, ed_s])
        if prows:
            lines.extend(render_markdown_table(["命主", "四柱", "五行分布"], prows))

    ccr = ctx.take(payload, "cross_chart_relations")
    if isinstance(ccr, Mapping):
        pairs = ccr.get("pairs")
        if isinstance(pairs, list) and pairs:
            lines.append("")
            lines.append(
                f"{'#' * min(heading_level + 1, 4)} 跨盘冲合刑害 ({len(pairs)}项)"
            )
            prows = []
            for item in pairs:
                if not isinstance(item, Mapping):
                    continue
                pos = item.get("positions")
                chars = item.get("characters")
                if isinstance(pos, list):
                    pos_s = " / ".join(_fmt_compat_pos(str(x)) for x in pos)
                else:
                    pos_s = _fmt_compat_pos(str(pos or "-"))
                ch_s = (
                    "-".join(str(x) for x in chars)
                    if isinstance(chars, list)
                    else str(chars or "-")
                )
                raw_kind = str(item.get("kind") or "-")
                raw_level = str(item.get("level") or "-")
                prows.append(
                    [
                        BAZI_RELATION_KIND_ZH.get(raw_kind, raw_kind),
                        BAZI_LEVEL_ZH.get(raw_level, raw_level),
                        pos_s,
                        ch_s,
                    ]
                )
            lines.extend(
                render_markdown_table(
                    ["关系", "层级", "位置", "干支"], prows, max_rows=ctx.max_table_rows
                )
            )
        rest_ccr = {
            k: v for k, v in ccr.items() if k != "pairs" and v not in (None, [], {})
        }
        if rest_ccr:
            lines.extend(render_generic_value(rest_ccr, ctx, level=heading_level + 1))

    return _finish(lines, payload, ctx, heading_level)


def render(
    tool_name: str,
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str] | None:
    if tool_name == "bazi_birth_chart" and (
        "four_pillars" in payload or "day_master" in payload
    ):
        return render_bazi_birth_chart(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "bazi_timing" and ("dayun" in payload or "liunian" in payload):
        return render_bazi_timing(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "bazi_compatibility" and "cross_chart_relations" in payload:
        return render_bazi_compatibility(
            payload, ctx, title=title, heading_level=heading_level
        )
    return None
