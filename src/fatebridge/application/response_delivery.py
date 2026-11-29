"""Prepare shared output before transport-specific JSON serialization."""

from collections.abc import Iterable

from pydantic import BaseModel, JsonValue

from fatebridge.application.delivery_flags import FIELDS_FLAG_DESC as FIELDS_FLAG_DESC
from fatebridge.application.delivery_flags import INCLUDE_FLAG_DESC as INCLUDE_FLAG_DESC
from fatebridge.application.examples import evidence_views
from fatebridge.application.projection import (
    include_issues,
    project_fields,
    prune_omitted_paths,
)
from fatebridge.application.tool_spec import ToolSpec
from fatebridge.utils.errors import ParameterError


def validate_delivery_controls(
    include: Iterable[str] | None,
    fields: Iterable[str] | None,
) -> None:
    """Reject mutually exclusive include and fields delivery controls."""
    if include is not None and fields is not None:
        raise ParameterError(
            "include 与 fields 不能同时指定",
            [
                {
                    "path": "fields",
                    "code": "conflicting_delivery_controls",
                    "message": "include 与 fields 互斥，请仅指定其一",
                    "constraints": {
                        "available": ["include", "fields"],
                        "mutually_exclusive_with": ["include"],
                    },
                }
            ],
        )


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


def _slim_run_metadata(
    payload: dict[str, JsonValue],
    *,
    omitted_views: list[str] = (),  # type: ignore[assignment]
    omitted_fields: list[str] = (),  # type: ignore[assignment]
) -> dict[str, JsonValue]:
    metadata = payload.get("run_metadata")
    if not isinstance(metadata, dict):
        return payload
    cleaned: dict[str, JsonValue] = {}
    for key, value in metadata.items():
        if key in {"omitted_views", "omitted_fields"}:
            continue
        if key == "engine_is_approximate" and value is False:
            continue
        if key in {"warnings", "clock_timezones", "replay_overrides"} and not value:
            continue
        cleaned[key] = value
    if omitted_views:
        cleaned["omitted_views"] = list(omitted_views)
    if omitted_fields:
        cleaned["omitted_fields"] = list(omitted_fields)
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
    """Deliver isomorphic canonical output with default_omit pruning, include, or strict fields projection."""
    validate_delivery_controls(include, fields)
    if failed:
        return _slim_run_metadata(payload)

    if fields:
        projected = _slim_run_metadata(project_fields(payload, fields))
        if "summary" in projected:
            return _apply_summary_builder(projected, spec=spec, request=request)
        return projected

    include_items = list(dict.fromkeys(include)) if include else []
    omit_patterns = spec.effective_omit_paths(request) if spec is not None else ()
    unomit_patterns: list[str] = []

    if include_items:
        views = evidence_views(spec) if spec is not None else None
        issues = include_issues(
            payload,
            include_items,
            views=views,
            default_omit=omit_patterns,
        )
        if issues:
            raise ParameterError("输出包含字段无效", issues)
        if "*" in include_items:
            return _apply_summary_builder(
                _slim_run_metadata(payload), spec=spec, request=request
            )
        for item in include_items:
            if views is not None and item in views:
                unomit_patterns.extend(views[item]["fields"])
                if item in payload:
                    unomit_patterns.append(item)
            else:
                unomit_patterns.append(item)

    if not omit_patterns:
        return _apply_summary_builder(
            _slim_run_metadata(payload), spec=spec, request=request
        )

    pruned, omitted = prune_omitted_paths(payload, omit_patterns, unomit_patterns)
    omitted_views, omitted_fields = _summarize_omitted(spec, omitted, unomit_patterns)
    delivered = _slim_run_metadata(
        pruned, omitted_views=omitted_views, omitted_fields=omitted_fields
    )
    return _apply_summary_builder(delivered, spec=spec, request=request)
