"""Tier 1 universal Markdown renderer (fallback for all 66 tools and unconsumed keys)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from fatebridge.application.rendering.context import RenderContext
from fatebridge.application.rendering.primitives import (
    render_epistemic_banner,
    render_markdown_table,
    render_omitted_footer,
)
from fatebridge.application.rendering.vocab import (
    BILINGUAL_BASE_FOR_ZH,
    BODY_ZH,
    NOISE_FALSE_KEYS,
    STATUS_ZH,
    tr_body,
    tr_tool,
)


def _is_empty(value: object) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _is_star_wrapper_list(items: Sequence[object]) -> bool:
    if not items or not all(isinstance(x, Mapping) for x in items):
        return False
    for x in items:
        assert isinstance(x, Mapping)
        keys = set(x.keys())
        if not keys or "name" not in keys:
            return False
        if not keys.issubset({"name", "brightness", "type", "mutagen", "sihua"}):
            return False
    return True


def _format_star_wrapper_list(items: Sequence[object]) -> str:
    out: list[str] = []
    for x in items:
        if not isinstance(x, Mapping):
            continue
        name = str(x.get("name") or "")
        extras = [
            str(x[k])
            for k in ("brightness", "mutagen", "sihua")
            if x.get(k) not in (None, "")
        ]
        out.append(f"{name}({','.join(extras)})" if extras else name)
    return " ".join(out)


def _dedupe_bilingual_keys(keys: Sequence[str]) -> list[str]:
    key_set = set(keys)
    drop: set[str] = set()
    for k in keys:
        base = BILINGUAL_BASE_FOR_ZH.get(k)
        if base and base in key_set:
            drop.add(base)
        if k.endswith("_label_zh"):
            stem = k[:-9]
            for cand in (stem, f"{stem}_en", f"{stem}_label"):
                if cand in key_set:
                    drop.add(cand)
        elif k.endswith("_zh"):
            stem = k[:-3]
            for cand in (stem, f"{stem}_en"):
                if cand in key_set:
                    drop.add(cand)
        elif k.endswith("_label"):
            stem = k[:-6]
            if stem in key_set:
                drop.add(stem)
    return [k for k in keys if k not in drop]


def _format_scalar(
    value: object,
    ctx: RenderContext,
    *,
    key: str = "",
    in_table: bool = False,
) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        if value is False and (in_table or key in NOISE_FALSE_KEYS):
            return None
        return "是" if value else "否"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return ctx.fmt_float(value, 2)
    if isinstance(value, str):
        if key == "status":
            return STATUS_ZH.get(value, value)
        if (
            "datetime" in key
            or key.endswith("_at")
            or key.endswith("_utc")
            or "T" in value
            and "+" in value
        ):
            return ctx.fmt_timestamp(value)
        return value
    if isinstance(value, list):
        if not value:
            return None
        if _is_star_wrapper_list(value):
            return _format_star_wrapper_list(value)
        if all(not isinstance(x, (dict, list)) for x in value):
            parts = [
                p
                for x in value
                if (p := _format_scalar(x, ctx, in_table=in_table)) is not None
            ]
            return ", ".join(parts) if parts else None
        return None
    if isinstance(value, Mapping):
        if not value:
            return None
        if "numerator" in value and "denominator" in value:
            unit = str(value.get("unit") or "").strip()
            frac = f"{value['numerator']}/{value['denominator']}"
            excl = value.get("excluded_before")
            if (
                isinstance(excl, Mapping)
                and "numerator" in excl
                and "denominator" in excl
            ):
                frac += f" (excl<{excl['numerator']}/{excl['denominator']})"
            return f"{unit} {frac}".strip()
        if len(value) <= 6 and all(
            not isinstance(v, (dict, list)) for v in value.values()
        ):
            keys = _dedupe_bilingual_keys(list(value.keys()))
            kv_parts: list[str] = []
            for k in keys:
                fv = _format_scalar(value[k], ctx, key=k, in_table=True)
                if fv is not None:
                    kv_parts.append(f"{k}:{fv}")
            return " ".join(kv_parts) if kv_parts else None
        return None
    return str(value)


def _try_render_table(
    items: Sequence[object],
    ctx: RenderContext,
) -> list[str] | None:
    if not items or not all(isinstance(x, Mapping) for x in items):
        return None
    if _is_star_wrapper_list(items):
        return ["- " + _format_star_wrapper_list(items)]
    dict_rows = [x for x in items if isinstance(x, Mapping)]
    all_keys: list[str] = []
    seen: set[str] = set()
    for row in dict_rows:
        for k, v in row.items():
            if _is_empty(v):
                continue
            if v is False and k in NOISE_FALSE_KEYS:
                continue
            if k not in seen:
                seen.add(k)
                all_keys.append(str(k))
    if not all_keys:
        return None
    cols = _dedupe_bilingual_keys(all_keys)
    # Only render as a flat table if every cell can be formatted inline.
    formatted_rows: list[list[str]] = []
    for row in dict_rows:
        f_row: list[str] = []
        for col in cols:
            raw = row.get(col)
            if _is_empty(raw):
                f_row.append("-")
                continue
            cell = _format_scalar(raw, ctx, key=col, in_table=True)
            if cell is None:
                if raw is False:
                    f_row.append("-")
                    continue
                return None
            f_row.append(cell)
        formatted_rows.append(f_row)
    # Drop columns that ended up entirely "-".
    kept_idx = [
        idx for idx in range(len(cols)) if any(r[idx] != "-" for r in formatted_rows)
    ]
    if not kept_idx:
        return None
    kept_cols = [cols[i] for i in kept_idx]
    kept_rows = [[r[i] for i in kept_idx] for r in formatted_rows]
    return render_markdown_table(kept_cols, kept_rows, max_rows=ctx.max_table_rows)


def _is_metric_scalar(val: object) -> bool:
    return val is None or isinstance(val, (int, float, bool))


def _try_render_metric_matrix(
    entries: Sequence[tuple[str, Mapping[str, object]]],
    ctx: RenderContext,
) -> list[str] | None:
    """Pivot >=3 numeric/bool metric dicts sharing the same >=4 scalar entity keys."""
    if len(entries) < 3:
        return None
    entity_keys: list[str] | None = None
    for _, mapping in entries:
        if not mapping or not all(_is_metric_scalar(v) for v in mapping.values()):
            return None
        ks = list(mapping.keys())
        if len(ks) < 4:
            return None
        if entity_keys is None:
            entity_keys = ks
        elif set(ks) != set(entity_keys):
            return None
    assert entity_keys is not None
    all_bodies = all(k in BODY_ZH for k in entity_keys)
    headers = ["项", *(metric for metric, _ in entries)]
    rows: list[list[str]] = []
    for ek in entity_keys:
        row_label = tr_body(ek) if all_bodies else str(ek)
        row = [row_label]
        for _, mapping in entries:
            val = mapping.get(ek)
            if isinstance(val, bool):
                row.append("是" if val else "否")
            elif val is None or val == "":
                row.append("-")
            elif isinstance(val, int):
                row.append(str(val))
            elif isinstance(val, float):
                row.append(ctx.fmt_float(val, 2))
            else:
                row.append(str(val))
        rows.append(row)
    return render_markdown_table(headers, rows, max_rows=ctx.max_table_rows)


def _try_render_mapping_table(
    mapping: Mapping[str, object],
    ctx: RenderContext,
) -> list[str] | None:
    if len(mapping) < 3 or not all(isinstance(v, Mapping) for v in mapping.values()):
        return None
    dict_items = [(str(k), v) for k, v in mapping.items() if isinstance(v, Mapping)]
    # Check if values share substantial flat structure
    all_keys: list[str] = []
    seen: set[str] = set()
    for _, row in dict_items:
        for k, v in row.items():
            if _is_empty(v) or (v is False and k in NOISE_FALSE_KEYS):
                continue
            if k not in seen:
                seen.add(k)
                all_keys.append(str(k))
    cols = _dedupe_bilingual_keys(all_keys)
    # Drop echo columns where every non-empty cell equals its row key
    cols = [
        col
        for col in cols
        if not all(
            str(row.get(col)) == rkey
            for rkey, row in dict_items
            if not _is_empty(row.get(col))
        )
    ]
    if not cols or len(cols) > 18:
        return None
    all_bodies = all(rkey in BODY_ZH for rkey, _ in dict_items)
    formatted_rows: list[list[str]] = []
    for rkey, row in dict_items:
        f_row = [tr_body(rkey) if all_bodies else rkey]
        for col in cols:
            raw = row.get(col)
            if _is_empty(raw):
                f_row.append("-")
                continue
            cell = _format_scalar(raw, ctx, key=col, in_table=True)
            if cell is None:
                if raw is False:
                    f_row.append("-")
                    continue
                return None
            f_row.append(cell)
        formatted_rows.append(f_row)
    kept_idx = [
        idx
        for idx in range(len(cols))
        if any(r[idx + 1] != "-" for r in formatted_rows)
    ]
    if not kept_idx:
        return None
    kept_cols = ["项", *(cols[i] for i in kept_idx)]
    kept_rows = [[r[0], *(r[i + 1] for i in kept_idx)] for r in formatted_rows]
    return render_markdown_table(kept_cols, kept_rows, max_rows=ctx.max_table_rows)


def _group_metric_siblings(
    nested: Sequence[tuple[str, object]],
) -> tuple[list[tuple[str, Mapping[str, object]]], list[tuple[str, object]]]:
    """Identify >=3 sibling numeric/bool dicts sharing the same >=4 scalar keys."""
    groups: dict[frozenset[str], list[tuple[str, Mapping[str, object]]]] = {}
    for k, v in nested:
        if (
            isinstance(v, Mapping)
            and len(v) >= 4
            and all(_is_metric_scalar(sv) for sv in v.values())
        ):
            sig = frozenset(str(sk) for sk in v.keys())
            groups.setdefault(sig, []).append((k, v))
    best_sig: frozenset[str] | None = None
    best_group: list[tuple[str, Mapping[str, object]]] = []
    for sig, grp in groups.items():
        if len(grp) >= 3 and len(grp) > len(best_group):
            best_sig = sig
            best_group = grp
    if best_sig is None:
        return [], list(nested)
    grouped_keys = {k for k, _ in best_group}
    remaining = [(k, v) for k, v in nested if k not in grouped_keys]
    return best_group, remaining


def render_generic_value(
    value: object,
    ctx: RenderContext,
    *,
    level: int = 2,
) -> list[str]:
    """Recursively render an arbitrary canonical JSON value into clean Markdown."""
    if _is_empty(value):
        return []
    if isinstance(value, Mapping):
        raw_keys = [
            k
            for k, v in value.items()
            if k != "run_metadata"
            and not _is_empty(v)
            and not (v is False and k in NOISE_FALSE_KEYS)
        ]
        keys = _dedupe_bilingual_keys(raw_keys)
        scalars: list[str] = []
        nested: list[tuple[str, object]] = []
        for k in keys:
            v = value[k]
            fv = _format_scalar(v, ctx, key=k, in_table=False)
            if fv is not None:
                scalars.append(f"{k}: {fv}")
            else:
                nested.append((k, v))
        out: list[str] = []
        if scalars:
            out.append("- " + " | ".join(scalars))
        metric_group, remaining_nested = _group_metric_siblings(nested)
        if metric_group:
            mtx = _try_render_metric_matrix(metric_group, ctx)
            if mtx is not None:
                out.extend(mtx)
            else:
                remaining_nested = nested
        for k, v in remaining_nested:
            hdr = "#" * min(max(level, 2), 4)
            if isinstance(v, list):
                tbl = _try_render_table(v, ctx)
                if tbl is not None:
                    out.append(f"\n{hdr} {k}")
                    out.extend(tbl)
                    continue
            elif isinstance(v, Mapping):
                if all(isinstance(sv, Mapping) for sv in v.values()):
                    sub_entries = [
                        (str(sk), sv) for sk, sv in v.items() if isinstance(sv, Mapping)
                    ]
                    mtx = _try_render_metric_matrix(sub_entries, ctx)
                    if mtx is not None:
                        out.append(f"\n{hdr} {k}")
                        out.extend(mtx)
                        continue
                mtbl = _try_render_mapping_table(v, ctx)
                if mtbl is not None:
                    out.append(f"\n{hdr} {k}")
                    out.extend(mtbl)
                    continue
            body = render_generic_value(v, ctx, level=level + 1)
            if body:
                out.append(f"\n{hdr} {k}")
                out.extend(body)
        return out
    if isinstance(value, list):
        tbl = _try_render_table(value, ctx)
        if tbl is not None:
            return tbl
        out = []
        limit = ctx.max_table_rows
        for item in value[:limit]:
            fv = _format_scalar(item, ctx)
            if fv is not None:
                out.append(f"- {fv}")
            else:
                sub = render_generic_value(item, ctx, level=level)
                if sub:
                    out.extend(sub)
        if len(value) > limit:
            out.append(
                f"> 已显示前 {limit} 条，共 {len(value)} 条；请收窄时间窗或使用 fields 投影"
            )
        return out
    fv = _format_scalar(value, ctx)
    return [f"- {fv}"] if fv is not None else []


def render_generic_tool(
    tool_name: str,
    payload: Mapping[str, object],
    ctx: RenderContext,
    *,
    title: str | None = None,
    heading_level: int = 1,
) -> list[str]:
    """Render any tool payload via the universal Markdown fallback."""
    lines: list[str] = []
    hdr_mark = "#" * min(max(heading_level, 1), 3)
    label = title or tr_tool(tool_name)
    lines.append(f"{hdr_mark} {label}")
    lines.extend(render_epistemic_banner(payload, ctx))
    remaining = ctx.unconsumed_items(payload)
    body = render_generic_value(remaining, ctx, level=heading_level + 1)
    if body:
        lines.append("")
        lines.extend(body)
    footer = render_omitted_footer(payload)
    if footer:
        lines.append(footer)
    return lines
