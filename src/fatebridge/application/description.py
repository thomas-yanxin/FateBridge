"""Schema and compact capability descriptions derived from ToolSpec."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from types import UnionType
from typing import Annotated, Literal, get_args, get_origin

from pydantic import BaseModel
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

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

_PAIR_PREFIXES: tuple[str, ...] = ("person1_", "person2_", "inner_", "outer_")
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
_INLINE_ENUM_MAX_ITEMS = 64

_GENDER_ENUM: tuple[object, ...] = ("male", "female", "unknown")
_ZI_HOUR_POLICY_ENUM: tuple[object, ...] = (
    "day_rollover_at_23",
    "night_zi_same_day_next_hour_stem",
    "night_zi_same_day_same_hour_stem",
)
_CHANGSHENG_SCHOOL_ENUM: tuple[object, ...] = (
    "fire_earth_same_palace",
    "water_earth_same_palace",
    "five_element_same_stage",
)
_DUTY_PROFILE_ENUM: tuple[object, ...] = ("sanming", "yuanhai", "6tail", "ditian")
_HOUSE_SYSTEM_FULL_ENUM: tuple[object, ...] = (
    "whole_sign",
    "alcabitus",
    "regiomontanus",
    "placidus",
    "koch",
    "vehlow_equal",
    "polich_page",
    "sripati",
    "equal_mc",
    "equal",
    "campanus",
    "porphyry",
    "morinus",
    "horizontal",
    "meridian",
    "apc",
    "krusinski",
    "carter_poli_equatorial",
    "sunshine",
    "sunshine_alternative",
    "pullen_sd",
    "equal_aries",
    "pullen_sr",
)
_ZODIAC_TYPE_ENUM: tuple[object, ...] = ("tropical", "sidereal")
_CLOCK_BASIS_ENUM: tuple[object, ...] = (
    "civil",
    "local_mean_solar",
    "local_apparent_solar",
)
_ANALYSIS_CALENDAR_ENUM: tuple[object, ...] = ("proleptic_gregorian", "julian")
_HOUR_ORIGIN_ENUM: tuple[object, ...] = ("midnight", "noon")
_UT1_SOURCE_ENUM: tuple[object, ...] = ("swiss_delta_t", "iers_c04")


@dataclass(frozen=True, slots=True)
class _ProfileFieldSpec:
    """Canonical type, enum options, and default for one shared-profile field."""

    type_label: str
    default: object = None
    enum: tuple[object, ...] | None = None


def _format_default_value(value: object) -> str | None:
    """Format a non-None, non-empty scalar/literal/list default for compact signatures."""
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
            return None
        formatted_items: list[str] = []
        for item in value:
            item_text = _format_default_value(item)
            if item_text is None:
                return None
            formatted_items.append(item_text)
        return "[" + ",".join(formatted_items) + "]"
    return None


def _canonical_profile_field_sig(name: str, spec: _ProfileFieldSpec) -> str:
    if spec.enum is not None:
        base = f"{name}({'|'.join(str(v) for v in spec.enum)})"
    else:
        base = f"{name}:{spec.type_label}"
    default_text = _format_default_value(spec.default)
    return f"{base}={default_text}" if default_text is not None else base


_BIRTH_CLOCK_FIELDS: dict[str, _ProfileFieldSpec] = {
    "birth_year": _ProfileFieldSpec("int"),
    "birth_month": _ProfileFieldSpec("int"),
    "birth_day": _ProfileFieldSpec("int"),
    "birth_hour": _ProfileFieldSpec("int"),
    "birth_minute": _ProfileFieldSpec("int", default=0),
    "birth_second": _ProfileFieldSpec("int"),
    "birth_timezone": _ProfileFieldSpec("str"),
    "birth_utc_offset": _ProfileFieldSpec("str"),
    "birth_place": _ProfileFieldSpec("str"),
    "birth_longitude": _ProfileFieldSpec("float"),
    "birth_latitude": _ProfileFieldSpec("float"),
    "name": _ProfileFieldSpec("str"),
    "gender": _ProfileFieldSpec("enum", default="unknown", enum=_GENDER_ENUM),
    "use_true_solar_time": _ProfileFieldSpec("bool", default=True),
}

_PAIR_BIRTH_CLOCK_FIELDS: dict[str, _ProfileFieldSpec] = {
    "birth_year": _ProfileFieldSpec("int"),
    "birth_month": _ProfileFieldSpec("int"),
    "birth_day": _ProfileFieldSpec("int"),
    "birth_hour": _ProfileFieldSpec("int"),
    "birth_minute": _ProfileFieldSpec("int", default=0),
    "birth_second": _ProfileFieldSpec("int"),
    "birth_timezone": _ProfileFieldSpec("str"),
    "birth_utc_offset": _ProfileFieldSpec("str"),
    "birth_place": _ProfileFieldSpec("str"),
    "birth_longitude": _ProfileFieldSpec("float"),
    "birth_latitude": _ProfileFieldSpec("float"),
    "name": _ProfileFieldSpec("str"),
    "gender": _ProfileFieldSpec("enum", default="unknown", enum=_GENDER_ENUM),
    "use_true_solar_time": _ProfileFieldSpec("bool", default=True),
    "zi_hour_policy": _ProfileFieldSpec(
        "enum", default="day_rollover_at_23", enum=_ZI_HOUR_POLICY_ENUM
    ),
}

_BAZI_CLOCK_FIELDS: dict[str, _ProfileFieldSpec] = {
    "birth_second": _ProfileFieldSpec("int"),
    "birth_utc_offset": _ProfileFieldSpec("str"),
    "zi_hour_policy": _ProfileFieldSpec(
        "enum", default="day_rollover_at_23", enum=_ZI_HOUR_POLICY_ENUM
    ),
    "changsheng_school": _ProfileFieldSpec(
        "enum", default="fire_earth_same_palace", enum=_CHANGSHENG_SCHOOL_ENUM
    ),
    "duty_profile": _ProfileFieldSpec(
        "enum", default="sanming", enum=_DUTY_PROFILE_ENUM
    ),
}

_ANALYSIS_CLOCK_FIELDS: dict[str, _ProfileFieldSpec] = {
    "analysis_year": _ProfileFieldSpec("int"),
    "analysis_month": _ProfileFieldSpec("int"),
    "analysis_day": _ProfileFieldSpec("int"),
    "analysis_hour": _ProfileFieldSpec("int"),
    "analysis_minute": _ProfileFieldSpec("int"),
    "analysis_second": _ProfileFieldSpec("int", default=0),
    "analysis_timezone": _ProfileFieldSpec("str"),
    "analysis_utc_offset": _ProfileFieldSpec("str"),
    "analysis_place": _ProfileFieldSpec("str"),
    "analysis_longitude": _ProfileFieldSpec("float"),
}

_TIME_WINDOW_FIELDS: dict[str, _ProfileFieldSpec] = {
    "window_start": _ProfileFieldSpec("str"),
    "window_end": _ProfileFieldSpec("str"),
}

_ANALYSIS_LOCATION_FIELDS: dict[str, _ProfileFieldSpec] = {
    "analysis_place": _ProfileFieldSpec("str"),
    "analysis_longitude": _ProfileFieldSpec("float"),
    "analysis_latitude": _ProfileFieldSpec("float"),
    "analysis_timezone": _ProfileFieldSpec("str"),
}

_CHART_SYSTEM_FIELDS: dict[str, _ProfileFieldSpec] = {
    "house_system": _ProfileFieldSpec(
        "enum", default="placidus", enum=_HOUSE_SYSTEM_FULL_ENUM
    ),
    "zodiac_type": _ProfileFieldSpec(
        "enum", default="tropical", enum=_ZODIAC_TYPE_ENUM
    ),
}

_LOCATION_FIELDS: dict[str, _ProfileFieldSpec] = {
    "analysis_timezone": _ProfileFieldSpec("str"),
    "analysis_place": _ProfileFieldSpec("str"),
    "analysis_longitude": _ProfileFieldSpec("float"),
    "analysis_latitude": _ProfileFieldSpec("float"),
    "analysis_clock_basis": _ProfileFieldSpec(
        "enum", default="civil", enum=_CLOCK_BASIS_ENUM
    ),
    "analysis_calendar": _ProfileFieldSpec(
        "enum", default="proleptic_gregorian", enum=_ANALYSIS_CALENDAR_ENUM
    ),
    "analysis_hour_origin": _ProfileFieldSpec(
        "enum", default="midnight", enum=_HOUR_ORIGIN_ENUM
    ),
    "ut1_source": _ProfileFieldSpec(
        "enum", default="swiss_delta_t", enum=_UT1_SOURCE_ENUM
    ),
}

_PROFILE_FIELD_SPECS: dict[str, dict[str, _ProfileFieldSpec]] = {
    "birth_clock": _BIRTH_CLOCK_FIELDS,
    "bazi_clock": _BAZI_CLOCK_FIELDS,
    "analysis_clock": _ANALYSIS_CLOCK_FIELDS,
    "time_window": _TIME_WINDOW_FIELDS,
    "analysis_location": _ANALYSIS_LOCATION_FIELDS,
    "chart_system": _CHART_SYSTEM_FIELDS,
    "location": _LOCATION_FIELDS,
}

_SHARED_PROFILE_PARAMS: dict[str, str] = {
    **{
        profile_name: ", ".join(
            _canonical_profile_field_sig(fname, fspec)
            for fname, fspec in fields.items()
        )
        for profile_name, fields in _PROFILE_FIELD_SPECS.items()
    },
    "pair_birth_clock": "person1_/person2_ (or inner_/outer_) + "
    + ", ".join(
        _canonical_profile_field_sig(fname, fspec)
        for fname, fspec in _PAIR_BIRTH_CLOCK_FIELDS.items()
    ),
}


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


def describe_spec(spec: ToolSpec) -> ServiceResult:
    """Describe one tool's full schemas, capabilities, and available transports."""
    example = example_input(spec)
    views = evidence_views(spec)
    guidance = call_guidance(spec)
    fields = suggested_fields(spec)
    root_fields = list(spec.output_fields)
    if not root_fields and spec.output_model:
        root_fields = list(spec.output_model.model_fields)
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
        "output_fields": root_fields,
    }
    if fields is not None:
        record["suggested_fields"] = fields
    if spec.default_omit:
        record["default_omit"] = list(spec.default_omit)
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
        if len(labels) <= 3 or all(
            isinstance(_unwrap_annotated(a), type)
            and issubclass(_unwrap_annotated(a), BaseModel)  # type: ignore[arg-type]
            for a in non_none
        ):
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
            inner_base = _unwrap_annotated(unwrap_optional(args[0]))
            if isinstance(inner_base, type) and issubclass(inner_base, BaseModel):
                return f"list[{inner_base.__name__}]"
            inner = _brief_type_label(args[0])
            if len(inner) <= 12:
                return f"list[{inner}]"
        return "list"
    if origin is dict:
        return "dict"
    if isinstance(unwrapped, type):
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
        base = _unwrap_annotated(unwrap_optional(annotation))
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
                    sig = f"{name}:{_brief_type_label(annotation)}"
            else:
                sig = f"{name}:{_brief_type_label(annotation)}"
        else:
            sig = f"{name}:{_brief_type_label(annotation)}"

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
        if _brief_type_label(field_info.annotation) != profile_spec.type_label:
            return False
    actual_default = _extract_field_default(field_info)
    return actual_default == profile_spec.default and type(actual_default) is type(
        profile_spec.default
    )


def _extract_model_types(annotation: object) -> list[type[BaseModel]]:
    """Collect nested Pydantic BaseModel classes referenced directly, in lists/dicts, or in unions."""
    unwrapped = _unwrap_annotated(annotation)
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
    """Derive active shared input profiles and matching covered fields from request MRO & batch_policy."""
    request_model = spec.request_model
    model_fields = request_model.model_fields

    matched_profiles: set[str] = set()
    covered_fields: set[str] = set()

    def _apply_profile(profile_name: str, candidate_names: Iterable[str]) -> None:
        canon_map = _PROFILE_FIELD_SPECS.get(profile_name)
        if canon_map is None:
            return
        any_covered = False
        any_required = False
        for fname in candidate_names:
            fi = model_fields.get(fname)
            fspec = canon_map.get(fname)
            if fi is None or fspec is None:
                continue
            if fi.is_required():
                any_required = True
            elif _field_matches_profile_spec(fi, fspec):
                covered_fields.add(fname)
                any_covered = True
        if any_covered or any_required:
            matched_profiles.add(profile_name)

    for cls in reversed(request_model.__mro__):
        profile_name = _MIXIN_PROFILE_BY_CLASS.get(cls.__name__)
        if profile_name and issubclass(cls, BaseModel):
            _apply_profile(profile_name, cls.model_fields.keys())

    # Flat models that declare canonical clock/system fields directly on the leaf class
    if {"birth_year", "birth_month", "birth_day"} <= set(model_fields):
        _apply_profile("birth_clock", _BIRTH_CLOCK_FIELDS.keys())

    if {"analysis_year", "analysis_month", "analysis_day"} <= set(model_fields):
        _apply_profile("analysis_clock", _ANALYSIS_CLOCK_FIELDS.keys())

    if {"house_system", "zodiac_type"} <= set(model_fields):
        _apply_profile("chart_system", _CHART_SYSTEM_FIELDS.keys())

    if spec.batch_policy.subject_mode == "pair" and spec.batch_policy.pair_prefixes:
        pair_covered = False
        pair_required = False
        for fname, fi in model_fields.items():
            matched_prefix = next(
                (p for p in spec.batch_policy.pair_prefixes if fname.startswith(p)),
                None,
            )
            if matched_prefix is None:
                continue
            suffix = fname[len(matched_prefix) :]
            fspec = _PAIR_BIRTH_CLOCK_FIELDS.get(suffix)
            if fspec is None:
                continue
            if fi.is_required():
                pair_required = True
            elif _field_matches_profile_spec(fi, fspec):
                covered_fields.add(fname)
                pair_covered = True
        if pair_covered or pair_required:
            matched_profiles.add("pair_birth_clock")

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


def _compact_input_signature(
    spec: ToolSpec,
) -> tuple[dict[str, object], dict[str, str]]:
    """Emit required fields, MRO-derived shared input_profiles, window badge, tool-own optionals, and input_models."""
    request_model = spec.request_model
    profiles, profiled_fields = _resolve_input_profiles(spec)

    required_fields = [
        (name, field_info)
        for name, field_info in request_model.model_fields.items()
        if field_info.is_required()
    ]
    optional_fields = [
        (name, request_model.model_fields[name])
        for name in _leaf_first_field_names(request_model)
        if not request_model.model_fields[name].is_required()
        and name not in profiled_fields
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

    if optional:
        signature["optional"] = ", ".join(optional)

    input_models = _collect_input_models(
        [fi for _, fi in required_fields] + [fi for _, fi in optional_fields]
    )
    return signature, input_models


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


def _item_model_skeleton(
    model: type[BaseModel],
    omit_tree: dict[str, object] | None,
) -> str:
    visible = [fname for fname, _ in _visible_model_fields(model, omit_tree)]
    if not visible:
        return "{}"
    return "{" + ", ".join(visible) + "}"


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
                f"{_item_model_skeleton(inner, star_omit if isinstance(star_omit, dict) else None)}"
                "]"
            )
    if origin is dict:
        args = get_args(unwrapped)
        val = _unwrap_annotated(unwrap_optional(args[1])) if len(args) == 2 else None
        if isinstance(val, type) and issubclass(val, BaseModel):
            star_omit = sub_omit.get("*") if isinstance(sub_omit, dict) else None
            return (
                f"{fname}: dict[str, "
                f"{_item_model_skeleton(val, star_omit if isinstance(star_omit, dict) else None)}"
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
                    )
                    + "]"
                )
        return "dict"
    if isinstance(unwrapped, type):
        if issubclass(unwrapped, BaseModel):
            if fname in _SHARED_META_OUTPUT_FIELDS:
                return _item_model_skeleton(unwrapped, sub_omit)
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
                for cfn, cann in vis
            ]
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
    """Minimal call contract: typed inputs, input_models, output_shape, and all omit_views."""
    input_sig, input_models = _compact_input_signature(spec)
    record: ServiceResult = {
        "tool": spec.name,
        "family": spec.family,
        "tradition": spec.tradition,
        "intent": list(spec.intent),
        "tier": spec.tier,
        "input_modes": list(spec.input_modes),
        "summary": spec.summary,
        "input": input_sig,
        **({"input_models": input_models} if input_models else {}),
        "output_shape": _compact_output_shape(spec),
    }
    if not spec.rest_path or not spec.expose_mcp:
        record["surfaces"] = _surfaces(spec)
    compact_views = _compact_evidence_views(spec)
    if compact_views is not None:
        record["evidence_views"] = compact_views
    return record
