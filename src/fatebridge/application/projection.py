"""Shared strict result field projection, include validation, and default_omit pruning."""

from __future__ import annotations

import difflib
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Any, Literal, get_args, get_origin

from pydantic import BaseModel, JsonValue

from fatebridge.application.tool_spec import ServiceResult
from fatebridge.core.public_output import (
    AUDIT_EXACT_KEYS,
    AUDIT_VIEW_NAME,
    is_audit_entry,
    schema_audit_paths,
)
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.typing_utils import (
    UNION_ORIGINS,
    non_none_branches,
    unwrap_annotated,
)

SelectionTree = dict[str, "Literal[True] | SelectionTree"]


def _view_paths(view_entry: object) -> list[str]:
    if isinstance(view_entry, Mapping):
        paths = view_entry.get("fields")
        if isinstance(paths, Iterable) and not isinstance(paths, (str, bytes)):
            return [str(p) for p in paths]
    return []


def expand_field_views(
    fields: Iterable[str],
    *,
    payload: Mapping[str, JsonValue] | None = None,
    views: Mapping[str, Mapping[str, object]] | None = None,
) -> list[str]:
    """Expand declared view names in fields to their underlying dotted/wildcard paths."""
    expanded: list[str] = []
    for item in dict.fromkeys(fields):
        if item == AUDIT_VIEW_NAME and (payload is None or item not in payload):
            continue
        if views is not None and item in views:
            paths = _view_paths(views[item])
            expanded.extend(paths)
            if payload is not None and item in payload and item not in paths:
                expanded.append(item)
        else:
            expanded.append(item)
    return list(dict.fromkeys(expanded))


def project_fields(
    result: dict[str, JsonValue],
    fields: Iterable[str] | None,
    *,
    validate_against: ServiceResult | None = None,
    views: Mapping[str, Mapping[str, object]] | None = None,
    default_omit: Iterable[str] = (),
    output_model: type[BaseModel] | None = None,
) -> ServiceResult:
    """Select dotted/wildcard object paths or declared view names strictly without injecting unrequested keys."""
    if fields is None:
        return result
    field_list = list(fields)
    if not field_list:
        return result
    target = result if validate_against is None else validate_against
    issues = projection_issues(
        target,
        field_list,
        views=views,
        default_omit=default_omit,
        output_model=output_model,
    )
    if issues:
        raise ParameterError("输出字段投影无效", issues)
    audit_requested = AUDIT_VIEW_NAME in field_list and AUDIT_VIEW_NAME not in target
    expanded = expand_field_views(field_list, payload=target, views=views)
    return _apply_projection(
        result,
        expanded,
        audit_schema=schema_audit_paths(output_model) if audit_requested else None,
        include_root_metadata=audit_requested,
    )


def _apply_projection(
    result: dict[str, JsonValue],
    fields: list[str],
    *,
    audit_schema: Iterable[str] | None = None,
    include_root_metadata: bool = False,
) -> ServiceResult:
    tree = build_selection_tree(fields) if fields else None
    audit_rules = (
        [tuple(path.split(".")) for path in dict.fromkeys(audit_schema) if path]
        if audit_schema is not None
        else None
    )
    if tree is None and audit_rules is None:
        return {}
    projected, matched = _select_tree_matched(
        result,
        tree,
        audit_rules,
        depth=0,
        include_root_metadata=include_root_metadata,
    )
    return projected if matched and isinstance(projected, dict) else {}


def _expand_schema_branches(candidates: Iterable[object]) -> list[object]:
    expanded: list[object] = []
    seen: set[int] = set()
    queue = list(candidates)
    while queue:
        item = queue.pop(0)
        if item is None or item is type(None):
            continue
        unwrapped = unwrap_annotated(item)
        if hasattr(unwrapped, "__value__") and not isinstance(unwrapped, type):
            unwrapped = getattr(unwrapped, "__value__")
        origin = get_origin(unwrapped)
        if origin in UNION_ORIGINS:
            for member in get_args(unwrapped):
                if member is not type(None):
                    queue.append(member)
            continue
        if id(unwrapped) not in seen:
            seen.add(id(unwrapped))
            expanded.append(unwrapped)
    return expanded


def _step_schema_candidates(candidates: Iterable[object], segment: str) -> list[object]:
    branches = _expand_schema_branches(candidates)
    next_candidates: list[object] = []
    if segment == "*":
        for branch in branches:
            origin = get_origin(branch)
            if origin in (list, set, frozenset):
                args = get_args(branch)
                next_candidates.append(args[0] if args else object)
            elif origin is tuple:
                args = get_args(branch)
                if args:
                    next_candidates.append(args[0])
            elif origin in (dict, Mapping):
                args = get_args(branch)
                next_candidates.append(args[1] if len(args) == 2 else object)
            elif branch in (dict, list, object, Any):
                next_candidates.append(object)
            else:
                next_candidates.extend(non_none_branches(branch))
        return _expand_schema_branches(next_candidates)
    for branch in branches:
        if isinstance(branch, type) and issubclass(branch, BaseModel):
            fi = branch.model_fields.get(segment)
            if fi is not None and fi.annotation is not None:
                next_candidates.append(fi.annotation)
        elif get_origin(branch) in (dict, Mapping):
            args = get_args(branch)
            next_candidates.append(args[1] if len(args) == 2 else object)
        elif branch in (dict, object, Any):
            next_candidates.append(object)
    return _expand_schema_branches(next_candidates)


def _validate_schema_wildcard_tail(
    output_model: type[BaseModel],
    traversed: tuple[str, ...],
    rest: list[str],
) -> tuple[str, dict[str, object] | None]:
    candidates: list[object] = [output_model]
    for seg in traversed:
        candidates = _step_schema_candidates(candidates, seg)
        if not candidates:
            return ("unknown_projection_path", {"available": []})
    candidates = _step_schema_candidates(candidates, "*")
    if not candidates:
        return ("unknown_projection_path", {"available": []})
    for seg in rest:
        branches = _expand_schema_branches(candidates)
        if seg == "*":
            candidates = _step_schema_candidates(branches, "*")
            if not candidates:
                return ("non_object_projection_path", None)
            continue
        model_branches = [
            b for b in branches if isinstance(b, type) and issubclass(b, BaseModel)
        ]
        matched_fields: list[object] = [
            b.model_fields[seg].annotation
            for b in model_branches
            if seg in b.model_fields and b.model_fields[seg].annotation is not None
        ]
        if matched_fields:
            candidates = matched_fields
            continue
        if any(
            get_origin(b) in (dict, Mapping) or b in (dict, object, Any)
            for b in branches
        ):
            candidates = _step_schema_candidates(branches, seg)
            continue
        avail = sorted({k for b in model_branches for k in b.model_fields})[:30]
        constraints: dict[str, object] = {"available": avail}
        suggestions = difflib.get_close_matches(seg, avail, n=5, cutoff=0.6)
        if suggestions:
            constraints["suggestions"] = suggestions
        return ("unknown_projection_path", constraints)
    return ("", None)


def is_valid_projection_path(path: str) -> bool:
    """Return True iff path has non-empty segments without leading/trailing whitespace."""
    return bool(path) and all(
        bool(part) and part.strip() == part for part in path.split(".")
    )


def projection_syntax_issues(paths: Iterable[str]) -> list[dict[str, object]]:
    """Return deterministic syntax issues for malformed include/fields projection paths."""
    return [
        {"path": item, "code": "invalid_projection_path"}
        for item in dict.fromkeys(paths)
        if not is_valid_projection_path(item)
    ]


def _declares_projection_path(
    output_model: type[BaseModel], segments: list[str]
) -> bool:
    candidates: list[object] = [output_model]
    for segment in segments:
        next_candidates: list[object] = []
        for branch in _expand_schema_branches(candidates):
            if isinstance(branch, type) and issubclass(branch, BaseModel):
                if segment == "*":
                    next_candidates.extend(
                        field.annotation for field in branch.model_fields.values()
                    )
                elif (field := branch.model_fields.get(segment)) is not None:
                    next_candidates.append(field.annotation)
            elif segment == "*" and get_origin(branch) in (
                list,
                set,
                frozenset,
                tuple,
                dict,
                Mapping,
            ):
                next_candidates.extend(_step_schema_candidates([branch], "*"))
        if not next_candidates:
            return False
        candidates = next_candidates
    return True


def projection_issues(
    result: dict[str, JsonValue],
    fields: list[str],
    *,
    views: Mapping[str, Mapping[str, object]] | None = None,
    default_omit: Iterable[str] = (),
    output_model: type[BaseModel] | None = None,
) -> list[dict[str, object]]:
    issues: list[dict[str, object]] = []
    allowed_empty_wildcards = set(default_omit)
    if views is not None:
        for view_entry in views.values():
            allowed_empty_wildcards.update(_view_paths(view_entry))
    for path in dict.fromkeys(fields):
        if path == AUDIT_VIEW_NAME and (views is not None or path in result):
            continue
        if views is not None and path in views:
            continue
        code = ""
        constraints: dict[str, object] | None = None
        if not is_valid_projection_path(path):
            code = "invalid_projection_path"
        else:
            segments = path.split(".")
            code, constraints, _ = _validate_include_segments(
                result,
                segments,
                is_root=True,
                views=views,
                full_pattern=path,
                default_omit_set=allowed_empty_wildcards,
                include_audit_in_candidates=views is not None,
                output_model=output_model,
            )
            if (
                code
                and output_model is not None
                and _declares_projection_path(output_model, segments)
            ):
                continue
        if code:
            issue: dict[str, object] = {"path": path, "code": code}
            if constraints is not None:
                issue["constraints"] = constraints
            issues.append(issue)
    return issues


def _validate_include_segments(
    node: JsonValue,
    parts: list[str],
    *,
    is_root: bool,
    views: Mapping[str, object] | None,
    full_pattern: str,
    default_omit_set: set[str],
    include_audit_in_candidates: bool = True,
    depth: int = 0,
    output_model: type[BaseModel] | None = None,
    traversed: tuple[str, ...] = (),
) -> tuple[str, dict[str, object] | None, int]:
    part = parts[0]
    rest = parts[1:]

    if part != "*":
        if not isinstance(node, dict):
            return ("non_object_projection_path", None, depth)
        if part not in node:
            candidates = (
                sorted(
                    set(node.keys())
                    | (set(views.keys()) if views else set())
                    | ({AUDIT_VIEW_NAME} if include_audit_in_candidates else set())
                )
                if is_root
                else sorted(node.keys())
            )
            limit = 60 if is_root else 30
            constraints: dict[str, object] = {"available": candidates[:limit]}
            suggestions = difflib.get_close_matches(part, candidates, n=5, cutoff=0.6)
            if suggestions:
                constraints["suggestions"] = suggestions
            return ("unknown_projection_path", constraints, depth)
        if not rest:
            return ("", None, depth)
        return _validate_include_segments(
            node[part],
            rest,
            is_root=False,
            views=None,
            full_pattern=full_pattern,
            default_omit_set=default_omit_set,
            include_audit_in_candidates=False,
            depth=depth + 1,
            output_model=output_model,
            traversed=(*traversed, part),
        )

    if not isinstance(node, (dict, list)):
        return ("non_object_projection_path", None, depth)
    children = list(node.values()) if isinstance(node, dict) else node
    if not children:
        if full_pattern in default_omit_set:
            return ("", None, depth)
        if output_model is not None:
            tail_code, tail_constraints = _validate_schema_wildcard_tail(
                output_model, traversed, rest
            )
            return (tail_code, tail_constraints, depth + 1 if tail_code else depth)
        return ("unknown_projection_path", {"available": []}, depth)
    if not rest:
        return ("", None, depth)

    failures: list[tuple[str, dict[str, object] | None, int]] = []
    for child in children:
        code, child_constraints, fail_depth = _validate_include_segments(
            child,
            rest,
            is_root=False,
            views=None,
            full_pattern=full_pattern,
            default_omit_set=default_omit_set,
            include_audit_in_candidates=False,
            depth=depth + 1,
            output_model=output_model,
            traversed=(*traversed, "*"),
        )
        if not code:
            return ("", None, depth)
        failures.append((code, child_constraints, fail_depth))

    unknown_failures = [
        item for item in failures if item[0] == "unknown_projection_path"
    ]
    if unknown_failures:
        max_depth = max(item[2] for item in unknown_failures)
        if max_depth == depth + 1:
            merged_keys = sorted(
                {
                    key
                    for child in children
                    if isinstance(child, dict)
                    for key in child.keys()
                }
            )
            merged_constraints: dict[str, object] = {"available": merged_keys[:30]}
            suggestions = difflib.get_close_matches(
                rest[0], merged_keys, n=5, cutoff=0.6
            )
            if suggestions:
                merged_constraints["suggestions"] = suggestions
            return ("unknown_projection_path", merged_constraints, max_depth)
        deepest = next(item for item in unknown_failures if item[2] == max_depth)
        return deepest

    return failures[0]


def include_issues(
    result: dict[str, JsonValue],
    includes: list[str],
    *,
    views: Mapping[str, Mapping[str, object]] | None = None,
    default_omit: Iterable[str] = (),
    output_model: type[BaseModel] | None = None,
) -> list[dict[str, object]]:
    """Validate include entries against '*' wildcard, evidence_views names, and dotted paths."""
    issues: list[dict[str, object]] = []
    default_omit_set = set(default_omit)
    for item in dict.fromkeys(includes):
        if item == "*" or item == AUDIT_VIEW_NAME:
            continue
        if views is not None and item in views:
            continue
        if not is_valid_projection_path(item):
            issues.append({"path": item, "code": "invalid_projection_path"})
            continue
        code, constraints, _ = _validate_include_segments(
            result,
            item.split("."),
            is_root=True,
            views=views,
            full_pattern=item,
            default_omit_set=default_omit_set,
            output_model=output_model,
        )
        if code:
            issue: dict[str, object] = {"path": item, "code": code}
            if constraints is not None:
                issue["constraints"] = constraints
            issues.append(issue)
    return issues


def _extend_unique(target: list[str], items: Iterable[str]) -> None:
    seen = set(target)
    for item in items:
        if item not in seen:
            target.append(item)
            seen.add(item)


def _project_descendants(
    value: JsonValue,
    include_rules: list[tuple[str, ...]],
    prefix: str,
) -> tuple[JsonValue, bool, list[str]]:
    """Keep only descendants matching include_rules and report exact pruned child paths."""
    if () in include_rules:
        return value, True, []
    if isinstance(value, dict):
        out: dict[str, JsonValue] = {}
        any_matched = False
        omitted_paths: list[str] = []
        for key, child in value.items():
            child_prefix = f"{prefix}.{key}" if prefix else key
            child_rules = [
                rule[1:] for rule in include_rules if rule and rule[0] in (key, "*")
            ]
            if not child_rules:
                _extend_unique(omitted_paths, (child_prefix,))
                continue
            projected, matched, child_omitted = _project_descendants(
                child, child_rules, child_prefix
            )
            if matched:
                out[key] = projected
                any_matched = True
                if child_omitted:
                    _extend_unique(omitted_paths, child_omitted)
            else:
                _extend_unique(omitted_paths, (child_prefix,))
        return out, any_matched, omitted_paths
    if isinstance(value, list):
        star_rules = [rule[1:] for rule in include_rules if rule and rule[0] == "*"]
        if not star_rules:
            return value, False, ([prefix] if value and prefix else [])
        elem_prefix = f"{prefix}.*" if prefix else "*"
        out_list: list[JsonValue] = []
        any_matched = False
        omitted_paths = []
        for elem in value:
            projected, matched, child_omitted = _project_descendants(
                elem, star_rules, elem_prefix
            )
            if matched:
                out_list.append(projected)
                any_matched = True
                if child_omitted:
                    _extend_unique(omitted_paths, child_omitted)
            else:
                _extend_unique(omitted_paths, (elem_prefix,))
        return out_list, any_matched, omitted_paths
    return value, False, ([prefix] if prefix else [])


def _has_nonempty_omitted_value(value: JsonValue) -> bool:
    return value is not None and value != {} and value != []


_AUDIT_ENTRY_CANDIDATE_KEYS: frozenset[str] = AUDIT_EXACT_KEYS | frozenset(
    {
        "analysis_type",
        "fold",
        "effect_status",
        "time_adjustment",
        "birth_time_sensitivity",
        "coverage",
        "focus",
        "scope",
    }
)


@lru_cache(maxsize=256)
def _compiled_omit_rules(
    omit_patterns: tuple[str, ...],
    inc_strs: tuple[str, ...],
) -> tuple[
    list[tuple[str, tuple[str, ...]]],
    list[tuple[str, ...]],
    frozenset[str],
]:
    omit_rules = [(pattern, tuple(pattern.split("."))) for pattern in omit_patterns]
    inc_rules = [tuple(path.split(".")) for path in inc_strs]
    partial_wildcards = frozenset(
        pattern
        for pattern in omit_patterns
        if "*" in pattern
        and any(
            all(
                x == y or x == "*" or y == "*"
                for x, y in zip(pattern.split("."), inc.split("."))
            )
            for inc in inc_strs
        )
    )
    return omit_rules, inc_rules, partial_wildcards


@lru_cache(maxsize=256)
def _compiled_split_rules(paths: tuple[str, ...]) -> list[tuple[str, ...]]:
    return [tuple(path.split(".")) for path in paths if path]


def _omit_node(
    node: JsonValue,
    active_omit: list[tuple[str, tuple[str, ...]]],
    active_include: list[tuple[str, ...]],
    *,
    current_path: tuple[str, ...] = (),
    partial_wildcards: frozenset[str] = frozenset(),
) -> tuple[JsonValue, list[str]]:
    if () in active_include or not active_omit:
        return node, []

    has_inc = bool(active_include)
    if type(node) is dict or isinstance(node, dict):
        changed = False
        out: dict[str, JsonValue] = {}
        omitted: list[str] = []
        for key, child in node.items():
            next_omit = [
                (pat, segs[1:])
                for pat, segs in active_omit
                if segs and segs[0] in (key, "*")
            ]
            if not next_omit:
                out[key] = child
                continue
            next_inc = (
                [segs[1:] for segs in active_include if segs and segs[0] in (key, "*")]
                if has_inc
                else []
            )
            terminating = [pat for pat, segs in next_omit if not segs]
            deeper = [(pat, segs) for pat, segs in next_omit if segs]
            if terminating:
                concrete_key_path = ".".join((*current_path, key))
                reported_terminating = (
                    [
                        concrete_key_path if pat in partial_wildcards else pat
                        for pat in terminating
                    ]
                    if partial_wildcards
                    else terminating
                )
                if () in next_inc:
                    if deeper:
                        remaining_inc = [segs for segs in next_inc if segs]
                        new_child, child_omitted = _omit_node(
                            child,
                            deeper,
                            remaining_inc,
                            current_path=(*current_path, key),
                            partial_wildcards=partial_wildcards,
                        )
                        if (
                            isinstance(child, dict)
                            and child
                            and isinstance(new_child, dict)
                            and not new_child
                        ):
                            changed = True
                            _extend_unique(omitted, child_omitted)
                            continue
                        if new_child is not child:
                            changed = True
                        out[key] = new_child
                        _extend_unique(omitted, child_omitted)
                    else:
                        out[key] = child
                elif next_inc and isinstance(child, dict):
                    projected, matched, sub_omitted = _project_descendants(
                        child,
                        next_inc,
                        (
                            concrete_key_path
                            if any(p in partial_wildcards for p in terminating)
                            else terminating[0]
                        ),
                    )
                    if matched:
                        out[key] = projected if sub_omitted else child
                        if sub_omitted:
                            changed = True
                            _extend_unique(omitted, sub_omitted)
                    else:
                        changed = True
                        if _has_nonempty_omitted_value(child):
                            _extend_unique(omitted, reported_terminating)
                else:
                    changed = True
                    if _has_nonempty_omitted_value(child):
                        _extend_unique(omitted, reported_terminating)
            else:
                new_child, child_omitted = _omit_node(
                    child,
                    deeper,
                    next_inc,
                    current_path=(*current_path, key),
                    partial_wildcards=partial_wildcards,
                )
                if (
                    isinstance(child, dict)
                    and child
                    and isinstance(new_child, dict)
                    and not new_child
                ):
                    changed = True
                    _extend_unique(omitted, child_omitted)
                    continue
                if new_child is not child:
                    changed = True
                out[key] = new_child
                _extend_unique(omitted, child_omitted)
        return (out if changed else node), omitted

    if type(node) is list or isinstance(node, list):
        next_omit = [
            (pat, segs[1:]) for pat, segs in active_omit if segs and segs[0] == "*"
        ]
        if not next_omit:
            return node, []
        next_inc = (
            [segs[1:] for segs in active_include if segs and segs[0] == "*"]
            if has_inc
            else []
        )
        terminating = [pat for pat, segs in next_omit if not segs]
        deeper = [(pat, segs) for pat, segs in next_omit if segs]
        if terminating:
            if () in next_inc:
                if not deeper:
                    return node, []
                remaining_inc = [segs for segs in next_inc if segs]
                changed = False
                out_list_inc: list[JsonValue] = []
                omitted_inc: list[str] = []
                for elem in node:
                    new_elem, elem_omitted = _omit_node(
                        elem,
                        deeper,
                        remaining_inc,
                        current_path=(*current_path, "*"),
                        partial_wildcards=partial_wildcards,
                    )
                    if new_elem is not elem:
                        changed = True
                    out_list_inc.append(new_elem)
                    _extend_unique(omitted_inc, elem_omitted)
                return (out_list_inc if changed else node), omitted_inc
            if node:
                return [], list(dict.fromkeys(terminating))
            return node, []
        changed = False
        out_list: list[JsonValue] = []
        omitted = []
        for elem in node:
            new_elem, elem_omitted = _omit_node(
                elem,
                deeper,
                next_inc,
                current_path=(*current_path, "*"),
                partial_wildcards=partial_wildcards,
            )
            if new_elem is not elem:
                changed = True
            out_list.append(new_elem)
            _extend_unique(omitted, elem_omitted)
        return (out_list if changed else node), omitted

    return node, []


def prune_omitted_paths(
    result: dict[str, JsonValue],
    default_omit: Iterable[str],
    include_paths: Iterable[str] = (),
) -> tuple[dict[str, JsonValue], list[str]]:
    """Copy-on-write removal of default_omit paths not un-omitted by include_paths."""
    omit_patterns = (
        default_omit
        if isinstance(default_omit, tuple)
        else tuple(dict.fromkeys(pattern for pattern in default_omit if pattern))
    )
    if not omit_patterns:
        return result, []
    inc_strs = tuple(dict.fromkeys(path for path in include_paths if path))
    omit_rules, inc_rules, partial_wildcards = _compiled_omit_rules(
        omit_patterns, inc_strs
    )
    pruned, raw_omitted = _omit_node(
        result, omit_rules, inc_rules, partial_wildcards=partial_wildcards
    )
    assert isinstance(pruned, dict)
    raw_set = set(raw_omitted)
    ordered_omitted: list[str] = []
    seen: set[str] = set()
    for pattern in omit_patterns:
        if pattern in raw_set and pattern not in seen:
            ordered_omitted.append(pattern)
            seen.add(pattern)
            continue
        prefix = f"{pattern}."
        for item in raw_omitted:
            if item.startswith(prefix) and item not in seen:
                ordered_omitted.append(item)
                seen.add(item)
    for item in raw_omitted:
        if item not in seen:
            ordered_omitted.append(item)
            seen.add(item)
    return pruned, ordered_omitted


def _prune_audit_node(
    node: JsonValue,
    active_schema: list[tuple[str, ...]],
    active_include: list[tuple[str, ...]],
    *,
    depth: int,
) -> tuple[JsonValue, bool]:
    if () in active_include:
        return node, False

    has_inc = bool(active_include)
    has_schema = bool(active_schema)
    audit_candidates = _AUDIT_ENTRY_CANDIDATE_KEYS
    if type(node) is dict or isinstance(node, dict):
        changed = False
        any_pruned = False
        out: dict[str, JsonValue] = {}
        for key, child in node.items():
            if depth == 0 and key == "run_metadata":
                out[key] = child
                continue
            if has_schema:
                next_schema = [
                    segs[1:] for segs in active_schema if segs and segs[0] in (key, "*")
                ]
                schema_terminates = any(not segs for segs in next_schema)
            else:
                next_schema = []
                schema_terminates = False
            next_inc = (
                [segs[1:] for segs in active_include if segs and segs[0] in (key, "*")]
                if has_inc
                else []
            )
            is_candidate = schema_terminates or (
                (key in audit_candidates or "pdf_page" in key)
                and is_audit_entry(key, child, depth=depth)
            )
            if is_candidate:
                if () in next_inc:
                    out[key] = child
                elif next_inc:
                    projected, matched, sub_omitted = _project_descendants(
                        child, next_inc, key
                    )
                    if matched:
                        out[key] = projected if sub_omitted else child
                        if sub_omitted:
                            changed = True
                            any_pruned = True
                    else:
                        changed = True
                        any_pruned = True
                else:
                    changed = True
                    any_pruned = True
                continue

            ct = type(child)
            if ct is dict or ct is list or isinstance(child, (dict, list)):
                deeper_schema = (
                    [segs for segs in next_schema if segs] if next_schema else []
                )
                new_child, child_pruned = _prune_audit_node(
                    child, deeper_schema, next_inc, depth=depth + 1
                )
                if (
                    child_pruned
                    and isinstance(child, dict)
                    and child
                    and isinstance(new_child, dict)
                    and not new_child
                ):
                    changed = True
                    any_pruned = True
                    continue
                if new_child is not child:
                    changed = True
                if child_pruned:
                    any_pruned = True
                out[key] = new_child
            else:
                out[key] = child
        return (out if changed else node), any_pruned

    if type(node) is list or isinstance(node, list):
        next_schema = (
            [segs[1:] for segs in active_schema if segs and segs[0] == "*"]
            if has_schema
            else []
        )
        next_inc = (
            [segs[1:] for segs in active_include if segs and segs[0] == "*"]
            if has_inc
            else []
        )
        if () in next_inc:
            return node, False
        changed = False
        any_pruned = False
        out_list: list[JsonValue] = []
        for elem in node:
            et = type(elem)
            if et is dict or et is list or isinstance(elem, (dict, list)):
                new_elem, elem_pruned = _prune_audit_node(
                    elem, next_schema, next_inc, depth=depth + 1
                )
                if new_elem is not elem:
                    changed = True
                if elem_pruned:
                    any_pruned = True
                out_list.append(new_elem)
            else:
                out_list.append(elem)
        return (out_list if changed else node), any_pruned

    return node, False


def prune_audit_fields(
    result: dict[str, JsonValue],
    *,
    schema_paths: Iterable[str] = (),
    include_paths: Iterable[str] = (),
) -> tuple[dict[str, JsonValue], bool]:
    """Copy-on-write removal of Tier-2 audit fields not explicitly included."""
    schema_tuple = (
        schema_paths
        if isinstance(schema_paths, tuple)
        else tuple(dict.fromkeys(schema_paths))
    )
    inc_tuple = (
        include_paths
        if isinstance(include_paths, tuple)
        else tuple(dict.fromkeys(include_paths))
    )
    schema_rules = _compiled_split_rules(schema_tuple) if schema_tuple else []
    inc_rules = _compiled_split_rules(inc_tuple) if inc_tuple else []
    pruned, any_pruned = _prune_audit_node(result, schema_rules, inc_rules, depth=0)
    assert isinstance(pruned, dict)
    return pruned, any_pruned


def extract_audit_fields(
    result: dict[str, JsonValue],
    *,
    schema_paths: Iterable[str] = (),
) -> dict[str, JsonValue]:
    """Extract Tier-2 domain audit fields and subtrees (dual of prune_audit_fields)."""
    schema_rules = [
        tuple(path.split(".")) for path in dict.fromkeys(schema_paths) if path
    ]
    extracted, matched = _select_tree_matched(
        result, None, schema_rules, depth=0, include_root_metadata=False
    )
    return extracted if matched and isinstance(extracted, dict) else {}


def build_selection_tree(fields: Iterable[str]) -> SelectionTree:
    root: SelectionTree = {}
    for field in fields:
        node = root
        parts = field.split(".")
        for i, part in enumerate(parts):
            if i == len(parts) - 1:
                node[part] = True
                break
            child = node.get(part)
            if child is True:
                break
            if child is None:
                child = {}
                node[part] = child
            node = child
    return root


def _merge_selection_nodes(
    left: Literal[True] | SelectionTree | None,
    right: Literal[True] | SelectionTree | None,
) -> Literal[True] | SelectionTree:
    if left is True or right is True:
        return True
    if left is None:
        assert right is not None
        return right
    if right is None:
        return left
    merged: SelectionTree = dict(left)
    for key, child in right.items():
        if key in merged:
            merged[key] = _merge_selection_nodes(merged[key], child)
        else:
            merged[key] = child
    return merged


def _select_tree_matched(
    value: JsonValue,
    selection: Literal[True] | SelectionTree | None,
    audit_schema: list[tuple[str, ...]] | None,
    *,
    depth: int = 0,
    include_root_metadata: bool = False,
) -> tuple[JsonValue, bool]:
    """Evaluate business SelectionTree and Tier-2 audit predicate together in one pass."""
    if selection is True or (audit_schema is not None and () in audit_schema):
        return value, True

    if isinstance(value, list):
        star_sel = selection.get("*") if isinstance(selection, dict) else None
        if star_sel is True:
            return value, True
        next_audit = (
            [segs[1:] for segs in audit_schema if segs and segs[0] == "*"]
            if audit_schema is not None
            else None
        )
        if next_audit is not None and () in next_audit:
            return value, True
        if star_sel is None and next_audit is None:
            return value, False
        if not value:
            return ([], True) if star_sel is not None else ([], False)
        out_list: list[JsonValue] = []
        any_matched = False
        for item in value:
            projected_item, item_matched = _select_tree_matched(
                item,
                star_sel,
                next_audit,
                depth=depth + 1,
                include_root_metadata=include_root_metadata,
            )
            if item_matched:
                out_list.append(projected_item)
                any_matched = True
            elif isinstance(item, dict):
                out_list.append({})
            else:
                out_list.append(None)
        return (out_list, True) if any_matched else ([], False)

    if isinstance(value, dict):
        star_sel = selection.get("*") if isinstance(selection, dict) else None
        if not value and star_sel is not None:
            return {}, True
        out: dict[str, JsonValue] = {}
        any_matched = False
        for key, child_val in value.items():
            if depth == 0 and key == "run_metadata":
                if audit_schema is not None and include_root_metadata:
                    out[key] = child_val
                    any_matched = True
                    continue
                if selection is None:
                    continue

            explicit_sel = selection.get(key) if isinstance(selection, dict) else None
            target_sel = (
                _merge_selection_nodes(explicit_sel, star_sel)
                if explicit_sel is not None or star_sel is not None
                else None
            )

            deeper_audit: list[tuple[str, ...]] | None = None
            child_is_audit = False
            if audit_schema is not None:
                next_audit = [
                    segs[1:] for segs in audit_schema if segs and segs[0] in (key, "*")
                ]
                child_is_audit = () in next_audit or is_audit_entry(
                    key, child_val, depth=depth
                )
                if not child_is_audit:
                    deeper_audit = [segs for segs in next_audit if segs]

            if target_sel is True or child_is_audit:
                out[key] = child_val
                any_matched = True
                continue
            if target_sel is None and deeper_audit is None:
                continue
            if not isinstance(child_val, (dict, list)):
                continue

            projected_child, child_matched = _select_tree_matched(
                child_val,
                target_sel,
                deeper_audit,
                depth=depth + 1,
                include_root_metadata=include_root_metadata,
            )
            if child_matched:
                out[key] = projected_child
                any_matched = True
        return (out, True) if any_matched else ({}, False)

    return value, False


def apply_selection(value: JsonValue, node: Literal[True] | SelectionTree) -> JsonValue:
    projected, matched = _select_tree_matched(value, node, None, depth=0)
    if matched:
        return projected
    if isinstance(value, dict):
        return {}
    if isinstance(value, list):
        return []
    return value
