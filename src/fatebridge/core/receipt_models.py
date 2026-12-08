"""Shared execution receipt output contracts, independent of domain models."""

from typing import Literal, get_args

from pydantic import JsonValue, field_validator

from fatebridge.core.contracts.base import PartialOutput, audit_field
from fatebridge.core.public_output import AUDIT_TIER_EXTRA_KEY, AUDIT_TIER_VALUE

Object = dict[str, JsonValue]
EpistemicClass = Literal[
    "empirical_psychometrics",
    "reference_lookup",
    "symbolic_astronomical",
    "symbolic_calendrical",
    "symbolic_divination",
    "cross_tradition_composite",
]
EPISTEMIC_CLASSES: frozenset[str] = frozenset(get_args(EpistemicClass))


class RunMetadata(PartialOutput):
    run_id: str | None = audit_field(full_result="non_null")
    tool_name: str | None = audit_field()
    epistemic_class: str | None = None
    generated_at: str | None = audit_field(full_result="non_null")
    engine: str | None = audit_field(full_result="non_null")
    engine_is_approximate: bool | None = None
    ephemeris_model: str | None = None
    as_of: str | None = None
    clock_timezones: list[str] | None = None
    replay_overrides: Object | None = None
    duration_ms: float | None = audit_field(ge=0)
    warnings: list[str] | None = None
    omitted_views: dict[str, str] | None = None
    omitted_fields: list[str] | None = None
    result_status: str | None = None
    has_conflicts: bool | None = None
    unavailable_fields: list[str] | None = None
    next_tools: list[str] | None = None

    @field_validator("epistemic_class")
    @classmethod
    def _validate_epistemic_class(cls, value: str | None) -> str | None:
        if value is not None and value not in EPISTEMIC_CLASSES:
            raise ValueError(f"Unknown epistemic_class: {value!r}")
        return value


RECEIPT_TELEMETRY_KEYS: frozenset[str] = frozenset(
    name
    for name, field_info in RunMetadata.model_fields.items()
    if isinstance(field_info.json_schema_extra, dict)
    and field_info.json_schema_extra.get(AUDIT_TIER_EXTRA_KEY) == AUDIT_TIER_VALUE
)
