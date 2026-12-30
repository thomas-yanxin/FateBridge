"""Cross-tradition batch Markdown dossier assembler with semantic header hoisting."""

from __future__ import annotations

from collections.abc import Mapping

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.vocab import GENDER_ZH, tr_tool


def _resolve_refs(
    node: object,
    shared: Mapping[str, object],
) -> object:
    """Resolve #/shared/<key> pointers lazily without deepcopying the batch payload."""
    if isinstance(node, Mapping):
        if (
            len(node) == 1
            and "$ref" in node
            and isinstance(node["$ref"], str)
            and node["$ref"].startswith("#/shared/")
        ):
            key = node["$ref"].removeprefix("#/shared/")
            if key in shared:
                return shared[key]
        # Avoid allocating new dicts if no nested $ref exists
        new_dict: dict[str, object] | None = None
        for k, v in node.items():
            rv = _resolve_refs(v, shared)
            if rv is not v:
                if new_dict is None:
                    new_dict = dict(node)
                new_dict[str(k)] = rv
        return new_dict if new_dict is not None else node
    if isinstance(node, list):
        new_list: list[object] | None = None
        for i, item in enumerate(node):
            ri = _resolve_refs(item, shared)
            if ri is not item:
                if new_list is None:
                    new_list = list(node)
                new_list[i] = ri
        return new_list if new_list is not None else node
    return node


def _extract_common_header(
    resolved_calls: list[tuple[str, str, Mapping[str, object]]],
    *,
    subjects: Mapping[str, object] | None = None,
    context: Mapping[str, object] | None = None,
    batch_payload: Mapping[str, object] | None = None,
) -> tuple[list[str], frozenset[str], tuple[object, ...] | None]:
    """Hoist one canonical subject/clock header across all calls in a batch."""
    lines: list[str] = []
    hoisted_keys: set[str] = set()
    first_sig: tuple[object, ...] | None = None

    # Gather first available person_info with time_adjustment, analysis_context, lunar_date
    pi: Mapping[str, object] | None = None
    ac: Mapping[str, object] | None = None
    lunar: Mapping[str, object] | None = None
    for _, _, res in resolved_calls:
        cand_pi = res.get("person_info")
        if (
            pi is None
            and isinstance(cand_pi, Mapping)
            and cand_pi.get("birth_datetime")
        ):
            pi = cand_pi
        cand_ac = res.get("analysis_context")
        if (
            ac is None
            and isinstance(cand_ac, Mapping)
            and (cand_ac.get("analysis_datetime") or cand_ac.get("corrected_datetime"))
        ):
            ac = cand_ac
        cand_lunar = res.get("lunar_date")
        if lunar is None and isinstance(cand_lunar, Mapping) and cand_lunar.get("year"):
            lunar = cand_lunar

    subject_count = len(subjects) if isinstance(subjects, Mapping) else 0
    if subject_count > 1 and isinstance(subjects, Mapping):
        for sid, prof in subjects.items():
            if not isinstance(prof, Mapping):
                continue
            g = GENDER_ZH.get(str(prof.get("gender") or ""), "")
            dt = f"{prof.get('birth_year')}-{prof.get('birth_month')}-{prof.get('birth_day')}"
            if prof.get("birth_hour") is not None:
                dt += f" {prof.get('birth_hour')}:{int(str(prof.get('birth_minute') or 0)):02d}"
            place = str(prof.get("birth_place") or "")
            tz = str(prof.get("birth_timezone") or "")
            bits = [x for x in (g, f"出生 {dt}", place, tz) if x]
            lines.append(f"- 命主 {sid}: " + " | ".join(bits))
    elif pi is not None:
        g = GENDER_ZH.get(str(pi.get("gender") or ""), "")
        place = str(pi.get("birth_place") or "")
        tz = str(pi.get("birth_timezone") or "")
        ta = pi.get("time_adjustment")
        lon_str = ""
        lon_val = ta.get("longitude") if isinstance(ta, Mapping) else None
        birth_lon = pi.get("birth_longitude")
        if isinstance(lon_val, (int, float)) and not isinstance(lon_val, bool):
            lon_str = f" {float(lon_val):.2f}°E"
        elif isinstance(birth_lon, (int, float)) and not isinstance(birth_lon, bool):
            lon_str = f" {float(birth_lon):.2f}°E"
        prefix = "命主: "
        if isinstance(subjects, Mapping) and len(subjects) == 1:
            only_id = next(iter(subjects.keys()))
            prefix = f"命主 {only_id}: "
        lines.append(
            f"- {prefix}{g + ' | ' if g else ''}出生 {pi.get('birth_datetime')} "
            f"({place}{lon_str}, {tz})"
        )
        if isinstance(ta, Mapping) and ta.get("applied") is True:
            total = float(ta.get("total_correction_minutes") or 0)
            lon_c = float(ta.get("longitude_correction_minutes") or 0)
            eot = float(ta.get("equation_of_time_minutes") or 0)
            dst = float(ta.get("daylight_saving_minutes") or 0)
            norm_dt = pi.get("normalized_birth_datetime") or ""
            dst_part = f" / 夏令时-{dst:.0f}" if dst else ""
            lines.append(
                f"- 真太阳时: {norm_dt} "
                f"(总修正 {total:+.2f}分: 经度{lon_c:+.2f} / 均时差{eot:+.2f}{dst_part})"
            )
            first_sig = (
                pi.get("birth_datetime"),
                round(total, 2),
                tz,
            )
            hoisted_keys.add("person_info")

    lunar_parts: list[str] = []
    if lunar is not None:
        leap = "闰" if lunar.get("is_leap_month") else ""
        lunar_parts.append(
            f"农历 {lunar.get('year')}年{leap}{lunar.get('month')}月{lunar.get('day')}日"
        )
    if ac is not None and ac.get("analysis_datetime"):
        ad = str(ac["analysis_datetime"])
        if "." in ad and "+" in ad:
            head, tail = ad.split(".", 1)
            plus_idx = tail.find("+")
            if plus_idx >= 0:
                ad = f"{head}{tail[plus_idx:]}"
        lunar_parts.append(f"分析时刻 {ad}")
        hoisted_keys.add("analysis_context")
    elif isinstance(context, Mapping) and context.get("analysis_year"):
        ad = f"{context.get('analysis_year')}-{context.get('analysis_month')}-{context.get('analysis_day')}"
        if context.get("analysis_hour") is not None:
            ad += f" {context.get('analysis_hour')}:{int(str(context.get('analysis_minute') or 0)):02d}"
        lunar_parts.append(f"分析时刻 {ad}")
    if isinstance(batch_payload, Mapping) and batch_payload.get("as_of"):
        lunar_parts.append(f"时钟基准 {batch_payload['as_of']}")
    if lunar_parts:
        lines.append("- " + " | ".join(lunar_parts))

    if not lines:
        return [], frozenset(), None
    return ["## 命主与时间口径", *lines], frozenset(hoisted_keys), first_sig


def render_batch_output(
    batch_payload: Mapping[str, object],
    *,
    subjects: Mapping[str, object] | None = None,
    context: Mapping[str, object] | None = None,
) -> str:
    """Render a multi-tool batch response into a deduplicated cross-tradition Markdown dossier."""
    from fatebridge.application.rendering.dispatch import (
        render_error_output,
        render_tool_lines,
    )

    shared_raw = batch_payload.get("shared")
    shared: Mapping[str, object] = shared_raw if isinstance(shared_raw, Mapping) else {}
    raw_results = batch_payload.get("results")
    results = raw_results if isinstance(raw_results, list) else []

    resolved_ok: list[tuple[str, str, Mapping[str, object]]] = []
    for entry in results:
        if not isinstance(entry, Mapping) or not entry.get("ok"):
            continue
        cid = str(entry.get("id") or "")
        tool = str(entry.get("tool") or "")
        res = _resolve_refs(entry.get("result"), shared)
        if isinstance(res, Mapping):
            resolved_ok.append((cid, tool, res))

    header_lines, hoisted_keys, hoisted_sig = _extract_common_header(
        resolved_ok,
        subjects=subjects,
        context=context,
        batch_payload=batch_payload,
    )

    lines: list[str] = ["# 跨体系合参排盘"]
    status = batch_payload.get("status")
    if isinstance(status, str) and status not in ("ok", "complete"):
        lines.append(f"> 批次状态: {status}")
    if header_lines:
        lines.append("")
        lines.extend(header_lines)

    # Track cross-call duplicate structural blocks (e.g. four_pillars, element_distribution)
    seen_blocks: dict[str, tuple[str, object]] = {}

    for idx, entry in enumerate(results, start=1):
        if not isinstance(entry, Mapping):
            continue
        cid = str(entry.get("id") or f"call_{idx}")
        tool = str(entry.get("tool") or "")
        ok = bool(entry.get("ok"))
        lines.append("")
        if not ok:
            lines.append(f"## {idx}. {tr_tool(tool)} [{cid}] 调用失败")
            err = entry.get("error")
            if isinstance(err, Mapping):
                lines.append(render_error_output(err))
            else:
                lines.append(f"> 错误: {err}")
            continue

        res = _resolve_refs(entry.get("result"), shared)
        if not isinstance(res, Mapping):
            lines.append(f"## {idx}. {tr_tool(tool)} [{cid}]")
            lines.append(f"- {res}")
            continue

        prior_refs: dict[str, str] = {}
        for dedupe_key in ("four_pillars", "element_distribution"):
            if dedupe_key in res and res[dedupe_key]:
                prev = seen_blocks.get(dedupe_key)
                if prev is not None and prev[1] == res[dedupe_key]:
                    prior_refs[dedupe_key] = prev[0]
                elif prev is None:
                    seen_blocks[dedupe_key] = (cid, res[dedupe_key])

        ctx = RenderContext(
            in_batch=True,
            call_id=cid,
            hoisted_subject_keys=hoisted_keys,
            prior_refs=prior_refs,
            hoisted_time_signature=hoisted_sig,
        )
        section = render_tool_lines(
            tool,
            res,
            ctx,
            title=f"{idx}. {tr_tool(tool)} [{cid}]",
            heading_level=2,
        )
        lines.extend(section)

    return "\n".join(lines).strip()
