"""Keep internal integrity bookkeeping out of public calculation results and classify Tier-2 audit facts."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import get_args, get_origin

from pydantic import BaseModel, JsonValue
from pydantic.fields import FieldInfo

from fatebridge.utils.typing_utils import non_none_branches

INTEGRITY_FIELD = re.compile(
    r"(?:^|_)(?:sha(?:1|224|256|384|512)|md5|hash(?:es)?|digest(?:s)?|fingerprint(?:s)?)(?:_|$)",
    re.IGNORECASE,
)
PDF_PAGE_FIELD = re.compile(r"(?:^|_)pdf_pages?(?:_|$)")

AUDIT_VIEW_NAME = "audit"
AUDIT_VIEW_PURPOSE = "学术溯源、规则版本与完整回执"
AUDIT_TIER_EXTRA_KEY = "x-fatebridge-tier"
AUDIT_TIER_VALUE = "audit"

AUDIT_EXACT_KEYS: frozenset[str] = frozenset(
    {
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
        "provenance",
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
        "julian_day_tt",
        "julian_day_ut1",
        "time_scale",
        "coordinate_precision",
        "engine_precision",
        "engine_backend",
        "horizon_method",
        "angle_method",
        "sect_convention",
        "equation_of_time_method",
        "equation_of_time_time_scale",
        "end_method",
        "end_source",
        "changed_line_mask",
        "operation_count",
    }
)


_INTEGRITY_CACHE: dict[str, bool] = {}
_JSON_SCALAR_TYPES = (str, int, float, bool, type(None))


def is_integrity_field(name: str) -> bool:
    cached = _INTEGRITY_CACHE.get(name)
    if cached is not None:
        return cached
    matched = INTEGRITY_FIELD.search(name) is not None
    if len(_INTEGRITY_CACHE) < 4096:
        _INTEGRITY_CACHE[name] = matched
    return matched


def public_value(value: JsonValue) -> JsonValue:
    """Copy structured facts while retaining source names, versions and locations.

    Internal validators consume the original result first. This boundary applies
    equally to full responses, projections and stored result bodies; it never
    changes source files or treats missing integrity fields as validation success.
    """
    t = type(value)
    if t in _JSON_SCALAR_TYPES:
        return value
    if t is dict:
        return public_payload(value)  # type: ignore[arg-type]
    if t is list:
        return [public_value(item) for item in value]  # type: ignore[union-attr]
    if isinstance(value, dict):
        return public_payload(value)
    if isinstance(value, (list, tuple)):
        return [public_value(item) for item in value]
    return value


def is_domain_fact(model: type[BaseModel] | None, name: str) -> bool:
    """Recognize an explicitly declared business field whose name also means a digest."""
    field = model.model_fields.get(name) if model is not None else None
    extra = field.json_schema_extra if field is not None else None
    return isinstance(extra, dict) and extra.get("x-fatebridge-domain-fact") is True


def public_payload(
    payload: dict[str, JsonValue], *, output_model: type[BaseModel] | None = None
) -> dict[str, JsonValue]:
    cache = _INTEGRITY_CACHE
    scalar_types = _JSON_SCALAR_TYPES
    out: dict[str, JsonValue] = {}
    for name, value in payload.items():
        if cache.get(name) or (name not in cache and is_integrity_field(name)):
            if not is_domain_fact(output_model, name):
                continue
        vt = type(value)
        if vt in scalar_types:
            out[name] = value
        elif vt is dict:
            out[name] = public_payload(value)  # type: ignore[arg-type]
        elif vt is list:
            out[name] = [public_value(item) for item in value]  # type: ignore[union-attr]
        else:
            out[name] = public_value(value)
    return out


def is_audit_model(model: object) -> bool:
    """Return True when a Pydantic BaseModel subclass is declared audit-tier."""
    if not (isinstance(model, type) and issubclass(model, BaseModel)):
        return False
    extra = model.model_config.get("json_schema_extra")
    return (
        isinstance(extra, dict) and extra.get(AUDIT_TIER_EXTRA_KEY) == AUDIT_TIER_VALUE
    )


def _annotation_is_audit_tier(annotation: object) -> bool:
    branches = non_none_branches(annotation)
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
    if name in AUDIT_EXACT_KEYS or PDF_PAGE_FIELD.search(name) is not None:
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
    if not model.__pydantic_fields_complete__:
        model.model_rebuild()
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
        for branch in non_none_branches(field_info.annotation):
            origin = get_origin(branch)
            if origin is list:
                args = get_args(branch)
                if args:
                    for elem in non_none_branches(args[0]):
                        if isinstance(elem, type) and issubclass(elem, BaseModel):
                            _walk_schema_audit_paths(
                                elem, f"{path}.*", next_visiting, collected
                            )
            elif origin is dict:
                args = get_args(branch)
                if len(args) == 2:
                    for val in non_none_branches(args[1]):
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
    if key in AUDIT_EXACT_KEYS or PDF_PAGE_FIELD.search(key) is not None:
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
        and not value.get("resolution_advisory")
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
