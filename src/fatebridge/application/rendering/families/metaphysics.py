"""Metaphysics (Qimen, Liuren, Taiyi, Jinkou, Sanshi) Markdown renderers."""

from __future__ import annotations

from collections.abc import Mapping

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.generic import render_generic_value
from fatebridge.application.rendering.primitives import (
    render_epistemic_banner,
    render_markdown_table,
    render_omitted_footer,
)
from fatebridge.application.rendering.vocab import DOOR_REL_ZH, tr_tool


def _fmt_fp_inline(fp: Mapping[str, object]) -> str:
    parts: list[str] = []
    for c in ("year", "month", "day", "hour"):
        col = fp.get(c)
        if isinstance(col, Mapping):
            parts.append(f"{col.get('stem','')}{col.get('branch','')}")
    return " ".join(parts)


def render_qimen(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('qimen')}"]
    lines.extend(render_epistemic_banner(payload, ctx))

    ac = ctx.take(payload, "analysis_context")
    fp = ctx.take(payload, "four_pillars")
    ju_text = ctx.take(payload, "ju_text")
    ctx.mark_consumed(
        payload,
        "dun_type",
        "ju_number",
        "yuan",
        "day_ganzhi",
        "time_ganzhi",
        "layout",
        "lodging_policy",
        "ju_method",
        "god_profile",
        "season_profile",
        "fu_tou",
        "day_xun_head",
        "ju_term",
        "stem_context",
        "void_palaces",
    )
    if not payload.get("source_disagreements"):
        ctx.mark_consumed(payload, "source_disagreements")
    line1: list[str] = []
    if isinstance(ac, Mapping) and not (
        ctx.in_batch and "analysis_context" in ctx.hoisted_subject_keys
    ):
        dt = ac.get("corrected_datetime") or ac.get("input_datetime")
        jq = ac.get("current_jieqi") or ""
        lu = ac.get("lunar_display") or ""
        cal = "/".join(str(x) for x in (jq, lu) if x)
        line1.append(f"时刻: {dt}{f' ({cal})' if cal else ''}")
    if ju_text:
        line1.append(str(ju_text))
    if isinstance(fp, Mapping):
        if "four_pillars" in ctx.prior_refs:
            line1.append(f"四柱同 [{ctx.prior_refs['four_pillars']}]")
        else:
            line1.append("四柱 " + _fmt_fp_inline(fp))
    if line1:
        lines.append("- " + " | ".join(line1))

    zf = ctx.take(payload, "zhifu")
    zs = ctx.take(payload, "zhishi")
    xh = ctx.take(payload, "xun_head")
    kw = ctx.take(payload, "kongwang")
    dkw = ctx.take(payload, "day_kongwang")
    hs_obj = ctx.take(payload, "horse_star")
    line2: list[str] = []
    if isinstance(zf, Mapping) and zf.get("star"):
        line2.append(f"值符 {zf['star']}({zf.get('palace','')})")
    if isinstance(zs, Mapping) and zs.get("door"):
        line2.append(f"值使 {zs['door']}({zs.get('palace','')})")
    if xh:
        line2.append(f"旬首 {xh}")
    if kw or dkw:
        line2.append(f"空亡 时({kw or '-'}) 日({dkw or '-'})")
    if isinstance(hs_obj, Mapping) and hs_obj.get("palace"):
        line2.append(f"驿马 {hs_obj['palace']}")
    if line2:
        lines.append("- " + " | ".join(line2))

    # Surface any True structure flags (fuyin/fanyin/etc.)
    st = ctx.take(payload, "structure")
    if isinstance(st, Mapping):
        active_st = [str(k) for k, v in st.items() if v is True]
        if active_st:
            lines.append("- 盘局特征: " + ", ".join(active_st))

    palaces = ctx.take(payload, "palaces")
    if isinstance(palaces, list) and palaces:
        rows: list[list[str]] = []
        for p in palaces:
            if not isinstance(p, Mapping):
                continue
            marks: list[str] = []
            if p.get("is_horse_palace"):
                marks.append("驿马")
            if p.get("door_pressure"):
                marks.append("门迫")
            if (
                isinstance(p.get("hour_void_branches"), list)
                and p["hour_void_branches"]
            ):
                marks.append(
                    f"时空({''.join(str(x) for x in p['hour_void_branches'])})"
                )
            if isinstance(p.get("day_void_branches"), list) and p["day_void_branches"]:
                marks.append(f"日空({''.join(str(x) for x in p['day_void_branches'])})")
            if isinstance(p.get("wonder_tombs"), list) and p["wonder_tombs"]:
                marks.append(f"奇墓({''.join(str(x) for x in p['wonder_tombs'])})")
            if isinstance(p.get("instrument_tombs"), list) and p["instrument_tombs"]:
                marks.append(f"仪墓({''.join(str(x) for x in p['instrument_tombs'])})")
            if isinstance(p.get("punishments"), list) and p["punishments"]:
                marks.append(f"击刑({''.join(str(x) for x in p['punishments'])})")
            if isinstance(p.get("hosted_stars"), list) and p["hosted_stars"]:
                marks.append(f"寄星({','.join(str(x) for x in p['hosted_stars'])})")
            hs = (
                "/".join(str(x) for x in p["heaven_stems"])
                if isinstance(p.get("heaven_stems"), list) and p["heaven_stems"]
                else str(p.get("heaven_stem") or "-")
            )
            es = (
                "/".join(str(x) for x in p["earth_stems"])
                if isinstance(p.get("earth_stems"), list) and p["earth_stems"]
                else str(p.get("earth_stem") or "-")
            )
            star = (
                f"{p['star']}({p.get('star_season_state','')})"
                if p.get("star")
                else "-"
            )
            rel = DOOR_REL_ZH.get(str(p.get("door_palace_relation") or ""), "")
            door = (
                f"{p['door']}({rel})"
                if p.get("door") and rel
                else str(p.get("door") or "-")
            )
            rows.append(
                [
                    str(p.get("name") or "-"),
                    str(p.get("god") or "-"),
                    star,
                    door,
                    hs,
                    es,
                    str(p.get("hidden_stem") or "-"),
                    " ".join(marks) or "-",
                ]
            )
        lines.append("")
        lines.extend(
            render_markdown_table(
                [
                    "宫位",
                    "八神",
                    "九星(旺相)",
                    "八门(门宫)",
                    "天盘",
                    "地盘",
                    "暗干",
                    "特殊标记",
                ],
                rows,
            )
        )

    pats = ctx.take(payload, "patterns")
    if isinstance(pats, list) and pats:
        pnames = [
            str(x.get("name") if isinstance(x, Mapping) else x) for x in pats if x
        ]
        if pnames:
            lines.append("- 格局: " + ", ".join(pnames))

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


def render_liuren(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('liuren')}"]
    lines.extend(render_epistemic_banner(payload, ctx))
    if ctx.in_batch and "analysis_context" in ctx.hoisted_subject_keys:
        ctx.mark_consumed(payload, "analysis_context")

    cls_obj = ctx.take(payload, "classification")
    if isinstance(cls_obj, Mapping):
        bits = [str(cls_obj.get("detail") or "")]
        pats = cls_obj.get("named_patterns")
        if isinstance(pats, list) and pats:
            bits.append("格局: " + ", ".join(str(x) for x in pats))
        if cls_obj.get("basis"):
            bits.append(str(cls_obj["basis"]))
        lines.append("- " + " | ".join(b for b in bits if b))

    fl = ctx.take(payload, "four_lessons")
    if isinstance(fl, list) and fl:
        lrows = [
            [
                f"第{x.get('index','')}课",
                str(
                    x.get("text")
                    or f"{x.get('upper_branch','')}/{x.get('lower_branch','')}"
                ),
                str(x.get("relation") or "-"),
                str(x.get("upper_lower_relation") or "-"),
                str(x.get("upper_day_stem_life_stage") or "-"),
            ]
            for x in fl
            if isinstance(x, Mapping)
        ]
        lines.append("")
        lines.extend(
            render_markdown_table(["课序", "课体", "六亲", "生克", "长生"], lrows)
        )

    tt = ctx.take(payload, "three_transmissions")
    if isinstance(tt, Mapping):
        trows: list[list[str]] = []
        for tk, tlbl in (("initial", "初传"), ("middle", "中传"), ("final", "末传")):
            tv = tt.get(tk)
            if not isinstance(tv, Mapping):
                continue
            kong = "空" if tv.get("xun_kong") is True else "-"
            trows.append(
                [
                    tlbl,
                    str(tv.get("ganzhi") or tv.get("branch") or "-"),
                    str(tv.get("relation") or "-"),
                    str(tv.get("god") or "-"),
                    str(tv.get("day_stem_life_stage") or "-"),
                    kong,
                ]
            )
        if trows:
            lines.append("")
            lines.extend(
                render_markdown_table(
                    ["三传", "干支", "六亲", "天将", "长生", "空亡"], trows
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


def render_sanshi_combined_chart(
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    hdr = "#" * min(max(heading_level, 1), 3)
    lines = [f"{hdr} {title or tr_tool('sanshi_combined_chart')}"]
    lines.extend(render_epistemic_banner(payload, ctx))

    ac = ctx.take(payload, "analysis_context")
    fp = ctx.take(payload, "four_pillars")
    bits: list[str] = []
    if isinstance(ac, Mapping) and not (
        ctx.in_batch and "analysis_context" in ctx.hoisted_subject_keys
    ):
        dt = f"{ac.get('date','')} {ac.get('time','')}".strip()
        tz = ac.get("timezone") or ""
        if dt:
            bits.append(f"时刻: {dt} {tz}".strip())
    if isinstance(fp, Mapping):
        if "four_pillars" in ctx.prior_refs:
            bits.append(f"四柱同 [{ctx.prior_refs['four_pillars']}]")
        else:
            bits.append("四柱 " + _fmt_fp_inline(fp))
    if bits:
        lines.append("- " + " | ".join(bits))

    qm = ctx.take(payload, "qimen")
    if isinstance(qm, Mapping):
        sub_ctx = RenderContext(
            in_batch=True,
            hoisted_subject_keys=frozenset({"analysis_context"}),
            prior_refs={"four_pillars": "本盘"},
            max_table_rows=ctx.max_table_rows,
            show_raw_precision=ctx.show_raw_precision,
        )
        lines.append("")
        lines.extend(
            render_qimen(qm, sub_ctx, title="奇门", heading_level=heading_level + 1)
        )

    ty = ctx.take(payload, "taiyi")
    if isinstance(ty, Mapping):
        sub_h = "#" * min(heading_level + 1, 4)
        cb = ty.get("core_board")
        tbits = [
            f"太乙宫:{ty.get('taiyi_palace','-')}",
            f"文昌宫:{ty.get('wenchang_palace','-')}",
        ]
        if isinstance(cb, Mapping):
            tbits.append(str(cb.get("main_calculation") or ""))
            if cb.get("jishen"):
                tbits.append(f"计神:{cb['jishen']}")
            if cb.get("shiji"):
                tbits.append(f"始击:{cb['shiji']}")
        lines.append("")
        lines.append(f"{sub_h} 太乙")
        lines.append("- " + " | ".join(b for b in tbits if b))
        ty_rest = {
            k: v
            for k, v in ty.items()
            if k not in {"taiyi_palace", "wenchang_palace", "core_board"}
            and v not in (None, [], {})
        }
        if ty_rest:
            lines.extend(render_generic_value(ty_rest, ctx, level=heading_level + 2))

    lr = ctx.take(payload, "liuren")
    if isinstance(lr, Mapping):
        sub_ctx = RenderContext(
            in_batch=True,
            hoisted_subject_keys=frozenset({"analysis_context"}),
            max_table_rows=ctx.max_table_rows,
            show_raw_precision=ctx.show_raw_precision,
        )
        lines.append("")
        lines.extend(
            render_liuren(lr, sub_ctx, title="六壬", heading_level=heading_level + 1)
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
    if tool_name == "qimen" and "palaces" in payload:
        return render_qimen(payload, ctx, title=title, heading_level=heading_level)
    if tool_name == "liuren" and (
        "four_lessons" in payload or "three_transmissions" in payload
    ):
        return render_liuren(payload, ctx, title=title, heading_level=heading_level)
    if tool_name == "sanshi_combined_chart" and (
        "qimen" in payload or "taiyi" in payload or "liuren" in payload
    ):
        return render_sanshi_combined_chart(
            payload, ctx, title=title, heading_level=heading_level
        )
    return None
