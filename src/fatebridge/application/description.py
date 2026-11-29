"""Schema and compact capability descriptions derived from ToolSpec."""

from types import UnionType
from typing import Annotated, Literal, get_args, get_origin

from pydantic import BaseModel

from fatebridge.application.examples import (
    call_guidance,
    evidence_views,
    example_input,
    suggested_fields,
)
from fatebridge.application.tool_spec import (
    EvidenceViews,
    ServiceResult,
    ToolSpec,
)
from fatebridge.core.schema_cache import model_schema

_BOILERPLATE_OPTIONAL_INPUTS = frozenset(
    {
        "name",
        "birth_minute",
        "birth_second",
        "birth_place",
        "birth_timezone",
        "birth_longitude",
        "birth_latitude",
        "birth_utc_offset",
        "birth_date",
        "birth_time",
        "use_true_solar_time",
        "ephemeris_policy",
        "analysis_minute",
        "analysis_second",
        "analysis_place",
        "analysis_timezone",
        "analysis_longitude",
        "analysis_latitude",
        "analysis_utc_offset",
    }
)

UNION_ORIGINS = (UnionType, get_origin(Annotated[int, "u"] | None))


def resolve_spec(specs: list[ToolSpec], name: str) -> ToolSpec | None:
    return next((spec for spec in specs if spec.name == name), None)


def unwrap_optional(annotation: object) -> object:
    """Return the first non-null union member for nested-model inspection."""
    if get_origin(annotation) in UNION_ORIGINS:
        non_none = [a for a in get_args(annotation) if a is not type(None)]
        if non_none:
            return non_none[0]
    return annotation


def is_model_field(annotation: object) -> bool:
    """True if the (unwrapped) annotation is a nested pydantic model."""
    base = unwrap_optional(annotation)
    return isinstance(base, type) and issubclass(base, BaseModel)


def field_type_name(annotation: object) -> str:
    """Render a field annotation as a short, agent-readable type string."""
    if get_origin(annotation) in UNION_ORIGINS:
        non_none = [a for a in get_args(annotation) if a is not type(None)]
        if len(non_none) > 1:
            return " | ".join(field_type_name(a) for a in non_none)
    base = unwrap_optional(annotation)
    origin = get_origin(base)
    if origin is list:
        args = get_args(base)
        inner = (
            args[0].__name__
            if args and isinstance(args[0], type)
            else (str(args[0]) if args else "str")
        )
        return f"list[{inner}]"
    if isinstance(base, type):
        return base.__name__
    return str(base)


def _surfaces(spec: ToolSpec) -> dict[str, bool | str | None]:
    return {
        "cli": True,
        "rest": spec.rest_path,
        "mcp": spec.expose_mcp,
    }


def describe_spec(
    spec: ToolSpec, *, include_output_schema: bool = False
) -> ServiceResult:
    """Describe one tool's schema, capabilities and available transports."""
    return _describe_contract(
        spec,
        include_output_fields=True,
        include_output_schema=include_output_schema,
    )


def _describe_contract(
    spec: ToolSpec,
    *,
    include_output_fields: bool,
    include_output_schema: bool,
) -> ServiceResult:
    """Build requested contracts without generating schemas that are discarded."""
    example = example_input(spec)
    views = evidence_views(spec)
    guidance = call_guidance(spec)
    fields = suggested_fields(spec)
    record: ServiceResult = {
        **({"example_input": example} if example is not None else {}),
        **({"evidence_views": views} if views is not None else {}),
        **({"call_guidance": guidance} if guidance is not None else {}),
        "tool": spec.name,
        "summary": spec.summary,
        "operation_label_zh": spec.operation_label_zh,
        "family": spec.family,
        "annotations": spec.execution_hints.as_annotations(),
        "full_result_required_fields": list(spec.required_output_fields),
        "execution": {
            "cpu_bound": spec.cpu_bound,
        },
        "surfaces": _surfaces(spec),
        "input_schema": model_schema(spec.request_model),
        "cli_request_file": spec.cli_request_file,
    }
    if include_output_fields:
        root_fields = list(spec.output_fields)
        if not root_fields and spec.output_model:
            root_fields = list(spec.output_model.model_fields)
        record["output_fields"] = root_fields
    if fields is not None:
        record["suggested_fields"] = fields
    if spec.default_omit:
        record["default_omit"] = list(spec.default_omit)
    if include_output_schema:
        record["output_schema"] = (
            model_schema(spec.output_model) if spec.output_model else None
        )
    return record


def summarize_spec(spec: ToolSpec) -> ServiceResult:
    return {
        "tool": spec.name,
        "family": spec.family,
        "label": spec.operation_label_zh,
        "summary": spec.summary,
        "surfaces": _surfaces(spec),
    }


def describe_input_spec(spec: ToolSpec) -> ServiceResult:
    """Call contract with input schema without materializing output models."""
    return _describe_contract(
        spec,
        include_output_fields=False,
        include_output_schema=False,
    )


def _unwrap_annotated(annotation: object) -> object:
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    return annotation


def _brief_type_label(annotation: object) -> str:
    unwrapped = _unwrap_annotated(annotation)
    if get_origin(unwrapped) in UNION_ORIGINS:
        non_none = [a for a in get_args(unwrapped) if a is not type(None)]
        if len(non_none) == 1:
            return _brief_type_label(non_none[0])
        labels = list(dict.fromkeys(_brief_type_label(a) for a in non_none))
        if len(labels) <= 3:
            return "|".join(labels)
        return "union"
    origin = get_origin(unwrapped)
    if origin is Literal:
        args = get_args(unwrapped)
        joined = "|".join(str(a) for a in args)
        return f"enum({joined})" if len(joined) <= 20 else "enum"
    if origin is list:
        args = get_args(unwrapped)
        if args:
            inner = _brief_type_label(args[0])
            if inner.startswith("obj"):
                return "list[obj]"
            if len(inner) <= 12:
                return f"list[{inner}]"
        return "list"
    if origin is dict:
        return "dict"
    if isinstance(unwrapped, type):
        if issubclass(unwrapped, BaseModel):
            return f"obj({len(unwrapped.model_fields)})"
        return unwrapped.__name__
    return "json"


def _compact_input_signature(request_model: type[BaseModel]) -> dict[str, str]:
    required: list[str] = []
    key_optional: list[str] = []
    for name, field_info in request_model.model_fields.items():
        base = _unwrap_annotated(unwrap_optional(field_info.annotation))
        if get_origin(base) is Literal:
            args = get_args(base)
            enum_text = "|".join(str(a) for a in args)
            sig = f"{name}({enum_text})" if len(enum_text) <= 20 else f"{name}:enum"
        else:
            sig = f"{name}:{_brief_type_label(field_info.annotation)}"
        if field_info.is_required():
            required.append(sig)
        elif name not in _BOILERPLATE_OPTIONAL_INPUTS:
            key_optional.append(sig)
    signature: dict[str, str] = {
        "required": ", ".join(required) if required else "none",
    }
    if key_optional:
        shown = ", ".join(key_optional[:6])
        if len(key_optional) > 6:
            shown = f"{shown} (+{len(key_optional) - 6})"
        signature["key_optional"] = shown
    return signature


def _build_omit_tree(omit_patterns: tuple[str, ...]) -> dict[str, object]:
    tree: dict[str, object] = {}
    for pattern in omit_patterns:
        node = tree
        for part in (seg for seg in pattern.split(".") if seg):
            child = node.get(part)
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
    return tree


def _format_omit_children(
    tree: dict[str, object], *, max_items: int = 4, max_leaf: int = 7
) -> str:
    items: list[str] = []
    entries = list(tree.items())
    limit = len(entries) if len(entries) <= 1 else max_items
    for key, sub in entries[:limit]:
        if isinstance(sub, dict) and sub:
            sub_entries = list(sub.items())
            child_parts = [
                f"{ck}.*" if isinstance(csub, dict) and csub else ck
                for ck, csub in sub_entries[:max_leaf]
            ]
            if len(sub_entries) > max_leaf:
                child_parts.append(f"+{len(sub_entries) - max_leaf}")
            items.append(f"{key}.({', '.join(child_parts)})")
        else:
            items.append(key)
    if len(entries) > limit:
        items.append(f"+{len(entries) - limit}")
    return ", ".join(items)


def _compact_output_shape(spec: ToolSpec) -> dict[str, str]:
    omit_tree = _build_omit_tree(spec.default_omit)
    shape: dict[str, str] = {}
    if spec.output_model is not None:
        field_types = {
            fname: _brief_type_label(field_info.annotation)
            for fname, field_info in spec.output_model.model_fields.items()
            if fname != "run_metadata"
        }
    else:
        names = list(spec.output_fields) or list(omit_tree.keys())
        field_types = {fname: "any" for fname in names}

    for fname, type_label in field_types.items():
        if fname in omit_tree:
            sub = omit_tree[fname]
            if isinstance(sub, dict) and sub:
                shape[fname] = f"{type_label}; omit: {_format_omit_children(sub)}"
            else:
                shape[f"{fname}*"] = f"{type_label} (omit)"
        else:
            shape[fname] = type_label

    for fname, sub in omit_tree.items():
        if fname not in field_types:
            if isinstance(sub, dict) and sub:
                shape[fname] = f"omit: {_format_omit_children(sub)}"
            else:
                shape[f"{fname}*"] = "omit"
    return shape


def _collapse_view_fields(fields: list[str]) -> list[str]:
    filtered = [
        f for f in fields if not f.endswith(".ruleset") and ".ruleset." not in f
    ] or fields
    prefix_counts: dict[str, int] = {}
    for path in filtered:
        if "." in path:
            prefix = path.rsplit(".", 1)[0]
            prefix_counts[prefix] = prefix_counts.get(prefix, 0) + 1
    collapsed: list[str] = []
    seen_prefixes: set[str] = set()
    for path in filtered:
        if "." in path:
            prefix = path.rsplit(".", 1)[0]
            if prefix_counts.get(prefix, 0) >= 3:
                if prefix not in seen_prefixes:
                    seen_prefixes.add(prefix)
                    collapsed.append(f"{prefix}.*")
                continue
        collapsed.append(path)
    return collapsed


def _restores_omit(view_fields: list[str], omit_patterns: tuple[str, ...]) -> bool:
    for vf in view_fields:
        for pat in omit_patterns:
            if (
                vf == pat
                or pat.startswith(vf + ".")
                or vf.startswith(pat + ".")
                or (".*." in pat and pat.split(".*.", 1)[0] == vf.split(".")[0])
            ):
                return True
    return False


def _compact_evidence_views(
    views: EvidenceViews | None, omit_patterns: tuple[str, ...]
) -> dict[str, object] | None:
    if not views:
        return None
    prioritized = [
        name
        for name, view in views.items()
        if _restores_omit(view["fields"], omit_patterns)
    ]
    others = [name for name in views if name not in prioritized]
    ordered = [*prioritized, *others]
    compact: dict[str, object] = {}
    for name in ordered[:3]:
        view = views[name]
        raw_purpose = (
            view.get("purpose") or view.get("description") or view.get("label") or ""
        ).strip()
        first_clause = raw_purpose
        for sep in ("。", "；", ";"):
            if sep in first_clause:
                first_clause = first_clause.split(sep, 1)[0]
        first_clause = first_clause.strip()
        if len(first_clause) > 22:
            first_clause = first_clause[:21] + "…"
        collapsed = _collapse_view_fields(view["fields"])
        field_text = ", ".join(collapsed[:3])
        if len(collapsed) > 3:
            field_text = f"{field_text} (+{len(collapsed) - 3})"
        entry: dict[str, str] = {}
        if first_clause:
            entry["purpose"] = first_clause
        entry["fields"] = field_text
        compact[name] = entry
    if len(ordered) > 3:
        compact["_more_views"] = ", ".join(ordered[3:])
    return compact


def describe_brief_spec(spec: ToolSpec) -> ServiceResult:
    """Minimal call contract: compact input signature, output_shape, and evidence_views."""
    views = evidence_views(spec)
    record: ServiceResult = {
        "tool": spec.name,
        "family": spec.family,
        "summary": spec.summary,
        "input": _compact_input_signature(spec.request_model),
        "output_shape": _compact_output_shape(spec),
    }
    if not spec.rest_path or not spec.expose_mcp:
        record["surfaces"] = _surfaces(spec)
    compact_views = _compact_evidence_views(views, spec.default_omit)
    if compact_views is not None:
        record["evidence_views"] = compact_views
    return record
