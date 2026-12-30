"""Ziwei Doushu family Markdown renderers."""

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
    DIRECTION_ZH,
    MUTAGEN_ZH,
    ZIWEI_SCOPE_ZH,
    tr_tool,
)


def _format_palace_stars(pal: Mapping[str, object]) -> tuple[str, str]:
    raw_maj = pal.get("major_stars")
    maj_set = set(str(x) for x in raw_maj) if isinstance(raw_maj, list) else set()
    maj_list: list[str] = []
    min_list: list[str] = []
    detail = pal.get("stars_detail")
    if isinstance(detail, list):
        for st in detail:
            if not isinstance(st, Mapping):
                continue
            name = str(st.get("name") or "")
            br = st.get("brightness")
            lbl = f"{name}({br})" if br else name
            if name in maj_set:
                maj_list.append(lbl)
            else:
                min_list.append(lbl)
    return (" ".join(maj_list) or "空宫", " ".join(min_list) or "-")


def render_ziwei_birth_chart(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('ziwei_birth_chart')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if payload.get("status") == "complete":
        ctx.mark_consumed(payload, "status")

    # Suppress redundant clock/calendar scalars when hoisted in batch
    if ctx.in_batch and "person_info" in ctx.hoisted_subject_keys:
        ctx.mark_consumed(payload, "analysis_context", "lunar_date", "time_algorithm")
    else:
        ac = ctx.take(payload, "analysis_context")
        if isinstance(ac, Mapping):
            parts = [
                f"出生 {ac.get('input_datetime')}",
                (
                    f"真太阳时 {ac.get('corrected_datetime')}"
                    if ac.get("corrected_datetime")
                    else ""
                ),
                f"农历 {ac.get('lunar_display')}" if ac.get("lunar_display") else "",
            ]
            lines.append("- " + " | ".join(p for p in parts if p))
        ctx.mark_consumed(payload, "lunar_date", "time_algorithm")

    # Core structural line
    wxj = ctx.take(payload, "wuxing_ju")
    mg = ctx.take(payload, "ming_gong")
    sg = ctx.take(payload, "shen_gong")
    lyg = ctx.take(payload, "laiyin_gong")
    dax = ctx.take(payload, "daxian_direction")
    school = ctx.take(payload, "school")
    astro_t = ctx.take(payload, "astro_type")
    ctx.mark_consumed(payload, "hour_branch", "zidou_branch")
    cal_cycles = payload.get("calendar_cycles")
    _basic_cycle_keys = {
        "status",
        "changsheng_start",
        "changsheng_direction",
        "changsheng_rule",
        "boshi_start",
        "boshi_direction",
        "boshi_rule",
    }
    if not isinstance(cal_cycles, Mapping) or set(cal_cycles.keys()).issubset(
        _basic_cycle_keys
    ):
        ctx.mark_consumed(payload, "calendar_cycles")

    core_bits: list[str] = []
    if isinstance(wxj, Mapping) and wxj.get("label"):
        nayin = f"({wxj['nayin']})" if wxj.get("nayin") else ""
        core_bits.append(f"{wxj['label']}{nayin}")
    if isinstance(mg, Mapping):
        core_bits.append(f"命宫 {mg.get('ganzhi') or mg.get('branch') or ''}")
    if isinstance(sg, Mapping):
        core_bits.append(f"身宫 {sg.get('ganzhi') or sg.get('branch') or ''}")
    if isinstance(lyg, Mapping):
        core_bits.append(f"来因 {lyg.get('name','')}({lyg.get('ganzhi','')})")
    if isinstance(dax, str):
        core_bits.append("大限" + DIRECTION_ZH.get(dax, dax))
    if isinstance(school, str) and school != "default":
        core_bits.append(f"派别:{school}")
    if isinstance(astro_t, str) and astro_t != "heaven":
        core_bits.append(f"盘:{astro_t}")
    if core_bits:
        lines.append("- " + " | ".join(core_bits))

    sh = ctx.take(payload, "sihua")
    ys = ctx.take(payload, "year_stem")
    cm = ctx.take(payload, "chart_masters")
    sh_bits: list[str] = []
    if isinstance(sh, Mapping):
        pairs = " ".join(f"{MUTAGEN_ZH.get(k,k)}-{v}" for k, v in sh.items() if v)
        sh_bits.append(f"生年四化({ys or ''}): {pairs}")
    if isinstance(cm, Mapping):
        life = cm.get("life")
        body = cm.get("body")
        m_parts: list[str] = []
        if isinstance(life, Mapping) and life.get("star"):
            m_parts.append(f"命主 {life['star']}({life.get('natal_palace_name','')})")
        if isinstance(body, Mapping) and body.get("star"):
            m_parts.append(f"身主 {body['star']}({body.get('natal_palace_name','')})")
        if m_parts:
            sh_bits.append(" / ".join(m_parts))
    if sh_bits:
        lines.append("- " + " | ".join(sh_bits))

    np = ctx.take(payload, "named_patterns")
    if isinstance(np, Mapping):
        matched = np.get("matched")
        names = (
            [
                str(m.get("name"))
                for m in matched
                if isinstance(m, Mapping) and m.get("name")
            ]
            if isinstance(matched, list)
            else []
        )
        checked = np.get("total_checked")
        chk_s = f" (共检{checked}项)" if checked is not None else ""
        lines.append(f"- 命中格局: {', '.join(names) or '无'}{chk_s}")

    rv = ctx.take(payload, "reading_view")
    if isinstance(rv, Mapping) and isinstance(rv.get("palaces"), list):
        rows: list[list[str]] = []
        for pal in rv["palaces"]:
            if not isinstance(pal, Mapping):
                continue
            maj, minor = _format_palace_stars(pal)
            s12 = f"{pal.get('changsheng12','')}/{pal.get('boshi12','')}"
            rows.append(
                [
                    str(pal.get("palace_name") or "-"),
                    str(pal.get("palace_ganzhi") or "-"),
                    str(pal.get("daxian") or "-"),
                    maj,
                    minor,
                    s12.strip("/") or "-",
                ]
            )
        if rows:
            lines.append("")
            lines.extend(
                render_markdown_table(
                    ["宫位", "干支", "大限", "主星", "辅杂星", "十二神"], rows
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


def render_ziwei_timing(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('ziwei_timing')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if payload.get("status") == "complete":
        ctx.mark_consumed(payload, "status")

    if ctx.in_batch and "analysis_context" in ctx.hoisted_subject_keys:
        ctx.mark_consumed(payload, "analysis_context")
    else:
        ac = ctx.take(payload, "analysis_context")
        if isinstance(ac, Mapping) and ac.get("analysis_datetime"):
            lines.append(
                f"- 分析时刻: {ctx.fmt_timestamp(str(ac['analysis_datetime']))}"
            )

    bits: list[str] = []
    if payload.get("nominal_age") is not None:
        bits.append(f"虚岁: {ctx.take(payload, 'nominal_age')}")
    if payload.get("doujun_branch") is not None:
        bits.append(f"斗君: {ctx.take(payload, 'doujun_branch')}")
    school = ctx.take(payload, "school")
    if isinstance(school, str) and school != "default":
        bits.append(f"派别: {school}")
    ctx.mark_consumed(payload, "astro_type", "childhood_limit")
    if bits:
        lines.append("- " + " | ".join(bits))

    scopes = ctx.take(payload, "scopes")
    if isinstance(scopes, Mapping) and scopes:
        srows: list[list[str]] = []
        for sk, sv in scopes.items():
            if not isinstance(sv, Mapping):
                continue
            mut = sv.get("mutagen")
            mut_s = (
                " ".join(
                    f"{MUTAGEN_ZH.get(mk, mk)}-{mv}" for mk, mv in mut.items() if mv
                )
                if isinstance(mut, Mapping)
                else "-"
            )
            srows.append(
                [
                    ZIWEI_SCOPE_ZH.get(sk, sk) or sk,
                    str(sv.get("natal_palace_name") or "-"),
                    str(sv.get("palace_ganzhi") or sv.get("branch") or "-"),
                    mut_s,
                ]
            )
        if srows:
            lines.append("")
            lines.extend(
                render_markdown_table(["层次", "落本命宫", "干支", "四化"], srows)
            )

    stacked = ctx.take(payload, "stacked_sihua")
    if isinstance(stacked, Mapping) and isinstance(stacked.get("by_star"), list):
        strows: list[list[str]] = []
        for item in stacked["by_star"]:
            if not isinstance(item, Mapping):
                continue
            hits = item.get("hits")
            hit_s = (
                " ".join(
                    (
                        f"{ZIWEI_SCOPE_ZH.get(str(h).split(':',1)[0], str(h).split(':',1)[0])}{MUTAGEN_ZH.get(str(h).split(':',1)[1], str(h).split(':',1)[1])}"
                        if ":" in str(h)
                        else str(h)
                    )
                    for h in hits
                )
                if isinstance(hits, list)
                else "-"
            )
            strows.append(
                [
                    str(item.get("star") or "-"),
                    str(item.get("natal_palace_name") or "-"),
                    hit_s,
                ]
            )
        if strows:
            lines.append("")
            lines.append(f"{'#' * min(heading_level + 1, 4)} 叠宫四化")
            lines.extend(render_markdown_table(["星曜", "本命宫", "叠化层次"], strows))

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


def _render_flying_sihua_block(data: Mapping[str, object]) -> list[str]:
    rows: list[list[str]] = []
    for _, entry in data.items():
        if not isinstance(entry, Mapping):
            continue
        src = f"{entry.get('source_palace','')}({entry.get('source_palace_ganzhi','')})"
        trans = entry.get("transforms")
        if not isinstance(trans, list):
            continue
        parts = [
            f"{t.get('transformation_zh', t.get('transformation',''))}:{t.get('star','')}→{t.get('target_palace','')}"
            for t in trans
            if isinstance(t, Mapping)
        ]
        if parts:
            rows.append([src, " · ".join(parts)])
    return render_markdown_table(["发射宫", "飞化落宫"], rows)


def render_ziwei_compatibility(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('ziwei_compatibility')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if payload.get("status") == "complete":
        ctx.mark_consumed(payload, "status")
    ctx.mark_consumed(payload, "school", "astro_type")
    if ctx.in_batch and "person_info" in ctx.hoisted_subject_keys:
        ctx.mark_consumed(payload, "person_info")

    for key, label in (
        ("person1_to_person2_flying_sihua", "甲飞乙四化"),
        ("person2_to_person1_flying_sihua", "乙飞甲四化"),
    ):
        val = ctx.take(payload, key)
        if isinstance(val, Mapping) and val:
            lines.append("")
            lines.append(f"{'#' * min(heading_level + 1, 4)} {label}")
            lines.extend(_render_flying_sihua_block(val))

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
    if tool_name == "ziwei_birth_chart" and "reading_view" in payload:
        return render_ziwei_birth_chart(
            payload, ctx, title=title, heading_level=heading_level
        )
    if tool_name == "ziwei_timing" and (
        "scopes" in payload or "stacked_sihua" in payload
    ):
        return render_ziwei_timing(
            payload, ctx, title=title, heading_level=heading_level
        )
    if (
        tool_name == "ziwei_compatibility"
        and "person1_to_person2_flying_sihua" in payload
    ):
        return render_ziwei_compatibility(
            payload, ctx, title=title, heading_level=heading_level
        )
    return None
