"""Prepare shared output before transport-specific JSON serialization."""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import cast

from pydantic import BaseModel, JsonValue

from fatebridge.application.examples import evidence_views
from fatebridge.application.projection import (
    _apply_projection,
    _merge_selection_nodes,
    _unknown_path_constraints,
    apply_selection,
    build_selection_tree,
    expand_field_views,
    extract_audit_fields,
    include_issues,
    is_valid_projection_path,
    projection_issues,
    prune_audit_fields,
    prune_omitted_paths,
)
from fatebridge.application.run_metadata import receipt_read_clock
from fatebridge.application.tool_spec import (
    ToolSpec,
    birth_time_rectifier_tool_name,
)
from fatebridge.core.public_output import (
    AUDIT_VIEW_NAME,
    AUDIT_VIEW_PURPOSE,
    schema_audit_paths,
)
from fatebridge.core.receipt_models import RECEIPT_TELEMETRY_KEYS
from fatebridge.utils.errors import ParameterError


def _segments_overlap(a: str, b: str) -> bool:
    return all(
        x == y or x == "*" or y == "*" for x, y in zip(a.split("."), b.split("."))
    )


def _pattern_has_non_null(obj: object, segments: Sequence[str]) -> bool:
    """Return True if at least one value matching dotted pattern segments is non-None."""
    if not segments:
        return obj is not None
    head, tail = segments[0], segments[1:]
    if head == "*":
        if isinstance(obj, Mapping):
            return any(_pattern_has_non_null(v, tail) for v in obj.values())
        if isinstance(obj, list):
            return any(_pattern_has_non_null(v, tail) for v in obj)
        return False
    if isinstance(obj, Mapping):
        if head not in obj:
            return False
        return _pattern_has_non_null(obj[head], tail)
    return False


def _summarize_omitted(
    spec: ToolSpec | None,
    omitted: list[str],
    unomit_patterns: list[str],
    *,
    payload: Mapping[str, JsonValue] | None = None,
) -> tuple[dict[str, str], list[str]]:
    """Collapse omitted paths into self-describing OmitView descriptions plus exact remaining paths."""
    if not omitted:
        return {}, []
    if spec is None or not spec.omit_views:
        remaining = [
            p
            for p in omitted
            if payload is None or _pattern_has_non_null(payload, p.split("."))
        ]
        return {}, remaining

    omitted_set = set(omitted)
    indexed_views = list(enumerate(spec.omit_views.items()))
    ordered_views = sorted(
        indexed_views, key=lambda item: (len(item[1][1].paths), item[0])
    )
    selected: list[tuple[int, str, str]] = []
    covered: set[str] = set()

    for orig_idx, (view_name, view) in ordered_views:
        matched = [p for p in view.paths if p in omitted_set]
        if not matched:
            continue
        partially_kept = any(
            (
                p not in omitted_set
                and any(_segments_overlap(p, inc) for inc in unomit_patterns)
            )
            or any(o.startswith(f"{p}.") for o in omitted)
            for p in view.paths
        )
        if partially_kept:
            continue
        if any(p not in covered for p in matched):
            has_data = payload is None or any(
                _pattern_has_non_null(payload, p.split(".")) for p in matched
            )
            if has_data:
                selected.append((orig_idx, view_name, view.purpose))
            covered.update(matched)

    selected.sort(key=lambda item: item[0])
    omitted_views = {name: purpose for _, name, purpose in selected}
    remaining_fields = [
        p
        for p in omitted
        if p not in covered
        and (payload is None or _pattern_has_non_null(payload, p.split(".")))
    ]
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


def _partial_unknown_time_next_tools(
    spec: ToolSpec | None,
    payload: Mapping[str, JsonValue],
    request: BaseModel | None,
) -> list[str] | None:
    if spec is None or spec.is_birth_time_rectifier:
        return None
    if payload.get("status") != "partial":
        return None
    cov = payload.get("coverage")
    has_cov_mode = isinstance(cov, Mapping) and cov.get("mode") in {
        "birth_time_unknown",
        "birth_time_window",
    }
    has_req_flag = request is not None and (
        bool(getattr(request, "birth_time_unknown", False))
        or bool(getattr(request, "birth_time_window", None))
        or any(
            k.endswith("birth_time_unknown") and getattr(request, k, None) is True
            for k in type(request).model_fields
        )
        or any(
            k.endswith("birth_time_window") and getattr(request, k, None) is not None
            for k in type(request).model_fields
        )
    )
    if has_cov_mode or has_req_flag:
        rectifier = birth_time_rectifier_tool_name()
        return [rectifier] if rectifier else None
    return None


def _slim_run_metadata(
    payload: dict[str, JsonValue],
    *,
    omitted_views: Mapping[str, str] | None = None,
    omitted_fields: Iterable[str] = (),
    include_receipt: bool = False,
    include_audit: bool = False,
    extra_receipt_keys: Iterable[str] = (),
    audit_fields_pruned: bool = False,
    suppress_default_metadata_keys: Collection[str] = (),
    extra_next_tools: list[str] | None = None,
) -> dict[str, JsonValue]:
    metadata = payload.get("run_metadata")
    if not isinstance(metadata, dict):
        if extra_next_tools:
            return {
                **payload,
                "run_metadata": {"next_tools": cast(JsonValue, extra_next_tools)},
            }
        return payload
    cleaned, receipt_slimmed = _build_slim_run_metadata(
        metadata,
        include_receipt=include_receipt,
        extra_receipt_keys=extra_receipt_keys,
        suppress_default_metadata_keys=suppress_default_metadata_keys,
    )
    final_views: dict[str, JsonValue] = dict(omitted_views or {})
    if (
        not include_audit
        and (audit_fields_pruned or receipt_slimmed)
        and AUDIT_VIEW_NAME not in final_views
    ):
        final_views[AUDIT_VIEW_NAME] = AUDIT_VIEW_PURPOSE
    if final_views:
        cleaned["omitted_views"] = final_views
    if omitted_fields:
        cleaned["omitted_fields"] = list(omitted_fields)
    if extra_next_tools:
        cleaned["next_tools"] = cast(JsonValue, extra_next_tools)
    if not cleaned:
        return {k: v for k, v in payload.items() if k != "run_metadata"}
    return {**payload, "run_metadata": cleaned}


def _receipt_flags(
    include_audit: bool,
    unomit_patterns: Sequence[str],
    expanded_fields: Sequence[str] = (),
) -> tuple[bool, tuple[str, ...]]:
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
    return include_receipt, extra_receipt_keys


def _deliver_projected_response(
    payload: dict[str, JsonValue],
    field_items: list[str],
    *,
    spec: ToolSpec | None,
    views: Mapping[str, Mapping[str, object]] | None,
    omit_patterns: tuple[str, ...],
    output_model: type[BaseModel] | None,
    unomit_patterns: list[str],
    include_audit: bool,
    wants_audit_projection: bool,
    suppress_default_metadata_keys: Collection[str],
    extra_next_tools: list[str] | None,
) -> dict[str, JsonValue]:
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
    audit_schema = (
        schema_audit_paths(output_model)
        if wants_audit_projection or not include_audit
        else ()
    )
    projected = _apply_projection(
        domain_payload,
        expanded_fields,
        audit_schema=audit_schema if wants_audit_projection else None,
    )
    if not include_audit:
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
    include_receipt, extra_receipt_keys = _receipt_flags(
        include_audit, unomit_patterns, expanded_fields
    )
    raw_meta = payload.get("run_metadata")
    if isinstance(raw_meta, dict):
        baseline_meta, _ = _build_slim_run_metadata(
            raw_meta,
            include_receipt=include_receipt,
            extra_receipt_keys=extra_receipt_keys,
            suppress_default_metadata_keys=(
                *suppress_default_metadata_keys,
                "epistemic_class",
            ),
        )
        selected_meta: dict[str, JsonValue] = {}
        if meta_selection is True or (
            isinstance(meta_selection, dict) and meta_selection.get("*") is True
        ):
            selected_meta, _ = _build_slim_run_metadata(raw_meta, include_receipt=True)
        elif meta_selection is not None:
            picked = apply_selection(raw_meta, meta_selection)
            if isinstance(picked, dict):
                selected_meta = picked
        meta_out: dict[str, JsonValue] = {**baseline_meta, **selected_meta}
    else:
        meta_out = {}

    raw_status = payload.get("status")
    if (
        isinstance(raw_status, str)
        and raw_status in NON_COMPLETE_RESULT_STATUSES
        and "status" not in projected
    ):
        meta_out["result_status"] = raw_status
    raw_conflicts = payload.get("conflicts")
    if (
        isinstance(raw_conflicts, list)
        and raw_conflicts
        and "conflicts" not in projected
    ):
        meta_out["has_conflicts"] = True
    raw_unavailable = payload.get("unavailable_fields")
    if (
        isinstance(raw_unavailable, list)
        and raw_unavailable
        and "unavailable_fields" not in projected
    ):
        meta_out["unavailable_fields"] = cast(JsonValue, list(raw_unavailable))
    if extra_next_tools:
        meta_out["next_tools"] = cast(JsonValue, extra_next_tools)
    if meta_out:
        projected = {**projected, "run_metadata": meta_out}
    return projected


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
    include_items = list(dict.fromkeys(include)) if include else []
    field_items = list(dict.fromkeys(fields)) if fields else []
    if failed:
        include_audit_requested = (
            "*" in include_items
            or AUDIT_VIEW_NAME in include_items
            or AUDIT_VIEW_NAME in field_items
        )
        return _slim_run_metadata(
            payload,
            include_receipt=bool(include_audit_requested),
            include_audit=True,
            suppress_default_metadata_keys=suppress_default_metadata_keys,
        )

    views = (
        evidence_views(spec)
        if spec is not None and (include is not None or fields is not None)
        else None
    )
    omit_patterns = spec.effective_omit_paths(request) if spec is not None else ()
    include_audit = ("*" in include_items) or (AUDIT_VIEW_NAME in include_items)
    unomit_patterns: list[str] = []
    if spec is not None and spec.omit_views:
        for view in spec.omit_views.values():
            if view.unomit_when_payload is not None and view.unomit_when_payload(
                payload
            ):
                unomit_patterns.extend(view.paths)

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

    requested_audit_only = False
    wants_audit_projection = False
    if AUDIT_VIEW_NAME in field_items and AUDIT_VIEW_NAME not in payload:
        include_audit = True
        wants_audit_projection = True
        field_items = [item for item in field_items if item != AUDIT_VIEW_NAME]
        requested_audit_only = not field_items

    extra_next_tools = _partial_unknown_time_next_tools(spec, payload, request)
    if requested_audit_only:
        projected = extract_audit_fields(
            payload, schema_paths=schema_audit_paths(output_model)
        )
        raw_meta = payload.get("run_metadata")
        if isinstance(raw_meta, dict):
            projected["run_metadata"] = raw_meta
            projected = _slim_run_metadata(
                projected, include_receipt=True, include_audit=True
            )
        return projected

    if field_items:
        return _deliver_projected_response(
            payload,
            field_items,
            spec=spec,
            views=views,
            omit_patterns=omit_patterns,
            output_model=output_model,
            unomit_patterns=unomit_patterns,
            include_audit=include_audit,
            wants_audit_projection=wants_audit_projection,
            suppress_default_metadata_keys=suppress_default_metadata_keys,
            extra_next_tools=extra_next_tools,
        )

    if include_items and "*" in include_items:
        return _slim_run_metadata(
            payload,
            include_receipt=True,
            include_audit=True,
            extra_next_tools=extra_next_tools,
        )

    pruned, omitted_domain = (
        prune_omitted_paths(payload, omit_patterns, unomit_patterns)
        if omit_patterns
        else (payload, [])
    )
    audit_fields_pruned = False
    if not include_audit:
        pruned, audit_fields_pruned = prune_audit_fields(
            pruned,
            schema_paths=schema_audit_paths(output_model),
            include_paths=tuple(unomit_patterns),
        )
    omitted_views, omitted_fields = _summarize_omitted(
        spec, omitted_domain, unomit_patterns, payload=payload
    )
    include_receipt, extra_receipt_keys = _receipt_flags(include_audit, unomit_patterns)
    return _slim_run_metadata(
        pruned,
        omitted_views=omitted_views,
        omitted_fields=omitted_fields,
        include_receipt=include_receipt,
        include_audit=include_audit,
        extra_receipt_keys=extra_receipt_keys,
        audit_fields_pruned=audit_fields_pruned,
        suppress_default_metadata_keys=suppress_default_metadata_keys,
        extra_next_tools=extra_next_tools,
    )


def hydrate_saved_payload(
    payload: Mapping[str, object],
    *,
    batch_as_of: str | None = None,
) -> dict[str, JsonValue]:
    """Hydrate batch-level as_of into a saved payload's run_metadata before validation."""
    out: dict[str, JsonValue] = {
        str(key): cast(JsonValue, value) for key, value in payload.items()
    }
    if batch_as_of is not None:
        raw_meta = out.get("run_metadata")
        if isinstance(raw_meta, dict) and "as_of" not in raw_meta:
            out["run_metadata"] = {**raw_meta, "as_of": batch_as_of}
    return out


NON_COMPLETE_RESULT_STATUSES: frozenset[str] = frozenset(
    {"partial", "unavailable", "insufficient_items", "ambiguous", "not_found"}
)


def _path_matches_omit_pattern(path: str, pattern: str) -> bool:
    path_parts = path.split(".")
    pat_parts = pattern.split(".")
    if len(path_parts) < len(pat_parts):
        return False
    return all(
        pat == "*" or seg == pat
        for seg, pat in zip(path_parts, pat_parts, strict=False)
    )


def _path_exists_in_payload(root: Mapping[str, object], path: str) -> bool:
    segments = path.split(".")
    nodes: list[object] = [root]
    for seg in segments:
        next_nodes: list[object] = []
        for node in nodes:
            if seg == "*":
                if isinstance(node, list):
                    next_nodes.extend(node)
                elif isinstance(node, Mapping):
                    next_nodes.extend(node.values())
            elif isinstance(node, Mapping) and seg in node:
                next_nodes.append(node[seg])
        if not next_nodes:
            return False
        nodes = next_nodes
    return True


def _omitted_issue(
    path: str,
    message: str,
    *,
    view: str | None = None,
    field: str | None = None,
) -> dict[str, object]:
    constraints: dict[str, object] = (
        {"omitted_view": view, "required_include": [view]}
        if view is not None
        else {"omitted_field": field, "required_include": [field]}
    )
    return {
        "path": path,
        "code": "omitted_in_saved_payload",
        "message": message,
        "constraints": constraints,
    }


def _omitted_saved_field_issue(
    payload: Mapping[str, object],
    path: str,
    spec: ToolSpec | None,
) -> dict[str, object] | None:
    raw_meta = payload.get("run_metadata")
    if not isinstance(raw_meta, Mapping):
        return None
    omitted_views = raw_meta.get("omitted_views")
    omitted_fields = raw_meta.get("omitted_fields")
    omit_view_names: set[str] = (
        set(omitted_views.keys())
        if isinstance(omitted_views, Mapping)
        else (
            {str(v) for v in omitted_views if isinstance(v, str)}
            if isinstance(omitted_views, list)
            else set()
        )
    )
    omit_field_pats: list[str] = (
        [p for p in omitted_fields if isinstance(p, str)]
        if isinstance(omitted_fields, list)
        else []
    )
    if not omit_view_names and not omit_field_pats:
        return None
    if path == AUDIT_VIEW_NAME:
        if AUDIT_VIEW_NAME in omit_view_names and AUDIT_VIEW_NAME not in payload:
            return _omitted_issue(
                path,
                "请求的视图 'audit' 在保存该结果时已被省略；请重新计算并添加 include=['audit']",
                view=AUDIT_VIEW_NAME,
            )
        return None
    if path in omit_view_names and path not in payload:
        view_obj = spec.omit_views.get(path) if spec is not None else None
        if view_obj is None or not any(
            _path_exists_in_payload(payload, vp) for vp in view_obj.paths
        ):
            return _omitted_issue(
                path,
                f"请求的视图 {path!r} 在保存该结果时已被省略；请重新计算并添加 include=[{path!r}]",
                view=path,
            )
    if _path_exists_in_payload(payload, path):
        return None
    if spec is not None:
        for view_name in sorted(omit_view_names):
            view_obj = spec.omit_views.get(view_name)
            if view_obj is not None and any(
                _path_matches_omit_pattern(path, vp) for vp in view_obj.paths
            ):
                return _omitted_issue(
                    path,
                    f"请求字段 {path!r} 属于默认省略视图 {view_name!r}，在保存结果中不存在；请重新计算并添加 include=[{view_name!r}]",
                    view=view_name,
                )
    for pat in omit_field_pats:
        if _path_matches_omit_pattern(path, pat):
            return _omitted_issue(
                path,
                f"请求字段 {path!r} 在保存该结果时已被省略（omitted_fields: {pat!r}）；请重新计算并显式包含该字段",
                field=pat,
            )
    return None


def deliver_saved_payload(
    payload: Mapping[str, object],
    fields: list[str],
    *,
    spec: ToolSpec | None = None,
    batch_as_of: str | None = None,
) -> dict[str, JsonValue]:
    """Project a saved single-tool or single-call payload using online delivery rules."""
    hydrated = hydrate_saved_payload(payload, batch_as_of=batch_as_of)
    if not fields:
        return hydrated
    omitted_issues: list[dict[str, object]] = []
    for path in dict.fromkeys(fields):
        if path == "*":
            continue
        iss = _omitted_saved_field_issue(hydrated, path, spec)
        if iss is not None:
            omitted_issues.append(iss)
    if omitted_issues:
        raise ParameterError("请求字段在保存结果中已被省略", omitted_issues)
    return deliver_response(hydrated, spec=spec, fields=fields)


def _validate_saved_entry_field(
    entry: dict[str, JsonValue],
    path: str,
    spec: ToolSpec | None,
) -> list[dict[str, object]]:
    if path == AUDIT_VIEW_NAME and AUDIT_VIEW_NAME not in entry:
        return []
    return projection_issues(
        entry,
        [path],
        views=evidence_views(spec) if spec is not None else None,
        default_omit=spec.default_omit if spec is not None else (),
        output_model=spec.output_model if spec is not None else None,
    )


def _raise_unknown_projection_path(
    path: str,
    available_pool: Iterable[str],
) -> None:
    raise ParameterError(
        "输出字段投影无效",
        [
            {
                "path": path,
                "code": "unknown_projection_path",
                "constraints": _unknown_path_constraints(
                    path, available_pool, limit=60
                ),
            }
        ],
    )


def _resolve_entry_spec(
    cid: str,
    entry: Mapping[str, object],
    specs_by_key: Mapping[str, ToolSpec | None] | None,
    spec_resolver: Callable[[Mapping[str, object]], ToolSpec | None] | None,
) -> ToolSpec | None:
    spec = specs_by_key.get(cid) if specs_by_key is not None else None
    if spec is None and spec_resolver is not None:
        return spec_resolver(entry)
    return spec


def _match_saved_token_entries(
    pool_entries: Mapping[str, dict[str, JsonValue]],
    field_path: str,
    *,
    error_path: str,
    ok_entries: Mapping[str, dict[str, JsonValue]],
    specs_by_key: Mapping[str, ToolSpec | None] | None,
    spec_resolver: Callable[[Mapping[str, object]], ToolSpec | None] | None,
    fail_fast_omitted: bool,
) -> tuple[list[str], list[dict[str, object]], list[str]]:
    matched: list[str] = []
    omitted_issues: list[dict[str, object]] = []
    unknown_available: list[str] = []
    for cid, hydrated in pool_entries.items():
        is_ok = cid in ok_entries
        spec = (
            _resolve_entry_spec(cid, hydrated, specs_by_key, spec_resolver)
            if is_ok
            else None
        )
        if is_ok:
            om_iss = _omitted_saved_field_issue(hydrated, field_path, spec)
            if om_iss is not None:
                if fail_fast_omitted:
                    raise ParameterError(
                        "请求字段在保存结果中已被省略", [{**om_iss, "path": error_path}]
                    )
                omitted_issues.append(om_iss)
                continue
        issues = _validate_saved_entry_field(hydrated, field_path, spec)
        if not issues:
            matched.append(cid)
            continue
        issue = issues[0]
        if issue.get("code") != "unknown_projection_path":
            raise ParameterError(
                "输出字段投影无效",
                [{**issue, "path": error_path}] if error_path != field_path else issues,
            )
        constraints = issue.get("constraints")
        if isinstance(constraints, dict):
            avail = constraints.get("available")
            if isinstance(avail, list):
                unknown_available.extend(str(item) for item in avail)
    return matched, omitted_issues, unknown_available


def _resolve_dotted_call_token(
    token: str,
    head: str,
    subpath: str,
    *,
    hydrated_entries: Mapping[str, dict[str, JsonValue]],
    hydrated_failed: Mapping[str, dict[str, JsonValue]],
    failed_set: set[str],
    specs_by_key: Mapping[str, ToolSpec | None] | None,
    spec_resolver: Callable[[Mapping[str, object]], ToolSpec | None] | None,
) -> tuple[list[tuple[str, str]], bool]:
    prefixed_entry = (
        hydrated_failed.get(head) if head in failed_set else hydrated_entries.get(head)
    )
    prefixed_spec = (
        _resolve_entry_spec(head, prefixed_entry, specs_by_key, spec_resolver)
        if prefixed_entry is not None and head not in failed_set
        else None
    )
    prefixed_omitted = (
        _omitted_saved_field_issue(prefixed_entry, subpath, prefixed_spec)
        if prefixed_entry is not None and head not in failed_set
        else None
    )
    prefixed_issues = (
        _validate_saved_entry_field(prefixed_entry, subpath, prefixed_spec)
        if prefixed_entry is not None and prefixed_omitted is None
        else []
    )
    prefixed_valid = (
        prefixed_entry is not None and prefixed_omitted is None and not prefixed_issues
    )
    inner_matches = [
        cid
        for cid, hydrated in hydrated_entries.items()
        if not _validate_saved_entry_field(
            hydrated,
            token,
            _resolve_entry_spec(cid, hydrated, specs_by_key, spec_resolver),
        )
    ]

    if prefixed_valid and inner_matches:
        raise ParameterError(
            f"字段路径 {token!r} 存在歧义：既可解释为调用 {head!r} 的字段 {subpath!r}，也可解释为跨调用内部字段 {token!r}。",
            [
                {
                    "path": token,
                    "code": "ambiguous_projection_path",
                    "constraints": {
                        "call_id": head,
                        "hint": f"请使用位置参数 `fatebridge read <file> {head} --fields {subpath}` 或 `--fields '*.{token}'` 消除歧义。",
                    },
                }
            ],
        )
    if prefixed_omitted is not None and not inner_matches:
        raise ParameterError(
            "请求字段在保存结果中已被省略", [{**prefixed_omitted, "path": token}]
        )
    if prefixed_valid:
        return [(head, subpath)], False
    if inner_matches:
        return [(cid, token) for cid in inner_matches], True
    if prefixed_entry is not None:
        first_issue = (
            prefixed_issues[0]
            if prefixed_issues
            else {"code": "unknown_projection_path"}
        )
        raise ParameterError("输出字段投影无效", [{**first_issue, "path": token}])
    return [], False


def deliver_saved_multi_call(
    target: Mapping[str, object],
    fields: list[str],
    *,
    specs_by_key: Mapping[str, ToolSpec | None] | None = None,
    failed_keys: Collection[str] = (),
    batch_as_of: str | None = None,
    spec_resolver: Callable[[Mapping[str, object]], ToolSpec | None] | None = None,
) -> dict[str, object]:
    """Project a multi-call saved mapping with unambiguous per-token field routing.

    Bare field names (without a dot, e.g. ``dayun`` or ``status``) always project
    that field across selected calls and never act as whole-call ID selectors
    (use positional ``call_ids`` in ``fatebridge read`` to select calls).
    Dotted ``head.subpath`` tokens where ``head`` matches a call ID resolve to
    call-prefixed only when unambiguous; if both call-prefixed and inner field
    paths are valid, fail closed with ``ambiguous_projection_path``.
    """
    if not fields:
        return dict(target)

    failed_set = set(failed_keys)
    hydrated_entries: dict[str, dict[str, JsonValue]] = {
        cid: hydrate_saved_payload(entry, batch_as_of=batch_as_of)
        for cid, entry in target.items()
        if isinstance(entry, Mapping) and cid not in failed_set
    }
    hydrated_failed: dict[str, dict[str, JsonValue]] = {
        cid: hydrate_saved_payload(entry, batch_as_of=None)
        for cid, entry in target.items()
        if isinstance(entry, Mapping) and cid in failed_set
    }
    if not hydrated_entries and not hydrated_failed:
        raise ParameterError(
            "仅 JSON 对象支持 --fields 投影",
            [{"path": "fields", "code": "non_object_projection_path"}],
        )

    per_call_fields: dict[str, list[str]] = {}
    has_unprefixed = False
    for token in dict.fromkeys(fields):
        if token == "*":
            has_unprefixed = True
            for cid in (*hydrated_entries, *hydrated_failed):
                per_call_fields.setdefault(cid, []).append("*")
            continue
        if token.startswith("*."):
            subpath = token[2:]
            if not subpath or not is_valid_projection_path(token):
                raise ParameterError(
                    "输出字段投影无效",
                    [{"path": token, "code": "invalid_projection_path"}],
                )
            matched, _, unknown_available = _match_saved_token_entries(
                hydrated_entries,
                subpath,
                error_path=token,
                ok_entries=hydrated_entries,
                specs_by_key=specs_by_key,
                spec_resolver=spec_resolver,
                fail_fast_omitted=True,
            )
            if not matched:
                _raise_unknown_projection_path(token, unknown_available)
            for cid in matched:
                per_call_fields.setdefault(cid, []).append(subpath)
            continue

        if "." in token:
            head, subpath = token.split(".", 1)
            if not subpath or not is_valid_projection_path(token):
                raise ParameterError(
                    "输出字段投影无效",
                    [{"path": token, "code": "invalid_projection_path"}],
                )
            if head in target:
                assignments, used_unprefixed = _resolve_dotted_call_token(
                    token,
                    head,
                    subpath,
                    hydrated_entries=hydrated_entries,
                    hydrated_failed=hydrated_failed,
                    failed_set=failed_set,
                    specs_by_key=specs_by_key,
                    spec_resolver=spec_resolver,
                )
                has_unprefixed = has_unprefixed or used_unprefixed
                for cid, routed in assignments:
                    per_call_fields.setdefault(cid, []).append(routed)
                if assignments:
                    continue

        has_unprefixed = True
        matched, omitted_issues, unknown_available = _match_saved_token_entries(
            hydrated_entries if hydrated_entries else hydrated_failed,
            token,
            error_path=token,
            ok_entries=hydrated_entries,
            specs_by_key=specs_by_key,
            spec_resolver=spec_resolver,
            fail_fast_omitted=False,
        )
        if not matched:
            if omitted_issues:
                raise ParameterError("请求字段在保存结果中已被省略", omitted_issues)
            _raise_unknown_projection_path(token, unknown_available)
        for cid in matched:
            per_call_fields.setdefault(cid, []).append(token)

    projected: dict[str, object] = {}
    for cid, raw_entry in target.items():
        call_fields = list(dict.fromkeys(per_call_fields.get(cid, [])))
        if cid in failed_set:
            if call_fields and isinstance(raw_entry, Mapping):
                projected[cid] = deliver_saved_payload(
                    raw_entry, call_fields, spec=None, batch_as_of=None
                )
            elif has_unprefixed:
                projected[cid] = raw_entry
        elif cid in hydrated_entries:
            assert isinstance(raw_entry, Mapping)
            if call_fields:
                spec = _resolve_entry_spec(cid, raw_entry, specs_by_key, spec_resolver)
                projected[cid] = deliver_saved_payload(
                    raw_entry, call_fields, spec=spec, batch_as_of=batch_as_of
                )
            elif has_unprefixed:
                raw_meta = hydrated_entries[cid].get("run_metadata")
                if isinstance(raw_meta, dict):
                    slim_meta, _ = _build_slim_run_metadata(
                        raw_meta, include_receipt=False
                    )
                    projected[cid] = {"run_metadata": slim_meta} if slim_meta else {}
                else:
                    projected[cid] = {}
        elif has_unprefixed:
            projected[cid] = raw_entry
    return projected
