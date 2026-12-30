"""Bounded caches for immutable model contracts, never requests or results."""

from copy import deepcopy
from functools import lru_cache
from threading import RLock

from pydantic import BaseModel, ConfigDict
from pydantic.json_schema import (
    GenerateJsonSchema,
    JsonSchemaMode,
    JsonSchemaValue,
)
from pydantic_core import CoreSchema, core_schema

SCHEMA_CACHE_LOCK = RLock()

_SCHEMA_DICT_KEYWORDS = (
    "properties",
    "patternProperties",
    "$defs",
    "definitions",
    "dependentSchemas",
)
_SCHEMA_LIST_KEYWORDS = ("anyOf", "oneOf", "allOf", "prefixItems")
_SINGLE_SCHEMA_KEYWORDS = (
    "items",
    "additionalProperties",
    "contains",
    "not",
    "if",
    "then",
    "else",
    "propertyNames",
    "unevaluatedItems",
    "unevaluatedProperties",
)
_UNMERGEABLE_ANYOF_KEYS = frozenset(
    {
        "$ref",
        "$dynamicRef",
        "anyOf",
        "oneOf",
        "allOf",
        "not",
        "if",
        "then",
        "else",
    }
)


def _merge_types(existing: object, extra: str) -> str | list[str]:
    types: list[str] = (
        [existing]
        if isinstance(existing, str)
        else (
            [item for item in existing if isinstance(item, str)]
            if isinstance(existing, list)
            else []
        )
    )
    if extra not in types:
        types.append(extra)
    return types[0] if len(types) == 1 else types


def _allows_null(node: JsonSchemaValue) -> bool:
    schema_type = node.get("type")
    if schema_type == "null" or (
        isinstance(schema_type, list) and "null" in schema_type
    ):
        return True
    for keyword in ("anyOf", "oneOf"):
        branches = node.get(keyword)
        if isinstance(branches, list) and any(
            isinstance(branch, dict) and _allows_null(branch) for branch in branches
        ):
            return True
    return False


def _collapse_anyof(node: JsonSchemaValue) -> None:
    branches = node.get("anyOf")
    if not isinstance(branches, list) or len(branches) < 2:
        return

    if "type" not in node and all(
        isinstance(branch, dict) and set(branch) == {"type"} for branch in branches
    ):
        merged_types: list[str] = []
        for branch in branches:
            branch_type = branch["type"]
            items = [branch_type] if isinstance(branch_type, str) else branch_type
            if not isinstance(items, list) or not all(
                isinstance(item, str) for item in items
            ):
                return
            for item in items:
                if item not in merged_types:
                    merged_types.append(item)
        del node["anyOf"]
        node["type"] = merged_types[0] if len(merged_types) == 1 else merged_types
        return

    null_branch = {"type": "null"}
    if len(branches) == 2 and null_branch in branches:
        other = branches[0] if branches[1] == null_branch else branches[1]
        if not isinstance(other, dict) or other == null_branch:
            return
        other_type = other.get("type")
        if not (
            isinstance(other_type, str)
            or (
                isinstance(other_type, list)
                and other_type
                and all(isinstance(item, str) for item in other_type)
            )
        ):
            return
        if any(key in other for key in _UNMERGEABLE_ANYOF_KEYS):
            return

        merged = dict(other)
        if "const" in merged:
            const_value = merged.pop("const")
            if "enum" in merged or "enum" in node:
                return
            merged["enum"] = [const_value, None] if const_value is not None else [None]
        elif "enum" in merged:
            enum_values = merged["enum"]
            if not isinstance(enum_values, list):
                return
            updated_enum = list(enum_values)
            if None not in updated_enum:
                updated_enum.append(None)
            merged["enum"] = updated_enum

        if any(key in node for key in merged if key != "anyOf"):
            return

        merged["type"] = _merge_types(other_type, "null")
        del node["anyOf"]
        node.update(merged)


def _compact_schema(
    node: JsonSchemaValue,
    *,
    auto_enum_titles: frozenset[str] = frozenset(),
) -> None:
    """Normalize a JSON Schema Draft 2020-12 node in place without changing semantics."""
    for keyword in _SCHEMA_DICT_KEYWORDS:
        mapping = node.get(keyword)
        if isinstance(mapping, dict):
            for child in mapping.values():
                if isinstance(child, dict):
                    _compact_schema(child, auto_enum_titles=auto_enum_titles)

    for keyword in _SCHEMA_LIST_KEYWORDS:
        items = node.get(keyword)
        if isinstance(items, list):
            for child in items:
                if isinstance(child, dict):
                    _compact_schema(child, auto_enum_titles=auto_enum_titles)

    for keyword in _SINGLE_SCHEMA_KEYWORDS:
        child = node.get(keyword)
        if isinstance(child, dict):
            _compact_schema(child, auto_enum_titles=auto_enum_titles)

    if (
        auto_enum_titles
        and "enum" in node
        and isinstance(node.get("title"), str)
        and node["title"] in auto_enum_titles
    ):
        del node["title"]

    _collapse_anyof(node)

    properties = node.get("properties")
    if isinstance(properties, dict):
        required_raw = node.get("required")
        required = set(required_raw) if isinstance(required_raw, list) else set()
        for prop_name, prop_schema in properties.items():
            if (
                isinstance(prop_schema, dict)
                and prop_name not in required
                and "default" in prop_schema
                and prop_schema["default"] is None
                and _allows_null(prop_schema)
            ):
                del prop_schema["default"]


class CompactJsonSchema(GenerateJsonSchema):
    """Canonical compact Draft 2020-12 JSON Schema generator for FateBridge contracts."""

    _auto_enum_titles: set[str]

    def field_title_should_be_set(self, schema: object) -> bool:
        return False

    def _update_class_schema(
        self, json_schema: JsonSchemaValue, cls: type[object], config: ConfigDict
    ) -> None:
        had_title = "title" in json_schema
        super()._update_class_schema(json_schema, cls, config)
        extra = config.get("json_schema_extra")
        extra_has_title = isinstance(extra, dict) and "title" in extra
        if (
            not had_title
            and config.get("title") is None
            and config.get("model_title_generator") is None
            and not extra_has_title
            and json_schema.get("title") == cls.__name__
        ):
            json_schema.pop("title", None)

    def enum_schema(self, schema: core_schema.EnumSchema) -> JsonSchemaValue:
        self._auto_enum_titles.add(schema["cls"].__name__)
        result = super().enum_schema(schema)
        result.pop("title", None)
        return result

    def generate(
        self, schema: CoreSchema, mode: JsonSchemaMode = "validation"
    ) -> JsonSchemaValue:
        self._auto_enum_titles = set()
        result = super().generate(schema, mode=mode)
        _compact_schema(result, auto_enum_titles=frozenset(self._auto_enum_titles))
        return result


class _SchemaRevision:
    """Keep the schema alive so a recycled object id cannot hit an old entry."""

    def __init__(self, schema: CoreSchema | None) -> None:
        self.schema: CoreSchema | None = schema

    def __hash__(self) -> int:
        return id(self.schema) if self.schema is not None else 0

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _SchemaRevision) and self.schema is other.schema


def model_core_schema_for_json_schema(model: type[BaseModel]) -> CoreSchema:
    """Return a model's CoreSchema without compiling Rust validators/serializers."""
    if model.__pydantic_complete__:
        return model.__pydantic_core_schema__
    try:
        from pydantic._internal._config import ConfigWrapper
        from pydantic._internal._generate_schema import GenerateSchema
        from pydantic._internal._model_construction import (
            get_model_typevars_map,
            rebuild_model_fields,
        )
        from pydantic._internal._namespace_utils import NsResolver

        config_wrapper = ConfigWrapper(model.model_config)
        ns_resolver = NsResolver(parent_namespace=model.__pydantic_parent_namespace__)
        typevars_map = get_model_typevars_map(model)
        if not model.__pydantic_fields_complete__:
            rebuilt = rebuild_model_fields(
                model,
                config_wrapper=config_wrapper,
                ns_resolver=ns_resolver,
                typevars_map=typevars_map,
            )
            # Pydantic 2.12 returns dict[str, FieldInfo]; 2.14+ returns (fields, extra_info).
            if isinstance(rebuilt, dict):
                model.__pydantic_fields__ = rebuilt
            elif isinstance(rebuilt, tuple) and len(rebuilt) == 2:
                model.__pydantic_fields__, model.__pydantic_extra_info__ = rebuilt
            else:
                raise TypeError(
                    f"Unexpected rebuild_model_fields return type: {type(rebuilt).__name__}"
                )
        gen_schema = GenerateSchema(config_wrapper, ns_resolver, typevars_map)
        schema = gen_schema.generate_schema(model)
        return gen_schema.clean_schema(schema)
    except (ImportError, AttributeError, TypeError):
        model.model_rebuild()
        return model.__pydantic_core_schema__


def _revision(model: type[BaseModel]) -> _SchemaRevision:
    if model.__pydantic_complete__:
        return _SchemaRevision(model.__pydantic_core_schema__)
    return _SchemaRevision(None)


@lru_cache(maxsize=256)
def _schema(model: type[BaseModel], revision: _SchemaRevision) -> JsonSchemaValue:
    """Private snapshot; revision is part of the cache key, not wire data."""
    if revision.schema is not None:
        return model.model_json_schema(schema_generator=CompactJsonSchema)
    core = model_core_schema_for_json_schema(model)
    return CompactJsonSchema().generate(core, mode="validation")


def compact_json_schema(schema: JsonSchemaValue) -> None:
    """Compact nullable Draft 2020-12 branches and redundant null defaults in place."""
    _compact_schema(schema)


def model_schema(model: type[BaseModel]) -> JsonSchemaValue:
    """Return an independent public copy of the canonical compact validation schema.

    The lock prevents concurrent cold calls from generating the same schema
    multiple times. Neither transports nor callers can mutate the snapshot.
    """
    with SCHEMA_CACHE_LOCK:
        return deepcopy(_schema(model, _revision(model)))


def clear_contract_caches() -> None:
    """Explicitly invalidate contracts after changing model configuration/hooks.

    Registered models are otherwise immutable for the process lifetime. Tests
    and dynamic integrations must clear this cache when changing schema hooks
    or nested models without rebuilding their root models.
    """
    with SCHEMA_CACHE_LOCK:
        _schema.cache_clear()
