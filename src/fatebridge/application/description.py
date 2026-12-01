"""Schema and compact capability descriptions derived from ToolSpec."""

from __future__ import annotations

from collections.abc import Iterable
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
    ServiceResult,
    ToolSpec,
)
from fatebridge.core.public_output import (
    AUDIT_VIEW_NAME,
    is_audit_schema_field,
)
from fatebridge.core.schema_cache import model_schema

UNION_ORIGINS = (UnionType, get_origin(Annotated[int, "u"] | None))

_SHARED_META_OUTPUT_FIELDS = frozenset(
    {"person_info", "analysis_context", "calendar_context", "chart_profile"}
)

_ITEM_KEY_PRIORITY = (
    "id",
    "name",
    "key",
    "code",
    "order",
    "body",
    "source",
    "target",
    "aspect",
    "kind",
    "scope",
    "palace_name",
    "start",
    "end",
    "at",
    "peak_at",
    "pillar",
    "sign",
    "degree_in_sign",
    "house",
    "retrograde",
)
_ITEM_KEY_RANK = frozenset(_ITEM_KEY_PRIORITY)

# Map canonical request mixin/base class names in a model's MRO to compact profile tokens.
# Covered field names are read directly from each live class's `model_fields` at runtime
# so `application` never imports domain request modules.
_MIXIN_PROFILE_BY_CLASS: dict[str, str] = {
    "BirthClockBase": "birth_clock",
    "AstroBirthBase": "birth_clock",
    "AstroBirthRequest": "birth_clock",
    "FateBridgeRequest": "birth_clock",
    "NumerologyBirthRequest": "birth_clock",
    "BaziClockRequest": "bazi_clock",
    "AnalysisDateFields": "analysis_clock",
    "OptionalAnalysisClockFields": "analysis_clock",
    "RequiredAnalysisClockFields": "analysis_clock",
    "TimeWindowMixin": "time_window",
    "AnalysisLocationMixin": "analysis_location",
    "WesternChartSystemFields": "chart_system",
    "_LocalChartSystemFields": "chart_system",
    "TimeInput": "location",
    "WesternEventClockFields": "location",
}

_CLOCK_COMPONENT_SUFFIXES: frozenset[str] = frozenset(
    {
        "year",
        "month",
        "day",
        "hour",
        "minute",
        "second",
        "timezone",
        "utc_offset",
        "longitude",
        "latitude",
        "place",
    }
)
_BIRTH_EXTRAS: frozenset[str] = frozenset({"name", "gender", "use_true_solar_time"})
_PAIR_EXTRAS: frozenset[str] = frozenset(
    {"name", "gender", "use_true_solar_time", "zi_hour_policy", "date", "time", "zone"}
)
_CHART_SYSTEM_ANCHORS: frozenset[str] = frozenset({"house_system", "zodiac_type"})
_PROFILE_ORDER: tuple[str, ...] = (
    "birth_clock",
    "pair_birth_clock",
    "bazi_clock",
    "analysis_clock",
    "time_window",
    "analysis_location",
    "chart_system",
    "location",
)
_SHARED_PROFILE_PARAMS: dict[str, str] = {
    "birth_clock": "birth_year, birth_month, birth_day, birth_hour, birth_minute, birth_second, birth_timezone, birth_utc_offset, birth_place, birth_longitude, birth_latitude, name, gender, use_true_solar_time",
    "pair_birth_clock": "person1_/person2_ (or inner_/outer_) + birth_year, birth_month, birth_day, birth_hour, birth_minute, birth_timezone, birth_place, birth_longitude, birth_latitude, name, gender, use_true_solar_time",
    "bazi_clock": "birth_second, birth_utc_offset, zi_hour_policy, changsheng_school, duty_profile",
    "analysis_clock": "analysis_year, analysis_month, analysis_day, analysis_hour, analysis_minute, analysis_second, analysis_timezone, analysis_utc_offset, analysis_place, analysis_longitude",
    "time_window": "window_start, window_end",
    "analysis_location": "analysis_place, analysis_longitude, analysis_latitude, analysis_timezone",
    "chart_system": "house_system, zodiac_type",
    "location": "analysis_timezone, analysis_place, analysis_longitude, analysis_latitude, analysis_clock_basis, analysis_calendar, analysis_hour_origin, ut1_source",
}
_INLINE_ENUM_MAX_ITEMS = 24


def describe_shared_profiles(profile_names: Iterable[str]) -> dict[str, str]:
    """Map referenced brief input_profile tokens to comma-separated parameter lists."""
    requested = set(profile_names)
    return {
        name: _SHARED_PROFILE_PARAMS[name]
        for name in _PROFILE_ORDER
        if name in requested and name in _SHARED_PROFILE_PARAMS
    }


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
        "tradition": spec.tradition,
        "intent": list(spec.intent),
        "tier": spec.tier,
        "input_modes": list(spec.input_modes),
        "full_result_required_fields": list(spec.required_output_fields),
        "surfaces": _surfaces(spec),
        "input_schema": model_schema(spec.request_model),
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
        "tradition": spec.tradition,
        "intent": list(spec.intent),
        "tier": spec.tier,
        "input_modes": list(spec.input_modes),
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


def _extract_literal_args(annotation: object) -> tuple[object, ...] | None:
    base = _unwrap_annotated(unwrap_optional(annotation))
    if get_origin(base) is Literal:
        return get_args(base)
    unwrapped = _unwrap_annotated(annotation)
    if get_origin(unwrapped) in UNION_ORIGINS:
        non_none = [a for a in get_args(unwrapped) if a is not type(None)]
        if non_none and all(
            get_origin(_unwrap_annotated(a)) is Literal for a in non_none
        ):
            merged: list[object] = []
            for member in non_none:
                merged.extend(get_args(_unwrap_annotated(member)))
            return tuple(merged)
    return None


def _field_signature(name: str, annotation: object) -> str:
    literal_args = _extract_literal_args(annotation)
    if literal_args is not None:
        if len(literal_args) <= _INLINE_ENUM_MAX_ITEMS:
            enum_text = "|".join(str(a) for a in literal_args)
            return f"{name}({enum_text})"
        return f"{name}:enum({len(literal_args)})"
    base = _unwrap_annotated(unwrap_optional(annotation))
    if get_origin(base) is list:
        args = get_args(base)
        if args:
            inner_args = _extract_literal_args(args[0])
            if inner_args is not None:
                if len(inner_args) <= _INLINE_ENUM_MAX_ITEMS:
                    enum_text = "|".join(str(a) for a in inner_args)
                    return f"{name}:list({enum_text})"
                return f"{name}:list[enum({len(inner_args)})]"
    return f"{name}:{_brief_type_label(annotation)}"


def _prefixed_clock_fields(model_fields: set[str], prefix: str) -> set[str]:
    return {
        fname
        for fname in model_fields
        if fname.startswith(prefix)
        and fname[len(prefix) :] in _CLOCK_COMPONENT_SUFFIXES
    }


def _resolve_input_profiles(spec: ToolSpec) -> tuple[list[str], set[str]]:
    """Derive active shared input profiles and covered fields from request MRO & batch_policy."""
    request_model = spec.request_model
    model_fields = set(request_model.model_fields)

    matched_profiles: set[str] = set()
    covered_fields: set[str] = set()

    for cls in reversed(request_model.__mro__):
        profile_name = _MIXIN_PROFILE_BY_CLASS.get(cls.__name__)
        if profile_name and issubclass(cls, BaseModel):
            matched_profiles.add(profile_name)
            covered_fields.update(set(cls.model_fields) & model_fields)

    # Flat models that declare canonical clock/system fields directly on the leaf class
    if {"birth_year", "birth_month", "birth_day"} <= model_fields:
        matched_profiles.add("birth_clock")
        covered_fields.update(_prefixed_clock_fields(model_fields, "birth_"))
        covered_fields.update(_BIRTH_EXTRAS & model_fields)

    if {"analysis_year", "analysis_month", "analysis_day"} <= model_fields:
        matched_profiles.add("analysis_clock")
        covered_fields.update(_prefixed_clock_fields(model_fields, "analysis_"))

    if _CHART_SYSTEM_ANCHORS <= model_fields:
        matched_profiles.add("chart_system")
        covered_fields.update(_CHART_SYSTEM_ANCHORS)

    if spec.batch_policy.subject_mode == "pair" and spec.batch_policy.pair_prefixes:
        matched_profiles.add("pair_birth_clock")
        for prefix in spec.batch_policy.pair_prefixes:
            covered_fields.update(
                _prefixed_clock_fields(model_fields, prefix + "birth_")
            )
            for fname in model_fields:
                if fname.startswith(prefix) and fname[len(prefix) :] in _PAIR_EXTRAS:
                    covered_fields.add(fname)

    ordered_profiles = [p for p in _PROFILE_ORDER if p in matched_profiles]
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


def _compact_input_signature(spec: ToolSpec) -> dict[str, object]:
    """Emit required fields, MRO-derived shared input_profiles, window badge, and ALL tool-own optionals."""
    request_model = spec.request_model
    profiles, profiled_fields = _resolve_input_profiles(spec)

    required = [
        _field_signature(name, field_info.annotation)
        for name, field_info in request_model.model_fields.items()
        if field_info.is_required()
    ]
    optional = [
        _field_signature(name, request_model.model_fields[name].annotation)
        for name in _leaf_first_field_names(request_model)
        if not request_model.model_fields[name].is_required()
        and name not in profiled_fields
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

    if optional:
        signature["optional"] = ", ".join(optional)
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


def _select_item_keys(
    names: list[str], *, max_keys: int, prioritize_ids: bool
) -> list[str]:
    if len(names) <= max_keys:
        return names
    selected = list(names[:max_keys])
    if not prioritize_ids:
        return selected
    for candidate in names[max_keys:]:
        if candidate not in _ITEM_KEY_RANK:
            continue
        for idx in range(len(selected) - 1, -1, -1):
            if selected[idx] not in _ITEM_KEY_RANK:
                selected[idx] = candidate
                break
    return selected


def _item_model_skeleton(
    model: type[BaseModel],
    omit_tree: dict[str, object] | None,
    *,
    max_keys: int = 8,
    prioritize_ids: bool = True,
) -> str:
    visible = [fname for fname, _ in _visible_model_fields(model, omit_tree)]
    if not visible:
        return "{}"
    shown = _select_item_keys(visible, max_keys=max_keys, prioritize_ids=prioritize_ids)
    extra = len(visible) - len(shown)
    body = ", ".join(shown)
    if extra > 0:
        body = f"{body}, +{extra}"
    return "{" + body + "}"


def _nested_child_skeleton(
    fname: str,
    annotation: object,
    sub_omit: dict[str, object] | None,
) -> str:
    unwrapped = _unwrap_annotated(unwrap_optional(annotation))
    origin = get_origin(unwrapped)
    if origin is list:
        args = get_args(unwrapped)
        inner = _unwrap_annotated(unwrap_optional(args[0])) if args else None
        if isinstance(inner, type) and issubclass(inner, BaseModel):
            star_omit = sub_omit.get("*") if isinstance(sub_omit, dict) else None
            return (
                f"{fname}: ["
                f"{_item_model_skeleton(inner, star_omit if isinstance(star_omit, dict) else None, max_keys=8)}"
                "]"
            )
    if origin is dict:
        args = get_args(unwrapped)
        val = _unwrap_annotated(unwrap_optional(args[1])) if len(args) == 2 else None
        if isinstance(val, type) and issubclass(val, BaseModel):
            star_omit = sub_omit.get("*") if isinstance(sub_omit, dict) else None
            return (
                f"{fname}: dict[str, "
                f"{_item_model_skeleton(val, star_omit if isinstance(star_omit, dict) else None, max_keys=6)}"
                "]"
            )
    if isinstance(unwrapped, type) and issubclass(unwrapped, BaseModel):
        vis = [k for k, _ in _visible_model_fields(unwrapped, sub_omit)]
        if 1 <= len(vis) <= 4:
            return f"{fname}: {{{', '.join(vis)}}}"
    return fname


def _root_type_skeleton(
    fname: str,
    annotation: object,
    sub_omit: dict[str, object] | None,
) -> str | None:
    """Derive a typed structural skeleton from one output_model field annotation.

    Returns None when a BaseModel field has zero non-omitted core children (fully omitted by default).
    """
    unwrapped = _unwrap_annotated(annotation)
    if get_origin(unwrapped) in UNION_ORIGINS:
        non_none = [a for a in get_args(unwrapped) if a is not type(None)]
        if len(non_none) == 1:
            return _root_type_skeleton(fname, non_none[0], sub_omit)
        labels = list(
            dict.fromkeys(
                lbl
                for a in non_none
                if (lbl := _root_type_skeleton(fname, a, sub_omit)) is not None
            )
        )
        if not labels:
            return "union"
        return "|".join(labels) if len(labels) <= 3 else "union"

    origin = get_origin(unwrapped)
    if origin is Literal:
        args = get_args(unwrapped)
        joined = "|".join(str(a) for a in args)
        return f"enum({joined})" if len(joined) <= 20 else "enum"
    if origin is list:
        args = get_args(unwrapped)
        if args:
            inner = _unwrap_annotated(unwrap_optional(args[0]))
            if isinstance(inner, type) and issubclass(inner, BaseModel):
                star_omit = sub_omit.get("*") if isinstance(sub_omit, dict) else None
                return (
                    "["
                    + _item_model_skeleton(
                        inner,
                        star_omit if isinstance(star_omit, dict) else None,
                        max_keys=10,
                    )
                    + "]"
                )
            inner_lbl = _brief_type_label(args[0])
            if len(inner_lbl) <= 12:
                return f"list[{inner_lbl}]"
        return "list"
    if origin is dict:
        args = get_args(unwrapped)
        if len(args) == 2:
            val = _unwrap_annotated(unwrap_optional(args[1]))
            if isinstance(val, type) and issubclass(val, BaseModel):
                star_omit = sub_omit.get("*") if isinstance(sub_omit, dict) else None
                return (
                    "dict[str, "
                    + _item_model_skeleton(
                        val,
                        star_omit if isinstance(star_omit, dict) else None,
                        max_keys=6,
                    )
                    + "]"
                )
        return "dict"
    if isinstance(unwrapped, type):
        if issubclass(unwrapped, BaseModel):
            if fname in _SHARED_META_OUTPUT_FIELDS:
                return _item_model_skeleton(
                    unwrapped, sub_omit, max_keys=4, prioritize_ids=False
                )
            vis = _visible_model_fields(unwrapped, sub_omit)
            if not vis:
                return None if (sub_omit or unwrapped.model_fields) else "{}"
            parts = [
                _nested_child_skeleton(
                    cfn,
                    cann,
                    (
                        csub
                        if isinstance(sub_omit, dict)
                        and isinstance(csub := sub_omit.get(cfn), dict)
                        else None
                    ),
                )
                for cfn, cann in vis[:24]
            ]
            if len(vis) > 24:
                parts.append(f"+{len(vis) - 24}")
            return "{" + ", ".join(parts) + "}"
        return unwrapped.__name__
    return "json"


def _compact_output_shape(spec: ToolSpec) -> dict[str, str]:
    omit_tree = _build_omit_tree(spec.default_omit)
    shape: dict[str, str] = {}
    if spec.output_model is not None:
        for fname, field_info in spec.output_model.model_fields.items():
            if fname == "run_metadata":
                continue
            if is_audit_schema_field(fname, field_info, depth=0):
                continue
            if fname in omit_tree and not omit_tree[fname]:
                skeleton = _root_type_skeleton(fname, field_info.annotation, None)
                shape[f"{fname}*"] = skeleton or "omit"
                continue
            raw_sub = omit_tree.get(fname)
            sub_omit = raw_sub if isinstance(raw_sub, dict) else None
            skeleton = _root_type_skeleton(fname, field_info.annotation, sub_omit)
            if skeleton is None:
                if sub_omit is not None:
                    full_skeleton = _root_type_skeleton(
                        fname, field_info.annotation, None
                    )
                    shape[f"{fname}*"] = full_skeleton or "omit"
            else:
                shape[fname] = skeleton
    else:
        for fname in list(spec.output_fields) or list(omit_tree):
            if fname in omit_tree and not omit_tree[fname]:
                shape[f"{fname}*"] = "omit"
            else:
                shape[fname] = "any"
    return shape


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


def describe_brief_spec(spec: ToolSpec) -> ServiceResult:
    """Minimal call contract: MRO-grouped inputs, typed output_shape, and all omit_views."""
    record: ServiceResult = {
        "tool": spec.name,
        "family": spec.family,
        "tradition": spec.tradition,
        "intent": list(spec.intent),
        "tier": spec.tier,
        "input_modes": list(spec.input_modes),
        "summary": spec.summary,
        "input": _compact_input_signature(spec),
        "output_shape": _compact_output_shape(spec),
    }
    if not spec.rest_path or not spec.expose_mcp:
        record["surfaces"] = _surfaces(spec)
    compact_views = _compact_evidence_views(spec)
    if compact_views is not None:
        record["evidence_views"] = compact_views
    return record
