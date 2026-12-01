"""Prepare shared output before transport-specific JSON serialization."""

from collections.abc import Iterable, Mapping

from pydantic import BaseModel, JsonValue

from fatebridge.application.examples import evidence_views
from fatebridge.application.projection import (
    _apply_projection,
    expand_field_views,
    include_issues,
    projection_issues,
    prune_audit_fields,
    prune_omitted_paths,
)
from fatebridge.application.tool_spec import ToolSpec
from fatebridge.core.public_output import (
    AUDIT_VIEW_NAME,
    RECEIPT_TELEMETRY_KEYS,
    schema_audit_paths,
)
from fatebridge.utils.errors import ParameterError


def validate_delivery_controls(
    include: Iterable[str] | None,
    fields: Iterable[str] | None,
) -> None:
    """Validate delivery controls (include and fields are composable)."""
    del include, fields
    return None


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
) -> tuple[dict[str, JsonValue], bool]:
    """Build deterministic action-only or full-receipt run_metadata and report telemetry omission."""
    warnings = metadata.get("warnings")
    clock_timezones = metadata.get("clock_timezones")
    clock_was_read = (isinstance(clock_timezones, list) and bool(clock_timezones)) or (
        isinstance(warnings, list) and "current_time_frozen" in warnings
    )
    is_approximate = metadata.get("engine_is_approximate") is True
    kept_extra = set(extra_receipt_keys)
    cleaned: dict[str, JsonValue] = {}
    receipt_slimmed = False

    for key, value in metadata.items():
        if key in {"omitted_views", "omitted_fields"}:
            continue
        if key == "engine_is_approximate" and value is False:
            continue
        if key in {"warnings", "clock_timezones", "replay_overrides"} and not value:
            continue
        if not include_receipt:
            if key in RECEIPT_TELEMETRY_KEYS:
                if key in kept_extra:
                    cleaned[key] = value
                else:
                    receipt_slimmed = True
                continue
            if key == "ephemeris_model" and not is_approximate:
                if key in kept_extra:
                    cleaned[key] = value
                else:
                    receipt_slimmed = True
                continue
            if key == "as_of" and not clock_was_read:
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
) -> dict[str, JsonValue]:
    metadata = payload.get("run_metadata")
    if not isinstance(metadata, dict):
        return payload
    cleaned, receipt_slimmed = _build_slim_run_metadata(
        metadata,
        include_receipt=include_receipt,
        extra_receipt_keys=extra_receipt_keys,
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


def _apply_summary_builder(
    delivered: dict[str, JsonValue],
    *,
    spec: ToolSpec | None,
    request: BaseModel | None,
) -> dict[str, JsonValue]:
    if spec is None or spec.summary_builder is None:
        return delivered
    summary = spec.summary_builder(delivered, request)
    summary_text = summary if isinstance(summary, str) else str(summary)
    return {**delivered, "summary": summary_text}


def deliver_response(
    payload: dict[str, JsonValue],
    *,
    spec: ToolSpec | None = None,
    request: BaseModel | None = None,
    include: list[str] | None = None,
    fields: list[str] | None = None,
    failed: bool = False,
) -> dict[str, JsonValue]:
    """Deliver isomorphic canonical output with default_omit/audit pruning, composable include, and fields projection."""
    validate_delivery_controls(include, fields)
    if failed:
        return _slim_run_metadata(payload, include_receipt=True, include_audit=True)

    views = evidence_views(spec) if spec is not None else None
    omit_patterns = spec.effective_omit_paths(request) if spec is not None else ()
    include_items = list(dict.fromkeys(include)) if include else []
    field_items = list(dict.fromkeys(fields)) if fields else []

    include_audit = ("*" in include_items) or (AUDIT_VIEW_NAME in include_items)
    unomit_patterns: list[str] = []

    if include_items:
        issues = include_issues(
            payload,
            include_items,
            views=views,
            default_omit=omit_patterns,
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

    if AUDIT_VIEW_NAME in field_items and AUDIT_VIEW_NAME not in payload:
        include_audit = True
        field_items = [item for item in field_items if item != AUDIT_VIEW_NAME]

    if field_items:
        issues = projection_issues(
            payload,
            field_items,
            views=views,
            default_omit=omit_patterns,
        )
        if issues:
            raise ParameterError("输出字段投影无效", issues)
        expanded_fields = expand_field_views(field_items, payload=payload, views=views)
        projected = _apply_projection(payload, expanded_fields)

        if not include_audit:
            audit_schema = schema_audit_paths(
                spec.output_model if spec is not None else None
            )
            projected, _ = prune_audit_fields(
                projected,
                schema_paths=audit_schema,
                include_paths=[*unomit_patterns, *expanded_fields],
            )

        requested_meta = any(
            field == "run_metadata" or field.startswith("run_metadata.")
            for field in expanded_fields
        )
        include_receipt = (
            include_audit or ("run_metadata" in unomit_patterns) or requested_meta
        )
        extra_receipt_keys = tuple(
            path.removeprefix("run_metadata.")
            for path in unomit_patterns
            if path.startswith("run_metadata.")
        )
        if requested_meta:
            projected = _slim_run_metadata(
                projected,
                include_receipt=True,
                include_audit=include_audit,
                extra_receipt_keys=extra_receipt_keys,
            )
        else:
            raw_meta = payload.get("run_metadata")
            if isinstance(raw_meta, dict):
                meta_out, _ = _build_slim_run_metadata(
                    raw_meta,
                    include_receipt=include_receipt,
                    extra_receipt_keys=extra_receipt_keys,
                )
                if meta_out:
                    projected = {**projected, "run_metadata": meta_out}
        if "summary" in projected:
            return _apply_summary_builder(projected, spec=spec, request=request)
        return projected

    if include_items and "*" in include_items:
        return _apply_summary_builder(
            _slim_run_metadata(payload, include_receipt=True, include_audit=True),
            spec=spec,
            request=request,
        )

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
    include_receipt = include_audit or ("run_metadata" in unomit_patterns)
    extra_receipt_keys = tuple(
        path.removeprefix("run_metadata.")
        for path in unomit_patterns
        if path.startswith("run_metadata.")
    )
    delivered = _slim_run_metadata(
        pruned,
        omitted_views=omitted_views,
        omitted_fields=omitted_fields,
        include_receipt=include_receipt,
        include_audit=include_audit,
        extra_receipt_keys=extra_receipt_keys,
        audit_fields_pruned=audit_fields_pruned,
    )
    return _apply_summary_builder(delivered, spec=spec, request=request)
