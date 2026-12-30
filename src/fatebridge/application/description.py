"""Schema and compact capability descriptions derived from ToolSpec."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from threading import Lock
from typing import Annotated, Literal, cast, get_args, get_origin

from pydantic import BaseModel
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from fatebridge.application.examples import (
    evidence_views,
    example_input,
)
from fatebridge.application.tool_spec import (
    ServiceResult,
    ToolSpec,
    registered_canonical_profile_loader,
)
from fatebridge.core.public_output import (
    AUDIT_VIEW_NAME,
    is_audit_model,
    is_audit_schema_field,
)
from fatebridge.core.schema_cache import model_schema
from fatebridge.utils.typing_utils import (
    UNION_ORIGINS,
    unwrap_annotated,
    unwrap_optional,
)

_SHARED_META_OUTPUT_FIELDS = frozenset(
    {"person_info", "analysis_context", "calendar_context", "chart_profile"}
)

_PROFILE_ORDER: tuple[str, ...] = (
    "birth_clock",
    "pair_birth_clock",
    "bazi_clock",
    "analysis_clock",
    "analysis_date",
    "time_window",
    "analysis_location",
    "chart_system",
    "location",
)
_PAIR_CORE_SUFFIXES: tuple[str, ...] = (
    "birth_year",
    "birth_month",
    "birth_day",
    "birth_hour",
    "birth_minute",
    "birth_timezone",
    "name",
)
_INLINE_ENUM_MAX_ITEMS = 64


@dataclass(frozen=True, slots=True)
class _ProfileFieldSpec:
    """Canonical type, enum options, and default for one shared-profile field."""

    type_label: str
    default: object = None
    enum: tuple[object, ...] | None = None


@dataclass(frozen=True, slots=True)
class _LiveProfileEntry:
    """Canonical immutable profile definition derived from canonical BaseModel mixins."""

    profile_name: str
    field_specs: Mapping[str, _ProfileFieldSpec]
    canonical_line: str
    rank: tuple[int, int, int, int, int]


def _build_profile_entry_from_model(
    profile_name: str,
    cls: type[BaseModel],
) -> _LiveProfileEntry:
    raw_pfields = cls.__dict__.get("profile_fields")
    p_fields: tuple[str, ...] = (
        tuple(raw_pfields)
        if isinstance(raw_pfields, tuple) and raw_pfields
        else tuple(cls.model_fields.keys())
    )
    valid_fields = tuple(f for f in p_fields if f in cls.model_fields)
    field_specs = {
        fname: _profile_field_spec_from_field(cls.model_fields[fname])
        for fname in valid_fields
    }
    canonical_line = ", ".join(
        _canonical_profile_field_sig(fname, fspec)
        for fname, fspec in field_specs.items()
    )
    return _LiveProfileEntry(
        profile_name=profile_name,
        field_specs=field_specs,
        canonical_line=canonical_line,
        rank=_profile_rank(cls, valid_fields, field_specs),
    )


_PROFILE_REGISTRY_LOCK = Lock()
_CANONICAL_PROFILE_REGISTRY: Mapping[str, _LiveProfileEntry] | None = None


def _build_profile_registry_from_models(
    models: Iterable[type[BaseModel]],
) -> dict[str, _LiveProfileEntry]:
    """Build a canonical profile registry deterministically from owner BaseModel classes."""
    registry: dict[str, _LiveProfileEntry] = {}
    for cls in models:
        profile_name = cls.__dict__.get("input_profile")
        if not isinstance(profile_name, str) or not profile_name:
            continue
        candidate = _build_profile_entry_from_model(profile_name, cls)
        existing = registry.get(profile_name)
        if existing is None or candidate.rank > existing.rank:
            registry[profile_name] = candidate

    birth_entry = registry.get("birth_clock")
    if birth_entry is not None:
        pair_specs = {
            suffix: birth_entry.field_specs[suffix]
            for suffix in _PAIR_CORE_SUFFIXES
            if suffix in birth_entry.field_specs
        }
        registry["pair_birth_clock"] = _LiveProfileEntry(
            profile_name="pair_birth_clock",
            field_specs=pair_specs,
            canonical_line="person1_/person2_ (or inner_/outer_) + "
            + ", ".join(
                _canonical_profile_field_sig(fname, fspec)
                for fname, fspec in pair_specs.items()
            ),
            rank=(len(pair_specs), 0, 0, 0, 1),
        )
    return registry


def _active_profile_registry() -> Mapping[str, _LiveProfileEntry]:
    global _CANONICAL_PROFILE_REGISTRY
    with _PROFILE_REGISTRY_LOCK:
        if _CANONICAL_PROFILE_REGISTRY is not None:
            return _CANONICAL_PROFILE_REGISTRY
    loader = registered_canonical_profile_loader()
    if loader is None:
        return {}
    built = _build_profile_registry_from_models(loader())
    with _PROFILE_REGISTRY_LOCK:
        if _CANONICAL_PROFILE_REGISTRY is None:
            _CANONICAL_PROFILE_REGISTRY = built
        return _CANONICAL_PROFILE_REGISTRY


def describe_shared_profiles(profile_names: Iterable[str]) -> dict[str, str]:
    """Map referenced brief input_profile tokens to comma-separated parameter lists."""
    registry = _active_profile_registry()
    requested = set(profile_names)
    ordered = [name for name in _PROFILE_ORDER if name in requested]
    extra = sorted(name for name in requested if name not in _PROFILE_ORDER)
    return {
        name: registry[name].canonical_line
        for name in (*ordered, *extra)
        if name in registry
    }


def _format_default_value(value: object) -> str | None:
    """Format a scalar, literal, container, or BaseModel default for compact signatures."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value if value != "" else None
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        formatted_items: list[str] = []
        for item in value:
            item_text = _format_default_value(item)
            if item_text is None:
                return None
            formatted_items.append(item_text)
        return "[" + ",".join(formatted_items) + "]"
    if isinstance(value, dict):
        if not value:
            return "{}"
        return None
    if isinstance(value, BaseModel):
        return "{}"
    return None


def _canonical_profile_field_sig(name: str, spec: _ProfileFieldSpec) -> str:
    if spec.enum is not None:
        base = f"{name}({'|'.join(str(v) for v in spec.enum)})"
    else:
        base = f"{name}:{spec.type_label}"
    default_text = _format_default_value(spec.default)
    return f"{base}={default_text}" if default_text is not None else base


def _profile_field_spec_from_field(field_info: FieldInfo) -> _ProfileFieldSpec:
    literal_args = _extract_literal_args(field_info.annotation)
    default = _extract_field_default(field_info)
    if literal_args is not None:
        return _ProfileFieldSpec("enum", default=default, enum=literal_args)
    return _ProfileFieldSpec(_brief_field_type_label(field_info), default=default)


def _profile_rank(
    cls: type[BaseModel],
    p_fields: tuple[str, ...],
    field_specs: dict[str, _ProfileFieldSpec],
) -> tuple[int, int, int, int, int]:
    required_count = sum(1 for f in p_fields if cls.model_fields[f].is_required())
    non_none_defaults = sum(
        1 for spec in field_specs.values() if spec.default is not None
    )
    total_enum_items = sum(
        len(spec.enum) for spec in field_specs.values() if spec.enum is not None
    )
    is_public = 0 if cls.__name__.startswith("_") else 1
    return (
        len(p_fields),
        -required_count,
        -non_none_defaults,
        total_enum_items,
        is_public,
    )


def resolve_spec(specs: list[ToolSpec], name: str) -> ToolSpec | None:
    return next((spec for spec in specs if spec.name == name), None)


def _surfaces(spec: ToolSpec) -> dict[str, bool | str | None]:
    return {
        "cli": True,
        "rest": spec.rest_path,
        "mcp": True,
    }


def describe_spec(
    spec: ToolSpec,
    *,
    include_output_schema: bool = False,
) -> ServiceResult:
    """Describe one tool's full schemas, capabilities, and available transports."""
    example = example_input(spec)
    views = evidence_views(spec)
    root_fields = list(spec.output_model.model_fields) if spec.output_model else []
    record: ServiceResult = {
        **({"example_input": example} if example is not None else {}),
        **({"evidence_views": views} if views is not None else {}),
        "tool": spec.name,
        "summary": spec.summary,
        "operation_label_zh": spec.operation_label_zh,
        "family": spec.family,
        "tradition": spec.tradition,
        "epistemic_class": spec.epistemic_class,
        "intent": list(spec.intent),
        "input_modes": list(spec.input_modes),
        "full_result_required_fields": list(spec.required_output_fields),
        "surfaces": _surfaces(spec),
        "input_schema": model_schema(spec.request_model),
        "output_fields": root_fields,
    }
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
        "tradition": spec.tradition,
        "epistemic_class": spec.epistemic_class,
        "intent": list(spec.intent),
        "input_modes": list(spec.input_modes),
        "label": spec.operation_label_zh,
        "summary": spec.summary,
        "surfaces": _surfaces(spec),
    }


def _collect_bounds_from_metadata(
    items: Iterable[object],
) -> tuple[
    int | float | None,
    int | float | None,
    int | float | None,
    int | float | None,
]:
    ge: int | float | None = None
    le: int | float | None = None
    gt: int | float | None = None
    lt: int | float | None = None
    for meta in items:
        candidates = getattr(meta, "metadata", None)
        sub_items = (
            candidates
            if isinstance(candidates, Iterable)
            and not isinstance(candidates, (str, bytes))
            else (meta,)
        )
        for item in sub_items:
            for attr, slot in (("ge", "ge"), ("le", "le"), ("gt", "gt"), ("lt", "lt")):
                val = getattr(item, attr, None)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    if slot == "ge":
                        ge = val
                    elif slot == "le":
                        le = val
                    elif slot == "gt":
                        gt = val
                    else:
                        lt = val
    return ge, le, gt, lt


def _extract_numeric_bounds(
    annotation: object,
    field_metadata: Iterable[object] = (),
) -> tuple[
    int | float | None,
    int | float | None,
    int | float | None,
    int | float | None,
]:
    """Extract numeric bounds from Annotated metadata and FieldInfo.metadata."""
    ge: int | float | None = None
    le: int | float | None = None
    gt: int | float | None = None
    lt: int | float | None = None
    current = annotation
    while get_origin(current) is Annotated:
        args = get_args(current)
        a_ge, a_le, a_gt, a_lt = _collect_bounds_from_metadata(args[1:])
        if a_ge is not None:
            ge = a_ge
        if a_le is not None:
            le = a_le
        if a_gt is not None:
            gt = a_gt
        if a_lt is not None:
            lt = a_lt
        current = args[0]
    f_ge, f_le, f_gt, f_lt = _collect_bounds_from_metadata(field_metadata)
    return (
        f_ge if f_ge is not None else ge,
        f_le if f_le is not None else le,
        f_gt if f_gt is not None else gt,
        f_lt if f_lt is not None else lt,
    )


def _apply_bounds_suffix(
    label: str,
    ge: int | float | None,
    le: int | float | None,
    gt: int | float | None = None,
    lt: int | float | None = None,
) -> str:
    if "(" in label:
        return label
    if ge is not None and le is not None:
        return f"{label}({ge}..{le})"
    parts: list[str] = []
    if ge is not None:
        parts.append(f">={ge}")
    elif gt is not None:
        parts.append(f">{gt}")
    if le is not None:
        parts.append(f"<={le}")
    elif lt is not None:
        parts.append(f"<{lt}")
    return f"{label}({','.join(parts)})" if parts else label


def _brief_type_label(
    annotation: object,
    *,
    preserve_null: bool = False,
    field_metadata: Iterable[object] = (),
) -> str:
    ge, le, gt, lt = _extract_numeric_bounds(annotation, field_metadata)
    unwrapped = unwrap_annotated(annotation)
    if get_origin(unwrapped) in UNION_ORIGINS:
        args = get_args(unwrapped)
        has_none = type(None) in args
        non_none = [a for a in args if a is not type(None)]
        if len(non_none) == 1:
            base_label = _apply_bounds_suffix(
                _brief_type_label(non_none[0], preserve_null=False),
                ge,
                le,
                gt,
                lt,
            )
            return f"{base_label}|null" if (preserve_null and has_none) else base_label
        labels = list(
            dict.fromkeys(_brief_type_label(a, preserve_null=False) for a in non_none)
        )
        if len(labels) <= 3 or all(
            isinstance(unwrap_annotated(a), type)
            and issubclass(unwrap_annotated(a), BaseModel)  # type: ignore[arg-type]
            for a in non_none
        ):
            joined = "|".join(labels)
            return f"{joined}|null" if (preserve_null and has_none) else joined
        return "union|null" if (preserve_null and has_none) else "union"
    origin = get_origin(unwrapped)
    if origin is Literal:
        args = get_args(unwrapped)
        joined = "|".join(str(a) for a in args)
        return f"enum({joined})" if len(joined) <= 20 else "enum"
    if origin is list:
        args = get_args(unwrapped)
        if args:
            elem_unwrapped = unwrap_annotated(args[0])
            elem_has_none = get_origin(elem_unwrapped) in UNION_ORIGINS and type(
                None
            ) in get_args(elem_unwrapped)
            inner_base = unwrap_optional(args[0])
            if isinstance(inner_base, type) and issubclass(inner_base, BaseModel):
                suffix = "|null" if elem_has_none else ""
                return f"list[{inner_base.__name__}{suffix}]"
            inner = _brief_type_label(args[0], preserve_null=True)
            return f"list[{inner}]"
        return "list"
    if origin is dict:
        args = get_args(unwrapped)
        if len(args) == 2:
            key_label = _brief_type_label(args[0], preserve_null=True)
            val_label = _brief_type_label(args[1], preserve_null=True)
            return f"dict[{key_label},{val_label}]"
        return "dict"
    if unwrapped is object:
        return "json"
    if isinstance(unwrapped, type):
        return _apply_bounds_suffix(unwrapped.__name__, ge, le, gt, lt)
    return "json"


def _brief_field_type_label(field_info: FieldInfo) -> str:
    return _brief_type_label(
        field_info.annotation,
        field_metadata=field_info.metadata,
    )


def _extract_literal_args(annotation: object) -> tuple[object, ...] | None:
    base = unwrap_optional(annotation)
    if get_origin(base) is Literal:
        return get_args(base)
    unwrapped = unwrap_annotated(annotation)
    if get_origin(unwrapped) in UNION_ORIGINS:
        non_none = [a for a in get_args(unwrapped) if a is not type(None)]
        if non_none and all(
            get_origin(unwrap_annotated(a)) is Literal for a in non_none
        ):
            merged: list[object] = []
            for member in non_none:
                merged.extend(get_args(unwrap_annotated(member)))
            return tuple(merged)
    return None


def _extract_field_default(field_info: FieldInfo) -> object:
    if field_info.is_required():
        return None
    val = field_info.get_default(call_default_factory=True)
    return None if val is PydanticUndefined else val


def _field_signature(
    name: str,
    field_info: FieldInfo,
    *,
    is_required: bool | None = None,
) -> str:
    annotation = field_info.annotation
    literal_args = _extract_literal_args(annotation)
    if literal_args is not None:
        if len(literal_args) <= _INLINE_ENUM_MAX_ITEMS:
            enum_text = "|".join(str(a) for a in literal_args)
            sig = f"{name}({enum_text})"
        else:
            sig = f"{name}:enum({len(literal_args)})"
    else:
        base = unwrap_optional(annotation)
        if get_origin(base) is list:
            args = get_args(base)
            if args:
                inner_args = _extract_literal_args(args[0])
                if inner_args is not None:
                    if len(inner_args) <= _INLINE_ENUM_MAX_ITEMS:
                        enum_text = "|".join(str(a) for a in inner_args)
                        sig = f"{name}:list({enum_text})"
                    else:
                        sig = f"{name}:list[enum({len(inner_args)})]"
                else:
                    sig = f"{name}:{_brief_field_type_label(field_info)}"
            else:
                sig = f"{name}:{_brief_field_type_label(field_info)}"
        else:
            sig = f"{name}:{_brief_field_type_label(field_info)}"

    req = field_info.is_required() if is_required is None else is_required
    if not req:
        default_text = _format_default_value(_extract_field_default(field_info))
        if default_text is not None:
            sig = f"{sig}={default_text}"
    return sig


def _field_matches_profile_spec(
    field_info: FieldInfo, profile_spec: _ProfileFieldSpec
) -> bool:
    if field_info.is_required():
        return False
    literal_args = _extract_literal_args(field_info.annotation)
    if profile_spec.enum is not None:
        if literal_args != profile_spec.enum:
            return False
    else:
        if literal_args is not None:
            return False
        if _brief_field_type_label(field_info) != profile_spec.type_label:
            return False
    actual_default = _extract_field_default(field_info)
    return actual_default == profile_spec.default and type(actual_default) is type(
        profile_spec.default
    )


def _extract_model_types(annotation: object) -> list[type[BaseModel]]:
    """Collect nested Pydantic BaseModel classes referenced directly, in lists/dicts, or in unions."""
    unwrapped = unwrap_annotated(annotation)
    origin = get_origin(unwrapped)
    if origin in UNION_ORIGINS:
        found: list[type[BaseModel]] = []
        for member in get_args(unwrapped):
            if member is not type(None):
                for model in _extract_model_types(member):
                    if model not in found:
                        found.append(model)
        return found
    if origin is list:
        args = get_args(unwrapped)
        return _extract_model_types(args[0]) if args else []
    if origin is dict:
        args = get_args(unwrapped)
        return _extract_model_types(args[1]) if len(args) == 2 else []
    if isinstance(unwrapped, type) and issubclass(unwrapped, BaseModel):
        return [unwrapped]
    return []


def _collect_input_models(fields: Iterable[FieldInfo]) -> dict[str, str]:
    """Recursively expand nested BaseModel input schemas with cycle protection."""
    collected: dict[str, str] = {}
    seen_models: set[type[BaseModel]] = set()

    def _visit(model: type[BaseModel]) -> None:
        if model in seen_models:
            return
        seen_models.add(model)
        parts: list[str] = []
        nested: list[type[BaseModel]] = []
        for fname, fi in model.model_fields.items():
            req = fi.is_required()
            sig_name = f"{fname}*" if req else fname
            parts.append(_field_signature(sig_name, fi, is_required=req))
            nested.extend(_extract_model_types(fi.annotation))
        collected[model.__name__] = "{" + ", ".join(parts) + "}"
        for sub_model in nested:
            _visit(sub_model)

    for fi in fields:
        for model in _extract_model_types(fi.annotation):
            _visit(model)
    return collected


def _resolve_input_profiles(spec: ToolSpec) -> tuple[list[str], set[str]]:
    """Derive active shared input profiles and matching covered fields from immutable canonical profiles."""
    registry = _active_profile_registry()
    request_model = spec.request_model
    model_fields = request_model.model_fields

    matched_profiles: set[str] = set()
    covered_fields: set[str] = set()

    def _apply_profile(
        profile_name: str, candidate_names: Iterable[str] | None = None
    ) -> None:
        entry = registry.get(profile_name)
        if entry is None:
            return
        canon_map = entry.field_specs
        candidate_set = (
            set(candidate_names) if candidate_names is not None else set(model_fields)
        )
        if not all(
            fname in model_fields and fname in candidate_set for fname in canon_map
        ):
            return
        any_covered = False
        any_required = False
        for fname, fspec in canon_map.items():
            fi = model_fields[fname]
            if fi.is_required():
                any_required = True
            elif _field_matches_profile_spec(fi, fspec):
                covered_fields.add(fname)
                any_covered = True
        if any_covered or any_required:
            matched_profiles.add(profile_name)

    for cls in reversed(request_model.__mro__):
        profile_name = cls.__dict__.get("input_profile")
        if (
            isinstance(profile_name, str)
            and profile_name in registry
            and issubclass(cls, BaseModel)
        ):
            _apply_profile(profile_name, cls.model_fields.keys())

    accounted_fields: set[str] = {
        fname
        for profile_name in matched_profiles
        if (entry := registry.get(profile_name)) is not None
        for fname in entry.field_specs
    }

    def _flat_profile_sort_key(
        item: tuple[str, _LiveProfileEntry],
    ) -> tuple[int, int, str]:
        name, entry = item
        exact_matches = sum(
            1
            for fname, fspec in entry.field_specs.items()
            if fname in model_fields
            and (
                model_fields[fname].is_required()
                or _field_matches_profile_spec(model_fields[fname], fspec)
            )
        )
        return (-exact_matches, -len(entry.field_specs), name)

    for profile_name, entry in sorted(
        registry.items(),
        key=_flat_profile_sort_key,
    ):
        if profile_name in matched_profiles or profile_name == "pair_birth_clock":
            continue
        if set(entry.field_specs) <= accounted_fields:
            continue
        if all(fname in model_fields for fname in entry.field_specs):
            before = len(matched_profiles)
            _apply_profile(profile_name)
            if len(matched_profiles) > before:
                accounted_fields.update(entry.field_specs)

    subsumed: set[str] = set()
    for p_sub in matched_profiles:
        entry_sub = registry.get(p_sub)
        if entry_sub is None:
            continue
        sub_keys = set(entry_sub.field_specs)
        for p_sup in matched_profiles:
            if p_sub == p_sup:
                continue
            entry_sup = registry.get(p_sup)
            if entry_sup is not None and sub_keys < set(entry_sup.field_specs):
                subsumed.add(p_sub)
                break
    matched_profiles -= subsumed

    if (
        spec.batch_policy.subject_mode == "pair"
        and spec.batch_policy.pair_prefixes
        and "pair_birth_clock" in registry
    ):
        prefixes = spec.batch_policy.pair_prefixes
        pair_entry = registry["pair_birth_clock"]
        pair_specs = pair_entry.field_specs
        if all(
            f"{p}{suffix}" in model_fields for p in prefixes for suffix in pair_specs
        ):
            pair_covered = False
            pair_required = False
            for p in prefixes:
                for suffix, fspec in pair_specs.items():
                    fname = f"{p}{suffix}"
                    fi = model_fields[fname]
                    if fi.is_required():
                        pair_required = True
                    elif _field_matches_profile_spec(fi, fspec):
                        covered_fields.add(fname)
                        pair_covered = True
            if pair_covered or pair_required:
                matched_profiles.add("pair_birth_clock")

    ordered_profiles = [p for p in _PROFILE_ORDER if p in matched_profiles] + sorted(
        p for p in matched_profiles if p not in _PROFILE_ORDER
    )
    return ordered_profiles, covered_fields


def _leaf_first_field_names(request_model: type[BaseModel]) -> list[str]:
    """Return model field names ordered from most-specific subclass to base mixins."""
    ordered: list[str] = []
    seen: set[str] = set()
    valid = request_model.model_fields
    for cls in request_model.__mro__:
        for fname in getattr(cls, "__annotations__", ()):
            if fname in valid and fname not in seen:
                seen.add(fname)
                ordered.append(fname)
    for fname in valid:
        if fname not in seen:
            seen.add(fname)
            ordered.append(fname)
    return ordered


def _collect_input_constraints(request_model: type[BaseModel]) -> list[str]:
    """Collect deduplicated formal cross-field constraints across the request MRO."""
    constraints: list[str] = []
    for cls in reversed(request_model.__mro__):
        raw = getattr(cls, "input_constraints", None)
        if not isinstance(raw, tuple):
            continue
        for item in raw:
            if isinstance(item, str) and item and item not in constraints:
                constraints.append(item)
    return constraints


def _compact_input_for_model(
    request_model: type[BaseModel],
    *,
    profiles: list[str] | None = None,
    profiled_fields: set[str] | None = None,
) -> tuple[dict[str, object], dict[str, str]]:
    """Emit required fields, optional shared input_profiles, window badge, constraints, optionals, and input_models."""
    excluded = profiled_fields or set()
    fields = request_model.model_fields
    shorthand_requirements = getattr(
        request_model, "birth_shorthand_requirements", None
    )
    alternatives: dict[str, tuple[str, ...]] = (
        shorthand_requirements() if callable(shorthand_requirements) else {}
    )
    replaceable_fields = {
        name for components in alternatives.values() for name in components
    }
    required_fields = [
        (name, field_info)
        for name, field_info in fields.items()
        if field_info.is_required() and name not in replaceable_fields
    ]
    optional_fields = [
        (name, fields[name])
        for name in _leaf_first_field_names(request_model)
        if (not fields[name].is_required() or name in replaceable_fields)
        and name not in excluded
    ]
    required = [
        _field_signature(name, field_info, is_required=True)
        for name, field_info in required_fields
    ]
    optional = [
        _field_signature(name, field_info, is_required=False)
        for name, field_info in optional_fields
    ]

    signature: dict[str, object] = {
        "required": ", ".join(required) if required else "none",
    }
    if profiles:
        signature["input_profiles"] = profiles

    window_policy = getattr(request_model, "window_policy", None)
    compact_badge = getattr(window_policy, "compact_badge", None)
    if callable(compact_badge):
        badge = compact_badge()
        if isinstance(badge, str) and badge:
            signature["window"] = badge

    constraints = _collect_input_constraints(request_model)
    constraints.extend(
        f"provide {shorthand} or {' + '.join(components)}"
        for shorthand, components in alternatives.items()
    )
    if constraints:
        signature["constraints"] = constraints

    if optional:
        signature["optional"] = ", ".join(optional)

    input_models = _collect_input_models(
        [fi for _, fi in required_fields] + [fi for _, fi in optional_fields]
    )
    return signature, input_models


def _compact_input_signature(
    spec: ToolSpec,
) -> tuple[dict[str, object], dict[str, str]]:
    """Emit required fields, MRO-derived shared input_profiles, window badge, constraints, tool-own optionals, and input_models."""
    profiles, profiled_fields = _resolve_input_profiles(spec)
    return _compact_input_for_model(
        spec.request_model, profiles=profiles, profiled_fields=profiled_fields
    )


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


def _child_omit_tree(
    omit_tree: dict[str, object] | None, key: str
) -> dict[str, object] | None:
    if not isinstance(omit_tree, dict):
        return None
    child = omit_tree.get(key)
    return child if isinstance(child, dict) else None


def _merge_omit_trees(
    primary: dict[str, object] | None,
    wildcard: dict[str, object] | None,
) -> dict[str, object] | None:
    if not isinstance(primary, dict):
        return wildcard
    if not isinstance(wildcard, dict):
        return primary
    merged: dict[str, object] = dict(primary)
    for key, val in wildcard.items():
        if key not in merged:
            merged[key] = val
        elif isinstance(merged[key], dict) and isinstance(val, dict):
            sub_primary = merged[key]
            assert isinstance(sub_primary, dict)
            if sub_primary and val:
                merged[key] = _merge_omit_trees(sub_primary, val)
            else:
                merged[key] = {}
    return merged


def _visible_model_fields(
    model: type[BaseModel],
    omit_tree: dict[str, object] | None,
) -> list[tuple[str, object]]:
    visible: list[tuple[str, object]] = []
    for fname, field_info in model.model_fields.items():
        if fname == "run_metadata":
            continue
        if is_audit_schema_field(fname, field_info, depth=1):
            continue
        if omit_tree and fname in omit_tree and not omit_tree[fname]:
            continue
        visible.append((fname, field_info.annotation))
    return visible


def _model_body_skeleton(
    model: type[BaseModel],
    omit_tree: dict[str, object] | None,
    seen: frozenset[type[BaseModel]],
    *,
    depth: int = 0,
    max_depth: int = 2,
) -> str:
    """Recursively expand core visible fields of a BaseModel with cycle and depth bounds."""
    if model in seen:
        return model.__name__
    next_seen = seen | {model}
    vis = _visible_model_fields(model, omit_tree)
    if not vis:
        return "{}"
    if depth >= max_depth or len(vis) >= 15:
        return "{" + ", ".join(cfn for cfn, _ in vis) + "}"
    star_omit = _child_omit_tree(omit_tree, "*")
    parts = [
        _nested_child_skeleton(
            cfn,
            cann,
            _merge_omit_trees(_child_omit_tree(omit_tree, cfn), star_omit),
            next_seen,
            depth=depth + 1,
            max_depth=max_depth,
        )
        for cfn, cann in vis
    ]
    return "{" + ", ".join(parts) + "}"


def _nested_child_skeleton(
    fname: str,
    annotation: object,
    sub_omit: dict[str, object] | None,
    seen: frozenset[type[BaseModel]],
    *,
    depth: int = 1,
    max_depth: int = 2,
) -> str:
    unwrapped = unwrap_optional(annotation)
    origin = get_origin(unwrapped)
    if origin in UNION_ORIGINS:
        non_none = [a for a in get_args(unwrapped) if a is not type(None)]
        model_branches: list[str] = []
        for branch in non_none:
            base = unwrap_annotated(branch)
            if isinstance(base, type) and issubclass(base, BaseModel):
                if not is_audit_model(base):
                    model_branches.append(
                        _model_body_skeleton(
                            base, sub_omit, seen, depth=depth, max_depth=max_depth
                        )
                    )
        if model_branches:
            deduped = list(dict.fromkeys(model_branches))
            if len(deduped) == 1:
                return f"{fname}: {deduped[0]}"
            if len(deduped) <= 3:
                return f"{fname}: {'|'.join(deduped)}"
        return fname
    if origin is list:
        args = get_args(unwrapped)
        inner = unwrap_optional(args[0]) if args else None
        if isinstance(inner, type) and issubclass(inner, BaseModel):
            star_omit = _child_omit_tree(sub_omit, "*")
            return (
                f"{fname}: ["
                f"{_model_body_skeleton(inner, star_omit, seen, depth=depth, max_depth=max_depth)}]"
            )
    if origin is dict:
        args = get_args(unwrapped)
        val = unwrap_optional(args[1]) if len(args) == 2 else None
        if isinstance(val, type) and issubclass(val, BaseModel):
            star_omit = _child_omit_tree(sub_omit, "*")
            return (
                f"{fname}: dict[str, "
                f"{_model_body_skeleton(val, star_omit, seen, depth=depth, max_depth=max_depth)}]"
            )
    if isinstance(unwrapped, type) and issubclass(unwrapped, BaseModel):
        return (
            f"{fname}: "
            f"{_model_body_skeleton(unwrapped, sub_omit, seen, depth=depth, max_depth=max_depth)}"
        )
    return fname


def _root_type_skeleton(
    fname: str,
    annotation: object,
    sub_omit: dict[str, object] | None,
    *,
    shallow: bool = False,
    seen: frozenset[type[BaseModel]] = frozenset(),
) -> str | None:
    """Derive a typed structural skeleton from one output_model field annotation.

    Returns None when a BaseModel field has zero non-omitted core children (fully omitted by default).
    """
    unwrapped = unwrap_annotated(annotation)
    if get_origin(unwrapped) in UNION_ORIGINS:
        non_none = [a for a in get_args(unwrapped) if a is not type(None)]
        if len(non_none) == 1:
            return _root_type_skeleton(
                fname, non_none[0], sub_omit, shallow=shallow, seen=seen
            )
        labels = list(
            dict.fromkeys(
                lbl
                for a in non_none
                if (
                    lbl := _root_type_skeleton(
                        fname, a, sub_omit, shallow=shallow, seen=seen
                    )
                )
                is not None
            )
        )
        if not labels:
            return "union"
        return "|".join(labels) if len(labels) <= 3 else "union"

    origin = get_origin(unwrapped)
    if origin is Literal:
        args = get_args(unwrapped)
        joined = "|".join(str(a) for a in args)
        return f"enum({joined})" if len(joined) <= 48 else "enum"
    if origin is list:
        args = get_args(unwrapped)
        if args:
            inner = unwrap_optional(args[0])
            if isinstance(inner, type) and issubclass(inner, BaseModel):
                if shallow:
                    return "list[dict]"
                star_omit = _child_omit_tree(sub_omit, "*")
                return "[" + _model_body_skeleton(inner, star_omit, seen) + "]"
            if get_origin(inner) in UNION_ORIGINS:
                model_branches = [
                    unwrap_annotated(a)
                    for a in get_args(inner)
                    if isinstance(unwrap_annotated(a), type)
                    and issubclass(unwrap_annotated(a), BaseModel)  # type: ignore[arg-type]
                    and not is_audit_model(unwrap_annotated(a))  # type: ignore[arg-type]
                ]
                if model_branches:
                    if shallow:
                        return "list[dict]"
                    star_omit = _child_omit_tree(sub_omit, "*")
                    rendered = list(
                        dict.fromkeys(
                            _model_body_skeleton(branch, star_omit, seen)  # type: ignore[arg-type]
                            for branch in model_branches
                        )
                    )
                    if len(rendered) <= 3:
                        return "[" + "|".join(rendered) + "]"
            inner_lbl = _brief_type_label(args[0])
            if len(inner_lbl) <= 12:
                return f"list[{inner_lbl}]"
        return "list"
    if origin is dict:
        args = get_args(unwrapped)
        if len(args) == 2:
            val = unwrap_optional(args[1])
            if isinstance(val, type) and issubclass(val, BaseModel):
                if shallow:
                    return "dict[str, dict]"
                star_omit = _child_omit_tree(sub_omit, "*")
                return "dict[str, " + _model_body_skeleton(val, star_omit, seen) + "]"
        return "dict"
    if isinstance(unwrapped, type):
        if issubclass(unwrapped, BaseModel):
            vis = _visible_model_fields(unwrapped, sub_omit)
            if not vis:
                return None if (sub_omit or unwrapped.model_fields) else "{}"
            if shallow or fname in _SHARED_META_OUTPUT_FIELDS:
                return "{" + ", ".join(cfn for cfn, _ in vis) + "}"
            return _model_body_skeleton(unwrapped, sub_omit, seen)
        return unwrapped.__name__
    return "json"


def _compact_output_shape_for_model(
    output_model: type[BaseModel] | None,
    *,
    default_omit: tuple[str, ...] = (),
) -> dict[str, str]:
    omit_tree = _build_omit_tree(default_omit)
    star_root = _child_omit_tree(omit_tree, "*")
    shape: dict[str, str] = {}
    if output_model is not None:
        for fname, field_info in output_model.model_fields.items():
            if fname == "run_metadata":
                continue
            if is_audit_schema_field(fname, field_info, depth=0):
                continue
            if fname in omit_tree and not omit_tree[fname]:
                skeleton = _root_type_skeleton(
                    fname, field_info.annotation, None, shallow=True
                )
                shape[f"{fname}*"] = skeleton or "omit"
                continue
            sub_omit = _merge_omit_trees(_child_omit_tree(omit_tree, fname), star_root)
            skeleton = _root_type_skeleton(fname, field_info.annotation, sub_omit)
            if skeleton is None:
                if sub_omit is not None:
                    full_skeleton = _root_type_skeleton(
                        fname, field_info.annotation, None, shallow=True
                    )
                    shape[f"{fname}*"] = full_skeleton or "omit"
            else:
                shape[fname] = skeleton
    else:
        for fname in omit_tree:
            if fname in omit_tree and not omit_tree[fname]:
                shape[f"{fname}*"] = "omit"
            else:
                shape[fname] = "any"
    return shape


def _compact_output_shape(spec: ToolSpec) -> dict[str, str]:
    return _compact_output_shape_for_model(
        spec.output_model, default_omit=spec.default_omit
    )


def describe_models_brief(
    request_model: type[BaseModel],
    output_model: type[BaseModel],
) -> tuple[dict[str, object], dict[str, str], dict[str, str]]:
    """Derive compact brief input signature, nested input_models, and output_shape from Pydantic models."""
    input_sig, input_models = _compact_input_for_model(request_model)
    output_shape = _compact_output_shape_for_model(output_model)
    return input_sig, input_models, output_shape


def _compact_evidence_views(spec: ToolSpec) -> dict[str, str]:
    """List ALL declared omit_views plus the universal audit view concisely."""
    views = {
        name: (
            f"{view.purpose.strip().rstrip('。')} [paths: {', '.join(view.paths)}]"
            if view.paths
            else view.purpose.strip().rstrip("。")
        )
        for name, view in spec.omit_views.items()
    }
    if AUDIT_VIEW_NAME not in views:
        views[AUDIT_VIEW_NAME] = "溯源与回执 [view: audit]"
    return views


_BRIEF_SPEC_CACHE_LOCK = Lock()
_BRIEF_SPEC_CACHE: dict[tuple[int, str], ServiceResult] = {}


def _batch_binding_label(spec: ToolSpec) -> str:
    policy = spec.batch_policy
    if policy.subject_mode == "none":
        return "none"
    if policy.subject_mode == "pair":
        return "subjects(2)"
    if policy.subject_mode == "date_clock":
        return "subject(date_clock)"
    if policy.subject_mode == "subject_list":
        return "subject|subjects(1+)"
    if policy.subject_mode == "psychometrics":
        return (
            f"subject(psychometrics:{policy.psychometric_scale})"
            if policy.psychometric_scale
            else "subject(psychometrics)"
        )
    if policy.partner_field is not None or policy.optional_pair_prefix is not None:
        return "subject|subjects(1-2)"
    return "subject"


def _clone_json(value: object) -> object:
    if type(value) is dict:
        return {k: _clone_json(v) for k, v in value.items()}
    if type(value) is list:
        return [_clone_json(v) for v in value]
    return value


@lru_cache(maxsize=1)
def _precomputed_brief_catalog() -> dict[str, ServiceResult]:
    resource = files("fatebridge.data").joinpath("reference/brief_catalog.json")
    try:
        raw = resource.read_text(encoding="utf-8")
    except OSError:
        return {}
    loaded = json.loads(raw)
    if not isinstance(loaded, dict):
        return {}
    return cast(dict[str, ServiceResult], loaded)


_BUILTIN_BRIEF_SPECS: dict[tuple[int, str], ToolSpec] = {}


def register_builtin_brief_spec(spec: ToolSpec) -> ToolSpec:
    """Register an unmodified built-in catalog ToolSpec for precomputed brief lookup."""
    with _BRIEF_SPEC_CACHE_LOCK:
        _BUILTIN_BRIEF_SPECS[(id(spec), spec.name)] = spec
    return spec


def _compute_brief_spec_live(spec: ToolSpec) -> ServiceResult:
    input_sig, input_models = _compact_input_signature(spec)
    record: ServiceResult = {
        "tool": spec.name,
        "family": spec.family,
        "tradition": spec.tradition,
        "epistemic_class": spec.epistemic_class,
        "intent": list(spec.intent),
        "input_modes": list(spec.input_modes),
        "batch_binding": _batch_binding_label(spec),
        "summary": spec.summary,
        "input": input_sig,
        **({"input_models": input_models} if input_models else {}),
        "output_shape": _compact_output_shape(spec),
    }
    if not spec.rest_path:
        record["surfaces"] = _surfaces(spec)
    if spec.next_tools:
        record["next_tools"] = list(spec.next_tools)
    compact_views = _compact_evidence_views(spec)
    if compact_views is not None:
        record["evidence_views"] = compact_views
    return record


def describe_brief_spec(spec: ToolSpec) -> ServiceResult:
    """Minimal call contract: typed inputs, input_models, output_shape, and all omit_views."""
    key = (id(spec), spec.name)
    with _BRIEF_SPEC_CACHE_LOCK:
        cached = _BRIEF_SPEC_CACHE.get(key)
        is_builtin = _BUILTIN_BRIEF_SPECS.get(key) is spec
    if cached is not None:
        return cast(ServiceResult, _clone_json(cached))
    if is_builtin:
        precomputed = _precomputed_brief_catalog().get(spec.name)
        if precomputed is not None:
            with _BRIEF_SPEC_CACHE_LOCK:
                _BRIEF_SPEC_CACHE[key] = precomputed
            return cast(ServiceResult, _clone_json(precomputed))
    record = _compute_brief_spec_live(spec)
    with _BRIEF_SPEC_CACHE_LOCK:
        _BRIEF_SPEC_CACHE[key] = record
    return cast(ServiceResult, _clone_json(record))
