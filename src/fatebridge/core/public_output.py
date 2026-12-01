"""Keep internal integrity bookkeeping out of public calculation results and classify Tier-2 audit facts."""

from __future__ import annotations

import re
from functools import lru_cache
from types import UnionType
from typing import Annotated, get_args, get_origin

from pydantic import BaseModel, JsonValue
from pydantic.fields import FieldInfo

from fatebridge.utils.json_values import same_value

INTEGRITY_FIELD = re.compile(
    r"(?:^|_)(?:sha\d*|md5|hash(?:es)?|digest(?:s)?|fingerprint(?:s)?)(?:_|$)",
    re.IGNORECASE,
)

AUDIT_VIEW_NAME = "audit"
AUDIT_VIEW_PURPOSE = (
    "学术溯源、规则版本、历法/星历工程依据与完整执行回执"
    "（含 run_id、generated_at、duration_ms、engine、as_of）"
)
AUDIT_TIER_EXTRA_KEY = "x-fatebridge-tier"
AUDIT_TIER_VALUE = "audit"

RECEIPT_TELEMETRY_KEYS: frozenset[str] = frozenset(
    {"run_id", "generated_at", "duration_ms", "engine", "tool_name"}
)

# Unambiguous scholarly provenance and engineering/ephemeris/solver keys.
# Never include ambiguous domain keys ("source", "basis", "meta", "note");
# handle audit-only instances of those declaratively via AUDIT_FACT in contracts.
AUDIT_EXACT_KEYS: frozenset[str] = frozenset(
    {
        # Bibliographic / Academic
        "ruleset",
        "ruleset_id",
        "rule_id",
        "method_id",
        "model_id",
        "policy_id",
        "corpus_id",
        "edition_status",
        "source_title",
        "source_authors",
        "source_pages",
        "source_pdf_pages",
        "source_pdf_page_one_based",
        "source_url",
        "source_section",
        "source_kind",
        "source_date",
        "source_id",
        "source_contexts",
        "citation",
        "author",
        "version",
        "derivation_policy",
        "yuantang_derivation",
        "diurnal_evidence",
        "condition_evidence",
        "classical_conformance",
        "classical_acceptance",
        "classical_acceptance_passed",
        "dsl",
        "rule_profiles",
        "moving_yaoci_rendering",
        "counting_basis",
        "triplicity_policy",
        "nature_policy",
        # Engineering / Ephemeris / Calendar / Solver
        "calculation_basis",
        "calculation_policy",
        "calculation_options",
        "progression_options",
        "calendar_policy",
        "calendar_rules",
        "precision_policy",
        "utc_representation",
        "solver",
        "ephemeris_model",
        "ephemeris_version",
        "resolution_provider",
        "require_swiss_files",
        "timezone_rules",
        "civil_point",
        "comparison_policy",
        "physical_ephemeris_source",
        "schema_version",
        "null_star_fields_omitted",
        "house_system_code",
        "utc_offset_seconds",
        "validation",
        "sector_profile",
        "lunar_calendar_support",
        "provided_fields",
        "defaulted_from_clock",
        "fixed_defaults",
        "label_precision",
        "precision_status",
        "engine",
    }
)

_UNION_ORIGINS = (UnionType, get_origin(Annotated[int, "u"] | None))


@lru_cache(maxsize=1024)
def is_integrity_field(name: str) -> bool:
    return (
        name in {"first_record_identities", "pixel_firsts"}
        or INTEGRITY_FIELD.search(name) is not None
    )


def public_value(value: JsonValue) -> JsonValue:
    """Copy structured facts while retaining source names, versions and locations.

    Internal validators consume the original result first. This boundary applies
    equally to full responses, projections and stored result bodies; it never
    changes source files or treats missing integrity fields as validation success.
    """
    if isinstance(value, dict):
        return public_payload(value)
    if isinstance(value, (list, tuple)):
        return [public_value(item) for item in value]
    return value


def public_payload(payload: dict[str, JsonValue]) -> dict[str, JsonValue]:
    return {
        name: public_value(value)
        for name, value in payload.items()
        if not is_integrity_field(name)
    }


def same_public_value(left: object, right: object) -> bool:
    return same_value(left, right, exclude_field=is_integrity_field)


def _unwrap_annotated(annotation: object) -> object:
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    return annotation


def _non_none_branches(annotation: object) -> list[object]:
    unwrapped = _unwrap_annotated(annotation)
    if get_origin(unwrapped) in _UNION_ORIGINS:
        branches: list[object] = []
        for member in get_args(unwrapped):
            if member is type(None):
                continue
            branches.extend(_non_none_branches(member))
        return branches
    return [unwrapped]


def is_audit_model(model: object) -> bool:
    """Return True when a Pydantic BaseModel subclass is declared audit-tier."""
    if not (isinstance(model, type) and issubclass(model, BaseModel)):
        return False
    extra = model.model_config.get("json_schema_extra")
    return (
        isinstance(extra, dict) and extra.get(AUDIT_TIER_EXTRA_KEY) == AUDIT_TIER_VALUE
    )


def _annotation_is_audit_tier(annotation: object) -> bool:
    branches = _non_none_branches(annotation)
    if not branches:
        return False
    for branch in branches:
        origin = get_origin(branch)
        if origin is list:
            args = get_args(branch)
            if not args or not _annotation_is_audit_tier(args[0]):
                return False
        elif origin is dict:
            args = get_args(branch)
            if len(args) != 2 or not _annotation_is_audit_tier(args[1]):
                return False
        elif not is_audit_model(branch):
            return False
    return True


def is_audit_schema_field(name: str, field_info: FieldInfo, *, depth: int = 1) -> bool:
    """Return True when a contract field is statically audit-tier."""
    if name in AUDIT_EXACT_KEYS:
        return True
    if depth == 0 and name == "analysis_type":
        return True
    extra = field_info.json_schema_extra
    if isinstance(extra, dict) and extra.get(AUDIT_TIER_EXTRA_KEY) == AUDIT_TIER_VALUE:
        return True
    return _annotation_is_audit_tier(field_info.annotation)


def _walk_schema_audit_paths(
    model: type[BaseModel],
    prefix: str,
    visiting: frozenset[type[BaseModel]],
    collected: list[str],
) -> None:
    if model in visiting:
        return
    next_visiting = visiting | {model}
    for fname, field_info in model.model_fields.items():
        if not prefix and fname == "run_metadata":
            continue
        path = f"{prefix}.{fname}" if prefix else fname
        extra = field_info.json_schema_extra
        if (
            isinstance(extra, dict)
            and extra.get(AUDIT_TIER_EXTRA_KEY) == AUDIT_TIER_VALUE
        ) or _annotation_is_audit_tier(field_info.annotation):
            collected.append(path)
            continue
        for branch in _non_none_branches(field_info.annotation):
            origin = get_origin(branch)
            if origin is list:
                args = get_args(branch)
                if args:
                    for elem in _non_none_branches(args[0]):
                        if isinstance(elem, type) and issubclass(elem, BaseModel):
                            _walk_schema_audit_paths(
                                elem, f"{path}.*", next_visiting, collected
                            )
            elif origin is dict:
                args = get_args(branch)
                if len(args) == 2:
                    for val in _non_none_branches(args[1]):
                        if isinstance(val, type) and issubclass(val, BaseModel):
                            _walk_schema_audit_paths(
                                val, f"{path}.*", next_visiting, collected
                            )
            elif isinstance(branch, type) and issubclass(branch, BaseModel):
                _walk_schema_audit_paths(branch, path, next_visiting, collected)


@lru_cache(maxsize=256)
def schema_audit_paths(model: type[BaseModel] | None) -> tuple[str, ...]:
    """Return deduplicated dotted path patterns for declaratively audit-tier fields."""
    if model is None or not (isinstance(model, type) and issubclass(model, BaseModel)):
        return ()
    collected: list[str] = []
    _walk_schema_audit_paths(model, "", frozenset(), collected)
    return tuple(dict.fromkeys(collected))


def is_audit_entry(key: str, value: JsonValue, *, depth: int) -> bool:
    """Return True when a runtime key/value pair belongs to the opt-in Tier-2 audit view."""
    if key in AUDIT_EXACT_KEYS:
        return True
    if key == "analysis_type" and depth == 0:
        return True
    if key == "fold" and type(value) is int and value == 0:
        return True
    if key == "effect_status" and value == "relation_only":
        return True
    if (
        key == "time_adjustment"
        and isinstance(value, dict)
        and value.get("applied") is False
        and not value.get("fallback_reason")
        and not value.get("warning")
    ):
        return True
    if (
        key == "birth_time_sensitivity"
        and isinstance(value, dict)
        and value.get("status") == "not_assessed"
    ):
        return True
    if (
        key == "coverage"
        and isinstance(value, dict)
        and not value.get("missing_inputs")
        and value.get("requested_analysis_status") == "complete"
    ):
        return True
    if (
        key == "focus"
        and isinstance(value, dict)
        and value.get("focus") == "general"
        and value.get("focused_aspect_count") == 0
    ):
        return True
    if (
        key == "scope"
        and isinstance(value, str)
        and (len(value) > 32 or " " in value or "。" in value or "；" in value)
    ):
        return True
    return False
