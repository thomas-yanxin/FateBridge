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


def _without_omitted_fields(payload: dict[str, JsonValue]) -> dict[str, JsonValue]:
    metadata = payload.get("run_metadata")
    if isinstance(metadata, dict) and "omitted_fields" in metadata:
        return {
            **payload,
            "run_metadata": {
                key: value for key, value in metadata.items() if key != "omitted_fields"
            },
        }
    return payload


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
        return _without_omitted_fields(payload)

    if fields:
        projected = _without_omitted_fields(project_fields(payload, fields))
        if "summary" in projected:
            return _apply_summary_builder(projected, spec=spec, request=request)
        return projected

    include_items = list(dict.fromkeys(include)) if include else []
    omit_patterns = (
        spec.default_omit_resolver(spec, request)
        if spec is not None and spec.default_omit_resolver is not None
        else (spec.default_omit if spec is not None else ())
    )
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
                _without_omitted_fields(payload), spec=spec, request=request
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
            _without_omitted_fields(payload), spec=spec, request=request
        )

    pruned, omitted = prune_omitted_paths(payload, omit_patterns, unomit_patterns)
    metadata = pruned.get("run_metadata")
    if omitted and isinstance(metadata, dict):
        omitted_json: list[JsonValue] = list(omitted)
        delivered: dict[str, JsonValue] = {
            **pruned,
            "run_metadata": {
                **metadata,
                "omitted_fields": omitted_json,
            },
        }
    else:
        delivered = _without_omitted_fields(pruned)
    return _apply_summary_builder(delivered, spec=spec, request=request)
