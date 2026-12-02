"""Prepare shared output before transport-specific JSON serialization."""

from collections.abc import Collection, Iterable, Mapping

from pydantic import BaseModel, JsonValue

from fatebridge.application.examples import evidence_views
from fatebridge.application.projection import (
    _apply_projection,
    _merge_selection_nodes,
    apply_selection,
    build_selection_tree,
    expand_field_views,
    extract_audit_fields,
    include_issues,
    projection_issues,
    prune_audit_fields,
    prune_omitted_paths,
)
from fatebridge.application.run_metadata import receipt_read_clock
from fatebridge.application.tool_spec import ToolSpec
from fatebridge.core.public_output import AUDIT_VIEW_NAME, schema_audit_paths
from fatebridge.core.receipt_models import RECEIPT_TELEMETRY_KEYS
from fatebridge.utils.errors import ParameterError


def _segments_overlap(a: str, b: str) -> bool:
    return all(
        x == y or x == "*" or y == "*" for x, y in zip(a.split("."), b.split("."))
    )


def _summarize_omitted(
    spec: ToolSpec | None,
    omitted: list[str],
    unomit_patterns: list[str],
) -> tuple[list[str], list[str]]:
    """Collapse omitted paths into compact OmitView names plus exact ungrouped/partial paths."""
    if not omitted:
        return [], []
    if spec is None or not spec.omit_views:
        return [], list(omitted)

    omitted_set = set(omitted)
    indexed_views = list(enumerate(spec.omit_views.items()))
    ordered_views = sorted(
        indexed_views, key=lambda item: (len(item[1][1].paths), item[0])
    )
    selected: list[tuple[int, str]] = []
    covered: set[str] = set()

    for orig_idx, (view_name, view) in ordered_views:
        matched = [p for p in view.paths if p in omitted_set]
        if not matched:
            continue
        partially_kept = any(
            any(_segments_overlap(p, inc) for inc in unomit_patterns)
            or any(o.startswith(f"{p}.") for o in omitted)
            for p in view.paths
        )
        if partially_kept:
            continue
        if any(p not in covered for p in matched):
            selected.append((orig_idx, view_name))
            covered.update(matched)

    selected.sort(key=lambda item: item[0])
    omitted_views = [name for _, name in selected]
    remaining_fields = [p for p in omitted if p not in covered]
    return omitted_views, remaining_fields


def _build_slim_run_metadata(
    metadata: Mapping[str, JsonValue],
    *,
    include_receipt: bool = False,
    extra_receipt_keys: Iterable[str] = (),
    suppress_default_metadata_keys: Collection[str] = (),
) -> tuple[dict[str, JsonValue], bool]:
    """Build deterministic action-only or full-receipt run_metadata and report telemetry omission."""
    clock_was_read = receipt_read_clock(metadata)
    is_approximate = metadata.get("engine_is_approximate") is True
    kept_extra = set(extra_receipt_keys)
    suppressed = set(suppress_default_metadata_keys)
    cleaned: dict[str, JsonValue] = {}
    receipt_slimmed = False

    for key, value in metadata.items():
        if key in {"omitted_views", "omitted_fields"}:
            continue
        if key == "engine_is_approximate" and value is False:
            continue
        if key in {"warnings", "clock_timezones", "replay_overrides"} and not value:
            continue
        if not include_receipt and (
            key in RECEIPT_TELEMETRY_KEYS
            or key in suppressed
            or (key == "ephemeris_model" and not is_approximate)
            or (key == "as_of" and not clock_was_read)
        ):
            if key in kept_extra:
                cleaned[key] = value
            else:
                receipt_slimmed = True
            continue
        cleaned[key] = value
    return cleaned, receipt_slimmed


def _slim_run_metadata(
    payload: dict[str, JsonValue],
    *,
    omitted_views: Iterable[str] = (),
    omitted_fields: Iterable[str] = (),
    include_receipt: bool = False,
    include_audit: bool = False,
    extra_receipt_keys: Iterable[str] = (),
    audit_fields_pruned: bool = False,
    suppress_default_metadata_keys: Collection[str] = (),
) -> dict[str, JsonValue]:
    metadata = payload.get("run_metadata")
    if not isinstance(metadata, dict):
        return payload
    cleaned, receipt_slimmed = _build_slim_run_metadata(
        metadata,
        include_receipt=include_receipt,
        extra_receipt_keys=extra_receipt_keys,
        suppress_default_metadata_keys=suppress_default_metadata_keys,
    )
    final_views: list[JsonValue] = list(omitted_views)
    if (
        not include_audit
        and (audit_fields_pruned or receipt_slimmed)
        and AUDIT_VIEW_NAME not in final_views
    ):
        final_views.append(AUDIT_VIEW_NAME)
    if final_views:
        cleaned["omitted_views"] = final_views
    if omitted_fields:
        cleaned["omitted_fields"] = list(omitted_fields)
    if not cleaned:
        return {k: v for k, v in payload.items() if k != "run_metadata"}
    return {**payload, "run_metadata": cleaned}


def _deep_merge_dicts(
    base: dict[str, JsonValue], overlay: dict[str, JsonValue]
) -> dict[str, JsonValue]:
    merged: dict[str, JsonValue] = dict(base)
    for key, val in overlay.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(val, dict):
            merged[key] = _deep_merge_dicts(existing, val)
        else:
            merged[key] = val
    return merged


def deliver_response(
    payload: dict[str, JsonValue],
    *,
    spec: ToolSpec | None = None,
    request: BaseModel | None = None,
    include: list[str] | None = None,
    fields: list[str] | None = None,
    failed: bool = False,
    suppress_default_metadata_keys: Collection[str] = (),
) -> dict[str, JsonValue]:
    """Deliver isomorphic canonical output with default_omit/audit pruning, composable include, and fields projection."""
    if failed:
        return _slim_run_metadata(payload, include_receipt=True, include_audit=True)

    views = evidence_views(spec) if spec is not None else None
    omit_patterns = spec.effective_omit_paths(request) if spec is not None else ()
    include_items = list(dict.fromkeys(include)) if include else []
    field_items = list(dict.fromkeys(fields)) if fields else []

    include_audit = ("*" in include_items) or (AUDIT_VIEW_NAME in include_items)
    unomit_patterns: list[str] = []

    output_model = spec.output_model if spec is not None else None
    if include_items:
        issues = include_issues(
            payload,
            include_items,
            views=views,
            default_omit=omit_patterns,
            output_model=output_model,
        )
        if issues:
            raise ParameterError("输出包含字段无效", issues)
        if "*" not in include_items:
            for item in include_items:
                if item == AUDIT_VIEW_NAME:
                    continue
                if views is not None and item in views:
                    unomit_patterns.extend(views[item]["fields"])
                    if item in payload:
                        unomit_patterns.append(item)
                else:
                    unomit_patterns.append(item)

    audit_schema = schema_audit_paths(spec.output_model if spec is not None else None)
    requested_audit_only = False
    wants_audit_projection = False
    if AUDIT_VIEW_NAME in field_items and AUDIT_VIEW_NAME not in payload:
        include_audit = True
        wants_audit_projection = True
        field_items = [item for item in field_items if item != AUDIT_VIEW_NAME]
        requested_audit_only = not field_items

    if requested_audit_only:
        projected = extract_audit_fields(payload, schema_paths=audit_schema)
        raw_meta = payload.get("run_metadata")
        if isinstance(raw_meta, dict):
            projected["run_metadata"] = raw_meta
            projected = _slim_run_metadata(
                projected,
                include_receipt=True,
                include_audit=True,
            )
        return projected

    if field_items:
        issues = projection_issues(
            payload,
            field_items,
            views=views,
            default_omit=omit_patterns,
            output_model=output_model,
        )
        if issues:
            raise ParameterError("输出字段投影无效", issues)
        expanded_fields = expand_field_views(field_items, payload=payload, views=views)
        domain_payload = {k: v for k, v in payload.items() if k != "run_metadata"}
        projected = _apply_projection(domain_payload, expanded_fields)

        if wants_audit_projection:
            extracted_audit = extract_audit_fields(payload, schema_paths=audit_schema)
            if extracted_audit:
                projected = _deep_merge_dicts(extracted_audit, projected)
        elif not include_audit:
            projected, _ = prune_audit_fields(
                projected,
                schema_paths=audit_schema,
                include_paths=[*unomit_patterns, *expanded_fields],
            )

        tree = build_selection_tree(expanded_fields)
        explicit_meta_node = tree.get("run_metadata")
        wildcard_node = tree.get("*")
        wildcard_sub_node = wildcard_node if isinstance(wildcard_node, dict) else None
        meta_selection = (
            _merge_selection_nodes(explicit_meta_node, wildcard_sub_node)
            if explicit_meta_node is not None or wildcard_sub_node is not None
            else None
        )

        include_receipt = (
            include_audit
            or ("run_metadata" in unomit_patterns)
            or ("run_metadata.*" in unomit_patterns)
        )
        extra_receipt_keys = tuple(
            dict.fromkeys(
                [
                    *(
                        path.removeprefix("run_metadata.")
                        for path in unomit_patterns
                        if path.startswith("run_metadata.")
                    ),
                    *(
                        field.removeprefix("run_metadata.")
                        for field in expanded_fields
                        if field.startswith("run_metadata.")
                    ),
                ]
            )
        )
        raw_meta = payload.get("run_metadata")
        if isinstance(raw_meta, dict):
            baseline_meta, _ = _build_slim_run_metadata(
                raw_meta,
                include_receipt=include_receipt,
                extra_receipt_keys=extra_receipt_keys,
                suppress_default_metadata_keys=suppress_default_metadata_keys,
            )
            selected_meta: dict[str, JsonValue] = {}
            if meta_selection is True or (
                isinstance(meta_selection, dict) and meta_selection.get("*") is True
            ):
                selected_meta, _ = _build_slim_run_metadata(
                    raw_meta,
                    include_receipt=True,
                )
            elif meta_selection is not None:
                picked = apply_selection(raw_meta, meta_selection)
                if isinstance(picked, dict):
                    selected_meta = picked
            meta_out: dict[str, JsonValue] = {**baseline_meta, **selected_meta}
            if meta_out:
                projected = {**projected, "run_metadata": meta_out}
        return projected

    if include_items and "*" in include_items:
        return _slim_run_metadata(payload, include_receipt=True, include_audit=True)

    if omit_patterns:
        pruned, omitted_domain = prune_omitted_paths(
            payload, omit_patterns, unomit_patterns
        )
    else:
        pruned, omitted_domain = payload, []

    audit_fields_pruned = False
    if not include_audit:
        audit_schema = schema_audit_paths(
            spec.output_model if spec is not None else None
        )
        pruned, audit_fields_pruned = prune_audit_fields(
            pruned, schema_paths=audit_schema, include_paths=unomit_patterns
        )

    omitted_views, omitted_fields = _summarize_omitted(
        spec, omitted_domain, unomit_patterns
    )
    include_receipt = (
        include_audit
        or ("run_metadata" in unomit_patterns)
        or ("run_metadata.*" in unomit_patterns)
    )
    extra_receipt_keys = tuple(
        path.removeprefix("run_metadata.")
        for path in unomit_patterns
        if path.startswith("run_metadata.")
    )
    return _slim_run_metadata(
        pruned,
        omitted_views=omitted_views,
        omitted_fields=omitted_fields,
        include_receipt=include_receipt,
        include_audit=include_audit,
        extra_receipt_keys=extra_receipt_keys,
        audit_fields_pruned=audit_fields_pruned,
        suppress_default_metadata_keys=suppress_default_metadata_keys,
    )
