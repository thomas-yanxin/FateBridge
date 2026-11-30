"""Architectural invariants for canonical compact Draft 2020-12 JSON Schemas."""

from __future__ import annotations

import json
from enum import Enum
from typing import Literal

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field

from fatebridge.core.schema_cache import clear_contract_caches, model_schema
from fatebridge.services.tool_catalog import all_catalog


class _SampleEnum(str, Enum):
    ALPHA = "alpha"
    BETA = "beta"


class _Nested(BaseModel):
    value: int = Field(ge=0)


class _ExplicitTitleModel(BaseModel):
    model_config = ConfigDict(title="ExplicitModelTitle")

    explicit_field: str = Field(title="Explicit Field Title")
    auto_field: int


class _EdgeModel(BaseModel):
    # Property names that collide with JSON Schema keywords must stay untouched.
    title: str | None = None
    anyOf: list[str] | None = None
    default: int | None = None
    properties: dict[str, int] | None = None
    constrained_hour: int | None = Field(default=None, ge=0, le=23)
    nullable_enum: _SampleEnum | None = None
    nullable_literal: Literal["a", "b"] | None = None
    nullable_const: Literal["only"] | None = None
    multi_union: int | str | None = None
    nullable_ref: _Nested | None = None
    non_null_default: bool = True
    required_int: int


def test_compact_schema_strips_auto_titles_and_preserves_explicit_metadata() -> None:
    clear_contract_caches()
    explicit = model_schema(_ExplicitTitleModel)
    Draft202012Validator.check_schema(explicit)
    assert explicit["title"] == "ExplicitModelTitle"
    assert explicit["properties"]["explicit_field"]["title"] == "Explicit Field Title"
    assert "title" not in explicit["properties"]["auto_field"]

    edge = model_schema(_EdgeModel)
    Draft202012Validator.check_schema(edge)
    assert "title" not in edge
    assert "title" not in edge["$defs"]["_Nested"]
    assert "title" not in edge["$defs"]["_SampleEnum"]
    # User property literally named "title" is preserved as a property key, not stripped.
    assert edge["properties"]["title"] == {"type": ["string", "null"]}
    assert edge["properties"]["anyOf"] == {
        "type": ["array", "null"],
        "items": {"type": "string"},
    }
    assert edge["properties"]["default"] == {"type": ["integer", "null"]}
    assert edge["properties"]["properties"] == {
        "type": ["object", "null"],
        "additionalProperties": {"type": "integer"},
    }


def test_compact_schema_collapses_nullable_types_and_preserves_validation_semantics() -> (
    None
):
    schema = model_schema(_EdgeModel)
    validator = Draft202012Validator(schema)
    props = schema["properties"]

    # Nullable primitive with numeric bounds collapses cleanly without default: null.
    assert props["constrained_hour"] == {
        "type": ["integer", "null"],
        "minimum": 0,
        "maximum": 23,
    }
    # Nullable Literal / const collapses to type + enum including null.
    assert props["nullable_literal"] == {
        "type": ["string", "null"],
        "enum": ["a", "b", None],
    }
    assert props["nullable_const"] == {
        "type": ["string", "null"],
        "enum": ["only", None],
    }
    # Multi-type primitive union collapses to type array.
    assert props["multi_union"] == {"type": ["integer", "string", "null"]}
    # Nullable $ref retains Draft 2020-12 anyOf (sibling $ref + type is logical AND).
    assert props["nullable_ref"] == {
        "anyOf": [{"$ref": "#/$defs/_Nested"}, {"type": "null"}]
    }
    # Non-null defaults are never dropped.
    assert props["non_null_default"] == {"default": True, "type": "boolean"}

    # Semantic equivalence checks across valid and invalid inputs.
    assert validator.is_valid({"required_int": 1})
    assert validator.is_valid(
        {
            "required_int": 1,
            "constrained_hour": None,
            "nullable_literal": None,
            "nullable_const": None,
            "nullable_enum": None,
            "nullable_ref": None,
            "multi_union": None,
        }
    )
    assert validator.is_valid(
        {
            "required_int": 1,
            "constrained_hour": 23,
            "nullable_literal": "a",
            "nullable_const": "only",
            "nullable_enum": "alpha",
            "nullable_ref": {"value": 3},
            "multi_union": "ok",
        }
    )
    for bad in (
        {"required_int": 1, "constrained_hour": 24},
        {"required_int": 1, "constrained_hour": True},
        {"required_int": 1, "nullable_literal": "c"},
        {"required_int": 1, "nullable_const": "other"},
        {"required_int": 1, "nullable_ref": {"value": -1}},
    ):
        assert not validator.is_valid(bad), bad


def test_all_catalog_schemas_are_valid_draft_2020_12_and_compact() -> None:
    def _has_schema_title(node: object) -> bool:
        if not isinstance(node, dict):
            return False
        if "title" in node:
            return True
        for kw in ("properties", "patternProperties", "$defs", "definitions"):
            mapping = node.get(kw)
            if isinstance(mapping, dict) and any(
                _has_schema_title(child) for child in mapping.values()
            ):
                return True
        for kw in ("anyOf", "oneOf", "allOf", "prefixItems"):
            items = node.get(kw)
            if isinstance(items, list) and any(_has_schema_title(c) for c in items):
                return True
        for kw in ("items", "additionalProperties", "not", "if", "then", "else"):
            if _has_schema_title(node.get(kw)):
                return True
        return False

    input_bytes = 0
    output_bytes = 0
    for spec in all_catalog():
        in_schema = model_schema(spec.request_model)
        Draft202012Validator.check_schema(in_schema)
        assert not _has_schema_title(in_schema), f"{spec.name} input leaked title"
        input_bytes += len(
            json.dumps(in_schema, ensure_ascii=False, separators=(",", ":")).encode()
        )
        if spec.output_model is not None:
            out_schema = model_schema(spec.output_model)
            Draft202012Validator.check_schema(out_schema)
            assert not _has_schema_title(out_schema), f"{spec.name} output leaked title"
            output_bytes += len(
                json.dumps(
                    out_schema, ensure_ascii=False, separators=(",", ":")
                ).encode()
            )

    assert input_bytes < 400_000, input_bytes
    assert output_bytes < 3_500_000, output_bytes
